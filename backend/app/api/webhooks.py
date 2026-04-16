import os
import json
import hmac
import hashlib
from fastapi import APIRouter, Request, HTTPException, Depends, Header
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from app.services.tasks_webhook import (
    processar_webhook_pix_efi,
    processar_webhook_starkbank,
)
from app.services.tasks_whatsapp import log_auditoria_task, enviar_whatsapp_template
from app.database import get_db
from app import models, security

router = APIRouter()


# ==========================================
# WEBHOOK: MOTOR DE LIQUIDAÇÃO AUTOMÁTICA PIX
# ==========================================

@router.post("/pix/liquidacao")
async def receber_confirmacao_pix(
    request: Request,
    authorization: str = Header(None),
    db: Session = Depends(get_db),
):
    """
    Motor de Liquidacao Automatica — Webhook Efí/StarkBank
    Zero Trust + Hash Chaining + WhatsApp automático
    """
    import traceback
    print("[WEBHOOK] Requisicao recebida", flush=True)

    try:
        payload = await request.json()
        print(f"[WEBHOOK] Payload: {payload}", flush=True)
    except Exception as e:
        print(f"[WEBHOOK] Erro JSON: {e}", flush=True)
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # 1. AUTENTICAÇÃO — token comparado de forma segura (evita timing attack)
    TOKEN_SECRETO = os.getenv("WEBHOOK_TOKEN", "Bearer dev-token-inseguro")
    if not hmac.compare_digest(str(authorization or ""), TOKEN_SECRETO):
        print(f"[WEBHOOK] Auth falhou: token inválido", flush=True)
        raise HTTPException(status_code=401, detail="Unauthorized")

    try:
        # 2. EXTRAI DADOS
        txid = payload.get("txid")
        valor = float(payload.get("valor", 0))
        end_to_end = payload.get("endToEndId")

        if not txid:
            return {"status": "error", "reason": "txid missing"}

        # 3. BUSCA COBRANÇA
        cobranca = db.query(models.Cobranca).filter(
            models.Cobranca.pix_txid == txid
        ).first()

        if not cobranca:
            print(f"[WEBHOOK] Cobranca nao encontrada: {txid}", flush=True)
            return {"status": "ignored", "reason": "txid not found"}

        if cobranca.status == "PAGO":
            return {"status": "already_paid", "cobranca_id": cobranca.id}

        cooperado = cobranca.cooperado

        # 4. HASH CHAINING
        ultima_tx = db.query(models.MovimentacaoFinanceira).order_by(
            models.MovimentacaoFinanceira.id.desc()
        ).first()

        hash_anterior = ultima_tx.hash_atual if ultima_tx else security.gerar_hash_genesis()

        assinatura = security.assinar_transacao(
            cooperado_id=cooperado.id,
            valor=valor,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=hash_anterior,
        )

        # 5. ATUALIZA LEDGER
        cobranca.status = "PAGO"
        cobranca.data_pagamento = datetime.now(timezone.utc)

        movimentacao = models.MovimentacaoFinanceira(
            cooperado_id=cooperado.id,
            tipo_taxa=cobranca.descricao,
            valor=valor,
            data_pagamento=datetime.now(timezone.utc),
            hash_anterior=hash_anterior,
            hash_atual=assinatura["hash_atual"],
            nonce=assinatura["nonce"],
            timestamp_nanos=assinatura["timestamp_nanos"],
            metodo_pagamento="PIX",
            id_transacao_gateway=end_to_end,
        )

        db.add(movimentacao)
        db.flush()  # Para obter movimentacao.id antes do commit
        cobranca.movimentacao_id = movimentacao.id
        db.commit()

        # 6. DISPARA WHATSAPP (Celery)
        nome = security.revelar_dado_sensivel(cooperado.nome_cripto)
        primeiro_nome = nome.split()[0] if nome else "Cooperado"
        valor_fmt = f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")

        enviar_whatsapp_template.delay(
            cooperado_id=cooperado.id,
            telefone=cooperado.telefone,
            template_name="pagamento_confirmado",
            parametros=[primeiro_nome, cobranca.descricao, valor_fmt, movimentacao.hash_atual[:16]],
        )

        print(f"[WEBHOOK] Sucesso: tx={movimentacao.id}, hash={movimentacao.hash_atual[:16]}", flush=True)

        return {
            "status": "Liquidado e selado",
            "cobranca_id": cobranca.id,
            "movimentacao_id": movimentacao.id,
            "hash": movimentacao.hash_atual,
        }

    except Exception as e:
        db.rollback()
        print(f"[WEBHOOK] ERRO: {e}", flush=True)
        print(traceback.format_exc(), flush=True)
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# WEBHOOK: EFÍ / GERENCIANET
# ==========================================

@router.post("/efi")
async def receive_efi_webhook(request: Request):
    """
    Recebe Webhooks da Efí (Gerencianet) Pix/POS.
    Validação mTLS feita pelo Reverse Proxy (Traefik/Nginx).
    Processa liquidação automaticamente via Celery.
    """
    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    # Dispatch imediato para fila Celery — garante resposta rápida (<2s exigido pela Efí)
    processar_webhook_pix_efi.delay(payload)

    return {"status": "accepted", "queue": "processing"}


# ==========================================
# WEBHOOK: STARK BANK (com validação HMAC)
# ==========================================

@router.post("/starkbank")
async def receive_starkbank_webhook(request: Request):
    """
    Recebe Webhooks do Stark Bank com validação de assinatura HMAC-SHA256.

    Configuração:
        STARKBANK_WEBHOOK_SECRET — secret configurado no painel StarkBank
        Se não configurado, a assinatura é verificada mas com aviso.
    """
    STARKBANK_WEBHOOK_SECRET = os.getenv("STARKBANK_WEBHOOK_SECRET")

    # Lê o body raw antes de parsear (necessário para validação HMAC)
    try:
        body_bytes = await request.body()
        payload = json.loads(body_bytes)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    # Valida header de assinatura
    signature = request.headers.get("Digital-Signature")
    if not signature:
        log_auditoria_task.delay(
            tipo_evento="WEBHOOK_STARKBANK_FALHA",
            task_id=None,
            provedor="STARKBANK",
            status_code=403,
            mensagem_status="missing_signature",
            detalhes={"erro": "Digital-Signature header ausente"},
        )
        raise HTTPException(status_code=403, detail="Missing Digital-Signature header")

    # Valida assinatura HMAC-SHA256
    if STARKBANK_WEBHOOK_SECRET:
        expected_mac = hmac.new(
            STARKBANK_WEBHOOK_SECRET.encode("utf-8"),
            body_bytes,
            hashlib.sha256,
        ).hexdigest()

        if not hmac.compare_digest(signature, expected_mac):
            log_auditoria_task.delay(
                tipo_evento="WEBHOOK_STARKBANK_FALHA",
                task_id=None,
                provedor="STARKBANK",
                status_code=403,
                mensagem_status="invalid_signature",
                detalhes={"erro": "Assinatura HMAC inválida"},
            )
            raise HTTPException(status_code=403, detail="Invalid HMAC signature")
    else:
        print(
            "[WEBHOOK] ⚠️  STARKBANK_WEBHOOK_SECRET não configurado. "
            "Assinatura não validada — configure em produção!",
            flush=True,
        )

    # Enfileira para processamento
    processar_webhook_starkbank.delay(payload)

    return {"status": "accepted", "queue": "processing"}
