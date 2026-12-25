"""
GrowAds Painel — Reference Data Router
===============================================
Exposes Golden Dataset benchmarks for Frontend and Agent consumption.

Endpoints:
    GET /api/v1/reference/benchmarks          → All niche benchmarks
    GET /api/v1/reference/benchmarks/{niche}  → Specific niche rules
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from auth import get_current_uid
from db import get_session_dep
from models import GoldenBenchmark, ReferenceArticle


router = APIRouter(prefix="/api/v1/reference", tags=["reference"])


@router.get("/benchmarks", summary="Get all niche benchmarks")
async def get_all_benchmarks(
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Return benchmarks for all niches from the Golden Dataset."""
    result = await session.execute(
        select(GoldenBenchmark).order_by(GoldenBenchmark.niche_name)
    )
    benchmarks = result.scalars().all()
    return {
        "total": len(benchmarks),
        "niches": [b.to_dict() for b in benchmarks],
    }


@router.get("/benchmarks/{niche}", summary="Get benchmark for a specific niche")
async def get_niche_benchmark(
    niche: str,
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Return benchmark rules for a specific niche."""
    result = await session.execute(
        select(GoldenBenchmark).where(GoldenBenchmark.niche_name == niche)
    )
    benchmark = result.scalar_one_or_none()

    if not benchmark:
        raise HTTPException(
            status_code=404,
            detail=f"Niche '{niche}' not found. Available niches: use GET /api/v1/reference/benchmarks",
        )

    # Include article count
    articles_result = await session.execute(
        select(ReferenceArticle).where(ReferenceArticle.niche_name == niche)
    )
    articles = articles_result.scalars().all()

    return {
        **benchmark.to_dict(),
        "reference_articles_count": len(articles),
        "reference_articles": [a.to_dict() for a in articles],
    }
