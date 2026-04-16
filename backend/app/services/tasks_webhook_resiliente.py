"""
MoneyLayer - Tasks Webhook Refatoradas com Separação de Responsabilidades
Orbe Systems - Resiliência Distribuída: DB commit ANTES de Celery tasks

ARQUITETURA DE SEPARAÇÃO DE RESPONSABILIDADES:

┌─────────────────────────────────────────────────────────────────┐
│  WEBHOOK RECEBIDO (Síncrono - FastAPI)                          │
│  ├── 1. Valida token de autenticação                            │
│  ├── 2. Parse do payload JSON                                   │
│  ├── 3. Chama processar_liquidacao_pix.delay()                   │
│  └── 4. Retorna 202 Accepted imediatamente                      │
└─────────────────────────────────────────────────────────────────┘
                            ↓
┌─────────────────────────────────────────────────────────────────┐
│  TASK CELERY (Assíncrono - processar_liquidacao_pix)             │
│  ├── 1. Abre sessão DB                                          │
│  ├── 2. Busca cobrança pelo txid                                │
│  ├── 3. ATUALIZA cobrança status='PAGO'                         │
│  ├── 4. CRIA movimentação no Ledger (hash chaining)             │
│  ├── 5. COMMIT no banco de dados ← PONTO CRÍTICO               │
│  ├── 6. Fecha sessão DB                                         │
│  └── 7. Dispara tasks Celery (WhatsApp, Auditoria)               │
│      ├── enviar_whatsapp_template.delay()                        │
│      └── log_auditoria_task.delay()                              │
└─────────────────────────────────────────────────────────────────┘

POR QUE SEPARAR ASSIM?

1. ATOMICIDADE DO BANCO:
   - Se o commit() falhar, NENHUMA notificação é enviada
   - Se o WhatsApp falhar, a liquidação JÁ ESTÁ salva
   - Garante consistência financeira mesmo com falha downstream

2. RESILIÊNCIA:
   - WhatsApp pode falhar e ser retentado sem reprocessar liquidação
   - Auditoria pode falhar sem afetar o negócio principal
   - Cada task tem seu próprio retry policy

3. PERFORMANCE:
   - Webhook retorna 202 imediatamente (não espera WhatsApp)
   - Processamento pesado é assíncrono
   - Banco é liberado rapidamente

4. DEBUGGABILITY:
   - Falhas em tasks separadas são isoladas
   - Logs claros de onde falhou
   - Reprocessamento granular
"""
from datetime import datetime, timezone
from typing import Dict, Any, Optional

from celery import shared_task
from celery.exceptions import MaxRetriesExceededError
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Cobranca, Cooperado, MovimentacaoFinanceira
from app.schemas import MovimentacaoCreate
from app.security import revelar_dado_sensivel


# ==========================================
# 1. TASK PRINCIPAL - PROCESSAMENTO DE LIQUIDAÇÃO
# ==========================================

@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=300,  # Máximo 5 min entre retries
    retry_jitter=True,
    max_retries=5,  # Mais retries para webhooks (externos)
    default_retry_delay=30,
    acks_late=True,
    reject_on_worker_lost=True,
)
def processar_liquidacao_pix(
    self,
    txid: str,
    valor_pago: float,
    end_to_end_id: Optional[str] = None,
    payload_raw: Optional[Dict] = None
) -> Dict[str, Any]:
    """
    Processa liquidação Pix com separação de responsabilidades.
    
    FLUXO DE EXECUÇÃO:
    
    FASE 1: Persistência (OBRIGATÓRIA - não pode falhar)
    1. Abre conexão com banco
    2. Busca cobrança pelo TXID
    3. Atualiza cobrança: status='PAGO', data_pagamento=agora
    4. Cria movimentação no Ledger com hash chaining
    5. COMMIT no banco ← PONTO DE NÃO RETORNO
    6. Fecha conexão com banco
    
    FASE 2: Notificações (OPCIONAL - pode falhar)
    7. Dispara enviar_whatsapp_template.delay()
    8. Dispara log_auditoria_task.delay()
    
    GARANTIAS:
    - Se FASE 1 falhar: Nada é salvo, webhook pode ser retentado pelo banco
    - Se FASE 2 falhar: Liquidação já está salva, tasks são retentadas separadamente
    - Idempotência: Se webhook chamado 2x com mesmo TXID, segunda vez é ignorada
    
    Args:
        self: Contexto Celery (bind=True)
        txid: ID da transação Pix
        valor_pago: Valor recebido
        end_to_end_id: ID end-to-end do SPI
        payload_raw: Payload completo para auditoria
    
    Returns:
        Dict com status da operação
    """
    task_id = self.request.id
    retry_count = self.request.retries
    
    print(f"[LIQUIDACAO] Task {task_id} | TXID: {txid} | Tentativa {retry_count + 1}")
    
    # ==========================================================
    # FASE 1: PERSISTÊNCIA (ATÔMICA - OBRIGATÓRIA)
    # ==========================================================
    
    db: Session = SessionLocal()
    cooperado: Optional[Cooperado] = None
    cobranca: Optional[Cobranca] = None
    movimentacao: Optional[MovimentacaoFinanceira] = None
    
    try:
        # 1. Busca cobrança pelo TXID
        cobranca = db.query(Cobranca).filter(Cobranca.pix_txid == txid).first()
        
        if not cobranca:
            print(f"[LIQUIDACAO] ⚠️ Cobrança não encontrada para TXID: {txid}")
            # Não é erro - pode ser webhook de outro sistema
            return {
                "status": "ignored",
                "reason": "txid_not_found",
                "txid": txid
            }
        
        # 2. Idempotência: verifica se já foi processada
        if cobranca.status == 'PAGO':
            print(f"[LIQUIDACAO] ℹ️ Cobrança {cobranca.id} já estava paga")
            return {
                "status": "already_paid",
                "cobranca_id": cobranca.id,
                "txid": txid
            }
        
        cooperado = cobranca.cooperado
        print(f"[LIQUIDACAO] Cooperado: {cooperado.id} | Cobrança: {cobranca.id}")
        
        # 3. Atualiza cobrança
        cobranca.status = 'PAGO'
        cobranca.data_pagamento = datetime.now(timezone.utc)
        
        # 4. Cria movimentação no Ledger
        from app.services.movimentacao_service import registrar_movimentacao
        
        movimentacao_data = MovimentacaoCreate(
            cooperado_id=cooperado.id,
            tipo_taxa=cobranca.descricao,
            valor=float(valor_pago),
            metodo_pagamento="PIX",
            id_transacao_gateway=end_to_end_id
        )
        
        movimentacao = registrar_movimentacao(db, movimentacao_data)
        cobranca.movimentacao_id = movimentacao.id
        
        print(f"[LIQUIDACAO] Movimentação criada: {movimentacao.id} | Hash: {movimentacao.hash_atual[:16]}...")
        
        # 5. COMMIT - PONTO CRÍTICO DE NÃO RETORNO
        # A partir daqui, a liquidação é permanente no banco
        db.commit()
        print(f"[LIQUIDACAO] ✅ COMMIT realizado - Liquidação persistida")
        
    except Exception as exc:
        db.rollback()
        print(f"[LIQUIDACAO] ❌ ERRO na FASE 1 (persistência): {exc}")
        
        # Se ainda tem retries, tenta novamente
        # Se esgotou retries, propaga erro para DLQ
        raise self.retry(exc=exc)
        
    finally:
        # 6. Fecha conexão com banco (sempre executa)
        db.close()
        print(f"[LIQUIDACAO] Conexão DB fechada")
    
    # ==========================================================
    # FASE 2: NOTIFICAÇÕES (NÃO-BLOQUEANTE - OPCIONAL)
    # ==========================================================
    # A partir daqui, já fizemos commit no banco.
    # Se notificações falharem, não afetam a liquidação.
    
    try:
        # 7. Prepara dados para WhatsApp
        nome_cooperado = revelar_dado_sensivel(cooperado.nome_cripto)
        primeiro_nome = nome_cooperado.split()[0] if nome_cooperado else "Cooperado"
        valor_fmt = f"R$ {float(valor_pago):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        
        # 8. Dispara task WhatsApp (resiliente - retry automático)
        from app.services.tasks_whatsapp_resiliente import enviar_whatsapp_template
        
        enviar_whatsapp_template.delay(
            cooperado_id=cooperado.id,
            telefone=cooperado.telefone,
            template_name="pagamento_confirmado",
            parametros=[
                primeiro_nome,
                cobranca.descricao,
                valor_fmt,
                movimentacao.hash_atual[:16]
            ]
        )
        print(f"[LIQUIDACAO] 📱 WhatsApp task disparada")
        
    except Exception as exc:
        # Falha no WhatsApp NÃO quebra a liquidação
        # O task tem autoretry - será retentado automaticamente
        print(f"[LIQUIDACAO] ⚠️ Falha ao disparar WhatsApp: {exc}")
        # Não propaga erro - liquidação já está salva
    
    try:
        # 9. Dispara log de auditoria
        from app.services.tasks_auditoria import log_auditoria_task
        
        log_auditoria_task.delay(
            tipo_evento="PIX_LIQUIDADO",
            task_id=task_id,
            cooperado_id=cooperado.id,
            provedor="EFI",
            status_code=200,
            mensagem_status="processed",
            detalhes={
                "txid": txid,
                "cobranca_id": cobranca.id,
                "movimentacao_id": movimentacao.id,
                "hash_atual": movimentacao.hash_atual,
                "hash_anterior": movimentacao.hash_anterior,
                "valor": valor_pago,
                "end_to_end_id": end_to_end_id,
                "retry_count": retry_count
            }
        )
        print(f"[LIQUIDACAO] 📝 Auditoria task disparada")
        
    except Exception as exc:
        print(f"[LIQUIDACAO] ⚠️ Falha ao disparar auditoria: {exc}")
        # Não propaga erro - liquidação já está salva
    
    # Retorna sucesso
    return {
        "status": "processed",
        "cobranca_id": cobranca.id,
        "movimentacao_id": movimentacao.id,
        "txid": txid,
        "hash_chain": movimentacao.hash_atual,
        "fase_1": "persisted",      # Sempre presente se chegamos aqui
        "fase_2": "notified"        # Pode ter falhado parcialmente
    }


# ==========================================
# 2. TASK LEGACY (para compatibilidade)
# ==========================================

@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=3,
    default_retry_delay=60,
    acks_late=True,
    reject_on_worker_lost=True,
)
def processar_webhook_pix_legacy(self, payload: Dict[str, Any]):
    """
    Task legacy para processar webhooks da Efí.
    
    Mantida para compatibilidade com webhooks existentes.
    Delega para a nova task processar_liquidacao_pix.
    """
    task_id = self.request.id
    
    print(f"[WEBHOOK-LEGACY] Task {task_id} - Processando payload Efí")
    
    # Extrai dados do payload Efí
    pix_data = payload.get("pix", [{}])[0] if "pix" in payload else payload
    
    txid = pix_data.get("txid") or payload.get("txid")
    valor = pix_data.get("valor") or payload.get("valor")
    end_to_end_id = pix_data.get("endToEndId") or payload.get("endToEndId")
    
    if not txid:
        print(f"[WEBHOOK-LEGACY] ❌ TXID ausente no payload")
        return {"status": "error", "reason": "txid_missing"}
    
    # Converte valor para float
    try:
        valor_float = float(valor) if valor else 0.0
    except (ValueError, TypeError):
        valor_float = 0.0
    
    # Delega para a nova task resiliente
    result = processar_liquidacao_pix.delay(
        txid=txid,
        valor_pago=valor_float,
        end_to_end_id=end_to_end_id,
        payload_raw=payload
    )
    
    print(f"[WEBHOOK-LEGACY] Delegado para processar_liquidacao_pix: {result.id}")
    
    return {
        "status": "delegated",
        "delegated_to": result.id,
        "txid": txid
    }


# ==========================================
# 3. DOCUMENTAÇÃO DE FLUXO
# ==========================================
"""
COMPARAÇÃO: ANTES vs DEPOIS

ANTES (Problemas):
------------------
def webhook_endpoint(payload):
    db = SessionLocal()
    try:
        # 1. Atualiza cobrança
        # 2. Cria movimentação
        # 3. Envia WhatsApp (síncrono - bloqueia!) ❌
        # 4. Salva auditoria (síncrono - bloqueia!) ❌
        db.commit()  # Só commita no final - risco de timeout ❌
    except:
        db.rollback()
    finally:
        db.close()

PROBLEMAS:
- WhatsApp lento = webhook timeout
- WhatsApp falha = liquidação perdida
- Sem retry granular
- Banco bloqueado por muito tempo


DEPOIS (Resiliente):
--------------------
def webhook_endpoint(payload):
    # Retorna 202 imediatamente
    processar_liquidacao_pix.delay(txid, valor, ...)
    return {"status": "accepted"}

# Task Celery separada:
def processar_liquidacao_pix():
    # FASE 1: Persistência
    db = SessionLocal()
    try:
        atualiza_cobranca()
        cria_movimentacao()
        db.commit()  # Commit rápido! ✅
    finally:
        db.close()
    
    # FASE 2: Notificações (não-bloqueantes)
    enviar_whatsapp_template.delay(...)  # Retry automático ✅
    log_auditoria_task.delay(...)         # Retry automático ✅

VANTAGENS:
- Webhook retorna imediatamente
- Liquidação salva antes de notificações
- Cada task tem retry independente
- Falha no WhatsApp não perde liquidação
- Escalabilidade: processar mais webhooks por segundo
"""
