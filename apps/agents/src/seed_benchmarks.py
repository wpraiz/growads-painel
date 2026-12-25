"""
Grava em `golden_benchmarks` os limites de partida por nicho (tamanho e seções).
São valores iniciais, para ajustar conforme o uso; não são medição.

    cd apps/agents/src && ../.venv/bin/python seed_benchmarks.py
"""

import asyncio
import logging

from sqlalchemy import select

from db import get_session, init_db
from models import GoldenBenchmark

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("growads.seed")

# ─── Dados de benchmark por nicho  ───

NICHES = [
    {
        "niche_name": "tecnologia",
        "wc_min": 1800, "wc_max": 3500,
        "h2_min": 6, "h2_max": 12,
        "avg_wc": 2400.0, "med_wc": 2200.0,
        "avg_h2": 8.5, "avg_h3": 3.2,
        "style": "hybrid",
        "td": ["rockcontent.com", "resultadosdigitais.com.br", "neilpatel.com", "hubspot.com.br", "techtudo.com.br"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["inteligência artificial", "automação", "SaaS", "cloud computing", "transformação digital"],
            "content_patterns": {"listicle_pct": 0.35, "how_to_pct": 0.40, "guide_pct": 0.25},
        },
    },
    {
        "niche_name": "saas_b2b",
        "wc_min": 2000, "wc_max": 4000,
        "h2_min": 7, "h2_max": 14,
        "avg_wc": 2800.0, "med_wc": 2600.0,
        "avg_h2": 9.0, "avg_h3": 3.5,
        "style": "hybrid",
        "td": ["rockcontent.com", "resultadosdigitais.com.br", "hubspot.com.br", "salesforce.com", "g2.com"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["CRM", "automação de marketing", "plataforma SaaS", "gestão de leads", "onboarding"],
            "content_patterns": {"listicle_pct": 0.30, "how_to_pct": 0.35, "guide_pct": 0.35},
        },
    },
    {
        "niche_name": "ecommerce",
        "wc_min": 1500, "wc_max": 3000,
        "h2_min": 5, "h2_max": 10,
        "avg_wc": 2100.0, "med_wc": 1900.0,
        "avg_h2": 7.5, "avg_h3": 2.8,
        "style": "listicle",
        "td": ["ecommercebrasil.com.br", "nuvemshop.com.br", "shopify.com", "rockcontent.com", "sebrae.com.br"],
        "rs": {
            "dominant_intent": "transactional",
            "trending_keywords": ["loja virtual", "marketplace", "dropshipping", "conversão", "carrinho abandonado"],
            "content_patterns": {"listicle_pct": 0.45, "how_to_pct": 0.30, "guide_pct": 0.25},
        },
    },
    {
        "niche_name": "marketing_digital",
        "wc_min": 1800, "wc_max": 3500,
        "h2_min": 6, "h2_max": 12,
        "avg_wc": 2500.0, "med_wc": 2300.0,
        "avg_h2": 8.0, "avg_h3": 3.0,
        "style": "hybrid",
        "td": ["resultadosdigitais.com.br", "neilpatel.com", "rockcontent.com", "hubspot.com.br", "moz.com"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["SEO", "tráfego orgânico", "funil de vendas", "copywriting", "growth hacking"],
            "content_patterns": {"listicle_pct": 0.30, "how_to_pct": 0.40, "guide_pct": 0.30},
        },
    },
    {
        "niche_name": "saude",
        "wc_min": 1500, "wc_max": 3000,
        "h2_min": 5, "h2_max": 10,
        "avg_wc": 2200.0, "med_wc": 2000.0,
        "avg_h2": 7.0, "avg_h3": 2.5,
        "style": "guide",
        "td": ["minhavida.com.br", "drauziovarella.uol.com.br", "tuasaude.com", "healthline.com", "webmd.com"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["bem-estar", "saúde mental", "nutrição", "exercícios", "qualidade de vida"],
            "content_patterns": {"listicle_pct": 0.25, "how_to_pct": 0.35, "guide_pct": 0.40},
        },
    },
    {
        "niche_name": "financas",
        "wc_min": 1800, "wc_max": 3500,
        "h2_min": 6, "h2_max": 12,
        "avg_wc": 2600.0, "med_wc": 2400.0,
        "avg_h2": 8.5, "avg_h3": 3.0,
        "style": "hybrid",
        "td": ["infomoney.com.br", "valor.globo.com", "investopedia.com", "xpinvestimentos.com.br", "nubank.com.br"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["investimentos", "renda fixa", "criptomoedas", "planejamento financeiro", "educação financeira"],
            "content_patterns": {"listicle_pct": 0.30, "how_to_pct": 0.35, "guide_pct": 0.35},
        },
    },
    {
        "niche_name": "educacao",
        "wc_min": 1500, "wc_max": 3000,
        "h2_min": 5, "h2_max": 10,
        "avg_wc": 2000.0, "med_wc": 1800.0,
        "avg_h2": 7.0, "avg_h3": 2.5,
        "style": "guide",
        "td": ["educamaisbrasil.com.br", "guiadoestudante.abril.com.br", "educa.ibge.gov.br", "infoescola.com", "brasilescola.uol.com.br"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["EAD", "cursos online", "vestibular", "ENEM", "carreira profissional"],
            "content_patterns": {"listicle_pct": 0.30, "how_to_pct": 0.30, "guide_pct": 0.40},
        },
    },
    {
        "niche_name": "juridico",
        "wc_min": 2000, "wc_max": 4000,
        "h2_min": 6, "h2_max": 12,
        "avg_wc": 2800.0, "med_wc": 2600.0,
        "avg_h2": 8.0, "avg_h3": 3.5,
        "style": "guide",
        "td": ["jusbrasil.com.br", "conjur.com.br", "migalhas.uol.com.br", "stf.jus.br", "planalto.gov.br"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["direitos do consumidor", "LGPD", "trabalhista", "contrato", "processo judicial"],
            "content_patterns": {"listicle_pct": 0.20, "how_to_pct": 0.30, "guide_pct": 0.50},
        },
    },
    {
        "niche_name": "imobiliario",
        "wc_min": 1500, "wc_max": 3000,
        "h2_min": 5, "h2_max": 10,
        "avg_wc": 2100.0, "med_wc": 1900.0,
        "avg_h2": 7.0, "avg_h3": 2.5,
        "style": "hybrid",
        "td": ["zapimoveis.com.br", "quintoandar.com.br", "vivareal.com.br", "imovelweb.com.br", "secovi.com.br"],
        "rs": {
            "dominant_intent": "transactional",
            "trending_keywords": ["financiamento imobiliário", "comprar apartamento", "investimento imobiliário", "aluguel", "Minha Casa Minha Vida"],
            "content_patterns": {"listicle_pct": 0.35, "how_to_pct": 0.35, "guide_pct": 0.30},
        },
    },
    {
        "niche_name": "geral",
        "wc_min": 1500, "wc_max": 3000,
        "h2_min": 6, "h2_max": 10,
        "avg_wc": 2200.0, "med_wc": 2000.0,
        "avg_h2": 7.5, "avg_h3": 2.5,
        "style": "hybrid",
        "td": ["rockcontent.com", "resultadosdigitais.com.br", "neilpatel.com", "hubspot.com.br", "sebrae.com.br"],
        "rs": {
            "dominant_intent": "informational",
            "trending_keywords": ["como fazer", "guia completo", "passo a passo", "melhores práticas", "dicas"],
            "content_patterns": {"listicle_pct": 0.33, "how_to_pct": 0.34, "guide_pct": 0.33},
        },
    },
]


async def seed():
    """Insere ou atualiza os benchmarks no banco de dados (SQLite ou PostgreSQL)."""
    await init_db()
    async with get_session() as session:
        for n in NICHES:
            row = (
                await session.execute(
                    select(GoldenBenchmark).where(GoldenBenchmark.niche_name == n["niche_name"])
                )
            ).scalar_one_or_none()
            if row is None:
                row = GoldenBenchmark(niche_name=n["niche_name"])
                session.add(row)
            row.target_word_count_min, row.target_word_count_max = n["wc_min"], n["wc_max"]
            row.target_h2_min, row.target_h2_max = n["h2_min"], n["h2_max"]
            row.avg_word_count, row.median_word_count = n["avg_wc"], n["med_wc"]
            row.avg_h2, row.avg_h3 = n["avg_h2"], n["avg_h3"]
            row.structure_style, row.top_domains, row.raw_stats = n["style"], n["td"], n["rs"]
    logger.info("%s nichos gravados", len(NICHES))


if __name__ == "__main__":
    asyncio.run(seed())
