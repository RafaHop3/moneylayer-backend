# Script para inicializar banco manualmente
import os
os.chdir('d:\\cooherreioscob\\backend')

from app.database import criar_tabelas, engine, DATABASE_URL
from app.models import Base

print(f"Database URL: {DATABASE_URL}")
print(f"Engine: {engine}")

print("\nCriando tabelas...")
Base.metadata.create_all(bind=engine)

from sqlalchemy import inspect
inspector = inspect(engine)
tabelas = inspector.get_table_names()
print(f"\nTabelas criadas: {tabelas}")

if 'cooperados' in tabelas:
    print("\n✅ Banco inicializado com sucesso!")
else:
    print("\n❌ Erro: tabela cooperados não foi criada")
