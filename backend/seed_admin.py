#!/usr/bin/env python
"""
MoneyLayer — Script de Seed do Usuário Admin
Orbe Systems

Uso:
    cd backend
    python seed_admin.py

Descrição:
    Cria o usuário SUPER_ADMIN inicial de forma idempotente.
    Se já existir um usuário com o email configurado, apenas atualiza a senha.

Variáveis de ambiente necessárias (.env):
    ADMIN_EMAIL    — email do administrador  (ex: admin@cooperativa.com)
    ADMIN_NOME     — nome completo           (ex: Administrador)
    ADMIN_PASSWORD — senha segura            (mínimo 8 caracteres)
"""
import os
import sys

# Garante que está no diretório correto
script_dir = os.path.dirname(os.path.abspath(__file__))
os.chdir(script_dir)

# Carrega .env antes de qualquer import
from dotenv import load_dotenv
load_dotenv()

# ==========================================
# VALIDAÇÕES DE CONFIGURAÇÃO
# ==========================================

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL")
ADMIN_NOME = os.getenv("ADMIN_NOME", "Administrador SUPER")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")

erros = []
if not ADMIN_EMAIL:
    erros.append("ADMIN_EMAIL não definido no .env")
if not ADMIN_PASSWORD:
    erros.append("ADMIN_PASSWORD não definido no .env")
if ADMIN_PASSWORD and len(ADMIN_PASSWORD) < 8:
    erros.append("ADMIN_PASSWORD deve ter pelo menos 8 caracteres")

if erros:
    print("\n❌ Erro de configuração:")
    for e in erros:
        print(f"   • {e}")
    print("\nAdicione ao seu .env:")
    print("   ADMIN_EMAIL=admin@cooperativa.com")
    print("   ADMIN_NOME=Administrador")
    print("   ADMIN_PASSWORD=suaSenhaSegura123")
    sys.exit(1)

# ==========================================
# SEED
# ==========================================

from app.database import SessionLocal, criar_tabelas
from app.models import Usuario
from app.auth import get_password_hash

print("\n" + "="*50)
print("  MoneyLayer — Seed do Usuário Admin")
print("="*50)

# Garante que as tabelas existem
print("\n[1/3] Verificando tabelas do banco...")
criar_tabelas()
print("      ✅ Tabelas OK")

db = SessionLocal()
try:
    print(f"\n[2/3] Verificando usuário: {ADMIN_EMAIL}")

    usuario_existente = db.query(Usuario).filter(
        Usuario.email == ADMIN_EMAIL
    ).first()

    if usuario_existente:
        # Atualiza senha e garante que está ativo como SUPER_ADMIN
        usuario_existente.senha_hash = get_password_hash(ADMIN_PASSWORD)
        usuario_existente.role = "SUPER_ADMIN"
        usuario_existente.ativo = True
        usuario_existente.nome = ADMIN_NOME
        db.commit()
        print(f"      ✅ Usuário existente atualizado:")
        print(f"         Nome  : {usuario_existente.nome}")
        print(f"         Email : {usuario_existente.email}")
        print(f"         Role  : {usuario_existente.role}")
        print(f"         Ativo : {usuario_existente.ativo}")
    else:
        # Cria novo usuário SUPER_ADMIN
        novo_admin = Usuario(
            nome=ADMIN_NOME,
            email=ADMIN_EMAIL,
            senha_hash=get_password_hash(ADMIN_PASSWORD),
            role="SUPER_ADMIN",
            ativo=True,
        )
        db.add(novo_admin)
        db.commit()
        db.refresh(novo_admin)
        print(f"      ✅ Novo usuário criado:")
        print(f"         ID    : {novo_admin.id}")
        print(f"         Nome  : {novo_admin.nome}")
        print(f"         Email : {novo_admin.email}")
        print(f"         Role  : {novo_admin.role}")

    print("\n[3/3] Verificando login...")
    from app.auth import authenticate_user
    user_check = authenticate_user(db, ADMIN_EMAIL, ADMIN_PASSWORD)
    if user_check:
        print(f"      ✅ Login verificado com sucesso!")
    else:
        print(f"      ❌ Falha na verificação de login — verifique a senha")
        sys.exit(1)

finally:
    db.close()

print("\n" + "="*50)
print("  ✅ Seed concluído com sucesso!")
print("="*50)
print(f"\n  Email   : {ADMIN_EMAIL}")
print(f"  Senha   : {'*' * len(ADMIN_PASSWORD)}")
print(f"\n  Endpoint de login: POST /api/v1/auth/login")
print("  Body: {\"email\": \"...\", \"password\": \"...\"}")
print("="*50 + "\n")
