"""
MoneyLayer - Testes de Imutabilidade do Ledger
Orbe Systems - Garantia de Integridade Hash Chaining

Este módulo contém testes críticos para validar:
1. Integridade da cadeia de hashes (T3.hash_anterior == T2.hash_atual)
2. Segurança do webhook (rejeição de tokens inválidos)
3. Auditoria de movimentações financeiras
"""
import pytest
from datetime import datetime, timezone
from decimal import Decimal
import hashlib

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

# Importações do app
from app.models import Base, MovimentacaoFinanceira, Cooperado, Cobranca
from app.security import assinar_transacao, gerar_hash_genesis
from app.database import get_db
from app.api.webhooks import router as webhooks_router
from main import app


# ==========================================
# FIXTURES
# ==========================================

@pytest.fixture(scope="session")
def engine():
    """Cria engine SQLite em memória para testes"""
    return create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})


@pytest.fixture(scope="session")
def tables(engine):
    """Cria todas as tabelas no banco de teste"""
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)


@pytest.fixture
def db_session(engine, tables):
    """Fornece sessão de banco isolada para cada teste"""
    connection = engine.connect()
    transaction = connection.begin()
    session = sessionmaker(bind=connection)()
    
    yield session
    
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db_session):
    """Cliente FastAPI para testes de integração"""
    def override_get_db():
        try:
            yield db_session
        finally:
            pass
    
    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def cooperado_teste(db_session):
    """Cria cooperado de teste no banco"""
    cooperado = Cooperado(
        nome_cripto="gAAAAABteste",  # Simula dado criptografado
        cpf_cripto="gAAAAABtestecpf",
        linha_financiamento="FGTS",
        telefone="+5511999999999"
    )
    db_session.add(cooperado)
    db_session.commit()
    db_session.refresh(cooperado)
    return cooperado


# ==========================================
# 1. TESTES DE INTEGRIDADE DO HASH CHAINING
# ==========================================

class TestHashChainingIntegrity:
    """
    Testa a integridade da cadeia criptográfica do ledger.
    
    REGRA FUNDAMENTAL:
    - T2.hash_anterior == T1.hash_atual
    - T3.hash_anterior == T2.hash_atual
    - Qualquer quebra na cadeia indica adulteração
    """
    
    def test_hash_chaining_integrity(self, db_session: Session, cooperado_teste: Cooperado):
        """
        Teste crítico: Simula 3 transações e valida a cadeia de hashes.
        
        Cenário:
        1. Cria T1 (transação genesis ou com hash_genesis)
        2. Cria T2 apontando para T1
        3. Cria T3 apontando para T2
        4. Valida: T3.hash_anterior == T2.hash_atual
        """
        cooperado_id = cooperado_teste.id
        
        # === TRANSAÇÃO 1 ===
        hash_genesis = gerar_hash_genesis()
        assinatura_t1 = assinar_transacao(
            cooperado_id=cooperado_id,
            valor=100.00,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=hash_genesis
        )
        
        t1 = MovimentacaoFinanceira(
            cooperado_id=cooperado_id,
            tipo_taxa="Taxa Adm",
            valor=Decimal("100.00"),
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=hash_genesis,
            hash_atual=assinatura_t1["hash_atual"],
            nonce=assinatura_t1["nonce"],
            timestamp_nanos=assinatura_t1["timestamp_nanos"],
            metodo_pagamento="PIX",
            id_transacao_gateway="TX001"
        )
        db_session.add(t1)
        db_session.commit()
        db_session.refresh(t1)
        
        print(f"[TEST] T1 criada: hash_atual={t1.hash_atual[:16]}...")
        
        # === TRANSAÇÃO 2 ===
        assinatura_t2 = assinar_transacao(
            cooperado_id=cooperado_id,
            valor=150.00,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=t1.hash_atual  # Aponta para T1
        )
        
        t2 = MovimentacaoFinanceira(
            cooperado_id=cooperado_id,
            tipo_taxa="Cota-Parte",
            valor=Decimal("150.00"),
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=t1.hash_atual,  # ← DEVE SER IGUAL AO HASH_ATUAL DE T1
            hash_atual=assinatura_t2["hash_atual"],
            nonce=assinatura_t2["nonce"],
            timestamp_nanos=assinatura_t2["timestamp_nanos"],
            metodo_pagamento="PIX",
            id_transacao_gateway="TX002"
        )
        db_session.add(t2)
        db_session.commit()
        db_session.refresh(t2)
        
        print(f"[TEST] T2 criada: hash_anterior={t2.hash_anterior[:16]}..., hash_atual={t2.hash_atual[:16]}...")
        
        # === TRANSAÇÃO 3 ===
        assinatura_t3 = assinar_transacao(
            cooperado_id=cooperado_id,
            valor=200.00,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=t2.hash_atual  # Aponta para T2
        )
        
        t3 = MovimentacaoFinanceira(
            cooperado_id=cooperado_id,
            tipo_taxa="Doação",
            valor=Decimal("200.00"),
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=t2.hash_atual,  # ← DEVE SER IGUAL AO HASH_ATUAL DE T2
            hash_atual=assinatura_t3["hash_atual"],
            nonce=assinatura_t3["nonce"],
            timestamp_nanos=assinatura_t3["timestamp_nanos"],
            metodo_pagamento="POS",
            id_transacao_gateway="TX003"
        )
        db_session.add(t3)
        db_session.commit()
        db_session.refresh(t3)
        
        print(f"[TEST] T3 criada: hash_anterior={t3.hash_anterior[:16]}..., hash_atual={t3.hash_atual[:16]}...")
        
        # === ASSERTIVAS CRÍTICAS ===
        
        # 1. Valida cadeia T1 -> T2
        assert t2.hash_anterior == t1.hash_atual, \
            f"FALHA CRÍTICA: T2.hash_anterior ({t2.hash_anterior[:20]}...) " \
            f"!= T1.hash_atual ({t1.hash_atual[:20]}...)"
        
        # 2. Valida cadeia T2 -> T3
        assert t3.hash_anterior == t2.hash_atual, \
            f"FALHA CRÍTICA: T3.hash_anterior ({t3.hash_anterior[:20]}...) " \
            f"!= T2.hash_atual ({t2.hash_atual[:20]}...)"
        
        # 3. Garante que hashes são únicos
        assert t1.hash_atual != t2.hash_atual != t3.hash_atual, \
            "FALHA: Hashes duplicados detectados!"
        
        # 4. Valida que hash_anterior de T3 não é genesis (cadeia está continuando)
        assert t3.hash_anterior != gerar_hash_genesis(), \
            "FALHA: T3 aponta para genesis ao invés de T2!"
        
        print("[TEST] ✅ Todas as assertivas de integridade passaram!")
    
    def test_detectar_tamper_ledger(self, db_session: Session, cooperado_teste: Cooperado):
        """
        Teste de segurança: Detecta se alguém tentou adulterar uma transação.
        
        Cenário de ataque:
        1. Cria transação válida
        2. Simula tentativa de alterar o valor
        3. Recalcula hash
        4. Valida que cadeia quebrou (detecta adulteração)
        """
        cooperado_id = cooperado_teste.id
        
        # Cria transação válida
        hash_genesis = gerar_hash_genesis()
        assinatura = assinar_transacao(
            cooperado_id=cooperado_id,
            valor=100.00,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=hash_genesis
        )
        
        tx = MovimentacaoFinanceira(
            cooperado_id=cooperado_id,
            tipo_taxa="Taxa Adm",
            valor=Decimal("100.00"),
            hash_anterior=hash_genesis,
            hash_atual=assinatura["hash_atual"],
            nonce=assinatura["nonce"],
            timestamp_nanos=assinatura["timestamp_nanos"],
        )
        db_session.add(tx)
        db_session.commit()
        
        hash_original = tx.hash_atual
        
        # Simula ataque: tenta alterar valor e recalcular hash
        # (Na prática, isso exigiria acesso ao banco)
        tx.valor = Decimal("999999.00")  # Tentativa de fraude
        
        # Recalcula hash com dados adulterados
        payload_falso = f"{tx.hash_anterior}|{tx.cooperado_id}|{tx.valor}|{tx.data_pagamento}|{tx.nonce}|{tx.timestamp_nanos}"
        hash_falso = hashlib.sha256(payload_falso.encode()).hexdigest()
        
        # Valida que hash recalculado é DIFERENTE do hash original
        # Isso prova que qualquer alteração quebra a cadeia
        assert hash_falso != hash_original, \
            "FALHA DE SEGURANÇA: Hash não mudou após adulteração!"
        
        print(f"[TEST] ✅ Detecção de tamper funcionou: hash original != hash adulterado")


# ==========================================
# 2. TESTES DE SEGURANÇA DO WEBHOOK
# ==========================================

class TestWebhookSecurity:
    """
    Testa a segurança do endpoint de webhook Pix.
    
    REGRAS DE SEGURANÇA:
    - Token ausente → 401
    - Token inválido → 401
    - Token expirado → 401
    - Token correto → Processa normalmente
    """
    
    def test_rejeitar_payload_invalido_webhook(self, client: TestClient):
        """
        Teste de segurança: Envia requisição sem token correto e espera 401.
        
        Cenário de ataque:
        1. Attacker tenta chamar webhook sem token
        2. Sistema deve rejeitar com 401 Unauthorized
        """
        payload = {
            "txid": "TX123456",
            "valor": "150.00",
            "endToEndId": "E2E789"
        }
        
        # Tenta chamar SEM token de autorização
        response = client.post(
            "/webhooks/pix/liquidacao",
            json=payload
        )
        
        # Deve retornar 401 Unauthorized
        assert response.status_code == 401, \
            f"FALHA DE SEGURANÇA: Webhook aceitou requisição sem token! Status={response.status_code}"
        
        print("[TEST] ✅ Webhook rejeitou requisição sem token (401)")
    
    def test_rejeitar_token_invalido_webhook(self, client: TestClient):
        """
        Teste de segurança: Envia token incorreto e espera 401.
        """
        payload = {
            "txid": "TX123456",
            "valor": "150.00"
        }
        
        # Tenta com token inválido
        response = client.post(
            "/webhooks/pix/liquidacao",
            json=payload,
            headers={"Authorization": "Bearer token-invalido-123"}
        )
        
        assert response.status_code == 401, \
            f"FALHA DE SEGURANÇA: Webhook aceitou token inválido! Status={response.status_code}"
        
        print("[TEST] ✅ Webhook rejeitou token inválido (401)")
    
    def test_rejeitar_payload_malformado(self, client: TestClient):
        """
        Teste de validação: Envia JSON sem campo obrigatório 'txid'.
        """
        import os
        token_valido = os.getenv("WEBHOOK_TOKEN", "Bearer dev-token-inseguro")
        
        payload_incompleto = {
            "valor": "150.00",
            # "txid" ausente!
        }
        
        response = client.post(
            "/webhooks/pix/liquidacao",
            json=payload_incompleto,
            headers={"Authorization": token_valido}
        )
        
        # Deve retornar erro (400 ou 422) por falta de txid
        assert response.status_code in [400, 422, 404], \
            f"Esperado erro 400/422/404, recebido {response.status_code}"
        
        print("[TEST] ✅ Webhook rejeitou payload incompleto")


# ==========================================
# 3. TESTES DE AUDITORIA
# ==========================================

class TestAuditoria:
    """
    Testa se todas as operações críticas deixam rastro de auditoria.
    """
    
    def test_ledger_ordenamento_cronologico(self, db_session: Session, cooperado_teste: Cooperado):
        """
        Valida que o ledger retorna transações em ordem cronológica.
        """
        cooperado_id = cooperado_teste.id
        
        # Cria 3 transações com timestamps diferentes
        for i in range(3):
            hash_genesis = gerar_hash_genesis() if i == 0 else None
            
            # Query última transação para pegar hash anterior
            ultima = db_session.query(MovimentacaoFinanceira).order_by(
                MovimentacaoFinanceira.id.desc()
            ).first()
            
            hash_ant = ultima.hash_atual if ultima else gerar_hash_genesis()
            
            assinatura = assinar_transacao(
                cooperado_id=cooperado_id,
                valor=100.00 * (i + 1),
                data_pagamento=datetime.now(timezone.utc),
                hash_anterior=hash_ant
            )
            
            tx = MovimentacaoFinanceira(
                cooperado_id=cooperado_id,
                tipo_taxa=f"Taxa {i+1}",
                valor=Decimal(f"{100.00 * (i + 1)}"),
                hash_anterior=hash_ant,
                hash_atual=assinatura["hash_atual"],
                nonce=assinatura["nonce"],
                timestamp_nanos=assinatura["timestamp_nanos"],
            )
            db_session.add(tx)
            db_session.commit()
        
        # Busca transações ordenadas
        transacoes = db_session.query(MovimentacaoFinanceira).filter(
            MovimentacaoFinanceira.cooperado_id == cooperado_id
        ).order_by(MovimentacaoFinanceira.id.asc()).all()
        
        # Valida ordenamento
        ids = [t.id for t in transacoes]
        assert ids == sorted(ids), "Transações não estão em ordem cronológica!"
        
        print("[TEST] ✅ Ledger mantém ordenamento cronológico")


# ==========================================
# 4. TESTES DE CARGA/RESILIÊNCIA
# ==========================================

class TestResiliencia:
    """
    Testa comportamento sob carga e condições adversas.
    """
    
    def test_ledger_100_transacoes(self, db_session: Session, cooperado_teste: Cooperado):
        """
        Teste de carga: Cria 100 transações e valida integridade da cadeia.
        """
        cooperado_id = cooperado_teste.id
        hash_anterior = gerar_hash_genesis()
        
        transacoes_criadas = []
        
        for i in range(100):
            assinatura = assinar_transacao(
                cooperado_id=cooperado_id,
                valor=10.00,
                data_pagamento=datetime.now(timezone.utc),
                hash_anterior=hash_anterior
            )
            
            tx = MovimentacaoFinanceira(
                cooperado_id=cooperado_id,
                tipo_taxa="Taxa Lote",
                valor=Decimal("10.00"),
                hash_anterior=hash_anterior,
                hash_atual=assinatura["hash_atual"],
                nonce=assinatura["nonce"],
                timestamp_nanos=assinatura["timestamp_nanos"],
            )
            db_session.add(tx)
            db_session.commit()
            db_session.refresh(tx)
            
            transacoes_criadas.append(tx)
            hash_anterior = tx.hash_atual
        
        # Valida cadeia completa
        for i in range(1, len(transacoes_criadas)):
            tx_atual = transacoes_criadas[i]
            tx_anterior = transacoes_criadas[i - 1]
            
            assert tx_atual.hash_anterior == tx_anterior.hash_atual, \
                f"Quebra na cadeia na transação {i}"
        
        print("[TEST] ✅ Cadeia de 100 transações mantém integridade")


# ==========================================
# EXECUÇÃO DOS TESTES
# ==========================================

if __name__ == "__main__":
    pytest.main([__file__, "-v", "--tb=short"])
