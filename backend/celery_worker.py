"""
celery_worker.py — Entrypoint para o Celery CLI.
Necessário para o comando: celery -A celery_worker worker ...

Mantido na raiz do backend para o Procfile e Railway.
"""
from dotenv import load_dotenv
load_dotenv()

from app.celery_app import celery_app

__all__ = ["celery_app"]
