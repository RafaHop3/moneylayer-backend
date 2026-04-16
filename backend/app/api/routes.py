"""
Rotas da API MoneyLayer — Cooperados, Movimentações, Cobranças e Gestão de Usuários.

ALTERAÇÕES v2:
- Login atualizado para usar email (alinhado com tabela usuarios)
- Token payload inclui email e nome do usuário
- Adicionado CRUD de usuários (/api/v1/usuarios) — apenas SUPER_ADMIN
- USERS_DB removido — autenticação via banco real
- Corrigido return result faltante em list_cooperados
- CobrancaResponse padronizado para Pydantic v2
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from datetime import date

from app.database import get_db
from app.schemas import (
    CooperadoCreate, CooperadoResponse,
    MovimentacaoCreate, MovimentacaoResponse,
    UsuarioCreate, UsuarioUpdate, UsuarioResponse,
)
from app.auth import (
    get_current_user, require_permissions, require_admin, Permission,
    authenticate_user, create_access_token, TokenData,
    UserRole, get_password_hash,
)
from app.services.cooperado_service import (
    criar_cooperado, buscar_cooperado_por_id,
    listar_cooperados, descriptografar_cooperado,
)
from app.services.movimentacao_service import (
    registrar_movimentacao, verificar_integridade_cadeia,
    listar_movimentacoes_cooperado,
)

router = APIRouter(prefix="/api/v1", tags=["MoneyLayer Core"])


# ==========================================
# SCHEMAS DE AUTENTICAÇÃO
# ==========================================

class LoginRequest(BaseModel):
    email: str
    password: str

class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    role: str
    nome: str


# ==========================================
# AUTENTICAÇÃO
# ==========================================

@router.post("/auth/login", response_model=LoginResponse)
def login(credentials: LoginRequest, db: Session = Depends(get_db)):
    """
    Autentica usuário com email + senha e retorna token JWT.

    Exemplo:
    {
        "email": "admin@cooperativa.com",
        "password": "suaSenhaAqui"
    }
    """
    user = authenticate_user(db, credentials.email, credentials.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Email ou senha incorretos",
            headers={"WWW-Authenticate": "Bearer"},
        )

    access_token = create_access_token(
        data={
            "sub": str(user.id),
            "email": user.email,
            "nome": user.nome,
            "role": user.role,
        }
    )

    return LoginResponse(
        access_token=access_token,
        expires_in=30 * 60,
        role=user.role,
        nome=user.nome,
    )


@router.get("/auth/me")
def get_current_user_info(user: TokenData = Depends(get_current_user)):
    """Retorna informações do usuário logado."""
    return {
        "user_id": user.user_id,
        "email": user.email,
        "nome": user.nome,
        "role": user.role,
        "permissions": user.permissions,
    }


# ==========================================
# GESTÃO DE USUÁRIOS (ADMIN ONLY)
# ==========================================

@router.get("/usuarios", response_model=List[UsuarioResponse], tags=["Usuários"])
def list_usuarios(
    skip: int = 0,
    limit: int = 100,
    db: Session = Depends(get_db),
    _user: TokenData = Depends(require_admin),
):
    """Lista todos os usuários do sistema. Apenas SUPER_ADMIN."""
    from app.models import Usuario
    return db.query(Usuario).offset(skip).limit(limit).all()


@router.post("/usuarios", response_model=UsuarioResponse, status_code=status.HTTP_201_CREATED, tags=["Usuários"])
def create_usuario(
    dados: UsuarioCreate,
    db: Session = Depends(get_db),
    _user: TokenData = Depends(require_admin),
):
    """Cria novo usuário no sistema. Apenas SUPER_ADMIN."""
    from app.models import Usuario

    # Verifica unicidade do email
    existente = db.query(Usuario).filter(Usuario.email == dados.email).first()
    if existente:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Email '{dados.email}' já está cadastrado",
        )

    # Valida role
    roles_validos = [r.value for r in UserRole]
    if dados.role not in roles_validos:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Role inválido. Valores aceitos: {', '.join(roles_validos)}",
        )

    usuario = Usuario(
        nome=dados.nome,
        email=dados.email,
        senha_hash=get_password_hash(dados.password),
        role=dados.role,
        ativo=True,
    )
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    return usuario


@router.get("/usuarios/{usuario_id}", response_model=UsuarioResponse, tags=["Usuários"])
def get_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    _user: TokenData = Depends(require_admin),
):
    """Recupera usuário por ID. Apenas SUPER_ADMIN."""
    from app.models import Usuario
    user = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")
    return user


@router.put("/usuarios/{usuario_id}", response_model=UsuarioResponse, tags=["Usuários"])
def update_usuario(
    usuario_id: int,
    dados: UsuarioUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(require_admin),
):
    """Atualiza dados de usuário. Apenas SUPER_ADMIN."""
    from app.models import Usuario

    user = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    if dados.nome is not None:
        user.nome = dados.nome
    if dados.email is not None:
        # Verifica se email já existe em outro usuário
        outro = db.query(Usuario).filter(
            Usuario.email == dados.email,
            Usuario.id != usuario_id
        ).first()
        if outro:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Email '{dados.email}' já pertence a outro usuário",
            )
        user.email = dados.email
    if dados.password is not None:
        user.senha_hash = get_password_hash(dados.password)
    if dados.role is not None:
        roles_validos = [r.value for r in UserRole]
        if dados.role not in roles_validos:
            raise HTTPException(
                status_code=400,
                detail=f"Role inválido. Valores aceitos: {', '.join(roles_validos)}",
            )
        user.role = dados.role
    if dados.ativo is not None:
        user.ativo = dados.ativo

    db.commit()
    db.refresh(user)
    return user


@router.delete("/usuarios/{usuario_id}", tags=["Usuários"])
def delete_usuario(
    usuario_id: int,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(require_admin),
):
    """
    Desativa usuário (soft delete — preserva histórico de auditoria).
    Apenas SUPER_ADMIN.
    """
    from app.models import Usuario

    # SUPER_ADMIN não pode se auto-desativar
    if str(usuario_id) == current_user.user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Você não pode desativar sua própria conta",
        )

    user = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="Usuário não encontrado")

    user.ativo = False
    db.commit()
    return {"status": "success", "message": f"Usuário {user.email} desativado"}


# ==========================================
# COOPERADOS
# ==========================================

@router.post("/cooperados", response_model=CooperadoResponse, status_code=status.HTTP_201_CREATED)
def create_cooperado(
    dados: CooperadoCreate,
    db: Session = Depends(get_db),
):
    """Cria novo cooperado criptografando dados PII automaticamente."""
    try:
        cooperado = criar_cooperado(db, dados)
        return descriptografar_cooperado(cooperado)
    except Exception as e:
        import traceback
        print(f"[ERRO] Criando cooperado: {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=f"Erro interno: {str(e)}")


@router.get("/cooperados/{cooperado_id}", response_model=CooperadoResponse)
def get_cooperado(cooperado_id: int, db: Session = Depends(get_db)):
    """Recupera cooperado por ID (descriptografa em memória autorizada)."""
    cooperado = buscar_cooperado_por_id(db, cooperado_id)
    if not cooperado:
        raise HTTPException(status_code=404, detail="Cooperado não encontrado")
    return descriptografar_cooperado(cooperado)


@router.get("/cooperados", response_model=List[CooperadoResponse])
def list_cooperados(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Lista cooperados com paginação."""
    print(f"[DEBUG] Listando cooperados... skip={skip}, limit={limit}")
    try:
        cooperados = listar_cooperados(db, skip, limit)
        print(f"[DEBUG] Encontrados {len(cooperados)} cooperados")

        result = []
        for i, c in enumerate(cooperados):
            print(f"[DEBUG] Descriptografando cooperado {i+1}/{len(cooperados)} (id={c.id})")
            try:
                dec = descriptografar_cooperado(c)
                result.append(dec)
            except Exception as e2:
                print(f"[DEBUG] Erro ao descriptografar cooperado {c.id}: {e2}")
                raise

        return result  # ← Bug corrigido: return estava faltando

    except Exception as e:
        import traceback
        print(f"[ERRO LISTAR COOPERADOS] {e}")
        print(traceback.format_exc())
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/cooperados/{cooperado_id}", response_model=CooperadoResponse)
def update_cooperado(cooperado_id: int, dados: CooperadoCreate, db: Session = Depends(get_db)):
    """Atualiza dados do cooperado."""
    from app.services.cooperado_service import atualizar_cooperado
    cooperado = atualizar_cooperado(db, cooperado_id, dados)
    if not cooperado:
        raise HTTPException(status_code=404, detail="Cooperado não encontrado")
    return descriptografar_cooperado(cooperado)


@router.delete("/cooperados/{cooperado_id}")
def delete_cooperado(cooperado_id: int, db: Session = Depends(get_db)):
    """Remove cooperado do sistema."""
    from app.services.cooperado_service import deletar_cooperado
    sucesso = deletar_cooperado(db, cooperado_id)
    if not sucesso:
        raise HTTPException(status_code=404, detail="Cooperado não encontrado")
    return {"status": "success", "message": "Cooperado excluído"}


# ==========================================
# MOVIMENTAÇÕES FINANCEIRAS (LEDGER)
# ==========================================

@router.post("/movimentacoes", response_model=MovimentacaoResponse, status_code=status.HTTP_201_CREATED)
def create_movimentacao(dados: MovimentacaoCreate, db: Session = Depends(get_db)):
    """
    Registra movimentação financeira com Hash Chaining automático.
    Cada transação é imutável e verificável.
    """
    return registrar_movimentacao(db, dados)


@router.get("/movimentacoes", response_model=List[MovimentacaoResponse])
def list_movimentacoes(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Lista todas as movimentações financeiras."""
    from app.models import MovimentacaoFinanceira
    return db.query(MovimentacaoFinanceira).order_by(
        MovimentacaoFinanceira.id.desc()
    ).offset(skip).limit(limit).all()


@router.get("/movimentacoes/cooperado/{cooperado_id}", response_model=List[MovimentacaoResponse])
def list_movimentacoes_cooperado(cooperado_id: int, db: Session = Depends(get_db)):
    """Lista movimentações de um cooperado específico."""
    return listar_movimentacoes_cooperado(db, cooperado_id)


@router.get("/ledger/auditoria")
def auditar_integridade(db: Session = Depends(get_db)):
    """
    Verifica a integridade da cadeia de hashes do Ledger.
    Endpoint para auditoria e compliance.
    """
    return verificar_integridade_cadeia(db)


# ==========================================
# COBRANÇAS
# ==========================================

class CobrancaCreate(BaseModel):
    cooperado_id: int
    descricao: str
    valor: float
    data_vencimento: date
    pix_txid: Optional[str] = None


class CobrancaResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    cooperado_id: int
    descricao: str
    valor: float
    data_vencimento: date
    status: str
    pix_txid: Optional[str] = None
    data_pagamento: Optional[date] = None


@router.post("/cobrancas", response_model=CobrancaResponse, status_code=status.HTTP_201_CREATED)
def create_cobranca(dados: CobrancaCreate, db: Session = Depends(get_db)):
    """Cria nova cobrança para cooperado."""
    from app.models import Cobranca
    cobranca = Cobranca(
        cooperado_id=dados.cooperado_id,
        descricao=dados.descricao,
        valor=dados.valor,
        data_vencimento=dados.data_vencimento,
        pix_txid=dados.pix_txid,
        status="PENDENTE",
    )
    db.add(cobranca)
    db.commit()
    db.refresh(cobranca)
    return cobranca


@router.get("/cobrancas", response_model=List[CobrancaResponse])
def list_cobrancas(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """Lista todas as cobranças."""
    from app.models import Cobranca
    return db.query(Cobranca).offset(skip).limit(limit).all()


@router.get("/cobrancas/{cobranca_id}", response_model=CobrancaResponse)
def get_cobranca(cobranca_id: int, db: Session = Depends(get_db)):
    """Recupera cobrança por ID."""
    from app.models import Cobranca
    cobranca = db.query(Cobranca).filter(Cobranca.id == cobranca_id).first()
    if not cobranca:
        raise HTTPException(status_code=404, detail="Cobrança não encontrada")
    return cobranca


@router.put("/cobrancas/{cobranca_id}", response_model=CobrancaResponse)
def update_cobranca(cobranca_id: int, dados: CobrancaCreate, db: Session = Depends(get_db)):
    """Atualiza cobrança."""
    from app.models import Cobranca
    cobranca = db.query(Cobranca).filter(Cobranca.id == cobranca_id).first()
    if not cobranca:
        raise HTTPException(status_code=404, detail="Cobrança não encontrada")

    for field, value in dados.model_dump().items():
        setattr(cobranca, field, value)

    db.commit()
    db.refresh(cobranca)
    return cobranca


@router.delete("/cobrancas/{cobranca_id}")
def delete_cobranca(cobranca_id: int, db: Session = Depends(get_db)):
    """Remove cobrança."""
    from app.models import Cobranca
    cobranca = db.query(Cobranca).filter(Cobranca.id == cobranca_id).first()
    if not cobranca:
        raise HTTPException(status_code=404, detail="Cobrança não encontrada")

    db.delete(cobranca)
    db.commit()
    return {"status": "success", "message": "Cobrança excluída"}


# ==========================================
# STATUS
# ==========================================

@router.get("/status")
def status_check():
    """Health check da API."""
    return {"status": "operacional", "versao": "1.0.0"}
