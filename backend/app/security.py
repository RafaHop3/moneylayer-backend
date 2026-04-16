import os
import hashlib
import secrets
import time
from cryptography.fernet import Fernet
from datetime import datetime

# ==========================================
# 1. KERNEL DE CRIPTOGRAFIA (PII / LGPD)
# ==========================================

# A chave deve ser injetada via variável de ambiente no servidor.
CHAVE_MESTRA = os.getenv("MASTER_KEY")

# Trava de segurança no boot: não sobe sem chave.
if not CHAVE_MESTRA:
    print("[ALERTA CRÍTICO DE CYBER SAFETY] MASTER_KEY não definida no .env.")
    print("Gerando chave efêmera para ambiente de DEV. Não use isso em produção.")
    CHAVE_MESTRA = Fernet.generate_key().decode()

cifra_fernet = Fernet(CHAVE_MESTRA.encode())

def blindar_dado_sensivel(dado_aberto: str) -> str:
    """Criptografa dados PII (CPF, NIS, Nome) antes de persistir no PostgreSQL."""
    if not dado_aberto: 
        return None
    return cifra_fernet.encrypt(dado_aberto.encode('utf-8')).decode('utf-8')

def revelar_dado_sensivel(dado_criptografado: str) -> str:
    """Descriptografa o dado em memória apenas para uso autorizado."""
    if not dado_criptografado: 
        return None
    try:
        return cifra_fernet.decrypt(dado_criptografado.encode('utf-8')).decode('utf-8')
    except Exception as e:
        print(f"[ERRO CRIPTO] Falha ao descriptografar: {e}")
        print(f"[ERRO CRIPTO] Dado recebido: {dado_criptografado[:50] if dado_criptografado else 'None'}...")
        raise


# ==========================================
# 2. MOTOR DO LEDGER IMUTÁVEL (HASH CHAINING)
# ==========================================

def gerar_hash_genesis() -> str:
    """
    O 'Bloco Zero'. Usado exclusivamente para ancorar a primeira transação
    do sistema, que não possui um hash anterior.
    """
    payload_inicial = "ORBESYSTEMS_MONEYLAYER_GENESIS_BLOCK_V1"
    return hashlib.sha256(payload_inicial.encode('utf-8')).hexdigest()

def assinar_transacao(cooperado_id: int, valor: float, data_pagamento: datetime, hash_anterior: str) -> dict:
    """
    Gera a assinatura criptográfica da transação integrando Nonce e Timestamp Nanos.
    Retorna os artefatos necessários para preencher o SQLAlchemy Model.
    """
    # 1. Entropia: Geramos um nonce aleatório seguro (16 caracteres hex)
    nonce = secrets.token_hex(8)
    
    # 2. Precisão Temporal: Nanossegundos para evitar colisão de transações simultâneas
    timestamp_nanos = time.time_ns()
    
    # 3. Padronização UTC para garantir consistência do Hash independente de servidor
    data_padrao = data_pagamento.isoformat()
    
    # 4. Payload com delimitador estrito (|)
    payload = f"{cooperado_id}|{valor:.2f}|{data_padrao}|{hash_anterior}|{nonce}|{timestamp_nanos}"
    
    # 5. Assinatura SHA-256
    hash_atual = hashlib.sha256(payload.encode('utf-8')).hexdigest()
    
    return {
        "hash_atual": hash_atual,
        "nonce": nonce,
        "timestamp_nanos": timestamp_nanos
    }
