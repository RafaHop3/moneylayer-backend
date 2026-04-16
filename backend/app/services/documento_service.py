"""
MoneyLayer - Serviço de Gestão de Documentos (Protocolo WORM)
Orbe Systems - Write Once, Read Many

REGRA DE NEGÓCIO FUNDAMENTAL:
- NUNCA fazemos DELETE físico de documentos
- NUNCA fazemos UPDATE direto nos registros
- SEMPRE criamos uma NOVA VERSÃO e inativamos a anterior
- Toda versão mantém referência (documento_anterior_id) para auditoria
"""
from typing import Optional, List, Dict, Any
from datetime import datetime, timezone
import hashlib

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.models import Documento, Cooperado
from app.schemas import DocumentoCreate, DocumentoResponse, DocumentoVersionamento


# ==========================================
# 1. REGRAS DE NEGÓCIO WORM (COMENTÁRIOS EXPLICATIVOS)
# ==========================================

"""
PROTOCOLO WORM - Write Once, Read Many

1. UPLOAD DE DOCUMENTO:
   - Calcula hash SHA-256 do arquivo antes de enviar ao S3
   - Envia arquivo para S3/MinIO
   - Cria registro na tabela Documento com versao=1
   - Marca como ativo=True

2. ATUALIZAÇÃO DE DOCUMENTO (Nova Versão):
   - Encontra documento atual (ativo=True)
   - Marca documento atual como ativo=False
   - Calcula hash do novo arquivo
   - Envia novo arquivo para S3/MinIO
   - Cria novo registro com:
     * versao = versao_anterior + 1
     * documento_anterior_id = id do documento anterior
     * ativo = True

3. EXCLUSÃO LÓGICA (WORM Compliance):
   - NUNCA fazemos DELETE físico
   - Apenas marcamos ativo=False
   - Documento permanece no banco para auditoria
   - Arquivo permanece no S3 (ou move para "cold storage")

4. CONSULTA:
   - Por padrão, sempre retorna apenas documentos ativos
   - Para auditoria, pode buscar todas as versões
   - Versionamento completo via documento_anterior_id
"""


# ==========================================
# 2. FUNÇÕES DE SERVIÇO
# ==========================================

def calcular_hash_arquivo(conteudo_arquivo: bytes) -> str:
    """
    Calcula SHA-256 do arquivo para garantir integridade.
    
    Args:
        conteudo_arquivo: Bytes do arquivo
    
    Returns:
        Hash SHA-256 hexadecimal (64 caracteres)
    """
    return hashlib.sha256(conteudo_arquivo).hexdigest()


def verificar_integridade_arquivo(conteudo_arquivo: bytes, hash_esperado: str) -> bool:
    """
    Verifica se o arquivo não foi corrompido/adulterado.
    
    Args:
        conteudo_arquivo: Bytes do arquivo atual
        hash_esperado: Hash armazenado no banco
    
    Returns:
        True se integridade OK, False se arquivo alterado
    """
    hash_atual = calcular_hash_arquivo(conteudo_arquivo)
    return hash_atual == hash_esperado


def upload_documento(
    db: Session,
    cooperado_id: int,
    tipo_documento: str,
    url_storage: str,
    hash_arquivo: str,
    metadata: Optional[Dict[str, Any]] = None
) -> Documento:
    """
    Cria novo documento (versão 1) seguindo protocolo WORM.
    
    Args:
        db: Sessão do banco
        cooperado_id: ID do cooperado
        tipo_documento: Tipo (Comprovante_Renda, RG, etc)
        url_storage: URL no S3/MinIO
        hash_arquivo: SHA-256 do arquivo
        metadata: Metadados adicionais
    
    Returns:
        Documento criado (versão 1, ativo=True)
    
    Raises:
        ValueError: Se cooperado não existir
    """
    # Verifica se cooperado existe
    cooperado = db.query(Cooperado).filter(Cooperado.id == cooperado_id).first()
    if not cooperado:
        raise ValueError(f"Cooperado {cooperado_id} não encontrado")
    
    # Cria documento versão 1
    documento = Documento(
        cooperado_id=cooperado_id,
        tipo_documento=tipo_documento,
        url_storage=url_storage,
        hash_arquivo=hash_arquivo,
        versao=1,
        ativo=True,
        documento_anterior_id=None,
        data_upload=datetime.now(timezone.utc),
    )
    
    db.add(documento)
    db.commit()
    db.refresh(documento)
    
    print(f"[WORM] Documento criado: ID={documento.id}, Tipo={tipo_documento}, Versão=1")
    return documento


def criar_nova_versao_documento(
    db: Session,
    documento_atual_id: int,
    url_storage: str,
    hash_arquivo: str,
    motivo: Optional[str] = None
) -> Documento:
    """
    Cria nova versão de documento (WORM Update).
    
    REGRA WORM:
    1. Inativa versão atual (ativo=False)
    2. Cria nova versão apontando para anterior
    3. Incrementa número da versão
    
    Args:
        db: Sessão do banco
        documento_atual_id: ID do documento a ser versionado
        url_storage: URL da nova versão no S3
        hash_arquivo: SHA-256 do novo arquivo
        motivo: Motivo da substituição (para auditoria)
    
    Returns:
        Nova versão do documento
    
    Raises:
        ValueError: Se documento atual não encontrado ou já inativo
    """
    # Busca documento atual
    doc_atual = db.query(Documento).filter(
        Documento.id == documento_atual_id,
        Documento.ativo == True
    ).first()
    
    if not doc_atual:
        raise ValueError(f"Documento ativo {documento_atual_id} não encontrado")
    
    # Extrai informações para auditoria
    cooperado_id = doc_atual.cooperado_id
    tipo_documento = doc_atual.tipo_documento
    versao_anterior = doc_atual.versao
    
    # PASSO 1: Inativa versão atual (WORM - nunca deletamos)
    doc_atual.ativo = False
    
    # PASSO 2: Cria nova versão apontando para a anterior
    nova_versao = Documento(
        cooperado_id=cooperado_id,
        tipo_documento=tipo_documento,
        url_storage=url_storage,
        hash_arquivo=hash_arquivo,
        versao=versao_anterior + 1,
        ativo=True,
        documento_anterior_id=documento_atual_id,  # Link para versão anterior
        data_upload=datetime.now(timezone.utc),
    )
    
    db.add(nova_versao)
    db.commit()
    db.refresh(nova_versao)
    
    print(f"[WORM] Nova versão criada: ID={nova_versao.id}, "
          f"Versão={nova_versao.versao}, Anterior={documento_atual_id}, "
          f"Motivo={motivo or 'Não informado'}")
    
    return nova_versao


def inativar_documento(
    db: Session,
    documento_id: int,
    motivo: Optional[str] = None
) -> bool:
    """
    Exclusão LÓGICA seguindo protocolo WORM.
    
    IMPORTANTE:
    - NÃO removemos o registro do banco
    - NÃO deletamos o arquivo do S3 (apenas movemos para 'archived/' se necessário)
    - Marcamos ativo=False para não aparecer nas buscas normais
    
    Args:
        db: Sessão do banco
        documento_id: ID do documento a inativar
        motivo: Motivo da exclusão (auditoria)
    
    Returns:
        True se inativado com sucesso
    
    Raises:
        ValueError: Se documento não encontrado
    """
    documento = db.query(Documento).filter(Documento.id == documento_id).first()
    
    if not documento:
        raise ValueError(f"Documento {documento_id} não encontrado")
    
    if not documento.ativo:
        print(f"[WORM] Documento {documento_id} já está inativo")
        return True
    
    # Exclusão lógica (WORM compliance)
    documento.ativo = False
    db.commit()
    
    print(f"[WORM] Documento inativado: ID={documento_id}, "
          f"Motivo={motivo or 'Não informado'}")
    
    # TODO: Mover arquivo no S3 para pasta 'archived/' se necessário
    # TODO: Log de auditoria
    
    return True


def listar_documentos_ativos(
    db: Session,
    cooperado_id: Optional[int] = None,
    tipo_documento: Optional[str] = None,
    skip: int = 0,
    limit: int = 100
) -> List[Documento]:
    """
    Lista documentos ativos (versões correntes).
    
    Por padrão WORM, apenas documentos ativos são visíveis
    para usuários normais.
    
    Args:
        db: Sessão do banco
        cooperado_id: Filtrar por cooperado (opcional)
        tipo_documento: Filtrar por tipo (opcional)
        skip: Offset para paginação
        limit: Limite de resultados
    
    Returns:
        Lista de documentos ativos
    """
    query = db.query(Documento).filter(Documento.ativo == True)
    
    if cooperado_id:
        query = query.filter(Documento.cooperado_id == cooperado_id)
    
    if tipo_documento:
        query = query.filter(Documento.tipo_documento == tipo_documento)
    
    return query.order_by(desc(Documento.data_upload)).offset(skip).limit(limit).all()


def listar_historico_documento(
    db: Session,
    documento_id: int
) -> List[Documento]:
    """
    Lista todo o histórico de versões de um documento.
    
    Útil para auditoria e compliance.
    
    Args:
        db: Sessão do banco
        documento_id: ID de qualquer versão do documento
    
    Returns:
        Lista de todas as versões (mais recente primeiro)
    """
    # Primeiro encontra a versão mais antiga na cadeia
    documento = db.query(Documento).filter(Documento.id == documento_id).first()
    if not documento:
        return []
    
    # Sobe na cadeia até encontrar a versão inicial
    versao_inicial = documento
    while versao_inicial.documento_anterior_id is not None:
        anterior = db.query(Documento).filter(
            Documento.id == versao_inicial.documento_anterior_id
        ).first()
        if not anterior:
            break
        versao_inicial = anterior
    
    # Agora desce na cadeia coletando todas as versões
    historico = [versao_inicial]
    atual_id = versao_inicial.id
    
    while True:
        proximo = db.query(Documento).filter(
            Documento.documento_anterior_id == atual_id
        ).first()
        if not proximo:
            break
        historico.append(proximo)
        atual_id = proximo.id
    
    # Ordena por versão decrescente
    return sorted(historico, key=lambda d: d.versao, reverse=True)


def buscar_documento_atual(
    db: Session,
    cooperado_id: int,
    tipo_documento: str
) -> Optional[Documento]:
    """
    Busca a versão mais recente (ativa) de um tipo de documento.
    
    Args:
        db: Sessão do banco
        cooperado_id: ID do cooperado
        tipo_documento: Tipo do documento
    
    Returns:
        Documento ativo ou None se não encontrado
    """
    return db.query(Documento).filter(
        Documento.cooperado_id == cooperado_id,
        Documento.tipo_documento == tipo_documento,
        Documento.ativo == True
    ).first()


def verificar_cadeia_integridade(
    db: Session,
    documento_id: int
) -> Dict[str, Any]:
    """
    Verifica a integridade da cadeia de versionamento.
    
    Garante que não houve adulteração nos links entre versões.
    
    Args:
        db: Sessão do banco
        documento_id: ID de qualquer versão
    
    Returns:
        Dict com status da verificação e detalhes
    """
    historico = listar_historico_documento(db, documento_id)
    
    if not historico:
        return {
            "valido": False,
            "erro": "Documento não encontrado",
            "total_versoes": 0
        }
    
    # Verifica se a cadeia está consistente
    erros = []
    for i, doc in enumerate(historico):
        versao_esperada = len(historico) - i
        if doc.versao != versao_esperada:
            erros.append(f"Versão {doc.id}: esperado {versao_esperada}, encontrado {doc.versao}")
    
    return {
        "valido": len(erros) == 0,
        "erros": erros,
        "total_versoes": len(historico),
        "versoes": [{"id": d.id, "versao": d.versao, "ativo": d.ativo} for d in historico]
    }


# ==========================================
# 3. FUNÇÕES DE CONVERSÃO PARA SCHEMAS
# ==========================================

def documento_to_response(documento: Documento) -> Dict[str, Any]:
    """Converte modelo Documento para dict de resposta"""
    return {
        "id": documento.id,
        "cooperado_id": documento.cooperado_id,
        "tipo_documento": documento.tipo_documento,
        "url_storage": documento.url_storage,
        "hash_arquivo": documento.hash_arquivo,
        "versao": documento.versao,
        "ativo": documento.ativo,
        "documento_anterior_id": documento.documento_anterior_id,
        "data_upload": documento.data_upload.isoformat() if documento.data_upload else None,
    }
