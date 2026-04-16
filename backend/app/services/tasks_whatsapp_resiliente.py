"""
MoneyLayer - Tasks Celery Resilientes para WhatsApp
Orbe Systems - Resiliência Distribuída com Retry e Backoff

Este módulo implementa o Pilar 4: Resiliência Distribuída (Celery)
- bind=True: Acesso ao contexto self da task
- autoretry_for=(Exception,): Retry em qualquer erro
- retry_backoff=True: Backoff exponencial (2^retry * delay)
- max_retries=3: Limite de tentativas
"""
import os
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any

from celery import shared_task
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

# ==========================================
# 1. CONFIGURAÇÃO TWILIO
# ==========================================

TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN", "")
TWILIO_WHATSAPP_NUMBER = os.getenv("TWILIO_WHATSAPP_NUMBER", "whatsapp:+14155238886")
TWILIO_MESSAGING_SID = os.getenv("TWILIO_MESSAGING_SID", "")

# Cache do cliente Twilio (singleton)
_twilio_client = None

def get_twilio_client() -> Optional[Client]:
    """Retorna cliente Twilio singleton"""
    global _twilio_client
    if _twilio_client is None and TWILIO_ACCOUNT_SID and TWILIO_AUTH_TOKEN:
        _twilio_client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    return _twilio_client


# ==========================================
# 2. TASK RESILIENTE - WHATSAPP
# ==========================================

@shared_task(
    bind=True,                          # Permite acesso a self.request
    autoretry_for=(Exception,),         # Retry em QUALQUER exceção
    retry_backoff=True,                 # Backoff exponencial: 2^retry * 1s
    retry_backoff_max=600,              # Máximo 10 min entre retries
    retry_jitter=True,                  # Adiciona jitter para evitar thundering herd
    max_retries=3,                      # Máximo 3 tentativas
    default_retry_delay=60,             # Delay base: 60s
    acks_late=True,                     # Só confirma após sucesso
    reject_on_worker_lost=True,         # Rejeita se worker morrer
)
def enviar_whatsapp_template(
    self,
    cooperado_id: int,
    telefone: str,
    template_name: str,
    parametros: List[str],
    tentativa: int = 0
) -> Dict[str, Any]:
    """
    Envia mensagem WhatsApp via Twilio com máxima resiliência.
    
    ARQUITETURA DE RESILIÊNCIA:
    
    1. BIND=True
       - Acesso a self.request.id para tracing
       - Acesso a self.retry() para retry manual
       - Acesso a self.max_retries para lógica condicional
    
    2. AUTORETRY_FOR=(Exception,)
       - Qualquer erro dispara retry automático
       - TwilioRestException, ConnectionError, Timeout, etc
    
    3. RETRY_BACKOFF=True
       - Tentativa 1: espera 1^2 * 60s = 60s
       - Tentativa 2: espera 2^2 * 60s = 240s  
       - Tentativa 3: espera 3^2 * 60s = 540s
       - Com JITTER: adiciona randomização ±20%
    
    4. MAX_RETRIES=3
       - Após 3 falhas, propaga exceção para DLQ (Dead Letter Queue)
    
    5. ACKS_LATE=True
       - Mensagem só é removida da fila após SUCESSO confirmado
       - Se worker morrer durante execução, mensagem volta para fila
    
    Args:
        self: Contexto da task Celery (grátis com bind=True)
        cooperado_id: ID do cooperado para logging
        telefone: Número WhatsApp (formato: +5511999999999)
        template_name: Nome do template aprovado no Twilio
        parametros: Lista de parâmetros para o template
        tentativa: Contador de tentativas (uso interno)
    
    Returns:
        Dict com status e SID da mensagem
    
    Raises:
        Exception: Após esgotar todas as tentativas
    """
    task_id = self.request.id
    retry_count = self.request.retries
    
    print(f"[WHATSAPP] Task {task_id} | Tentativa {retry_count + 1}/{self.max_retries}")
    print(f"[WHATSAPP] Cooperado: {cooperado_id} | Telefone: {telefone}")
    
    # === VALIDAÇÃO PRÉ-EXECUÇÃO ===
    
    if not telefone:
        print(f"[WHATSAPP] ❌ Telefone ausente - abortando")
        return {
            "status": "failed",
            "error": "Telefone não informado",
            "cooperado_id": cooperado_id,
            "retry_count": retry_count
        }
    
    if not telefone.startswith("+"):
        telefone = f"+{telefone}"
        print(f"[WHATSAPP] Telefone normalizado: {telefone}")
    
    # === CONFIGURAÇÃO TWILIO ===
    
    client = get_twilio_client()
    if not client:
        error_msg = "Credenciais Twilio não configuradas"
        print(f"[WHATSAPP] ❌ {error_msg}")
        
        # Se ainda temos retries disponíveis, tenta novamente
        # (pode ser problema transitório de configuração)
        if retry_count < self.max_retries:
            print(f"[WHATSAPP] 🔄 Agendando retry em {self.default_retry_delay}s...")
            raise self.retry(exc=Exception(error_msg), countdown=self.default_retry_delay)
        
        return {
            "status": "failed",
            "error": error_msg,
            "cooperado_id": cooperado_id,
            "retry_count": retry_count
        }
    
    # === ENVIO DA MENSAGEM ===
    
    try:
        # Monta mensagem com template
        message = client.messages.create(
            from_=TWILIO_WHATSAPP_NUMBER,
            to=f"whatsapp:{telefone}",
            content_sid=TWILIO_MESSAGING_SID if TWILIO_MESSAGING_SID else None,
            body=formatar_mensagem_template(template_name, parametros) if not TWILIO_MESSAGING_SID else None
        )
        
        print(f"[WHATSAPP] ✅ Mensagem enviada | SID: {message.sid} | Status: {message.status}")
        
        # Log de sucesso
        log_resultado.delay(
            task_id=task_id,
            cooperado_id=cooperado_id,
            status="success",
            message_sid=message.sid,
            telefone=telefone,
            template=template_name,
            retry_count=retry_count
        )
        
        return {
            "status": "success",
            "message_sid": message.sid,
            "cooperado_id": cooperado_id,
            "retry_count": retry_count,
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
    except TwilioRestException as e:
        # Erro específico do Twilio - pode ser retryable ou não
        error_code = e.code
        error_msg = str(e)
        
        print(f"[WHATSAPP] ❌ Erro Twilio (código {error_code}): {error_msg}")
        
        # Códigos que NÃO devem ter retry (erros permanentes)
        if error_code in [21610, 21211, 21408]:  # Número inválido, não WhatsApp, etc
            print(f"[WHATSAPP] ⛔ Erro permanente - não será retentado")
            return {
                "status": "failed_permanent",
                "error_code": error_code,
                "error": error_msg,
                "cooperado_id": cooperado_id,
                "retry_count": retry_count
            }
        
        # Erros transitórios (rate limit, timeout, etc) - deixa Celery fazer retry
        print(f"[WHATSAPP] 🔄 Erro transitório - retry automático ativado")
        raise  # Propaga para trigger do autoretry_for
        
    except Exception as e:
        # Qualquer outro erro (ConnectionError, Timeout, etc)
        print(f"[WHATSAPP] ❌ Erro inesperado: {type(e).__name__}: {str(e)}")
        print(f"[WHATSAPP] 🔄 Retry automático ativado pelo autoretry_for")
        raise  # Propaga para trigger do autoretry_for


# ==========================================
# 3. TASK AUXILIAR - LOG DE RESULTADO
# ==========================================

@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    max_retries=3,
    default_retry_delay=30,
    acks_late=True
)
def log_resultado(
    self,
    task_id: str,
    cooperado_id: int,
    status: str,
    message_sid: Optional[str],
    telefone: str,
    template: str,
    retry_count: int
):
    """
    Task dedicada para logging de resultados WhatsApp.
    
    Separação de Responsabilidades:
    - enviar_whatsapp_template: Só envia mensagem
    - log_resultado: Só faz logging
    
    Isso garante que:
    1. Se logging falhar, mensagem já foi enviada
    2. Podemos escalar logging independentemente
    3. Facilita debugging e auditoria
    """
    try:
        from app.services.tasks_auditoria import log_auditoria_task
        
        log_auditoria_task.delay(
            tipo_evento="WHATSAPP_ENVIADO" if status == "success" else "WHATSAPP_FALHA",
            task_id=task_id,
            cooperado_id=cooperado_id,
            provedor="TWILIO",
            status_code=200 if status == "success" else 500,
            mensagem_status=status,
            detalhes={
                "message_sid": message_sid,
                "telefone": telefone,
                "template": template,
                "retry_count": retry_count,
                "task_log_id": self.request.id
            }
        )
        
        print(f"[LOG] ✅ Log registrado para task {task_id}")
        
    except Exception as e:
        print(f"[LOG] ⚠️ Falha ao registrar log: {e}")
        # Não propaga erro - logging é secondary


# ==========================================
# 4. FUNÇÕES UTILITÁRIAS
# ==========================================

def formatar_mensagem_template(template_name: str, parametros: List[str]) -> str:
    """
    Formata mensagem usando template (fallback se não usar Messaging SID).
    
    Templates suportados:
    - pagamento_confirmado: "Olá {nome}, seu pagamento de {descricao} no valor de {valor} foi confirmado. Ref: {hash}"
    - lembrete_vencimento: "Olá {nome}, lembrete: {descricao} vence em {data}. Valor: {valor}"
    - boas_vindas: "Bem-vindo, {nome}! Seu cadastro foi aprovado."
    """
    templates = {
        "pagamento_confirmado": (
            f"Olá {parametros[0] if len(parametros) > 0 else 'Cooperado'}, "
            f"seu pagamento de *{parametros[1] if len(parametros) > 1 else '-'}* "
            f"no valor de *{parametros[2] if len(parametros) > 2 else '-'}* foi confirmado. "
            f"Ref: {parametros[3] if len(parametros) > 3 else '---'}"
        ),
        "lembrete_vencimento": (
            f"Olá {parametros[0] if len(parametros) > 0 else 'Cooperado'}, "
            f"lembrete: *{parametros[1] if len(parametros) > 1 else '-'}* "
            f"vence em {parametros[2] if len(parametros) > 2 else '-'}. "
            f"Valor: {parametros[3] if len(parametros) > 3 else '-'}"
        ),
        "boas_vindas": (
            f"Bem-vindo, {parametros[0] if len(parametros) > 0 else 'Cooperado'}! "
            f"Seu cadastro na MoneyLayer foi aprovado. 🎉"
        ),
    }
    
    return templates.get(template_name, f"Template: {template_name} | Params: {parametros}")


# ==========================================
# 5. EXEMPLO DE USO E DOCUMENTAÇÃO
# ==========================================
"""
EXEMPLO DE USO:

# 1. Enviar mensagem (retry automático em caso de falha)
result = enviar_whatsapp_template.delay(
    cooperado_id=123,
    telefone="+5511999999999",
    template_name="pagamento_confirmado",
    parametros=["João", "Taxa Adm", "R$ 150,00", "a1b2c3d4"]
)

# 2. Verificar resultado (após execução)
resultado = result.get(timeout=30)  # Espera até 30s
print(resultado)
# {
#     "status": "success",
#     "message_sid": "SM1234567890abcdef",
#     "cooperado_id": 123,
#     "retry_count": 0,
#     "timestamp": "2024-01-15T10:30:00+00:00"
# }

# 3. Em caso de falha permanente (ex: número inválido):
# {
#     "status": "failed_permanent",
#     "error_code": 21610,
#     "error": "The message To phone number is not a valid WhatsApp...",
#     "cooperado_id": 123,
#     "retry_count": 0
# }

COMPORTAMENTO DE RETRY:
- Falha na tentativa 1: espera 60s, retry automático
- Falha na tentativa 2: espera 240s (exponential backoff), retry automático
- Falha na tentativa 3: espera 540s, último retry
- Falha na tentativa 4 (max_retries=3): propaga exceção

MONITORAMENTO:
- Acesse o Flower (Celery Monitor) em http://localhost:5555
- Filtre por task name: "app.services.tasks_whatsapp.enviar_whatsapp_template"
- Verifique taxa de sucesso, retries e tempos de execução
"""
