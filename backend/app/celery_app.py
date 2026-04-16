"""
Configuração do Celery para tasks assíncronas do MoneyLayer.
Usa Redis se REDIS_URL estiver configurada (produção/Railway),
senão SQLite para desenvolvimento local.
"""
import os
from celery import Celery
from celery.signals import task_failure, task_success

# REDIS_URL injetada automaticamente pela Railway quando o plugin Redis é adicionado.
# Em desenvolvimento local, configure REDIS_URL=redis://localhost:6379/0 no .env
REDIS_URL = os.getenv("REDIS_URL")

if REDIS_URL:
    BROKER_URL = REDIS_URL
    BACKEND_URL = REDIS_URL
    print(f"[CELERY] ✅ Usando Redis: {REDIS_URL.split('@')[-1] if '@' in REDIS_URL else REDIS_URL}")
else:
    # SQLite fallback para desenvolvimento local sem Redis
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BROKER_URL = f"sqlalchemy+sqlite:///{os.path.join(BASE_DIR, 'celery_broker.db')}"
    BACKEND_URL = "rpc://"
    print("[CELERY] ⚠️  REDIS_URL não configurada — usando SQLite broker (somente DEV)")
    print("[CELERY] ⚠️  Tasks assíncronas NÃO funcionam corretamente sem Redis!")

celery_app = Celery(
    "moneylayer",
    broker=BROKER_URL,
    backend=BACKEND_URL,
    include=[
        "app.services.tasks_cobranca",
        "app.services.tasks_webhook",
        "app.services.tasks_whatsapp",
    ]
)

# Configurações de execução
if not REDIS_AVAILABLE:
    # Configurações especiais para SQLite broker
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="America/Sao_Paulo",
        enable_utc=True,
        task_track_started=True,
        task_time_limit=3600,
        # SQLite não suporta prefetch, usar modo solo
        worker_concurrency=1,
        worker_prefetch_multiplier=1,
        task_always_eager=False,  # Async real, mas com SQLite
        broker_connection_retry_on_startup=True,
    )
else:
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="America/Sao_Paulo",
        enable_utc=True,
        task_track_started=True,
        task_time_limit=3600,
        worker_prefetch_multiplier=1,
        task_acks_late=True,
    )

# Beat Schedule - Agendamentos automáticos
celery_app.conf.beat_schedule = {
    "verificar_cobrancas_diarias": {
        "task": "app.services.tasks_cobranca.verificar_cobrancas_vencimento",
        "schedule": 86400.0,  # 24 horas
        "args": (3,),  # 3 dias de antecedência
    },
    "enviar_cobrancas_vencendo_hoje": {
        "task": "app.services.tasks_cobranca.enviar_cobrancas_vencimento",
        "schedule": 86400.0,
    },
}


@task_failure.connect
def handle_task_failure(sender=None, task_id=None, exception=None, **kwargs):
    """Log automático de falhas de tasks para auditoria."""
    from app.services.tasks_whatsapp import log_auditoria_task
    log_auditoria_task.delay(
        tipo_evento="TASK_FAILURE",
        task_id=task_id,
        detalhes={"exception": str(exception), "task": sender.name if sender else None},
        status_code=500
    )


@task_success.connect
def handle_task_success(sender=None, result=None, **kwargs):
    """Opcional: Log de sucesso para tracking."""
    pass
