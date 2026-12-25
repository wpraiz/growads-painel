"""
Créditos e pagamento (MercadoPago). Desligados por padrão (`BILLING=off`):
o uso local não tem limite e as rotas de cobrança respondem "desligado".

    GET  /api/v1/credits/balance       saldo (informa quando está desligado)
    POST /api/v1/credits/deduct        debita créditos
    POST /api/v1/credits/checkout      cria o link de pagamento
    POST /api/v1/credits/webhook       aviso de pagamento, conferido por assinatura
    GET  /api/v1/credits/transactions  histórico
"""

import hashlib
import hmac
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select, desc
from sqlalchemy.exc import IntegrityError

from core.config import get_settings
from core.errors import NotConfigured, api_error
from db import get_session
from models import UserCredits, CreditTransaction
from auth import get_current_uid
from services.credit_service import get_or_create_user, check_and_deduct_credits, CREDIT_COSTS, PLANS
from services.analytics import posthog_client

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/credits", tags=["credits"])
webhook_router = APIRouter(prefix="/api/v1/credits", tags=["credits"])


def require_billing() -> None:
    if not get_settings().billing_on:
        raise api_error(503, "BILLING_OFF", "Cobrança desligada: o uso local não tem limite.")


# ─── Schemas ─────────────────────────────────────────────────────

class BalanceResponse(BaseModel):
    firebase_uid: str
    balance: int
    plan: str
    billing: str = "on"
    unlimited: bool = False

class DeductRequest(BaseModel):
    action: str  # one of CREDIT_COSTS keys
    description: Optional[str] = Field(default="", max_length=500)
    firebase_uid: Optional[str] = ""  # Deprecated: UID comes from auth header

    @field_validator("action")
    @classmethod
    def action_must_be_valid(cls, v: str) -> str:
        if v not in CREDIT_COSTS:
            valid = ", ".join(sorted(CREDIT_COSTS.keys()))
            raise ValueError(f"Invalid action '{v}'. Valid actions: {valid}")
        return v

class DeductResponse(BaseModel):
    success: bool
    balance_before: int
    balance_after: int
    cost: int

class CheckoutRequest(BaseModel):
    plan: str  # pro or agency
    email: Optional[str] = ""
    firebase_uid: Optional[str] = ""  # Deprecated: UID comes from auth header

class CheckoutResponse(BaseModel):
    checkout_url: str
    preference_id: str

class TransactionItem(BaseModel):
    id: str
    amount: int
    tx_type: str
    description: str
    balance_after: int
    created_at: Optional[str] = None

# ─── Endpoints ───────────────────────────────────────────────────

@router.get("/balance", response_model=BalanceResponse)
async def get_balance(uid: str = Depends(get_current_uid)):
    """Saldo de créditos. Com a cobrança desligada, `unlimited` vem verdadeiro."""
    if not get_settings().billing_on:
        return BalanceResponse(firebase_uid=uid, balance=0, plan="local", billing="off", unlimited=True)
    user = await get_or_create_user(uid)
    return BalanceResponse(
        firebase_uid=user.firebase_uid,
        balance=user.balance,
        plan=user.plan,
    )


@router.post("/deduct", response_model=DeductResponse)
async def deduct_credits(req: DeductRequest, uid: str = Depends(get_current_uid)):
    """Deduct credits for an action. Usa o UID autenticado, ignora firebase_uid do body."""
    require_billing()
    try:
        result = await check_and_deduct_credits(uid, req.action, req.description)
        return DeductResponse(**result)
    except ValueError as e:
        logger.warning(f"Credit deduction validation error for uid={uid}: {e}")
        raise HTTPException(400, "Ação de crédito inválida ou saldo insuficiente.")


@router.post("/checkout", response_model=CheckoutResponse)
async def create_checkout(req: CheckoutRequest, uid: str = Depends(get_current_uid)):
    """Cria o link de pagamento do plano no MercadoPago."""
    require_billing()
    if req.plan not in PLANS or req.plan == "starter":
        raise api_error(400, "PLAN_INVALID", "Plano inválido. Opções: pro, agency.")

    settings = get_settings()
    if not settings.mercadopago_access_token:
        raise NotConfigured("MERCADOPAGO_NOT_CONFIGURED", "Pagamento não configurado: falta MERCADOPAGO_ACCESS_TOKEN.")

    plan = PLANS[req.plan]
    front = settings.frontend_url.rstrip("/")
    preference_data = {
        "items": [{
            "title": f"GrowAds Painel: plano {req.plan}",
            "quantity": 1,
            "unit_price": plan["price_brl"] / 100,
            "currency_id": "BRL",
        }],
        "back_urls": {
            "success": f"{front}/settings?payment=success",
            "failure": f"{front}/settings?payment=failure",
            "pending": f"{front}/settings?payment=pending",
        },
        "auto_return": "approved",
        "notification_url": f"{settings.api_base_url.rstrip('/')}/api/v1/credits/webhook",
        "external_reference": f"{uid}:{req.plan}",
    }
    if req.email:
        preference_data["payer"] = {"email": req.email}

    try:
        import mercadopago

        sdk = mercadopago.SDK(settings.mercadopago_access_token)
        preference = sdk.preference().create(preference_data).get("response", {})
    except Exception as exc:
        logger.error("MercadoPago não criou o checkout: %s", type(exc).__name__)
        raise api_error(502, "CHECKOUT_FAILED", "Não foi possível criar o pagamento. Tente mais tarde.")

    posthog_client.capture(distinct_id=uid, event="checkout_started", properties={"plan": req.plan})
    return CheckoutResponse(
        checkout_url=preference.get("init_point", ""),
        preference_id=preference.get("id", ""),
    )


def _check_signature(request: Request, data_id: str, secret: str) -> None:
    parts = dict(
        p.strip().split("=", 1) for p in request.headers.get("x-signature", "").split(",") if "=" in p
    )
    ts, received = parts.get("ts", ""), parts.get("v1", "")
    manifest = f"id:{data_id};request-id:{request.headers.get('x-request-id', '')};ts:{ts};"
    expected = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    if not ts or not received or not hmac.compare_digest(expected.encode(), received.encode()):
        logger.warning("Aviso de pagamento com assinatura inválida")
        raise api_error(401, "INVALID_SIGNATURE", "Assinatura do aviso inválida.")


@webhook_router.post("/webhook")
async def mercadopago_webhook(request: Request):
    """Aviso de pagamento. Sem segredo de assinatura configurado, nada é processado."""
    require_billing()
    settings = get_settings()
    if not settings.mercadopago_webhook_secret or not settings.mercadopago_access_token:
        raise NotConfigured(
            "MERCADOPAGO_NOT_CONFIGURED",
            "Aviso de pagamento não configurado: faltam MERCADOPAGO_ACCESS_TOKEN e MERCADOPAGO_WEBHOOK_SECRET.",
        )
    try:
        body = await request.json()
        data_id = str(body.get("data", {}).get("id", ""))
        action = body.get("action")
    except (ValueError, AttributeError):
        raise api_error(400, "INVALID_BODY", "Corpo do aviso inválido.")
    _check_signature(request, data_id, settings.mercadopago_webhook_secret)

    # Um pagamento pendente é aprovado depois e chega como `payment.updated`.
    if action not in ("payment.created", "payment.updated") or not data_id:
        return {"status": "ignored"}

    try:
        import mercadopago

        sdk = mercadopago.SDK(settings.mercadopago_access_token)
        payment = sdk.payment().get(data_id).get("response", {})
        if payment.get("status") != "approved":
            return {"status": "not_approved"}
        reference = str(payment.get("external_reference", "")).split(":")
        if len(reference) != 2:
            return {"status": "bad_reference"}
        uid, plan = reference
        credits_to_add = PLANS.get(plan, {}).get("monthly_credits", 0)
        if not credits_to_add:
            return {"status": "unknown_plan"}

        async with get_session() as session:
            # O mesmo pagamento avisado de novo não credita duas vezes.
            seen = await session.execute(
                select(CreditTransaction).where(CreditTransaction.mp_payment_id == data_id).limit(1)
            )
            if seen.scalar_one_or_none():
                return {"status": "already_processed"}
            result = await session.execute(select(UserCredits).where(UserCredits.firebase_uid == uid))
            user = result.scalar_one_or_none()
            if not user:
                user = UserCredits(firebase_uid=uid, balance=0, plan=plan)
                session.add(user)
                await session.flush()
            user.balance += credits_to_add
            user.plan = plan
            session.add(CreditTransaction(
                firebase_uid=uid,
                amount=credits_to_add,
                tx_type="purchase",
                description=f"Plano {plan}: {credits_to_add} créditos",
                mp_payment_id=data_id,
                balance_after=user.balance,
            ))
    except IntegrityError:
        # Dois avisos ao mesmo tempo: o índice único deixa só um creditar.
        return {"status": "already_processed"}
    except Exception as exc:
        # 500 faz o MercadoPago tentar de novo; o detalhe fica só no log.
        logger.error("Aviso de pagamento não processado: %s", type(exc).__name__)
        raise api_error(500, "WEBHOOK_ERROR", "Erro ao processar o aviso.")

    posthog_client.capture(distinct_id=uid, event="payment_received", properties={"plan": plan})
    return {"status": "processed", "credits_added": credits_to_add}


@router.get("/transactions")
async def get_transactions(uid: str = Depends(get_current_uid), limit: int = Query(default=20, ge=1, le=100)):
    """Get credit transaction history for the authenticated user."""
    require_billing()
    async with get_session() as session:
        result = await session.execute(
            select(CreditTransaction)
            .where(CreditTransaction.firebase_uid == uid)
            .order_by(desc(CreditTransaction.created_at))
            .limit(limit)
        )
        txs = result.scalars().all()
        return [tx.to_dict() for tx in txs]
