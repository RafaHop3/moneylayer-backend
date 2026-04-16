"""
Serviço de gestão de cooperados com criptografia PII.
"""
from sqlalchemy.orm import Session
from app.models import Cooperado
from app.schemas import CooperadoCreate
from app.security import blindar_dado_sensivel, revelar_dado_sensivel
from typing import List, Optional

def criar_cooperado(db: Session, dados: CooperadoCreate) -> Cooperado:
    """
    Cria novo cooperado criptografando todos os dados PII antes de persistir.
    """
    cooperado = Cooperado(
        # 🔒 Dados PII blindados
        nome_cripto=blindar_dado_sensivel(dados.nome),
        cpf_cripto=blindar_dado_sensivel(dados.cpf),
        nis_cripto=blindar_dado_sensivel(dados.nis) if dados.nis else None,
        loas_cripto=blindar_dado_sensivel(dados.loas) if dados.loas else None,
        microcefalia_cripto=blindar_dado_sensivel(dados.microcefalia) if dados.microcefalia else None,
        
        # 🏢 Dados de negócio em claro
        matricula_correios=dados.matricula_correios,
        linha_financiamento=dados.linha_financiamento,
        chefe_familia_solo=dados.chefe_familia_solo,
        telefone=dados.telefone,
    )
    
    db.add(cooperado)
    db.commit()
    db.refresh(cooperado)
    return cooperado

def buscar_cooperado_por_id(db: Session, cooperado_id: int) -> Optional[Cooperado]:
    """Busca cooperado pelo ID (dados permanecem criptografados no objeto)."""
    return db.query(Cooperado).filter(Cooperado.id == cooperado_id).first()

def buscar_cooperado_por_cpf(db: Session, cpf: str) -> Optional[Cooperado]:
    """
    Busca cooperado por CPF. 
    ATENÇÃO: Requer iterar e descriptografar - use com cautela em grandes volumes.
    """
    cpf_cripto = blindar_dado_sensivel(cpf)
    return db.query(Cooperado).filter(Cooperado.cpf_cripto == cpf_cripto).first()

def listar_cooperados(db: Session, skip: int = 0, limit: int = 100) -> List[Cooperado]:
    """Lista cooperados com paginação."""
    return db.query(Cooperado).offset(skip).limit(limit).all()

def descriptografar_cooperado(cooperado: Cooperado) -> dict:
    """
    Retorna dict com dados descriptografados para uso autorizado.
    NUNCA logue ou exponha esse retorno indevidamente.
    """
    return {
        "id": cooperado.id,
        "nome": revelar_dado_sensivel(cooperado.nome_cripto),
        "cpf": revelar_dado_sensivel(cooperado.cpf_cripto),
        "nis": revelar_dado_sensivel(cooperado.nis_cripto),
        "loas": revelar_dado_sensivel(cooperado.loas_cripto),
        "microcefalia": revelar_dado_sensivel(cooperado.microcefalia_cripto),
        "matricula_correios": cooperado.matricula_correios,
        "linha_financiamento": cooperado.linha_financiamento,
        "chefe_familia_solo": cooperado.chefe_familia_solo,
        "telefone": cooperado.telefone,
        "data_ingresso": cooperado.data_ingresso,
    }

def atualizar_cooperado(db: Session, cooperado_id: int, dados: CooperadoCreate) -> Optional[Cooperado]:
    """
    Atualiza dados do cooperado.
    """
    cooperado = buscar_cooperado_por_id(db, cooperado_id)
    if not cooperado:
        return None
    
    # Atualiza dados PII criptografados
    cooperado.nome_cripto = blindar_dado_sensivel(dados.nome)
    cooperado.cpf_cripto = blindar_dado_sensivel(dados.cpf)
    if dados.nis:
        cooperado.nis_cripto = blindar_dado_sensivel(dados.nis)
    if dados.loas:
        cooperado.loas_cripto = blindar_dado_sensivel(dados.loas)
    if dados.microcefalia:
        cooperado.microcefalia_cripto = blindar_dado_sensivel(dados.microcefalia)
    
    # Atualiza dados de negócio
    cooperado.matricula_correios = dados.matricula_correios
    cooperado.linha_financiamento = dados.linha_financiamento
    cooperado.chefe_familia_solo = dados.chefe_familia_solo
    cooperado.telefone = dados.telefone
    
    db.commit()
    db.refresh(cooperado)
    return cooperado

def deletar_cooperado(db: Session, cooperado_id: int) -> bool:
    """
    Remove cooperado do sistema.
    Retorna True se excluiu, False se não encontrou.
    """
    cooperado = buscar_cooperado_por_id(db, cooperado_id)
    if not cooperado:
        return False
    
    db.delete(cooperado)
    db.commit()
    return True
