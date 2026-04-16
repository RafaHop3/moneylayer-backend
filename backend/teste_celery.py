"""
MoneyLayer - Teste 2: Agendamento de Cobranças (Celery)
Verifica se o robô sabe identificar cobranças pendentes e enviar lembretes

Este teste:
1. Cria uma cobrança de teste com vencimento em 3 dias
2. Dispara manualmente a task Celery
3. Verifica se a mensagem foi agendada no WhatsApp
"""
import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal

# Adiciona o backend ao path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from app.database import SessionLocal
from app.models import Cooperado, Cobranca
from app.services.tasks_cobranca import verificar_cobrancas_vencimento

print("=" * 60)
print("🧪 TESTE 2: Agendamento de Cobranças (Celery)")
print("=" * 60)

db = SessionLocal()

try:
    # 1. Busca ou cria cooperado de teste
    cooperado = db.query(Cooperado).filter(Cooperado.telefone == "+5511999999999").first()
    
    if not cooperado:
        print("📝 Criando cooperado de teste...")
        from app.services.cooperado_service import criar_cooperado
        from app.schemas import CooperadoCreate
        
        dados = CooperadoCreate(
            nome="Rafael Teste",
            cpf="12345678901",
            telefone="+5511999999999",
            linha_financiamento="FGTS",
            email="teste@moneylayer.com"
        )
        cooperado = criar_cooperado(db, dados)
        print(f"   ✅ Cooperado criado: ID {cooperado.id}")
    else:
        print(f"📝 Cooperado de teste encontrado: ID {cooperado.id}")
    
    # 2. Cria cobrança de teste vencendo em 3 dias
    print("📝 Criando cobrança de teste...")
    
    # Remove cobranças de teste antigas
    db.query(Cobranca).filter(
        Cobranca.descricao.like("%TESTE CELERY%")
    ).delete(synchronize_session=False)
    db.commit()
    
    # Cria nova cobrança
    data_vencimento = datetime.now(timezone.utc) + timedelta(days=3)
    
    cobranca = Cobranca(
        cooperado_id=cooperado.id,
        descricao="[TESTE CELERY] Taxa Administrativa",
        valor=Decimal("150.00"),
        data_vencimento=data_vencimento,
        status="PENDENTE",
        lembrete_enviado=False,
        cobranca_enviada=False
    )
    db.add(cobranca)
    db.commit()
    db.refresh(cobranca)
    
    print(f"   ✅ Cobrança criada: ID {cobranca.id}")
    print(f"   📅 Vencimento: {data_vencimento.strftime('%d/%m/%Y')}")
    print(f"   💰 Valor: R$ {cobranca.valor}")
    print("-" * 60)
    
    # 3. Dispara task Celery manualmente
    print("🚀 Disparando task Celery 'verificar_cobrancas_vencimento'...")
    print("   ⏳ Executando... (aguarde)")
    print("-" * 60)
    
    # Executa síncrono para teste (ou .delay() para async)
    resultado = verificar_cobrancas_vencimento.apply(args=[3])
    
    print(f"✅ Task executada!")
    print(f"   📊 Resultado: {resultado.result if resultado.successful() else 'Falha'}")
    print("-" * 60)
    
    # 4. Verifica status
    db.refresh(cobranca)
    print(f"📋 STATUS APÓS EXECUÇÃO:")
    print(f"   Cobrança ID: {cobranca.id}")
    print(f"   Status: {cobranca.status}")
    print(f"   Lembrete Enviado: {cobranca.lembrete_enviado}")
    
    if cobranca.lembrete_enviado:
        print("-" * 60)
        print("✅ Pilar 2 APROVADO!")
        print("   O robô identificou a cobrança e agendou o WhatsApp!")
    else:
        print("-" * 60)
        print("⚠️ O lembrete pode ter sido agendado de forma assíncrona")
        print("   Verifique os logs do Celery Worker")
    
    print("=" * 60)
    print("📋 COMO SIMULAR NO CELERY BEAT:")
    print("   1. Certifique-se que o Celery Beat está rodando")
    print("   2. Aguarde o próximo ciclo (ou force com:)")
    print("      celery -A app.celery_app:app call app.services.tasks_cobranca.verificar_cobrancas_vencimento -a '[3]'")
    print("   3. Observe os logs do Worker")
    print("=" * 60)
    
except Exception as e:
    print(f"❌ ERRO: {e}")
    import traceback
    traceback.print_exc()
    
finally:
    db.close()
