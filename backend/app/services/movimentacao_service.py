"""
Serviço de movimentações financeiras com Ledger Imutável (Hash Chaining).
"""
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.models import MovimentacaoFinanceira
from app.schemas import MovimentacaoCreate
from app.security import assinar_transacao, gerar_hash_genesis
from decimal import Decimal
from datetime import datetime, timezone

def obter_ultimo_hash(db: Session) -> str:
    """
    Recupera o hash_atual da última transação registrada.
    Se não houver transações, retorna o hash genesis.
    """
    ultima = db.query(MovimentacaoFinanceira).order_by(
        desc(MovimentacaoFinanceira.id)
    ).first()
    
    if ultima:
        return ultima.hash_atual
    return gerar_hash_genesis()

def registrar_movimentacao(db: Session, dados: MovimentacaoCreate) -> MovimentacaoFinanceira:
    """
    Registra nova movimentação financeira com assinatura criptográfica.
    Mantém a integridade da cadeia de hashes (Ledger Imutável).
    """
    # 1. Recupera o hash da transação anterior (ou genesis)
    hash_anterior = obter_ultimo_hash(db)
    
    # 2. Prepara timestamp UTC
    agora = datetime.now(timezone.utc)
    
    # 3. Gera assinatura criptográfica (hash + nonce + timestamp)
    assinatura = assinar_transacao(
        cooperado_id=dados.cooperado_id,
        valor=float(dados.valor),
        data_pagamento=agora,
        hash_anterior=hash_anterior
    )
    
    # 4. Cria registro no banco
    movimentacao = MovimentacaoFinanceira(
        cooperado_id=dados.cooperado_id,
        tipo_taxa=dados.tipo_taxa,
        valor=dados.valor,
        data_pagamento=agora,
        hash_anterior=hash_anterior,
        hash_atual=assinatura["hash_atual"],
        nonce=assinatura["nonce"],
        timestamp_nanos=assinatura["timestamp_nanos"],
        metodo_pagamento=dados.metodo_pagamento,
        id_transacao_gateway=dados.id_transacao_gateway,
    )
    
    db.add(movimentacao)
    db.commit()
    db.refresh(movimentacao)
    return movimentacao

def verificar_integridade_cadeia(db: Session) -> dict:
    """
    Verifica a integridade da cadeia de hashes.
    Retorna relatório de validação para auditoria.
    """
    movimentacoes = db.query(MovimentacaoFinanceira).order_by(
        MovimentacaoFinanceira.id
    ).all()
    
    if not movimentacoes:
        return {"status": "VAZIO", "mensagem": "Nenhuma transação registrada"}
    
    erros = []
    hash_esperado = gerar_hash_genesis()
    
    for i, mov in enumerate(movimentacoes):
        # Verifica se hash_anterior bate com o esperado
        if mov.hash_anterior != hash_esperado:
            erros.append({
                "transacao_id": mov.id,
                "problema": "HASH_ANTERIOR_INVALIDO",
                "esperado": hash_esperado,
                "encontrado": mov.hash_anterior
            })
        
        # Atualiza hash esperado para próxima iteração
        hash_esperado = mov.hash_atual
    
    if erros:
        return {
            "status": "CORROMPIDO",
            "total_transacoes": len(movimentacoes),
            "erros_encontrados": len(erros),
            "detalhes": erros
        }
    
    return {
        "status": "VALIDO",
        "total_transacoes": len(movimentacoes),
        "ultimo_hash": hash_esperado,
        "mensagem": "Cadeia de integridade verificada com sucesso"
    }

def listar_movimentacoes_cooperado(db: Session, cooperado_id: int) -> list:
    """Lista todas as movimentações de um cooperado específico."""
    return db.query(MovimentacaoFinanceira).filter(
        MovimentacaoFinanceira.cooperado_id == cooperado_id
    ).order_by(MovimentacaoFinanceira.data_pagamento.desc()).all()
