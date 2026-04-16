# MoneyLayer — Deploy Railway
## Fase 2: PostgreSQL + Redis + HTTPS

---

## Arquivos criados para deploy

```
Procfile         → web + worker (Celery+Beat)
railway.toml     → health check /api/v1/status
nixpacks.toml    → Python 3.11
.gitignore       → exclui .env, *.db, venv
celery_worker.py → entrypoint celery CLI
requirements.txt → + gunicorn, celery[redis], alembic
```

## Bugs corrigidos nesta fase

- celery_app.py: Redis detectado via REDIS_URL (não localhost!)
- admin.html: URL relativa (funciona em dev e produção)

## Passos de deploy

### 1. Git + GitHub
```powershell
cd d:\Cooherreioscob
git init
git add backend/
git commit -m "feat: MoneyLayer production-ready"
# Crie repo privado em github.com/new
git remote add origin https://github.com/SEU_USUARIO/moneylayer.git
git push -u origin main
```

### 2. Railway
- https://railway.app/new → Deploy from GitHub
- + New → PostgreSQL (DATABASE_URL automática)
- + New → Redis (REDIS_URL automática)

### 3. Variáveis (copie para Railway → Variables)
```
MASTER_KEY=qH0InNDzOIkMyPs1exBglwvSLGbj4gpuqbsbtVTnDRA=
JWT_SECRET_KEY=ta2y-Is0isCdD7oz9mSSk_XZxfFtivTVROAa-q8Da9E
ACCESS_TOKEN_EXPIRE_MINUTES=30
ADMIN_EMAIL=admin@cooperativa.com
ADMIN_NOME=Orbesystems
ADMIN_PASSWORD=Muhammadalivsroyjonesjr
DOCS_USERNAME=orbesystems
DOCS_PASSWORD=0rb3$D0cs#2026!ML@x9k
ENVIRONMENT=production
DEBUG=False
LOG_LEVEL=INFO
ALLOWED_ORIGINS=https://SEU-APP.railway.app
WEBHOOK_TOKEN=Bearer 7rX2@kP9!mN5vQ8wL3sE
STARKBANK_WEBHOOK_SECRET=K4j#bN7@xR2!mL9vP5qW
```

### 4. Worker Celery (segundo serviço Railway)
Start command:
```
celery -A celery_worker worker --beat --loglevel=info -Q default,pix,whatsapp --concurrency=2
```

### 5. Seed em producao (Railway Shell)
```bash
python seed_admin.py
```

### 6. Verificar
- /             → {"status":"operacional"}
- /admin        → Dashboard login
- /docs         → Basic Auth popup
- /api/v1/status → health check
