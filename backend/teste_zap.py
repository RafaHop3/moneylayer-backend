"""
MoneyLayer - Teste 1: Conexão WhatsApp/Twilio
Verifica se o Twilio está linkado com seu celular

IMPORTANTE: Se estiver usando Sandbox do Twilio, você precisa:
1. Mandar mensagem "join <palavra-chave>" para o número do Twilio primeiro
2. Exemplo: envie "join understood-would" para +1 (415) 523-8886
"""
from twilio.rest import Client
import os
from dotenv import load_dotenv

load_dotenv()

# CONFIGURAÇÃO - ALTERE AQUI
SEU_NUMERO_WHATSAPP = "+5551981598760"  # Número do Rafael

print("=" * 60)
print("🧪 TESTE 1: Conexão WhatsApp/Twilio")
print("=" * 60)

# Valida configurações
account_sid = os.getenv("TWILIO_ACCOUNT_SID")
auth_token = os.getenv("TWILIO_AUTH_TOKEN")
from_number = os.getenv("TWILIO_WHATSAPP_NUMBER", "whatsapp:+14155238886")

if not account_sid or not auth_token:
    print("❌ ERRO: TWILIO_ACCOUNT_SID ou TWILIO_AUTH_TOKEN não definidos no .env")
    exit(1)

if "SEUNUMEROAQUI" in SEU_NUMERO_WHATSAPP:
    print("❌ ERRO: Edite o arquivo teste_zap.py e substitua 'SEUNUMEROAQUI' pelo seu número!")
    print(f"   Atual: {SEU_NUMERO_WHATSAPP}")
    exit(1)

print(f"📱 De: {from_number}")
print(f"📱 Para: {SEU_NUMERO_WHATSAPP}")
print("-" * 60)

# Cria cliente Twilio
client = Client(account_sid, auth_token)

try:
    # Envia mensagem de teste
    message = client.messages.create(
        from_=from_number,
        body="[MoneyLayer Audits] - O robô está online e linkado com sucesso! 🤖✅",
        to=f"whatsapp:{SEU_NUMERO_WHATSAPP}" if not SEU_NUMERO_WHATSAPP.startswith("whatsapp:") else SEU_NUMERO_WHATSAPP
    )
    
    print(f"✅ SUCESSO! Mensagem enviada!")
    print(f"   📨 ID da Mensagem (SID): {message.sid}")
    print(f"   📊 Status: {message.status}")
    print(f"   🔗 URI: {message.uri}")
    print("-" * 60)
    print("📋 PRÓXIMOS PASSOS:")
    print("   1. Verifique se a mensagem chegou no seu WhatsApp")
    print("   2. Se não chegar em 30s, verifique o Sandbox do Twilio")
    print("   3. Envie 'join understood-would' para +1 (415) 523-8886")
    print("   4. Rode este teste novamente")
    print("=" * 60)
    
except Exception as e:
    print(f"❌ ERRO DE LINK: {e}")
    print("-" * 60)
    print("🔧 POSSÍVEIS CAUSAS:")
    print("   1. Número do WhatsApp não está no formato correto (+55...)")
    print("   2. Sandbox do Twilio não ativado (envie 'join understood-would')")
    print("   3. Credenciais Twilio inválidas no .env")
    print("   4. Número não está registrado no Sandbox do Twilio")
    print("=" * 60)
    exit(1)
