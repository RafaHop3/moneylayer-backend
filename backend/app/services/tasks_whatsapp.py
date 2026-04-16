"""
Tasks Celery para integração WhatsApp via Twilio.
"""
import os
import json
import hashlib
from celery import shared_task
from datetime import datetime, timezone

# Configurações Twilio (carregadas do .env)
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_WHATSAPP_NUMBER = os.getenv("TWILIO_WHATSAPP_NUMBER", "whatsapp:+14155238886")  # Sandbox ou número oficial
TWILIO_MESSAGING_SID = os.getenv("TWILIO_MESSAGING_SID")  # SID do template aprovado


def _gerar_hash_log(tipo_evento, cooperado_id, timestamp, detalhes):
    """Gera hash de integridade para logs de auditoria."""
    payload = f"{tipo_evento}|{cooperado_id}|{timestamp}|{json.dumps(detalhes, sort_keys=True)}"
    return hashlib.sha256(payload.encode()).hexdigest()


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def log_auditoria_task(self, tipo_evento, task_id, detalhes, status_code, cooperado_id=None, provedor=None, mensagem_status=None):
    """
    Registra evento de auditoria de forma assíncrona.
    Usado por todas as tasks para manter rastro de operações.
    """
    from app.database import SessionLocal
    from app.models import LogAuditoria
    
    db = SessionLocal()
    try:
        timestamp = datetime.now(timezone.utc)
        hash_integridade = _gerar_hash_log(
            tipo_evento=tipo_evento,
            cooperado_id=cooperado_id,
            timestamp=timestamp.isoformat(),
            detalhes=detalhes
        )
        
        log = LogAuditoria(
            timestamp=timestamp,
            tipo_evento=tipo_evento,
            task_id=task_id or self.request.id,
            cooperado_id=cooperado_id,
            provedor=provedor,
            status_code=status_code,
            mensagem_status=mensagem_status,
            detalhes_json=json.dumps(detalhes, default=str),
            hash_integridade=hash_integridade
        )
        
        db.add(log)
        db.commit()
        return {"log_id": log.id, "hash": hash_integridade}
        
    except Exception as exc:
        db.rollback()
        # Retry em caso de falha no banco
        raise self.retry(exc=exc)
    finally:
        db.close()


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def enviar_whatsapp_template(self, cooperado_id, telefone, template_name, parametros):
    """
    Envia mensagem WhatsApp via Twilio usando template pré-aprovado.
    
    Args:
        cooperado_id: ID do cooperado para auditoria
        telefone: Número no formato +5511999999999
        template_name: Nome do template aprovado no Twilio
        parametros: Lista de parâmetros para o template {{1}}, {{2}}, etc
    """
    try:
        from twilio.rest import Client
    except ImportError:
        # Fallback se Twilio não instalado
        print(f"[WHATSAPP SIMULADO] Para: {telefone}, Template: {template_name}, Params: {parametros}")
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_SIMULADO",
            task_id=self.request.id,
            cooperado_id=cooperado_id,
            provedor="MOCK",
            status_code=200,
            mensagem_status="simulated",
            detalhes={"telefone": telefone, "template": template_name, "params": parametros}
        )
        return {"sid": "MOCK_SID", "status": "simulated"}
    
    if not all([TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN]):
        raise ValueError("Credenciais Twilio não configuradas")
    
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    
    # Formata número para WhatsApp
    para_numero = f"whatsapp:{telefone}" if not telefone.startswith("whatsapp:") else telefone
    
    try:
        # Usa Content API para templates aprovados (Twilio v2)
        message = client.messages.create(
            from_=TWILIO_WHATSAPP_NUMBER,
            to=para_numero,
            content_sid=TWILIO_MESSAGING_SID,  # SID do template
            content_variables=json.dumps({
                str(i+1): str(v) for i, v in enumerate(parametros)
            }) if parametros else {}
        )
        
        # Log de sucesso
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_ENVIADO",
            task_id=self.request.id,
            cooperado_id=cooperado_id,
            provedor="TWILIO",
            status_code=201,
            mensagem_status=message.status,
            detalhes={
                "message_sid": message.sid,
                "telefone": telefone,
                "template": template_name,
                "content_sid": TWILIO_MESSAGING_SID
            }
        )
        
        return {"sid": message.sid, "status": message.status}
        
    except Exception as exc:
        # Log de falha
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_FALHA",
            task_id=self.request.id,
            cooperado_id=cooperado_id,
            provedor="TWILIO",
            status_code=500,
            mensagem_status="failed",
            detalhes={"erro": str(exc), "telefone": telefone}
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=2, default_retry_delay=60)
def enviar_whatsapp_texto_simples(self, cooperado_id, telefone, mensagem):
    """
    Envio de mensagem de texto simples (não template).
    ATENÇÃO: Requer número aprovado pelo WhatsApp Business.
    """
    try:
        from twilio.rest import Client
        client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        
        para_numero = f"whatsapp:{telefone}" if not telefone.startswith("whatsapp:") else telefone
        
        message = client.messages.create(
            from_=TWILIO_WHATSAPP_NUMBER,
            body=mensagem,
            to=para_numero
        )
        
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_TEXTO_ENVIADO",
            task_id=self.request.id,
            cooperado_id=cooperado_id,
            provedor="TWILIO",
            status_code=201,
            mensagem_status=message.status,
            detalhes={"message_sid": message.sid, "telefone": telefone}
        )
        
        return {"sid": message.sid, "status": message.status}
        
    except Exception as exc:
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_TEXTO_FALHA",
            task_id=self.request.id,
            cooperado_id=cooperado_id,
            provedor="TWILIO",
            status_code=500,
            mensagem_status="failed",
            detalhes={"erro": str(exc)}
        )
        raise self.retry(exc=exc)
