"""
MoneyLayer - Teste 3: Simulação de Webhook Pix
Testa se o sistema "ouve" o webhook e processa a liquidação

Este teste simula um webhook do banco sem precisar pagar Pix de verdade!
"""
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dotenv import load_dotenv
load_dotenv()

from app.database import SessionLocal
from app.models import Cooperado, Cobranca, MovimentacaoFinanceira

print("=" * 60)
print("🧪 TESTE 3: Simulação de Webhook Pix")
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
            nome="Rafael Teste Webhook",
            cpf="12345678901",
            telefone="+5511999999999",
            linha_financiamento="FGTS",
            email="teste@moneylayer.com"
        )
        cooperado = criar_cooperado(db, dados)
        print(f"   ✅ Cooperado criado: ID {cooperado.id}")
    else:
        print(f"📝 Cooperado de teste: ID {cooperado.id}")
    
    # 2. Cria cobrança pendente para teste
    print("📝 Criando cobrança PENDENTE...")
    
    # Limpa cobranças de teste antigas
    db.query(Cobranca).filter(
        Cobranca.descricao.like("%TESTE WEBHOOK%")
    ).delete(synchronize_session=False)
    db.commit()
    
    txid_teste = f"TXTESTE{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    
    cobranca = Cobranca(
        cooperado_id=cooperado.id,
        descricao="[TESTE WEBHOOK] Taxa Administrativa",
        valor=Decimal("150.00"),
        data_vencimento=datetime.now(timezone.utc) + timedelta(days=5),
        status="PENDENTE",
        pix_txid=txid_teste,
        lembrete_enviado=False,
        cobranca_enviada=False
    )
    db.add(cobranca)
    db.commit()
    db.refresh(cobranca)
    
    print(f"   ✅ Cobrança criada: ID {cobranca.id}")
    print(f"   🔖 TXID: {txid_teste}")
    print(f"   💰 Valor: R$ {cobranca.valor}")
    print(f"   📊 Status inicial: {cobranca.status}")
    print("-" * 60)
    
    # 3. Mostra instruções para o teste via PowerShell
    token = os.getenv("WEBHOOK_TOKEN", "Bearer dev-token-inseguro")
    
    print("📋 INSTRUÇÕES PARA SIMULAR O WEBHOOK:")
    print("-" * 60)
    print("Execute no PowerShell:")
    print()
    print(f"$headers = @{{")
    print(f'    "Authorization" = "{token}"')
    print('    "Content-Type" = "application/json"')
    print("}")
    print()
    print("$body = @{")
    print(f'    "txid" = "{txid_teste}"')
    print('    "valor" = 150.00')
    print('    "endToEndId" = "E2E00020241234567890"')
    print("} | ConvertTo-Json")
    print()
    print('Invoke-RestMethod -Uri "http://localhost:8000/webhooks/pix/liquidacao" -Method POST -Headers $headers -Body $body')
    print()
    print("-" * 60)
    print("📋 OU use curl:")
    print(f'curl -X POST http://localhost:8000/webhooks/pix/liquidacao \\')
    print(f'  -H "Authorization: {token}" \\')
    print(f'  -H "Content-Type: application/json" \\')
    print(f'  -d \'{{"txid":"{txid_teste}","valor":150.00,"endToEndId":"E2E00020241234567890"}}\'')
    print("-" * 60)
    
    print("📋 O QUE ESPERAR:")
    print("   1. API deve retornar 200 OK com 'Liquidado e selado'")
    print("   2. No Dashboard, a cobrança deve mudar de 'Pendente' para 'Pago'")
    print("   3. O Ledger deve ter uma nova movimentação com Hash SHA-256")
    print("   4. Uma mensagem WhatsApp pode ser agendada (se Twilio ativo)")
    print("=" * 60)
    
    # Salva TXID para referência
    with open("ultimo_txid_teste.txt", "w") as f:
        f.write(txid_teste)
    print(f"💾 TXID salvo em: ultimo_txid_teste.txt")
    
except Exception as e:
    print(f"❌ ERRO: {e}")
    import traceback
    traceback.print_exc()
    
finally:
    db.close()
    
from datetime import timedelta
