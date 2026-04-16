"""
MoneyLayer - Sistema de Autenticação e Autorização (RBAC)
Orbe Systems - Defesa em Profundidade

ALTERAÇÕES v2:
- Autenticação migrada para banco de dados real (tabela 'usuarios')
- Removido USERS_DB (dict em memória que se perdia a cada restart)
- Removido admin hardcoded no boot
- JWT_SECRET_KEY com proteção: bloqueia em produção se não definida
- Roles alinhados com o modelo Usuario: SUPER_ADMIN, SECRETARIO_GERAL, OPERADOR
"""
import os
import secrets
from datetime import datetime, timedelta
from typing import Optional, Dict, Any
from enum import Enum

from fastapi import Depends, HTTPException, status, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
import jwt
import bcrypt

# ==========================================
# 1. CONFIGURAÇÃO E CONSTANTES
# ==========================================

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
REFRESH_TOKEN_EXPIRE_DAYS = 7

if not SECRET_KEY:
    ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
    if ENVIRONMENT == "production":
        raise RuntimeError(
            "[AUTH] CRÍTICO: JWT_SECRET_KEY não definida. "
            "Sistema bloqueado em produção. Defina a variável de ambiente."
        )
    else:
        SECRET_KEY = secrets.token_urlsafe(32)
        print("[AUTH] ⚠️  JWT_SECRET_KEY não definida no .env.")
        print("[AUTH] ⚠️  Usando chave efêmera — todos os tokens serão inválidos após restart!")
        print("[AUTH] ⚠️  Execute: python -c \"import secrets; print(secrets.token_urlsafe(32))\"")
        print("[AUTH] ⚠️  E adicione JWT_SECRET_KEY=<valor> ao seu .env")

security = HTTPBearer()


# ==========================================
# 2. ENUMS E MODELOS DE PERMISSÃO (RBAC)
# ==========================================

class UserRole(str, Enum):
    """
    Níveis de acesso — alinhados com o campo 'role' da tabela 'usuarios'.
    SUPER_ADMIN   : Acesso total + gestão de usuários
    SECRETARIO_GERAL : Gerencia cooperados, cobranças, movimentações e documentos
    OPERADOR      : Somente leitura e criação básica
    """
    SUPER_ADMIN = "SUPER_ADMIN"
    SECRETARIO_GERAL = "SECRETARIO_GERAL"
    OPERADOR = "OPERADOR"


class Permission(str, Enum):
    """Permissões granulares por recurso."""
    # Cooperados
    COOPERADO_CREATE = "cooperado:create"
    COOPERADO_READ = "cooperado:read"
    COOPERADO_UPDATE = "cooperado:update"
    COOPERADO_DELETE = "cooperado:delete"

    # Cobranças
    COBRANCA_CREATE = "cobranca:create"
    COBRANCA_READ = "cobranca:read"
    COBRANCA_UPDATE = "cobranca:update"
    COBRANCA_DELETE = "cobranca:delete"

    # Movimentações (Ledger)
    MOVIMENTACAO_CREATE = "movimentacao:create"
    MOVIMENTACAO_READ = "movimentacao:read"

    # Documentos
    DOCUMENTO_CREATE = "documento:create"
    DOCUMENTO_READ = "documento:read"
    DOCUMENTO_VERSION = "documento:version"

    # Admin / Gestão
    USER_MANAGE = "user:manage"
    CONFIG_READ = "config:read"
    CONFIG_WRITE = "config:write"


# Matriz de permissões por role
ROLE_PERMISSIONS: Dict[UserRole, list] = {
    UserRole.SUPER_ADMIN: [
        Permission.COOPERADO_CREATE, Permission.COOPERADO_READ,
        Permission.COOPERADO_UPDATE, Permission.COOPERADO_DELETE,
        Permission.COBRANCA_CREATE, Permission.COBRANCA_READ,
        Permission.COBRANCA_UPDATE, Permission.COBRANCA_DELETE,
        Permission.MOVIMENTACAO_CREATE, Permission.MOVIMENTACAO_READ,
        Permission.DOCUMENTO_CREATE, Permission.DOCUMENTO_READ,
        Permission.DOCUMENTO_VERSION,
        Permission.USER_MANAGE, Permission.CONFIG_READ, Permission.CONFIG_WRITE,
    ],
    UserRole.SECRETARIO_GERAL: [
        Permission.COOPERADO_CREATE, Permission.COOPERADO_READ,
        Permission.COOPERADO_UPDATE,
        Permission.COBRANCA_CREATE, Permission.COBRANCA_READ,
        Permission.COBRANCA_UPDATE,
        Permission.MOVIMENTACAO_CREATE, Permission.MOVIMENTACAO_READ,
        Permission.DOCUMENTO_CREATE, Permission.DOCUMENTO_READ,
        Permission.DOCUMENTO_VERSION,
        Permission.CONFIG_READ,
    ],
    UserRole.OPERADOR: [
        Permission.COOPERADO_READ,
        Permission.COBRANCA_READ,
        Permission.MOVIMENTACAO_READ,
        Permission.DOCUMENTO_READ,
    ],
}


# ==========================================
# 3. SCHEMAS PYDANTIC
# ==========================================

class TokenData(BaseModel):
    """Dados do usuário extraídos do JWT para uso nas dependências FastAPI."""
    user_id: Optional[str] = None
    email: Optional[str] = None
    nome: Optional[str] = None
    role: Optional[UserRole] = None
    permissions: list = []


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: UserRole
    nome: str


# ==========================================
# 4. FUNÇÕES CRIPTOGRÁFICAS
# ==========================================

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifica senha contra hash bcrypt."""
    password_bytes = plain_password.encode('utf-8')[:72]  # bcrypt limite 72 bytes
    hashed_bytes = hashed_password.encode('utf-8')
    return bcrypt.checkpw(password_bytes, hashed_bytes)


def get_password_hash(password: str) -> str:
    """Gera hash bcrypt com 12 rounds (bom balanço segurança/performance)."""
    password_bytes = password.encode('utf-8')[:72]
    salt = bcrypt.gensalt(rounds=12)
    hashed = bcrypt.hashpw(password_bytes, salt)
    return hashed.decode('utf-8')


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """
    Gera JWT access token com claims de segurança.

    Args:
        data: Payload com user_id (sub), email, nome, role
        expires_delta: Tempo de expiração (default: ACCESS_TOKEN_EXPIRE_MINUTES)

    Returns:
        Token JWT assinado com HS256
    """
    to_encode = data.copy()

    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))

    to_encode.update({
        "exp": expire,
        "iat": datetime.utcnow(),
        "type": "access",
        "jti": secrets.token_hex(16),  # JWT ID único para futura invalidação
    })

    # Injeta permissões baseadas no role
    if "role" in to_encode:
        role = to_encode["role"]
        if isinstance(role, str):
            try:
                role = UserRole(role)
            except ValueError:
                role = UserRole.OPERADOR
        to_encode["permissions"] = [p.value for p in ROLE_PERMISSIONS.get(role, [])]

    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decodifica e valida JWT.

    Returns:
        Payload decodificado ou None se inválido/expirado
    """
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        return None
    except jwt.InvalidTokenError:
        return None


# ==========================================
# 5. AUTENTICAÇÃO DE USUÁRIO (BANCO REAL)
# ==========================================

def authenticate_user(db, email: str, password: str):
    """
    Autentica usuário buscando na tabela 'usuarios' do banco de dados.

    Args:
        db: Sessão SQLAlchemy
        email: Email do usuário
        password: Senha em texto puro para verificação

    Returns:
        Objeto Usuario se autenticado, None caso contrário
    """
    from app.models import Usuario
    from datetime import timezone

    user = db.query(Usuario).filter(
        Usuario.email == email,
        Usuario.ativo == True
    ).first()

    if not user:
        return None

    if not verify_password(password, user.senha_hash):
        return None

    # Atualiza timestamp de último login
    user.last_login = datetime.now(timezone.utc)
    db.commit()

    return user


# ==========================================
# 6. DEPENDÊNCIAS FASTAPI
# ==========================================

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> TokenData:
    """
    Dependência FastAPI que extrai e valida o usuário do JWT.

    Uso:
        @router.get("/protegido")
        async def endpoint(user: TokenData = Depends(get_current_user)):
            return {"user": user.email}

    Raises:
        HTTPException 401: Token inválido ou expirado
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas ou token expirado",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_token(credentials.credentials)
    if payload is None:
        raise credentials_exception

    # Garante que é um access token, não um refresh token
    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Tipo de token inválido. Use o access token.",
        )

    user_id: str = payload.get("sub")
    if user_id is None:
        raise credentials_exception

    role_str: str = payload.get("role")
    try:
        role = UserRole(role_str) if role_str else UserRole.OPERADOR
    except ValueError:
        role = UserRole.OPERADOR

    return TokenData(
        user_id=user_id,
        email=payload.get("email"),
        nome=payload.get("nome"),
        role=role,
        permissions=payload.get("permissions", []),
    )


def require_permissions(required_permissions: list):
    """
    Factory de dependências para verificar permissões RBAC.

    Uso:
        @router.post("/cooperados")
        async def create(user: TokenData = Depends(require_permissions([Permission.COOPERADO_CREATE]))):
            ...

    Args:
        required_permissions: Lista de Permission (verificação OR — basta ter uma)

    Returns:
        Dependência FastAPI que retorna TokenData ou lança 403
    """
    async def permission_checker(
        user: TokenData = Depends(get_current_user)
    ) -> TokenData:
        # SUPER_ADMIN tem todas as permissões sem verificação
        if user.role == UserRole.SUPER_ADMIN:
            return user

        user_perms = set(user.permissions)
        required = {p.value if isinstance(p, Permission) else p for p in required_permissions}

        if not required.intersection(user_perms):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permissão insuficiente. Necessário: {', '.join(required)}",
            )

        return user

    return permission_checker


# Atalhos de permissão pré-construídos
require_admin = require_permissions([Permission.USER_MANAGE])
require_secretario = require_permissions([Permission.COOPERADO_CREATE])
require_operador = require_permissions([Permission.COOPERADO_READ])


# ==========================================
# 7. UTILITÁRIO DE LOG DE ACESSO
# ==========================================

async def log_access(
    user: TokenData,
    resource: str,
    action: str,
    details: Optional[Dict] = None
):
    """Log de auditoria para ações do usuário. Integrar com log_auditoria_task.delay()."""
    log_entry = {
        "timestamp": datetime.utcnow().isoformat(),
        "user_id": user.user_id,
        "email": user.email,
        "role": user.role.value if user.role else None,
        "resource": resource,
        "action": action,
        "details": details or {},
    }
    print(f"[AUDIT] {log_entry}")
