#!/usr/bin/env python3
"""
Script para configurar ambiente de produção do MoneyLayer.
Gera MASTER_KEY e configura PostgreSQL + Redis.
"""
import os
from cryptography.fernet import Fernet

# Gera chave Fernet segura
master_key = Fernet.generate_key().decode()
print(f"\n🔐 MASTER_KEY gerada: {master_key}")
print("⚠️  GUARDE ESTA CHAVE EM LOCAL SEGURO!\n")

# Configuração de produção
env_content = f"""# ==========================================
# MoneyLayer - Configuração de PRODUÇÃO
# Orbe Systems - NUNCA comite este arquivo
# ==========================================

# ==========================================
# 1. CRIPTOGRAFIA (OBRIGATÓRIO)
# ==========================================
# Chave mestra Fernet para criptografia PII
MASTER_KEY={master_key}

# ==========================================
# 2. BANCO DE DADOS - PostgreSQL (OBRIGATÓRIO)
# ==========================================
# Substitua com suas credenciais do PostgreSQL
DATABASE_URL=postgresql://usuario:senha@localhost:5432/moneylayer

# ==========================================
# 3. REDIS / CELERY (OBRIGATÓRIO)
# ==========================================
REDIS_URL=redis://localhost:6379/0

# ==========================================
# 4. TWILIO / WHATSAPP (OPCIONAL)
# ==========================================
TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_WHATSAPP_NUMBER=whatsapp:+14155238886
TWILIO_MESSAGING_SID=your_messaging_service_sid

# ==========================================
# 5. EFI / PIX (OPCIONAL)
# ==========================================
EFI_CLIENT_ID=your_efi_client_id
EFI_CLIENT_SECRET=your_efi_client_secret
EFI_BASE_URL=https://pix.api.efipay.com.br
EFI_PIX_KEY=your-pix-key-here
EFI_CERT_PATH=/path/to/certificate.pem

# ==========================================
# 6. AMBIENTE
# ==========================================
ENVIRONMENT=production
DEBUG=False
LOG_LEVEL=WARNING
"""

# Escreve arquivo .env
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.env')
with open(env_path, 'w') as f:
    f.write(env_content)

print(f"✅ Arquivo .env criado em: {env_path}")
print("\n📋 Próximos passos:")
print("1. Edite o arquivo .env e configure:")
print("   - DATABASE_URL (usuário/senha do PostgreSQL)")
print("   - REDIS_URL (se Redis estiver em outro host)")
print("   - Credenciais Twilio (para WhatsApp)")
print("   - Credenciais Efí (para Pix)")
print("\n2. Instale PostgreSQL e Redis:")
print("   Windows: https://www.postgresql.org/download/windows/")
print("   Docker: docker run -d -p 5432:5432 -e POSTGRES_PASSWORD=senha postgres:15")
print("   Docker: docker run -d -p 6379:6379 redis:7")
print("\n3. Reinicie a API: .\\start.ps1")
print("4. Inicie o Worker: .\\start-worker.ps1")
