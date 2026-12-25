"""
GrowAds Painel — Sitemap / Internal Links Service
=========================================================
Fetches published articles and categories from the WordPress site
to provide real internal links for the writer agent.

Uses the WP REST API (public endpoints — no auth required):
- /wp-json/wp/v2/posts?per_page=50&_fields=id,title,link,categories
- /wp-json/wp/v2/categories?per_page=100

Also tries XML sitemap at /post-sitemap.xml for comprehensive URLs.
"""

import re
import logging
from dataclasses import dataclass, field

import httpx

from services.url_validation import safe_client

logger = logging.getLogger(__name__)


@dataclass
class SiteLink:
    """A published article on the WP site."""
    url: str
    title: str
    categories: list[str] = field(default_factory=list)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __getitem__(self, key):
        if hasattr(self, key):
            return getattr(self, key)
        raise KeyError(key)

    def __contains__(self, key):
        return hasattr(self, key)


class SitemapService:
    """Fetches internal links from a WordPress site."""

    def __init__(self, wp_url: str):
        self.wp_url = (wp_url or "").rstrip("/")
        self._cache: dict[str, list[dict]] = {}
        self._categories_cache: dict[str, list[dict]] = {}

    async def get_published_articles(self, limit: int = 50) -> list[dict]:
        """Fetch published articles from WP REST API."""
        if not self.wp_url:
            return []

        cache_key = f"{self.wp_url}:articles:{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        articles = []
        try:
            async with safe_client(timeout=10.0) as client:
                # Need to fetch categories first to map IDs to names
                cat_map = await self._get_category_map(client)

                resp = await client.get(
                    f"{self.wp_url}/wp-json/wp/v2/posts",
                    params={"status": "publish", "per_page": min(limit, 100), "_fields": "id,title,link,categories"}
                )
                if resp.status_code == 200:
                    data = resp.json()
                    for post in data:
                        title = post.get("title", {}).get("rendered", "")
                        link = post.get("link", "")
                        cat_ids = post.get("categories", [])
                        cat_names = [cat_map.get(cid, "") for cid in cat_ids if cid in cat_map]

                        articles.append({
                            "url": link,
                            "title": self._strip_html(title),
                            "categories": cat_names
                        })
        except Exception as e:
            logger.warning(f"Failed to fetch WP articles from {self.wp_url}: {e}")

        self._cache[cache_key] = articles
        return articles

    async def get_categories(self) -> list[dict]:
        """Fetch site categories."""
        if not self.wp_url:
            return []

        cache_key = f"{self.wp_url}:categories"
        if cache_key in self._categories_cache:
            return self._categories_cache[cache_key]

        categories: list[dict] = []
        try:
            async with safe_client(timeout=15.0) as client:
                resp = await client.get(
                    f"{self.wp_url}/wp-json/wp/v2/categories",
                    params={"per_page": 100, "orderby": "count", "order": "desc"},
                )
                if resp.status_code == 200:
                    categories = [
                        {"id": c["id"], "name": c["name"], "slug": c["slug"], "count": c["count"]}
                        for c in resp.json()
                        if c.get("count", 0) > 0  # Only categories with posts
                    ]
        except Exception as e:
            logger.warning(f"Failed to fetch categories from {self.wp_url}: {e}")

        self._categories_cache[cache_key] = categories
        return categories

    async def _get_category_map(self, client: httpx.AsyncClient) -> dict[int, str]:
        """Get id->name mapping for categories."""
        try:
            resp = await client.get(
                f"{self.wp_url}/wp-json/wp/v2/categories",
                params={"per_page": 100},
            )
            if resp.status_code == 200:
                return {c["id"]: c["name"] for c in resp.json()}
        except Exception as e:
            logger.debug("Failed to fetch WP categories: %s", e)
        return {}

    async def get_links_for_niche(self, niche: str, limit: int = 10) -> list[dict]:
        """Get internal links filtered by niche/category relevance."""
        all_articles = await self.get_published_articles(50)

        # Try to match by category
        niche_lower = niche.lower()
        matched = [
            a for a in all_articles
            if any(niche_lower in cat.lower() for cat in a.get("categories", []))
        ]

        # If no category match, return recent articles
        if not matched:
            matched = all_articles

        return matched[:limit]

    @staticmethod
    def _strip_html(text: str) -> str:
        """Remove HTML tags from text."""
        return re.sub(r"<[^>]+>", "", text).strip()

    def format_for_prompt(self, links: list[dict]) -> str:
        """Format links as a list for the writer prompt."""
        if not links:
            return "Nenhum artigo publicado encontrado no site."

        lines = []
        for link in links:
            cats = link.get("categories", [])
            cats_str = f" [{', '.join(cats)}]" if cats else ""
            lines.append(f"- [{link.get('title', '')}]({link.get('url', '')}){cats_str}")

        return "\n".join(lines)
