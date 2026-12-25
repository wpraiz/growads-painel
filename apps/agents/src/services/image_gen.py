"""Imagem de destaque de um artigo (16:9), pelo modelo configurado em `services/llm.py`."""

from services import llm


async def generate_featured_image(title: str, niche: str = "") -> bytes:
    niche_context = f" in the {niche} industry" if niche else ""
    prompt = (
        f'Create a professional blog featured image for an article titled: "{title}"{niche_context}. '
        "Style: modern editorial photograph, clean composition, soft depth of field. "
        "NO text, NO watermarks, NO logos, NO letters, NO words."
    )
    return await llm.generate_image(prompt)
