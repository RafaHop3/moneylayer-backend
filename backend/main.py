"""
MoneyLayer - API Principal FastAPI
Orbe Systems - Sistema Financeiro com Ledger Imutável
"""
import os
import secrets
# Carrega variáveis de ambiente do .env antes de qualquer import
from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.openapi.utils import get_openapi
from contextlib import asynccontextmanager

from app.api.routes import router as api_router
from app.api.webhooks import router as webhooks_router
from app.database import criar_tabelas


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Gerenciamento do ciclo de vida da aplicação.
    Cria tabelas no startup.
    """
    print("[BOOT] Inicializando MoneyLayer...")
    criar_tabelas()
    print("[BOOT] Tabelas verificadas/criadas com sucesso.")
    yield
    print("[SHUTDOWN] Encerrando MoneyLayer...")


# /docs e /redoc desabilitados — servidos via endpoints protegidos abaixo
app = FastAPI(
    title="MoneyLayer API",
    description="Sistema Financeiro Cooperativista com Ledger Imutável e Criptografia PII",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
)

_http_basic = HTTPBasic()


def _verificar_docs_auth(credentials: HTTPBasicCredentials = Depends(_http_basic)):
    """Protege /docs com HTTP Basic Auth via DOCS_USERNAME / DOCS_PASSWORD no .env."""
    DOCS_USER = os.getenv("DOCS_USERNAME", "admin")
    DOCS_PASS = os.getenv("DOCS_PASSWORD", "admin123")
    ok = secrets.compare_digest(
        credentials.username.encode(), DOCS_USER.encode()
    ) and secrets.compare_digest(
        credentials.password.encode(), DOCS_PASS.encode()
    )
    if not ok:
        raise HTTPException(
            status_code=401,
            detail="Credenciais inválidas",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials

# ==========================================
# CORS — Origens configuráveis via .env
# ==========================================
# Em produção, defina: ALLOWED_ORIGINS=https://app.dominio.com,https://admin.dominio.com
# Em desenvolvimento, deixe vazio ou defina como *
_allowed_origins_env = os.getenv("ALLOWED_ORIGINS", "")

if _allowed_origins_env.strip() in ("", "*"):
    # Desenvolvimento: permite qualquer origem (com aviso)
    if os.getenv("ENVIRONMENT", "development") == "production":
        print("[CORS] ⚠️  ALLOWED_ORIGINS não configurado em produção! Restringindo a localhost.")
        _origins = ["http://localhost:3000", "http://localhost:8080"]
    else:
        print("[CORS] ℹ️  Modo desenvolvimento — aceitando todas as origens.")
        _origins = ["*"]
else:
    _origins = [o.strip() for o in _allowed_origins_env.split(",") if o.strip()]
    print(f"[CORS] Origens permitidas: {_origins}")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files
app.mount("/static", StaticFiles(directory="app/static"), name="static")


# ==========================================
# ROTAS PROTEGIDAS DE DOCUMENTAÇÃO
# ==========================================

@app.get("/docs", include_in_schema=False)
async def protected_docs(_: HTTPBasicCredentials = Depends(_verificar_docs_auth)):
    """Swagger UI — protegido com HTTP Basic Auth (DOCS_USERNAME/DOCS_PASSWORD)."""
    return get_swagger_ui_html(
        openapi_url="/openapi.json",
        title="MoneyLayer API — Docs",
        swagger_favicon_url="/static/favicon.ico",
    )


@app.get("/openapi.json", include_in_schema=False)
async def protected_openapi(_: HTTPBasicCredentials = Depends(_verificar_docs_auth)):
    """Schema OpenAPI — protegido com HTTP Basic Auth."""
    return get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )


# ==========================================
# ADMIN DASHBOARD
# ==========================================

@app.get("/admin", include_in_schema=False)
@app.get("/admin/{path:path}", include_in_schema=False)
async def admin_dashboard(path: str = ""):
    """Dashboard administrativo — autenticação via JWT no frontend."""
    return FileResponse("app/static/admin.html")


# Dashboard legado
@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse("app/static/index.html")


# Routers
app.include_router(api_router)
app.include_router(webhooks_router, prefix="/webhooks", tags=["Webhooks"])


@app.get("/")
def root():
    return {
        "sistema": "MoneyLayer",
        "versao": "1.0.0",
        "status": "operacional",
        "docs": "/docs",
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
