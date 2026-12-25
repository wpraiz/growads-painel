"""
Critic Agent Test

Tests the Critic Agent against sample articles to validate
scoring logic and benchmark integration.

Usage:
    python -m pytest tests/test_critic.py -v
    python tests/test_critic.py
"""

import sys
import asyncio
import json
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from nodes.critic import (
    critic_node,
    _count_words,
    _extract_headings,
    _extract_sections,
    _score_commercial_elements,
)


def _run_critic(state: dict) -> dict:
    """Helper para rodar critic_node (async) de forma síncrona nos testes."""
    return asyncio.run(critic_node(state))


# ─── Test Articles ────────────────────────────────────────────

GOOD_ARTICLE = """# Melhores Cartões de Crédito sem Anuidade em 2026

Se você está buscando um cartão de crédito sem anuidade, está no lugar certo. Neste guia completo, vamos apresentar as melhores opções disponíveis no mercado brasileiro para 2026, considerando benefícios, cashback e programas de pontos.

## O Que é um Cartão Sem Anuidade?

Um cartão de crédito sem anuidade é aquele que não cobra uma taxa mensal ou anual pelo seu uso. Isso representa uma economia significativa ao longo do tempo, já que muitos cartões tradicionais cobram valores que podem ultrapassar R$ 500 por ano.

É importante entender que a ausência de anuidade não significa que o cartão não oferece benefícios. Muitos cartões sem anuidade hoje oferecem cashback, programas de pontos e seguros inclusos.

## Como Escolher o Melhor Cartão

Para escolher o cartão ideal, você precisa considerar vários fatores importantes:

- **Limite de crédito**: avalie se o limite oferecido atende suas necessidades
- **Benefícios inclusos**: cashback, milhas, seguros, acesso a salas VIP
- **Bandeira**: Visa, Mastercard ou Elo — cada uma com seus diferenciais
- **Aplicativo**: a qualidade do app para gerenciamento

Saiba que o melhor cartão depende do seu perfil de gastos. Quem viaja muito deve priorizar programas de milhas, enquanto quem faz compras no dia a dia deve focar em cashback.

## Top 5 Cartões Sem Anuidade 2026

### 1. Nubank Ultravioleta
O Nubank continua sendo referência com cashback de 1% em todas as compras e programa de pontos flexível. O Ultravioleta oferece benefícios premium sem cobrança de anuidade para clientes com determinado perfil.

### 2. C6 Bank Carbon
Cartão com programa de pontos Átomos, acesso a salas VIP e tag de pedágio gratuita. Ideal para quem busca uma experiência premium sem custos fixos.

### 3. Inter Mastercard Black
O cartão do Banco Inter oferece cashback diferenciado e acesso ao programa Mastercard Surpreenda. Sem anuidade e com limite alto para clientes fidelizados.

### 4. BTG+ Investimentos
Voltado para investidores, oferece cashback que pode ser investido diretamente na plataforma. Uma opção inteligente para quem quer fazer o dinheiro render.

### 5. PagBank Visa Infinite
Surpreendendo o mercado, o PagBank lançou um cartão Visa Infinite sem anuidade com sala VIP e seguros premium inclusos.

## Dicas Para Aproveitar Melhor

Descubra como maximizar os benefícios do seu cartão sem anuidade:

1. **Concentre gastos**: use um único cartão para acumular mais pontos
2. **Pague sempre em dia**: evite juros que anulam a economia da anuidade zero
3. **Active ofertas**: muitos apps oferecem cashback extra em lojas parceiras
4. **Compare periodicamente**: o mercado muda e novos cartões surgem frequentemente

## Conclusão

Escolher um cartão de crédito sem anuidade em 2026 é uma decisão financeiramente inteligente. Com as opções que apresentamos, você pode ter acesso a benefícios premium sem comprometer seu orçamento. Confira as condições atualizadas no site de cada instituição e faça a escolha que melhor se adapta ao seu perfil.
"""

BAD_ARTICLE = """# Cartões

Cartões são bons. Todo mundo deveria ter um.

## Fim

Obrigado por ler.
"""

MEDIUM_ARTICLE = """# Como Investir com Pouco Dinheiro

Investir com pouco dinheiro é possível. Muitas pessoas acham que precisam de muito dinheiro, mas não é verdade. Existem várias opções acessíveis no mercado.

## Por Que Investir?

Investir é importante para fazer seu dinheiro crescer. Com a inflação, guardar dinheiro na poupança pode não ser suficiente. Por isso, entenda que começar cedo é fundamental.

## Opções de Investimento

Existem várias opções para quem quer começar com pouco:

- Tesouro Direto
- CDBs
- Fundos de investimento
- Ações fracionárias

## Conclusão

Comece hoje mesmo a investir, mesmo que com pouco dinheiro. O mais importante é dar o primeiro passo.
"""


def test_word_count():
    """Test word counting."""
    assert _count_words("Hello world") == 2
    assert _count_words("# Heading\n\nSome text here") > 3
    print("✅ test_word_count passed")


def test_extract_headings():
    """Test heading extraction."""
    headings = _extract_headings(GOOD_ARTICLE)
    assert headings["h1"] == 1
    assert headings["h2"] >= 5
    assert headings["h3"] >= 3
    print(f"✅ test_extract_headings passed (H1:{headings['h1']}, H2:{headings['h2']}, H3:{headings['h3']})")


def test_extract_sections():
    """Test section extraction."""
    sections = _extract_sections(GOOD_ARTICLE)
    assert len(sections) >= 5
    assert all(s["word_count"] > 0 for s in sections)
    print(f"✅ test_extract_sections passed ({len(sections)} sections)")


def test_critic_good_article():
    """Test critic on a good article."""
    state = {
        "draft": GOOD_ARTICLE,
        "goal": "melhores cartões de crédito sem anuidade 2026",
        "pm_context": {
            "niche": "financas",
            "keyword": "melhores cartões de crédito sem anuidade 2026",
        },
        "messages": [],
    }

    result = _run_critic(state)
    review = result["seo_review"]

    print(f"\n📊 GOOD ARTICLE Score: {review.score}/10")
    print(f"   Structure: {review.fidelity}/10")
    print(f"   SEO: {review.seo_adherence}/10")
    print(f"   Readability: {review.readability}/10")
    print(f"   Tone: {review.tone_match}/10")
    print(f"   Originality: {review.originality}/10")
    print(f"   Approved: {'✅' if review.approved else '❌'}")
    print(f"   Feedback: {review.feedback[:200]}")

    # Good article should score well
    assert review.score >= 6.0, f"Good article scored too low: {review.score}"
    print("✅ test_critic_good_article passed")


# ─── O que conta como texto do artigo ─────────────────────────

def _state(draft: str, **extra) -> dict:
    keyword = "melhores cartões de crédito sem anuidade 2026"
    return {"draft": draft, "goal": keyword, "pm_context": {"niche": "financas", "keyword": keyword}, "messages": [], **extra}


def test_structured_data_is_not_scored_as_text():
    """JSON-LD e CSS dentro do artigo não são texto: a avaliação é a mesma com e sem eles."""
    blocks = (
        '\n<script type="application/ld+json">\n'
        + json.dumps({"@type": "Article", "articleBody": GOOD_ARTICLE * 2}, ensure_ascii=False)
        + "\n</script>\n<style>.destaque { color: red; font-weight: bold }</style>\n"
    )
    plain = _run_critic(_state(GOOD_ARTICLE))["seo_review"]
    with_blocks = _run_critic(_state(GOOD_ARTICLE + blocks))["seo_review"]
    assert with_blocks.model_dump() == plain.model_dump()


def test_title_from_the_outline_counts_as_h1():
    """O escritor entrega o corpo sem <h1> (o título do post é o H1): vale o título do roteiro."""
    title, body = GOOD_ARTICLE.split("\n", 1)
    with_h1 = _run_critic(_state(GOOD_ARTICLE))["seo_review"]
    untitled = _run_critic(_state(body))["seo_review"]
    in_outline = _run_critic(_state(body, article_outline={"title_suggestion": title.removeprefix("# ")}))["seo_review"]

    assert untitled.fidelity < with_h1.fidelity and untitled.seo_adherence < with_h1.seo_adherence
    assert (in_outline.fidelity, in_outline.seo_adherence) == (with_h1.fidelity, with_h1.seo_adherence)
    assert "H1" not in in_outline.feedback


def test_title_with_apostrophe_still_carries_the_keyword():
    """O título entra no H1 como a pessoa escreveu: "caixa d'água" segue reconhecida, como num <h1> do corpo."""
    keyword, title = "caixa d'água", "Como limpar caixa d'água em casa"
    body = GOOD_ARTICLE.split("\n", 1)[1]
    about = {"goal": keyword, "pm_context": {"niche": "casa", "keyword": keyword}}
    written = _run_critic({**_state(f"<h1>{title}</h1>\n\n{body}"), **about})["seo_review"]
    in_outline = _run_critic({**_state(body, article_outline={"title_suggestion": title}), **about})["seo_review"]
    assert in_outline.seo_adherence == written.seo_adherence


def test_critic_bad_article():
    """Test critic on a bad article."""
    state = {
        "draft": BAD_ARTICLE,
        "goal": "melhores cartões de crédito sem anuidade 2026",
        "pm_context": {
            "niche": "financas",
            "keyword": "melhores cartões de crédito sem anuidade 2026",
        },
        "messages": [],
    }

    result = _run_critic(state)
    review = result["seo_review"]

    print(f"\n📊 BAD ARTICLE Score: {review.score}/10")
    print(f"   Approved: {'✅' if review.approved else '❌'}")
    print(f"   Feedback: {review.feedback[:200]}")

    # Bad article should NOT be approved
    assert not review.approved, f"Bad article was wrongly approved (score: {review.score})"
    assert review.score < 7.0
    print("✅ test_critic_bad_article passed")


def test_critic_medium_article():
    """Test critic on a medium article."""
    state = {
        "draft": MEDIUM_ARTICLE,
        "goal": "como investir com pouco dinheiro",
        "pm_context": {
            "niche": "financas",
            "keyword": "como investir com pouco dinheiro",
        },
        "messages": [],
    }

    result = _run_critic(state)
    review = result["seo_review"]

    print(f"\n📊 MEDIUM ARTICLE Score: {review.score}/10")
    print(f"   Approved: {'✅' if review.approved else '❌'}")
    print(f"   Feedback: {review.feedback[:300]}")

    # Medium article is borderline — either way is fine, but should have clear feedback
    assert len(review.feedback) > 20, "Should have meaningful feedback"
    print("✅ test_critic_medium_article passed")


TRANSACTIONAL_ARTICLE = """# RD Station vs HubSpot: Qual a Melhor Ferramenta em 2026?

Escolher entre RD Station e HubSpot é uma decisão crucial para empresas que querem automatizar seu marketing digital. Neste comparativo completo, analisamos preço, funcionalidades e suporte para ajudar você a decidir.

## Visão Geral das Plataformas

RD Station é a líder no mercado brasileiro, com mais de 30 mil clientes. HubSpot é referência global com presença consolidada no Brasil desde 2018.

Ambas são ferramentas de automação de marketing comprovadas, mas atendem perfis diferentes de empresas.

## Comparativo de Preços

| Recurso | RD Station | HubSpot |
|---|---|---|
| Plano inicial | R$ 50/mês | R$ 200/mês |
| Plano Pro | R$ 479/mês | R$ 890/mês |
| Plano Enterprise | R$ 1.489/mês | R$ 3.600/mês |
| Teste grátis | 10 dias | 14 dias |

## Prós e Contras

### RD Station
**Vantagens:** Interface em português, suporte local, preço acessível, integração com ferramentas BR.
**Desvantagens:** Menos funcionalidades avançadas, relatórios limitados no plano básico.

### HubSpot
**Vantagens:** Ecossistema completo (CRM + Marketing + Vendas), relatórios avançados, marketplace de integrações.
**Desvantagens:** Preço elevado, suporte em inglês, complexidade para PMEs.

## Qual Escolher?

Para PMEs brasileiras com orçamento limitado, o RD Station é a escolha mais inteligente. Para empresas maiores que precisam de um ecossistema completo, o HubSpot justifica o investimento.

**Confira agora** os planos atualizados e teste grátis em cada plataforma antes de decidir.

## Conclusão

Ambas as ferramentas são excelentes, mas para diferentes perfis. Avalie seu orçamento, tamanho de equipe e necessidades específicas. Experimente o teste grátis de ambas antes de contratar.
"""


def test_critic_transactional():
    """Test critic on a transactional article with intent='transactional'."""
    state = {
        "draft": TRANSACTIONAL_ARTICLE,
        "goal": "RD Station vs HubSpot preço e funcionalidades",
        "pm_context": {
            "niche": "financas",
            "keyword": "RD Station vs HubSpot preço e funcionalidades",
            "intent": "transactional",
        },
        "messages": [],
    }

    result = _run_critic(state)
    review = result["seo_review"]
    details = result["messages"][0]["details"]

    print(f"\n📊 TRANSACTIONAL ARTICLE Score: {review.score}/10")
    print(f"   Intent: {details.get('intent', 'N/A')}")
    print(f"   Intent Bonus: {details.get('intent_bonus', 0)}")
    print(f"   Approved: {'✅' if review.approved else '❌'}")
    print(f"   Feedback: {review.feedback[:300]}")

    # Transactional article with all elements should get positive bonus
    assert details.get("intent_bonus", 0) > 0, f"Should have positive intent bonus, got {details.get('intent_bonus')}"
    assert details.get("intent") == "transactional"
    print("✅ test_critic_transactional passed")


def test_commercial_elements_scoring():
    """Test commercial elements scoring directly."""
    # Transactional with all elements
    full_trans = """
    | Plano | R$ 99/mês | R$ 199/mês |
    Confira agora o melhor plano.
    Vantagens e desvantagens. Prós e contras.
    Líder do mercado, especialista comprovado.
    """
    bonus, feedback = _score_commercial_elements(full_trans, "transactional")
    assert bonus > 0, f"Full transactional should have positive bonus, got {bonus}"
    print(f"   Full transactional bonus: {bonus:+.1f} ({len(feedback)} feedbacks)")

    # Transactional without elements
    empty_trans = "Este é um artigo genérico sem nenhum elemento comercial."
    bonus2, feedback2 = _score_commercial_elements(empty_trans, "transactional")
    assert bonus2 < 0, f"Empty transactional should have negative bonus, got {bonus2}"
    print(f"   Empty transactional bonus: {bonus2:+.1f} ({len(feedback2)} feedbacks)")

    # Informational with depth markers
    info_deep = "O que é automação de marketing? Como funciona na prática? Veja este exemplo passo a passo."
    bonus3, _ = _score_commercial_elements(info_deep, "informational")
    assert bonus3 >= 0, f"Deep informational should have non-negative bonus, got {bonus3}"
    print(f"   Deep informational bonus: {bonus3:+.1f}")

    # Informational with aggressive selling
    info_sell = "Compre agora! Contrate hoje! Assine já! Oferta imperdível desconto exclusivo!"
    bonus4, _feedback4 = _score_commercial_elements(info_sell, "informational")
    assert bonus4 < 0, f"Selling in informational should penalize, got {bonus4}"
    print(f"   Aggressive sell in info bonus: {bonus4:+.1f}")

    print("✅ test_commercial_elements_scoring passed")


def main():
    print("=" * 60)
    print("🧪 Critic Agent: testes")
    print("=" * 60)

    test_word_count()
    test_extract_headings()
    test_extract_sections()
    test_critic_good_article()
    test_critic_bad_article()
    test_critic_medium_article()
    test_critic_transactional()
    test_commercial_elements_scoring()

    print("\n" + "=" * 60)
    print("✅ ALL TESTS PASSED!")
    print("=" * 60)


if __name__ == "__main__":
    main()
