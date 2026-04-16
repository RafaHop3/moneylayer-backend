from sqlalchemy import Column, Integer, String, Boolean, Numeric, DateTime, ForeignKey, Text
from sqlalchemy.orm import declarative_base, relationship
from datetime import datetime, timezone

Base = declarative_base()

class Cooperado(Base):
    __tablename__ = 'cooperados'
    
    id = Column(Integer, primary_key=True, index=True)
    
    # 🔒 DADOS PII (Armazenados SEMPRE criptografados via security.py)
    nome_cripto = Column(String, nullable=False)
    cpf_cripto = Column(String, unique=True, nullable=False)
    nis_cripto = Column(String, nullable=True)
    loas_cripto = Column(String, nullable=True) 
    microcefalia_cripto = Column(String, nullable=True)
    
    # 🏢 VÍNCULO E HABITAÇÃO (Dados de negócio)
    matricula_correios = Column(String, nullable=True)
    linha_financiamento = Column(String, nullable=False) # Ex: FGTS, FDS, FAR, SBPE
    chefe_familia_solo = Column(Boolean, default=False)
    data_ingresso = Column(DateTime, default=datetime.now(timezone.utc))
    
    # 📱 COMUNICAÇÃO (WhatsApp)
    telefone = Column(String(20), nullable=True)  # Formato: +5511999999999
    
    # Relacionamentos
    movimentacoes = relationship("MovimentacaoFinanceira", back_populates="cooperado")
    documentos = relationship("Documento", back_populates="cooperado")

class MovimentacaoFinanceira(Base):
    __tablename__ = 'movimentacoes_financeiras'
    
    id = Column(Integer, primary_key=True, index=True)
    cooperado_id = Column(Integer, ForeignKey('cooperados.id'), nullable=False)
    
    # 💰 DADOS FINANCEIROS
    tipo_taxa = Column(String(50), nullable=False) # Cota-Parte, Taxa Adm, Doação
    valor = Column(Numeric(15, 2), nullable=False)
    data_pagamento = Column(DateTime, default=datetime.now(timezone.utc))
    
    # ⛓️ LEDGER IMUTÁVEL (Hash Chaining)
    hash_anterior = Column(String(64), nullable=False) # SHA-256 Hex da transação anterior
    hash_atual = Column(String(64), nullable=False, unique=True)
    nonce = Column(String(32), nullable=False) # Previne colisões e ataques de replay
    timestamp_nanos = Column(Integer, nullable=False) # Precisão extra para a Blockchain
    
    # 📡 INTEGRAÇÃO WEBHOOK
    metodo_pagamento = Column(String(50)) # PIX, POS (Maquininha)
    id_transacao_gateway = Column(String(100), unique=True) # ID gerado pela Efí/StarkBank
    
    cooperado = relationship("Cooperado", back_populates="movimentacoes")

class Documento(Base):
    __tablename__ = 'documentos'
    
    id = Column(Integer, primary_key=True, index=True)
    cooperado_id = Column(Integer, ForeignKey('cooperados.id'), nullable=False)
    
    # 📄 PROTOCOLO WORM (Write Once, Read Many)
    tipo_documento = Column(String(50), nullable=False) # Ex: Comprovante_Renda
    url_storage = Column(String(255), nullable=False) # URL do S3/MinIO
    hash_arquivo = Column(String(64), nullable=False) # Garante que o PDF/IMG não foi adulterado no S3
    
    # Controle de Versão (Nunca fazemos DELETE, apenas inativamos e apontamos para o novo)
    versao = Column(Integer, default=1, nullable=False)
    ativo = Column(Boolean, default=True) 
    documento_anterior_id = Column(Integer, ForeignKey('documentos.id'), nullable=True)
    data_upload = Column(DateTime, default=datetime.now(timezone.utc))

    cooperado = relationship("Cooperado", back_populates="documentos")

class Cobranca(Base):
    """Cobranças agendadas com Pix gerado."""
    __tablename__ = 'cobrancas'
    
    id = Column(Integer, primary_key=True, index=True)
    cooperado_id = Column(Integer, ForeignKey('cooperados.id'), nullable=False)
    
    # 💳 DADOS DA COBRANÇA
    descricao = Column(String(255), nullable=False)  # "Cota-Parte Março/2026"
    valor = Column(Numeric(15, 2), nullable=False)
    data_vencimento = Column(DateTime, nullable=False)
    
    # 🔗 PIX GERADO
    pix_txid = Column(String(35), unique=True, nullable=True)  # ID da transação Pix
    pix_copia_cola = Column(String(500), nullable=True)  # String Pix Copia e Cola
    
    # 📊 STATUS
    status = Column(String(50), default='PENDENTE')  # PENDENTE, LEMBRETE_ENVIADO, VENCIDO, PAGO, CANCELADO
    data_pagamento = Column(DateTime, nullable=True)
    
    # 📨 COMUNICAÇÃO
    notificacao_whatsapp_id = Column(String(100), nullable=True)  # ID da mensagem Twilio
    lembrete_enviado = Column(Boolean, default=False)
    cobranca_enviada = Column(Boolean, default=False)
    
    # Vínculo com movimentação quando pago
    movimentacao_id = Column(Integer, ForeignKey('movimentacoes_financeiras.id'), nullable=True)
    
    cooperado = relationship("Cooperado")
    movimentacao = relationship("MovimentacaoFinanceira")

class LogAuditoria(Base):
    """Logs de auditoria para todas as operações automatizadas."""
    __tablename__ = 'logs_auditoria'
    
    id = Column(Integer, primary_key=True, index=True)
    timestamp = Column(DateTime, default=datetime.now(timezone.utc))
    
    # 🎯 IDENTIFICAÇÃO
    tipo_evento = Column(String(50), nullable=False)  # WHATSAPP_ENVIADO, WEBHOOK_RECEBIDO, PIX_LIQUIDADO, etc
    task_id = Column(String(100), nullable=True)  # ID da task Celery
    cooperado_id = Column(Integer, ForeignKey('cooperados.id'), nullable=True)
    
    # 📋 DETALHES
    provedor = Column(String(50), nullable=True)  # TWILIO, EFI, STARKBANK
    status_code = Column(Integer, nullable=True)  # HTTP status ou código interno
    mensagem_status = Column(String(255), nullable=True)  # "sent", "delivered", "failed"
    
    # 🔒 INTEGRIDADE (Hash do registro para prova jurídica)
    detalhes_json = Column(Text, nullable=True)  # JSON com payload completo
    hash_integridade = Column(String(64), nullable=False)  # SHA-256 do registro


class Usuario(Base):
    """
    Tabela de Usuários do Sistema MoneyLayer (IAM).
    
    TRAVAS DE SEGURANÇA:
    - Senha SEMPRE armazenada como hash bcrypt (nunca plaintext)
    - Email único para evitar duplicidade
    - Role enum: SUPER_ADMIN (único), SECRETARIO_GERAL, OPERADOR
    - Campo 'ativo' permite desativar sem deletar (soft delete)
    - created_at e last_login para auditoria
    """
    __tablename__ = 'usuarios'
    
    id = Column(Integer, primary_key=True, index=True)
    
    # 📋 DADOS PESSOAIS
    nome = Column(String(100), nullable=False)
    email = Column(String(255), unique=True, nullable=False, index=True)
    
    # 🔐 SEGURANÇA (nunca expor em APIs)
    senha_hash = Column(String(255), nullable=False)  # bcrypt hash
    
    # 🎭 CONTROLE DE ACESSO (RBAC)
    # SUPER_ADMIN: Pode criar/gestir outros usuários, acesso total
    # SECRETARIO_GERAL: Gerencia cooperados, cobranças, movimentações
    # OPERADOR: Apenas visualização e criação básica
    role = Column(String(20), nullable=False, default='OPERADOR')
    
    # ✅ STATUS
    ativo = Column(Boolean, default=True, nullable=False)
    
    # 🕐 AUDITORIA
    created_at = Column(DateTime, default=datetime.now(timezone.utc), nullable=False)
    last_login = Column(DateTime, nullable=True)
    
    def __repr__(self):
        return f"<Usuario(id={self.id}, email={self.email}, role={self.role}, ativo={self.ativo})>"
