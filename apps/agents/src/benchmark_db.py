"""
Leitura dos benchmarks por nicho
==========================================
Async functions to load niche benchmark rules from the PostgreSQL
golden_benchmarks table. Replaces the filesystem-based benchmarks.py
for the pipeline agents (Writer, Critic).

Falls back to niche 'tecnologia' if the requested niche is not found.
Caches results in-process to avoid repeated DB calls within one pipeline run.
"""

import logging
from typing import Any

from sqlalchemy import select
from db import async_session_factory
from models import GoldenBenchmark

logger = logging.getLogger("growads.benchmark_db")

# In-process cache (per-session lifetime)
_cache: dict[str, dict[str, Any]] = {}


async def get_niche_rules_from_db(niche: str) -> dict[str, Any]:
    """
    Load benchmark rules for a niche from PostgreSQL.

    Returns dict with keys like:
        target_word_count_min, target_word_count_max,
        target_h2_min, target_h2_max, structure_style,
        dominant_intent, top_domains, etc.

    Falls back to 'tecnologia' if niche not found.
    """
    # Check cache first
    if niche in _cache:
        return _cache[niche]

    try:
        async with async_session_factory() as session:
            found = (
                await session.execute(
                    select(GoldenBenchmark).where(GoldenBenchmark.niche_name == niche).limit(1)
                )
            ).scalar_one_or_none()
            row = None
            if found:
                row = {
                    column: getattr(found, column)
                    for column in (
                        "niche_name", "target_word_count_min", "target_word_count_max",
                        "target_h2_min", "target_h2_max", "avg_word_count", "median_word_count",
                        "avg_h2", "avg_h3", "structure_style", "top_domains", "raw_stats",
                    )
                }

            if row:
                rules = dict(row)
                # Map avg_h3 to target_h3_avg for backward compat
                rules["target_h3_avg"] = rules.get("avg_h3", 2)
                # Extract dominant_intent from raw_stats if available
                raw = rules.get("raw_stats", {}) or {}
                rules["dominant_intent"] = raw.get("dominant_intent", "informational")
                rules["trending_keywords"] = raw.get("trending_keywords", [])
                rules["content_patterns"] = raw.get("content_patterns", {})
                _cache[niche] = rules
                logger.info(f"✅ Benchmark loaded from DB: {niche}")
                return rules

            # Niche not found — try fallback
            if niche != "tecnologia":
                logger.info("Nicho '%s' sem benchmark no banco: tentando 'tecnologia'.", niche)
                return await get_niche_rules_from_db("tecnologia")

            # Even fallback not found — return safe defaults
            logger.info("Sem benchmarks no banco: usando os limites padrão (seed_benchmarks.py grava os de partida).")
            return _get_defaults()

    except Exception as e:
        logger.debug(f"DB benchmarks unavailable for '{niche}': {e}")
        return _get_defaults()


async def get_system_prompt_rules_from_db(niche: str) -> str:
    """
    Generate system prompt rules section from DB benchmarks.
    Used by the Writer to know the hard constraints.
    """
    rules = await get_niche_rules_from_db(niche)

    wc_min = rules.get("target_word_count_min", 1500)
    wc_max = rules.get("target_word_count_max", 3000)
    h2_min = rules.get("target_h2_min", 6)
    h2_max = rules.get("target_h2_max", 10)
    style = rules.get("structure_style", "hybrid")
    intent = rules.get("dominant_intent", "informational")

    top_domains = rules.get("top_domains", [])
    domains_text = ", ".join(top_domains[:5]) if top_domains else "N/A"

    return f"""## 📊 Hard Rules — Benchmark do Nicho: {niche}
(Limites de referência cadastrados para o nicho)

- **Word Count**: {wc_min} – {wc_max} palavras
- **Headings H2**: {h2_min} – {h2_max} seções
- **Estrutura**: {style}
- **Intent Dominante**: {intent}
- **Referências Top**: {domains_text}

> REGRA: O artigo DEVE respeitar esses limites. Fora da margem = REPROVADO pelo Critic.
"""


async def get_all_niches_from_db() -> list[str]:
    """Return list of all available niche names from DB."""
    try:
        async with async_session_factory() as session:
            result = await session.execute(
                select(GoldenBenchmark.niche_name).order_by(GoldenBenchmark.niche_name)
            )
            return list(result.scalars().all())
    except Exception as e:
        logger.error("DB error listing niches: %s", type(e).__name__)
        return []


def clear_cache():
    """Clear the in-process benchmark cache."""
    _cache.clear()


def _get_defaults() -> dict[str, Any]:
    """Safe defaults when DB is unavailable."""
    return {
        "niche_name": "geral",
        "target_word_count_min": 1500,
        "target_word_count_max": 3000,
        "target_h2_min": 6,
        "target_h2_max": 10,
        "target_h3_avg": 2,
        "structure_style": "hybrid",
        "dominant_intent": "informational",
        "top_domains": [],
        "trending_keywords": [],
        "content_patterns": {},
    }
