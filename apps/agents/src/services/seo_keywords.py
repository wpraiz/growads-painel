"""
SEO Keywords Service (NeuronWriter-calibrated)
=========================================================
Builds keyword density briefs from SERP analysis.
Validates article HTML against keyword frequency targets.
"""

import re
import logging
from collections import Counter
from dataclasses import dataclass, field

logger = logging.getLogger("growads.seo_keywords")


@dataclass
class KeywordBrief:
    """NeuronWriter-style keyword density targets."""
    focus_keyword: str = ""
    title_terms: list[str] = field(default_factory=list)
    h1_terms: list[str] = field(default_factory=list)
    h2_terms: list[str] = field(default_factory=list)
    basic_terms: dict[str, dict] = field(default_factory=dict)   # {term: {min, max}}
    extended_terms: dict[str, dict] = field(default_factory=dict) # {term: {min, max}}

    def to_prompt_section(self) -> str:
        """Format as writer prompt injection."""
        lines = [
            "## KEYWORD DENSITY RULES (NeuronWriter-calibrated)",
            "",
            "IMPORTANTE: Estas regras de densidade são OBRIGATÓRIAS. O Critic vai validar.",
            "",
        ]

        if self.title_terms:
            lines.append(f"### Título (H1) DEVE conter: {', '.join(self.title_terms[:5])}")

        if self.h2_terms:
            lines.append(f"### Headers H2 DEVEM usar (distribuir entre os H2s): {', '.join(self.h2_terms[:15])}")

        if self.basic_terms:
            lines.append("")
            lines.append("### Termos OBRIGATÓRIOS no corpo (com frequência alvo):")
            for term, freq in list(self.basic_terms.items())[:15]:
                mn, mx = freq.get("min", 1), freq.get("max", 3)
                lines.append(f'- "{term}": usar {mn}-{mx}x no texto')

        if self.extended_terms:
            lines.append("")
            lines.append("### Termos EXTENDED (incluir pelo menos 1x cada):")
            # Group in batches of 5 for readability
            ext_terms = list(self.extended_terms.keys())[:40]
            for i in range(0, len(ext_terms), 5):
                batch = ext_terms[i:i+5]
                lines.append(f'- {", ".join(batch)}')

        lines.append("")
        lines.append("> REGRA: Distribua os termos NATURALMENTE. Não force. O Critic valida density.")
        return "\n".join(lines)

    def to_dict(self) -> dict:
        return {
            "focus_keyword": self.focus_keyword,
            "title_terms": self.title_terms,
            "h1_terms": self.h1_terms,
            "h2_terms": self.h2_terms,
            "basic_terms": self.basic_terms,
            "extended_terms": self.extended_terms,
        }


def build_keyword_brief_from_ai(
    focus_keyword: str,
    niche: str,
    serp_sources: list[dict],
) -> KeywordBrief:
    """
    Build a NeuronWriter-style keyword brief by analyzing SERP titles and snippets.
    This is a heuristic approach — for production, use the NeuronWriter API data.
    """
    brief = KeywordBrief(focus_keyword=focus_keyword)

    # Collect all text from SERP
    all_titles = []
    all_snippets = []
    for src in serp_sources:
        title = src.get("title", "")
        snippet = src.get("snippet", "")
        if title:
            all_titles.append(title.lower())
        if snippet:
            all_snippets.append(snippet.lower())

    all_text = " ".join(all_titles + all_snippets)

    # Extract significant terms (2-4 word n-grams)
    words = re.findall(r'\b[a-záàâãéèêíïóôõöúçñ]{3,}\b', all_text)
    word_freq = Counter(words)

    # Title terms: most common words in titles
    title_words = " ".join(all_titles)
    title_freq = Counter(re.findall(r'\b[a-záàâãéèêíïóôõöúçñ]{3,}\b', title_words))
    brief.title_terms = [w for w, _ in title_freq.most_common(5) if len(w) > 3]

    # H1 terms = title terms + focus keyword parts
    brief.h1_terms = list(set(brief.title_terms + focus_keyword.lower().split()))

    # H2 terms: top 20 terms from all SERP text
    brief.h2_terms = [w for w, c in word_freq.most_common(25) if len(w) > 3 and c >= 2][:20]

    # Basic terms: high-frequency words that should appear multiple times
    for word, count in word_freq.most_common(15):
        if len(word) > 3 and count >= 2:
            # Scale frequency based on SERP prevalence
            max_freq = min(count, 9)
            min_freq = max(1, count // 3)
            brief.basic_terms[word] = {"min": min_freq, "max": max_freq}

    # Extended terms: less common but present in multiple sources
    bigrams = _extract_ngrams(all_text, 2)
    trigrams = _extract_ngrams(all_text, 3)

    for ngram, count in (bigrams + trigrams):
        if count >= 1 and ngram not in brief.basic_terms:
            brief.extended_terms[ngram] = {"min": 1, "max": 1}
            if len(brief.extended_terms) >= 50:
                break

    return brief


def build_keyword_brief_from_neuronwriter(data: dict) -> KeywordBrief:
    """
    Build KeywordBrief from actual NeuronWriter JSON data.
    Expected structure matches the user-provided format.
    """
    brief = KeywordBrief()
    brief.focus_keyword = data.get("focus_keyword", "")
    brief.title_terms = data.get("title_terms", [])
    brief.h1_terms = data.get("h1_terms", [])
    brief.h2_terms = data.get("h2_terms", [])

    # Parse basic_terms: [{"term": {"min": 1, "max": 3}}, ...]
    for item in data.get("basic_terms", []):
        if isinstance(item, dict):
            for term, freq in item.items():
                if isinstance(freq, dict):
                    brief.basic_terms[term] = freq

    # Parse extended_terms
    for item in data.get("extended_terms", []):
        if isinstance(item, dict):
            for term, freq in item.items():
                if isinstance(freq, dict):
                    brief.extended_terms[term] = freq

    return brief


def validate_keyword_density(html: str, brief: KeywordBrief) -> dict:
    """
    Validate article HTML against keyword brief targets.
    Returns compliance report with score and feedback.
    """
    # Strip HTML tags for text analysis
    text = re.sub(r'<[^>]+>', ' ', html).lower()
    text = re.sub(r'\s+', ' ', text).strip()

    # Extract headers
    h1_matches = re.findall(r'<h1[^>]*>(.*?)</h1>', html, re.I | re.S)
    h2_matches = re.findall(r'<h2[^>]*>(.*?)</h2>', html, re.I | re.S)
    h1_text = " ".join(re.sub(r'<[^>]+>', '', h) for h in h1_matches).lower()
    h2_text = " ".join(re.sub(r'<[^>]+>', '', h) for h in h2_matches).lower()

    feedback = []
    score = 10.0
    total_checks = 0
    passed_checks = 0

    # Check title terms in H1
    for term in brief.title_terms[:5]:
        total_checks += 1
        if term.lower() in h1_text:
            passed_checks += 1
        else:
            feedback.append(f"TITLE: Termo '{term}' ausente no H1")
            score -= 0.3

    # Check H2 terms
    h2_terms_found = 0
    for term in brief.h2_terms[:15]:
        total_checks += 1
        if term.lower() in h2_text:
            h2_terms_found += 1
            passed_checks += 1
    if brief.h2_terms and h2_terms_found < len(brief.h2_terms[:15]) * 0.4:
        feedback.append(f"H2: Apenas {h2_terms_found}/{len(brief.h2_terms[:15])} termos H2 encontrados")
        score -= 1.0

    # Check basic terms density
    for term, freq in list(brief.basic_terms.items())[:15]:
        total_checks += 1
        count = text.count(term.lower())
        mn, mx = freq.get("min", 1), freq.get("max", 5)
        if count < mn:
            feedback.append(f"DENSITY: '{term}' aparece {count}x (mínimo: {mn})")
            score -= 0.5
        elif count > mx:
            feedback.append(f"OVERSTUFF: '{term}' aparece {count}x (máximo: {mx})")
            score -= 0.3
        else:
            passed_checks += 1

    # Check extended terms (at least 60% should be present)
    ext_found = 0
    ext_total = min(len(brief.extended_terms), 40)
    for term in list(brief.extended_terms.keys())[:40]:
        if term.lower() in text:
            ext_found += 1
    if ext_total > 0:
        ext_ratio = ext_found / ext_total
        if ext_ratio < 0.4:
            feedback.append(f"EXTENDED: Apenas {ext_found}/{ext_total} termos extended ({ext_ratio:.0%})")
            score -= 1.5
        elif ext_ratio < 0.6:
            feedback.append(f"EXTENDED: {ext_found}/{ext_total} termos extended ({ext_ratio:.0%}) — bom mas pode melhorar")
            score -= 0.5

    score = max(0.0, min(10.0, score))

    return {
        "score": round(score, 1),
        "total_checks": total_checks,
        "passed_checks": passed_checks,
        "compliance_ratio": round(passed_checks / max(total_checks, 1), 2),
        "feedback": feedback,
        "basic_terms_coverage": f"{sum(1 for t in brief.basic_terms if t.lower() in text)}/{len(brief.basic_terms)}",
        "extended_terms_coverage": f"{ext_found}/{ext_total}",
    }


def _extract_ngrams(text: str, n: int) -> list[tuple[str, int]]:
    """Extract n-grams from text with frequency."""
    words = re.findall(r'\b[a-záàâãéèêíïóôõöúçñ]{3,}\b', text)
    ngrams = []
    for i in range(len(words) - n + 1):
        ngram = " ".join(words[i:i+n])
        ngrams.append(ngram)

    freq = Counter(ngrams)
    # Filter: only n-grams that appear 2+ times and are meaningful
    stop_words = {"para", "como", "mais", "com", "que", "uma", "dos", "das", "por", "seu", "sua", "nos", "nas"}
    results = [
        (ng, c) for ng, c in freq.most_common(100)
        if c >= 2 and not all(w in stop_words for w in ng.split())
    ]
    return results[:30]
