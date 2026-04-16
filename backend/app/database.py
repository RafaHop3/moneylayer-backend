"""
Configuração do banco de dados SQLAlchemy.
Suporta PostgreSQL (produção) ou SQLite (desenvolvimento).
"""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base  # declarative_base migrado de ext.declarative (deprecated)

# DATABASE_URL do .env ou SQLite para desenvolvimento
DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    DATABASE_URL = f"sqlite:///{os.path.join(BASE_DIR, 'moneylayer.db')}"
    print(f"[DATABASE] Usando SQLite para desenvolvimento: {DATABASE_URL}")
else:
    print(f"[DATABASE] Usando: {DATABASE_URL.split('://')[0]}")

# Configura engine com check_same_thread=False para SQLite
if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(
        DATABASE_URL,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,  # Verifica conexão antes de usar (evita conexões mortas)
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Base compartilhado — NÃO defina modelos aqui, importe de app.models
# Mantido para compatibilidade com imports existentes
Base = declarative_base()


def get_db():
    """
    Dependência FastAPI para injeção de sessão do banco.
    Garante fechamento da conexão após a request.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def criar_tabelas():
    """
    Cria todas as tabelas definidas nos models.
    IMPORTANTE: usa o Base de app.models onde os modelos estão registrados.
    """
    # Importa o Base real onde todos os modelos SQLAlchemy estão registrados
    from app.models import Base as ModelBase

    print(f"[DATABASE] Criando tabelas no banco: {DATABASE_URL.split('://')[0]}://***")
    ModelBase.metadata.create_all(bind=engine)

    from sqlalchemy import inspect
    inspector = inspect(engine)
    tabelas = inspector.get_table_names()
    print(f"[DATABASE] Tabelas existentes: {tabelas}")
