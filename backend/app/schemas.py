"""
Schemas Pydantic para validação de entrada/saída da API MoneyLayer.
Padronizado para Pydantic v2 (from_attributes = True).
"""
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime
from decimal import Decimal
from typing import Optional, List

# ==========================================
# COOPERADO SCHEMAS
# ==========================================

class CooperadoBase(BaseModel):
    """Dados base do cooperado (entrada criptografada)."""
    nome: str = Field(..., min_length=3, max_length=255, description="Nome completo do cooperado")
    cpf: str = Field(..., min_length=11, max_length=14, description="CPF do cooperado")
    nis: Optional[str] = Field(None, max_length=20, description="NIS/PIS do cooperado")
    loas: Optional[str] = Field(None, max_length=50, description="Número LOAS se aplicável")
    microcefalia: Optional[str] = Field(None, max_length=50, description="Protocolo microcefalia se aplicável")
    matricula_correios: Optional[str] = Field(None, max_length=20, description="Matrícula dos Correios")
    linha_financiamento: str = Field(..., max_length=20, description="FGTS, FDS, FAR, SBPE")
    chefe_familia_solo: bool = Field(default=False, description="É chefe de família solo?")
    telefone: Optional[str] = Field(None, max_length=20, description="WhatsApp: +5511999999999")

class CooperadoCreate(CooperadoBase):
    """Schema para criação de cooperado."""
    pass

class CooperadoResponse(BaseModel):
    """Schema de resposta (dados descriptografados em memória autorizada)."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: Optional[str] = None
    cpf: Optional[str] = None
    nis: Optional[str] = None
    loas: Optional[str] = None
    microcefalia: Optional[str] = None
    matricula_correios: Optional[str] = None
    linha_financiamento: Optional[str] = None
    chefe_familia_solo: Optional[bool] = False
    telefone: Optional[str] = None
    data_ingresso: Optional[datetime] = None

# ==========================================
# MOVIMENTAÇÃO FINANCEIRA SCHEMAS
# ==========================================

class MovimentacaoCreate(BaseModel):
    """Schema para registrar pagamento/taxa."""
    cooperado_id: int = Field(..., description="ID do cooperado")
    tipo_taxa: str = Field(..., max_length=50, description="Cota-Parte, Taxa Adm, Doação")
    valor: Decimal = Field(..., gt=0, decimal_places=2, description="Valor da movimentação")
    metodo_pagamento: Optional[str] = Field(None, max_length=50, description="PIX, POS, etc")
    id_transacao_gateway: Optional[str] = Field(None, max_length=100, description="ID do gateway (Efí/StarkBank)")

class MovimentacaoResponse(BaseModel):
    """Schema de resposta com prova de integridade."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    cooperado_id: int
    tipo_taxa: str
    valor: Decimal
    data_pagamento: datetime
    hash_anterior: str
    hash_atual: str
    nonce: str
    timestamp_nanos: int
    metodo_pagamento: Optional[str]
    id_transacao_gateway: Optional[str]

# ==========================================
# DOCUMENTO SCHEMAS (WORM)
# ==========================================

class DocumentoCreate(BaseModel):
    """Schema para upload de documento."""
    cooperado_id: int
    tipo_documento: str = Field(..., max_length=50, description="Comprovante_Renda, RG, etc")
    url_storage: str = Field(..., max_length=255, description="URL S3/MinIO")
    hash_arquivo: str = Field(..., min_length=64, max_length=64, description="SHA-256 do arquivo")

class DocumentoResponse(BaseModel):
    """Schema de resposta com versionamento."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    cooperado_id: int
    tipo_documento: str
    url_storage: str
    hash_arquivo: str
    versao: int
    ativo: bool
    documento_anterior_id: Optional[int]
    data_upload: datetime

class DocumentoVersionamento(BaseModel):
    """Schema para trocar versão ativa (WORM)."""
    documento_novo_id: int
    motivo: Optional[str] = Field(None, max_length=500, description="Motivo da substituição")

# ==========================================
# USUARIO SCHEMAS (IAM)
# ==========================================

class UsuarioCreate(BaseModel):
    """Schema para criação de usuário (apenas SUPER_ADMIN)."""
    nome: str = Field(..., min_length=3, max_length=100)
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8, description="Mínimo 8 caracteres")
    role: str = Field(default="OPERADOR", description="SUPER_ADMIN, SECRETARIO_GERAL, OPERADOR")

class UsuarioUpdate(BaseModel):
    """Schema para atualização de usuário."""
    nome: Optional[str] = Field(None, min_length=3, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    password: Optional[str] = Field(None, min_length=8)
    role: Optional[str] = None
    ativo: Optional[bool] = None

class UsuarioResponse(BaseModel):
    """Schema de resposta sem dados sensíveis."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    nome: str
    email: str
    role: str
    ativo: bool
    created_at: datetime
    last_login: Optional[datetime] = None
