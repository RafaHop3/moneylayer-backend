"""
Serviço de integração com gateway Pix (Efí/BB/etc).
"""
import os
import requests
from datetime import datetime, timedelta

# Configurações Efí
EFI_CLIENT_ID = os.getenv("EFI_CLIENT_ID")
EFI_CLIENT_SECRET = os.getenv("EFI_CLIENT_SECRET")
EFI_BASE_URL = os.getenv("EFI_BASE_URL", "https://pix.api.efipay.com.br")  # Produção ou sandbox
EFI_CERT_PATH = os.getenv("EFI_CERT_PATH")  # Caminho do certificado .pem


def _obter_token_efi():
    """Obtém token de acesso OAuth2 da Efí."""
    url = f"{EFI_BASE_URL}/oauth/token"
    
    response = requests.post(
        url,
        auth=(EFI_CLIENT_ID, EFI_CLIENT_SECRET),
        headers={"Content-Type": "application/json"},
        json={"grant_type": "client_credentials"},
        cert=EFI_CERT_PATH if EFI_CERT_PATH else None,
        timeout=30
    )
    response.raise_for_status()
    return response.json()["access_token"]


def gerar_pix_cobranca(cobranca):
    """
    Gera cobrança Pix via Efí.
    
    Args:
        cobranca: Objeto Cobranca do banco
        
    Returns:
        dict com txid, pixCopiaECola, location, etc
    """
    # Verifica se está em modo mock/dev
    if not all([EFI_CLIENT_ID, EFI_CLIENT_SECRET]):
        print("[PIX MOCK] Gerando Pix simulado para desenvolvimento")
        return {
            "txid": f"MOCK{datetime.now().strftime('%Y%m%d%H%M%S')}{cobranca.id:06d}",
            "pixCopiaECola": f"00020126580014BR.GOV.BCB.PIX0118+cobranca@mock.com{float(cobranca.valor):013.2f}BR{ cobranca.descricao[:20] }MOCK",
            "location": "https://mock.pix/qr/123",
            "status": "ATIVA"
        }
    
    token = _obter_token_efi()
    
    # Calcula expiração (3 dias)
    expiracao_segundos = 3 * 24 * 3600
    
    payload = {
        "calendario": {"expiracao": expiracao_segundos},
        "valor": {"original": f"{float(cobranca.valor):.2f}"},
        "chave": os.getenv("EFI_PIX_KEY"),  # Chave Pix da OrbeSystems
        "solicitacaoPagador": cobranca.descricao,
        "infoAdicionais": [
            {"nome": "Cooperado", "valor": f"ID: {cobranca.cooperado_id}"},
            {"nome": "Cobranca", "valor": f"ID: {cobranca.id}"}
        ]
    }
    
    response = requests.post(
        f"{EFI_BASE_URL}/v2/cob",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        },
        json=payload,
        cert=EFI_CERT_PATH if EFI_CERT_PATH else None,
        timeout=30
    )
    response.raise_for_status()
    
    data = response.json()
    return {
        "txid": data.get("txid"),
        "pixCopiaECola": data.get("pixCopiaECola"),
        "location": data.get("location"),
        "status": data.get("status")
    }


def consultar_pix(txid):
    """Consulta status de um Pix pela Efí."""
    if not all([EFI_CLIENT_ID, EFI_CLIENT_SECRET]):
        return {"status": "MOCK", "txid": txid}
    
    token = _obter_token_efi()
    
    response = requests.get(
        f"{EFI_BASE_URL}/v2/cob/{txid}",
        headers={"Authorization": f"Bearer {token}"},
        cert=EFI_CERT_PATH if EFI_CERT_PATH else None,
        timeout=30
    )
    response.raise_for_status()
    return response.json()
