from typing import Optional
from sqlalchemy import select
from fastapi import HTTPException

from core.config import get_settings
from db import get_session
from models import UserCredits, CreditTransaction

CREDIT_COSTS = {
    "article_generate": 10,
    "article_seo_optimize": 5,
    "fact_check": 3,  # Novo custo para verificação de fatos
    "image_generate": 3,
    "keyword_research": 2,
    "seo_audit": 2,
    "chat_message": 1,
}

PLANS = {
    "starter": {"monthly_credits": 100, "price_brl": 0},
    "pro": {"monthly_credits": 500, "price_brl": 19700},
    "agency": {"monthly_credits": 2000, "price_brl": 49700},
    "enterprise": {"monthly_credits": 10000, "price_brl": 149700},
}

def billing_on() -> bool:
    return get_settings().billing_on


async def get_or_create_user(firebase_uid: str) -> UserCredits:
    """Get user credits or create with starter plan."""
    async with get_session() as session:
        result = await session.execute(
            select(UserCredits).where(UserCredits.firebase_uid == firebase_uid)
        )
        user = result.scalar_one_or_none()
        if not user:
            user = UserCredits(firebase_uid=firebase_uid, balance=100, plan="starter")
            session.add(user)
            # Also log the initial bonus
            tx = CreditTransaction(
                firebase_uid=firebase_uid,
                amount=100,
                tx_type="bonus",
                description="Creditos iniciais — plano Starter",
                balance_after=100,
            )
            session.add(tx)
        return user

async def check_and_deduct_credits(firebase_uid: str, action: str, description: Optional[str] = "") -> dict:
    """
    Checks if user has enough credits and deducts them.
    Raises HTTPException(402) if not enough credits.
    """
    cost = CREDIT_COSTS.get(action)
    if cost is None:
        raise ValueError(f"Unknown action: {action}")
    if not billing_on():
        # Uso local sem limite.
        return {"success": True, "balance_before": 0, "balance_after": 0, "cost": 0}

    async with get_session() as session:
        result = await session.execute(
            select(UserCredits).where(UserCredits.firebase_uid == firebase_uid)
        )
        user = result.scalar_one_or_none()
        if not user:
            user = UserCredits(firebase_uid=firebase_uid, balance=100, plan="starter")
            session.add(user)
            await session.flush()

        if user.balance < cost:
            raise HTTPException(402, f"Créditos insuficientes. Necessário: {cost}, saldo: {user.balance}")

        balance_before = user.balance
        user.balance -= cost
        balance_after = user.balance

        tx = CreditTransaction(
            firebase_uid=firebase_uid,
            amount=-cost,
            tx_type="deduction",
            description=description or f"Deducao: {action}",
            balance_after=balance_after,
        )
        session.add(tx)

        return {
            "success": True,
            "balance_before": balance_before,
            "balance_after": balance_after,
            "cost": cost,
        }

async def refund_credits(firebase_uid: str, action: str, reason: str = "") -> dict:
    """
    Refund credits for a failed AI operation.
    Called when credits were deducted but the AI call failed,
    so the user doesn't lose money without receiving value.
    """
    cost = CREDIT_COSTS.get(action)
    if cost is None:
        raise ValueError(f"Unknown action: {action}")
    if not billing_on():
        return {"success": True, "refunded": 0, "balance_after": 0}

    async with get_session() as session:
        result = await session.execute(
            select(UserCredits).where(UserCredits.firebase_uid == firebase_uid)
        )
        user = result.scalar_one_or_none()
        if not user:
            return {"success": False, "error": "User not found"}

        user.balance += cost
        balance_after = user.balance

        tx = CreditTransaction(
            firebase_uid=firebase_uid,
            amount=cost,
            tx_type="refund",
            description=reason or f"Reembolso: {action} (operação não concluída)",
            balance_after=balance_after,
        )
        session.add(tx)

    return {
        "success": True,
        "refunded": cost,
        "balance_after": balance_after,
    }
