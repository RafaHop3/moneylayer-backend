"""
Tasks Celery para automação de cobranças e lembretes.
"""
from celery import shared_task
from datetime import datetime, timedelta, timezone
from sqlalchemy import and_, func

from app.celery_app import celery_app
from app.services.tasks_whatsapp import enviar_whatsapp_template, log_auditoria_task


@shared_task(bind=True)
def verificar_cobrancas_vencimento(self, dias_antecedencia=3):
    """
    Task agendada: Verifica cobranças próximas do vencimento e agenda lembretes.
    Executa diariamente às 08:00 via beat schedule.
    
    Args:
        dias_antecedencia: Quantos dias antes enviar lembrete (padrão: 3)
    """
    from app.database import SessionLocal
    from app.models import Cobranca, Cooperado
    from app.security import revelar_dado_sensivel
    
    db = SessionLocal()
    try:
        hoje = datetime.now(timezone.utc).date()
        data_lembrete = hoje + timedelta(days=dias_antecedencia)
        
        # Busca cobranças que vencem em 'dias_antecedencia' e ainda não tiveram lembrete
        cobrancas = db.query(Cobranca).join(Cooperado).filter(
            and_(
                func.date(Cobranca.data_vencimento) == data_lembrete,
                Cobranca.status == 'PENDENTE',
                Cobranca.lembrete_enviado == False
            )
        ).all()
        
        print(f"[COBRANÇA] {len(cobrancas)} lembretes para enviar (vencimento em {dias_antecedencia} dias)")
        
        enviados = 0
        for cobranca in cobrancas:
            # Recupera dados do cooperado (descriptografa nome)
            cooperado = cobranca.cooperado
            nome_cooperado = revelar_dado_sensivel(cooperado.nome_cripto)
            
            # Extrai primeiro nome
            primeiro_nome = nome_cooperado.split()[0] if nome_cooperado else "Cooperado"
            
            # Formata valor
            valor_fmt = f"R$ {float(cobranca.valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
            
            # Agenda envio de lembrete via WhatsApp
            # Template: "lembrete_vencimento" com params: [nome, descrição, valor, data]
            data_fmt = cobranca.data_vencimento.strftime("%d/%m/%Y")
            
            enviar_whatsapp_template.delay(
                cooperado_id=cooperado.id,
                telefone=cooperado.telefone if hasattr(cooperado, 'telefone') else None,
                template_name="lembrete_vencimento",
                parametros=[primeiro_nome, cobranca.descricao, valor_fmt, data_fmt]
            )
            
            # Marca como lembrete enviado
            cobranca.lembrete_enviado = True
            cobranca.status = 'LEMBRETE_ENVIADO'
            enviados += 1
        
        db.commit()
        
        log_auditoria_task.delay(
            tipo_evento="LEMBRETES_AGENDADOS",
            task_id=self.request.id,
            cooperado_id=None,
            provedor="SISTEMA",
            status_code=200,
            mensagem_status="success",
            detalhes={"total_cobrancas": len(cobrancas), "enviados": enviados, "dias_antecedencia": dias_antecedencia}
        )
        
        return {"processados": len(cobrancas), "lembretes_enviados": enviados}
        
    finally:
        db.close()


@shared_task(bind=True)
def enviar_cobrancas_vencimento(self):
    """
    Task agendada: Envia cobranças no dia do vencimento com Pix Copia e Cola.
    Executa diariamente às 08:00.
    """
    from app.database import SessionLocal
    from app.models import Cobranca, Cooperado
    from app.security import revelar_dado_sensivel
    
    db = SessionLocal()
    try:
        hoje = datetime.now(timezone.utc).date()
        
        # Busca cobranças que vencem hoje
        cobrancas = db.query(Cobranca).join(Cooperado).filter(
            and_(
                func.date(Cobranca.data_vencimento) == hoje,
                Cobranca.status.in_(['PENDENTE', 'LEMBRETE_ENVIADO']),
                Cobranca.cobranca_enviada == False
            )
        ).all()
        
        print(f"[COBRANÇA] {len(cobrancas)} cobranças vencendo hoje")
        
        enviados = 0
        for cobranca in cobrancas:
            cooperado = cobranca.cooperado
            nome_cooperado = revelar_dado_sensivel(cooperado.nome_cripto)
            primeiro_nome = nome_cooperado.split()[0] if nome_cooperado else "Cooperado"
            
            # Verifica se tem Pix gerado
            if not cobranca.pix_copia_cola:
                # Gera Pix via serviço de pagamento
                from app.services.pix_service import gerar_pix_cobranca
                pix_data = gerar_pix_cobranca(cobranca)
                cobranca.pix_txid = pix_data.get("txid")
                cobranca.pix_copia_cola = pix_data.get("pixCopiaECola")
            
            # Envia cobrança com Pix
            if cobranca.pix_copia_cola:
                valor_fmt = f"R$ {float(cobranca.valor):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                
                enviar_whatsapp_template.delay(
                    cooperado_id=cooperado.id,
                    telefone=cooperado.telefone if hasattr(cooperado, 'telefone') else None,
                    template_name="cobranca_pix",
                    parametros=[
                        primeiro_nome,
                        cobranca.descricao,
                        valor_fmt,
                        cobranca.pix_copia_cola[:50] + "..."  # Truncado para preview
                    ]
                )
                
                cobranca.cobranca_enviada = True
                enviados += 1
        
        db.commit()
        
        log_auditoria_task.delay(
            tipo_evento="COBRANCAS_ENVIADAS",
            task_id=self.request.id,
            cooperado_id=None,
            provedor="SISTEMA",
            status_code=200,
            mensagem_status="success",
            detalhes={"total_cobrancas": len(cobrancas), "enviados": enviados, "data": hoje.isoformat()}
        )
        
        return {"processados": len(cobrancas), "cobrancas_enviadas": enviados}
        
    finally:
        db.close()


@shared_task(bind=True, max_retries=5, default_retry_delay=300)
def gerar_pix_para_cobranca(self, cobranca_id):
    """
    Gera Pix Copia e Cola para uma cobrança específica.
    Re-tenta em caso de falha do gateway.
    """
    from app.database import SessionLocal
    from app.models import Cobranca
    from app.services.pix_service import gerar_pix_cobranca
    
    db = SessionLocal()
    try:
        cobranca = db.query(Cobranca).filter(Cobranca.id == cobranca_id).first()
        if not cobranca:
            return {"error": "Cobrança não encontrada"}
        
        if cobranca.pix_copia_cola:
            return {"message": "Pix já gerado", "txid": cobranca.pix_txid}
        
        pix_data = gerar_pix_cobranca(cobranca)
        
        cobranca.pix_txid = pix_data.get("txid")
        cobranca.pix_copia_cola = pix_data.get("pixCopiaECola")
        db.commit()
        
        log_auditoria_task.delay(
            tipo_evento="PIX_GERADO",
            task_id=self.request.id,
            cooperado_id=cobranca.cooperado_id,
            provedor="EFI",
            status_code=201,
            mensagem_status="created",
            detalhes={"txid": cobranca.pix_txid, "cobranca_id": cobranca_id}
        )
        
        return {"txid": cobranca.pix_txid, "status": "created"}
        
    except Exception as exc:
        db.rollback()
        raise self.retry(exc=exc)
    finally:
        db.close()
