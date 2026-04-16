"""
Tasks Celery para processamento de webhooks de liquidação Pix.
"""
from celery import shared_task
from datetime import datetime, timezone

from app.services.tasks_whatsapp import enviar_whatsapp_template, log_auditoria_task
from app.services.movimentacao_service import registrar_movimentacao
from app.schemas import MovimentacaoCreate


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def processar_webhook_pix_efi(self, payload):
    """
    Processa webhook da Efí confirmando pagamento Pix.
    Fluxo:
    1. Valida o payload
    2. Identifica a cobrança pelo txid
    3. Atualiza status da cobrança
    4. Cria movimentação financeira no Ledger
    5. Envia WhatsApp de confirmação
    6. Gera próximo hash do Ledger
    """
    from app.database import SessionLocal
    from app.models import Cobranca, Cooperado
    from app.security import revelar_dado_sensivel
    
    db = SessionLocal()
    try:
        # Log recebimento
        log_auditoria_task.delay(
            tipo_evento="WEBHOOK_RECEBIDO",
            task_id=self.request.id,
            cooperado_id=None,
            provedor="EFI",
            status_code=200,
            mensagem_status="received",
            detalhes={"payload_summary": str(payload)[:500]}
        )
        
        # Extrai dados do webhook
        pix_data = payload.get("pix", [{}])[0]
        txid = pix_data.get("txid")
        valor_pago = pix_data.get("valor")
        horario_pagamento = pix_data.get("horario")
        end_to_end_id = pix_data.get("endToEndId")
        
        if not txid:
            raise ValueError("txid não encontrado no webhook")
        
        # Busca cobrança pelo txid
        cobranca = db.query(Cobranca).filter(Cobranca.pix_txid == txid).first()
        if not cobranca:
            log_auditoria_task.delay(
                tipo_evento="WEBHOOK_COBRANCA_NAO_ENCONTRADA",
                task_id=self.request.id,
                cooperado_id=None,
                provedor="EFI",
                status_code=404,
                mensagem_status="cobranca_not_found",
                detalhes={"txid": txid, "valor": valor_pago}
            )
            return {"status": "ignored", "reason": "txid not found"}
        
        # Verifica se já não foi paga
        if cobranca.status == 'PAGO':
            return {"status": "already_paid", "cobranca_id": cobranca.id}
        
        cooperado = cobranca.cooperado
        
        # 1. Atualiza cobrança
        cobranca.status = 'PAGO'
        cobranca.data_pagamento = datetime.now(timezone.utc)
        
        # 2. Cria movimentação no Ledger (hash chaining automático)
        movimentacao_data = MovimentacaoCreate(
            cooperado_id=cooperado.id,
            tipo_taxa=cobranca.descricao,  # Ou mapear para categoria específica
            valor=float(valor_pago),
            metodo_pagamento="PIX",
            id_transacao_gateway=end_to_end_id
        )
        
        movimentacao = registrar_movimentacao(db, movimentacao_data)
        cobranca.movimentacao_id = movimentacao.id
        
        db.commit()
        
        # 3. Envia confirmação WhatsApp
        nome_cooperado = revelar_dado_sensivel(cooperado.nome_cripto)
        primeiro_nome = nome_cooperado.split()[0] if nome_cooperado else "Cooperado"
        valor_fmt = f"R$ {float(valor_pago):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        
        enviar_whatsapp_template.delay(
            cooperado_id=cooperado.id,
            telefone=cooperado.telefone if hasattr(cooperado, 'telefone') else None,
            template_name="pagamento_confirmado",
            parametros=[
                primeiro_nome,
                cobranca.descricao,
                valor_fmt,
                movimentacao.hash_atual[:16]  # Hash curto para referência
            ]
        )
        
        # 4. Log de sucesso
        log_auditoria_task.delay(
            tipo_evento="PIX_LIQUIDADO",
            task_id=self.request.id,
            cooperado_id=cooperado.id,
            provedor="EFI",
            status_code=200,
            mensagem_status="paid",
            detalhes={
                "txid": txid,
                "cobranca_id": cobranca.id,
                "movimentacao_id": movimentacao.id,
                "hash_atual": movimentacao.hash_atual,
                "valor": valor_pago,
                "end_to_end_id": end_to_end_id
            }
        )
        
        return {
            "status": "processed",
            "cobranca_id": cobranca.id,
            "movimentacao_id": movimentacao.id,
            "hash_chain": movimentacao.hash_atual
        }
        
    except Exception as exc:
        db.rollback()
        log_auditoria_task.delay(
            tipo_evento="WEBHOOK_PROCESSAMENTO_FALHA",
            task_id=self.request.id,
            cooperado_id=cobranca.cooperado_id if 'cobranca' in locals() and cobranca else None,
            provedor="EFI",
            status_code=500,
            mensagem_status="failed",
            detalhes={"erro": str(exc), "txid": payload.get("pix", [{}])[0].get("txid")}
        )
        raise self.retry(exc=exc)
    finally:
        db.close()


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def processar_webhook_starkbank(self, payload):
    """
    Processa webhook da Stark Bank (se usado como alternativa/complemento).
    """
    from app.database import SessionLocal
    
    db = SessionLocal()
    try:
        # StarkBank envia eventos diferentes
        evento = payload.get("event", {})
        tipo = evento.get("log", {}).get("type")
        
        log_auditoria_task.delay(
            tipo_evento="WEBHOOK_STARKBANK_RECEBIDO",
            task_id=self.request.id,
            cooperado_id=None,
            provedor="STARKBANK",
            status_code=200,
            mensagem_status="received",
            detalhes={"event_type": tipo}
        )
        
        # Implementar lógica específica da StarkBank se necessário
        return {"status": "received", "event_type": tipo}
        
    finally:
        db.close()
