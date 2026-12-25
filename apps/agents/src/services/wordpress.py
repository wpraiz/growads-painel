"""
Cliente do WordPress do usuário. Autenticação por senha de aplicativo (HTTP Basic).

Publicação, nesta ordem:
1. plugin WPRaiz Content API Tool (`/wp-json/wpraiz/v2`);
2. rota antiga do mesmo plugin (`/wp-json/api-post-creator/v1`);
3. REST nativa do WordPress (`/wp-json/wp/v2/posts`), sem plugin.

Todo acesso passa pela proteção contra endereço interno (`services/url_validation.py`).
"""

import base64
import logging
import mimetypes
import re
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx

from services.url_validation import (
    BlockedAddress,
    InsecureAddress,
    ResponseTooLarge,
    check_secure,
    safe_client,
)

logger = logging.getLogger(__name__)

PLUGIN_NAME = "WPRaiz Content API Tool"
PLUGIN_URL = "https://wordpress.org/plugins/wpraiz-content-api-tool/"
PLUGIN_NAMESPACES = ("wpraiz/v2", "api-post-creator/v1")
_STATUSES = ("draft", "publish", "pending", "private", "future")
_SEO_NEEDS_PLUGIN = f"Título e descrição de SEO não foram enviados: eles precisam do plugin {PLUGIN_NAME}."


class WordPressError(Exception):
    """Erro ao falar com o WordPress. `code` e `status` viram a resposta da API."""

    code = "WP_API_ERROR"
    status = 502


class WordPressAuthError(WordPressError):
    code = "WP_AUTH_ERROR"
    status = 401


class WordPressBlocked(WordPressError):
    code = "WP_URL_BLOCKED"
    status = 400


class WordPressInsecure(WordPressError):
    code = "WP_HTTP_INSECURE"
    status = 400


@dataclass
class WordPressClient:
    url: str
    user: str
    app_password: str

    @property
    def base(self) -> str:
        return self.url.strip().rstrip("/")

    def _api(self, path: str) -> str:
        return f"{self.base}/wp-json/{path.lstrip('/')}"

    @property
    def _auth_header(self) -> str:
        credentials = f"{self.user}:{self.app_password}".encode()
        return f"Basic {base64.b64encode(credentials).decode()}"

    async def _require_secure(self) -> None:
        """A senha de aplicativo não viaja sem cifra para endereço público."""
        try:
            await check_secure(self.base)
        except InsecureAddress as exc:
            raise WordPressInsecure(str(exc))
        except BlockedAddress as exc:
            raise WordPressBlocked(str(exc))

    async def _request(
        self, method: str, path: str, *, auth: bool = True, timeout: float = 30.0, **kwargs
    ) -> httpx.Response:
        headers = dict(kwargs.pop("headers", {}))
        if auth:
            await self._require_secure()
            headers["Authorization"] = self._auth_header
        try:
            # Sem seguir redirecionamento: um POST viraria GET e a senha mudaria de destino.
            async with safe_client(timeout=timeout) as client:
                response = await client.request(method, self._api(path), headers=headers, **kwargs)
        except BlockedAddress as exc:
            raise WordPressBlocked(str(exc))
        except ResponseTooLarge as exc:
            raise WordPressError(str(exc))
        except httpx.TimeoutException:
            raise WordPressError("O WordPress não respondeu a tempo.")
        except (httpx.HTTPError, httpx.InvalidURL):
            raise WordPressError("Não foi possível conectar ao site. Confira o endereço.")
        if response.is_redirect:
            target = response.headers.get("location", "")[:200]
            raise WordPressError(f"O site redireciona para outro endereço ({target}). Use o endereço final.")
        return response

    @staticmethod
    def _json(response: httpx.Response):
        try:
            return response.json()
        except ValueError:
            raise WordPressError("O site respondeu algo que não é a API do WordPress.")

    def _check(self, response: httpx.Response, action: str) -> None:
        if response.status_code == 401:
            raise WordPressAuthError("Usuário ou senha de aplicativo recusados pelo WordPress.")
        if response.status_code == 403:
            raise WordPressAuthError(f"O usuário do WordPress não tem permissão para {action}.")
        if response.status_code >= 400:
            raise WordPressError(f"O WordPress respondeu {response.status_code} ao {action}.")

    # ─── Conexão ────────────────────────────────────────────

    async def plugin_status(self) -> dict:
        """Procura o plugin da casa (rota nova e depois a antiga)."""
        for namespace in PLUGIN_NAMESPACES:
            response = await self._request("GET", f"{namespace}/check-status", timeout=15.0)
            if response.status_code != 200:
                continue
            try:
                data = response.json()
            except ValueError:
                continue
            if isinstance(data, dict):
                return {
                    "active": True,
                    "namespace": namespace,
                    "version": str(data.get("version", "")),
                    "seo_plugin": str(data.get("seo_plugin", "") or ""),
                }
        return {"active": False, "namespace": "", "version": "", "seo_plugin": ""}

    async def inspect(self) -> dict:
        """
        Diz o que está conectado, sem levantar erro para credencial recusada:
        `is_wordpress`, `auth_valid`, `has_categories_endpoint` e o plugin.
        """
        result = {
            "is_wordpress": False, "auth_valid": False, "has_categories_endpoint": False,
            "plugin": {"active": False, "namespace": "", "version": "", "seo_plugin": ""},
        }
        if self.user and self.app_password:
            await self._require_secure()  # antes de qualquer pedido ao site
        root = await self._request("GET", "", auth=False, timeout=15.0)
        if root.status_code == 200:
            try:
                data = root.json()
                result["is_wordpress"] = isinstance(data, dict) and "namespaces" in data
            except ValueError:
                pass
        if not result["is_wordpress"]:
            return result
        categories = await self._request(
            "GET", "wp/v2/categories", auth=False, timeout=15.0, params={"per_page": 1}
        )
        result["has_categories_endpoint"] = categories.status_code == 200
        if self.user and self.app_password:
            me = await self._request("GET", "wp/v2/users/me", timeout=15.0, params={"context": "edit"})
            result["auth_valid"] = me.status_code == 200
        result["plugin"] = await self.plugin_status()
        return result

    async def test_connection(self) -> dict:
        info = await self.inspect()
        if not info["is_wordpress"]:
            raise WordPressError("Não achei a API do WordPress nesse endereço.")
        if not info["auth_valid"]:
            raise WordPressAuthError("Usuário ou senha de aplicativo recusados pelo WordPress.")
        plugin = info["plugin"]
        return {
            "connected": True,
            "plugin_active": plugin["active"],
            "plugin_version": plugin["version"],
            "seo_plugin": plugin["seo_plugin"],
            "message": "" if plugin["active"] else f"Recomendado: instale o plugin {PLUGIN_NAME}.",
        }

    # ─── Publicação ─────────────────────────────────────────

    async def upload_media_full(
        self, image_bytes: bytes, filename: str = "destaque.png", mime_type: str = ""
    ) -> dict:
        """Envia uma imagem para a biblioteca de mídia. Devolve `{"id", "url"}`."""
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip("-.") or "imagem.png"
        mime_type = mime_type or mimetypes.guess_type(safe_name)[0] or "image/png"
        response = await self._request(
            "POST", "wp/v2/media", timeout=60.0, content=image_bytes,
            headers={
                "Content-Type": mime_type,
                "Content-Disposition": f'attachment; filename="{safe_name}"',
            },
        )
        self._check(response, "enviar imagem")
        data = self._json(response)
        return {"id": int(data.get("id") or 0), "url": str(data.get("source_url", ""))}

    async def upload_media(
        self, image_bytes: bytes, filename: str = "destaque.png", mime_type: str = ""
    ) -> str:
        return (await self.upload_media_full(image_bytes, filename, mime_type))["url"]

    async def publish_draft(
        self,
        title: str,
        html_content: str,
        slug: str = "",
        status: str = "draft",
        seo_title: str = "",
        seo_desc: str = "",
        image_url: str = "",
        primary_category: str = "",
        scheduled_date: str | None = None,
        featured_media: int = 0,
    ) -> dict:
        """
        Cria o post. Devolve `{"post_id", "edit_link", "status", "link", "via", "warnings", "featured_set"}`.
        `featured_media` é o id de uma imagem já enviada à biblioteca.
        """
        status = status if status in _STATUSES else "draft"
        base_payload: dict = {"title": title, "content": html_content, "status": status}
        if slug:
            base_payload["slug"] = slug
        if status == "future" and scheduled_date:
            base_payload["date"] = scheduled_date

        plugin_payload = dict(base_payload, auto_seo=False)
        for key, value in (
            ("seo_title", seo_title), ("seo_desc", seo_desc), ("primary_category", primary_category),
        ):
            if value:
                plugin_payload[key] = value
        if image_url and not featured_media:
            plugin_payload["image_url"] = image_url

        warnings: list[str] = []
        via = ""
        data: dict = {}
        for namespace, name in zip(PLUGIN_NAMESPACES, ("plugin", "plugin_legacy")):
            response = await self._request("POST", f"{namespace}/create-post", json=plugin_payload)
            if response.status_code == 404:
                continue
            self._check(response, "criar o post")
            data, via = self._json(response), name
            break

        if not via:
            response = await self._request("POST", "wp/v2/posts", json=base_payload)
            self._check(response, "criar o post")
            data, via = self._json(response), "wordpress_rest"

        post_id = int(data.get("post_id") or data.get("id") or 0)
        if not post_id:
            raise WordPressError("O WordPress não devolveu o número do post criado.")
        if isinstance(data.get("warnings"), list):
            warnings += [str(w) for w in data["warnings"]][:10]

        if via == "wordpress_rest" and (seo_title or seo_desc):
            warnings.append(_SEO_NEEDS_PLUGIN)
        featured_set = bool(featured_media) and await self._set_featured(post_id, featured_media, warnings)

        return self._published(post_id, data, status, via, warnings, featured_set)

    def _published(
        self, post_id: int, data: dict, status: str, via: str, warnings: list[str], featured_set: bool
    ) -> dict:
        return {
            "post_id": post_id,
            "edit_link": f"{self.base}/wp-admin/post.php?post={post_id}&action=edit",
            "status": str(data.get("status") or status),
            "link": str(data.get("post_url") or data.get("link") or ""),
            "via": via,
            "warnings": warnings,
            "featured_set": featured_set,
        }

    async def _set_featured(self, post_id: int, media_id: int, warnings: list[str]) -> bool:
        try:
            response = await self._request("POST", f"wp/v2/posts/{post_id}", json={"featured_media": media_id})
            self._check(response, "definir a imagem de destaque")
        except WordPressError as exc:
            warnings.append(str(exc))
            return False
        return True

    @staticmethod
    def _error_code(response: httpx.Response) -> str:
        try:
            return str(response.json().get("code", ""))
        except (ValueError, AttributeError):
            return ""

    async def find_post(self, post_id: int) -> dict | None:
        """`{"status", "featured_media"}` do post, ou `None` se o WordPress diz que ele não existe."""
        response = await self._request("GET", f"wp/v2/posts/{post_id}", timeout=15.0, params={"context": "edit"})
        if response.status_code in (404, 410) and self._error_code(response) == "rest_post_invalid_id":
            return None
        self._check(response, "ler o post")
        data = self._json(response)
        if not isinstance(data, dict):
            raise WordPressError("O site respondeu algo que não é a API do WordPress.")
        return {"status": str(data.get("status", "")), "featured_media": int(data.get("featured_media") or 0)}

    async def update_post(
        self,
        post_id: int,
        title: str,
        html_content: str,
        slug: str = "",
        status: str = "draft",
        seo_title: str = "",
        seo_desc: str = "",
        image_url: str = "",
        scheduled_date: str | None = None,
        featured_media: int = 0,
        current_status: str = "",
    ) -> dict:
        """
        Atualiza um post que já existe. Sem `slug`, o endereço do post não muda.
        O `status` devolvido é o que o WordPress mostra depois, não o que foi pedido.
        """
        status = status if status in _STATUSES else "draft"
        base_payload: dict = {"title": title, "content": html_content, "status": status}
        if slug:
            base_payload["slug"] = slug
        if status == "future" and scheduled_date:
            base_payload["date"] = scheduled_date
        elif status == "publish" and current_status == "future":
            # Com a data ainda no futuro, o WordPress devolveria o post para agendado.
            base_payload["date"] = datetime.now(timezone.utc).isoformat(timespec="seconds")

        plugin_payload = dict(base_payload, post_id=post_id)
        for key, value in (("seo_title", seo_title), ("seo_desc", seo_desc)):
            if value:
                plugin_payload[key] = value
        if image_url and not featured_media:
            plugin_payload["image_url"] = image_url

        warnings: list[str] = []
        via = ""
        data: dict = {}
        for namespace, name in zip(PLUGIN_NAMESPACES, ("plugin", "plugin_legacy")):
            response = await self._request("POST", f"{namespace}/update-post", json=plugin_payload)
            # `rest_no_route`: sem o plugin, ou versão dele sem a rota de atualizar.
            if response.status_code == 404 and self._error_code(response) != "not_found":
                continue
            self._check(response, "atualizar o post")
            data, via = self._json(response), name
            break

        if not via:
            response = await self._request("POST", f"wp/v2/posts/{post_id}", json=base_payload)
            self._check(response, "atualizar o post")
            data, via = self._json(response), "wordpress_rest"
            if seo_title or seo_desc:
                warnings.append(_SEO_NEEDS_PLUGIN)

        if isinstance(data.get("warnings"), list):
            warnings += [str(w) for w in data["warnings"]][:10]
        featured_set = bool(featured_media) and await self._set_featured(post_id, featured_media, warnings)
        # O plugin não devolve o status: sem reler, a API só repetiria o pedido.
        try:
            saved = await self.find_post(post_id)
            if saved and saved["status"]:
                data = {**data, "status": saved["status"]}
        except WordPressError as exc:
            warnings.append(f"O post foi enviado, mas não consegui conferir o status dele: {exc}")
        return self._published(post_id, data, status, via, warnings, featured_set)

    async def list_categories(self) -> list[dict]:
        try:
            response = await self._request(
                "GET", "wp/v2/categories", auth=False, timeout=15.0,
                params={"per_page": 100, "orderby": "count", "order": "desc"},
            )
            if response.status_code == 200:
                return [
                    {"id": c["id"], "name": c["name"], "slug": c["slug"], "count": c["count"]}
                    for c in response.json()
                ]
        except (WordPressError, ValueError, KeyError, TypeError) as exc:
            logger.warning("Não foi possível listar categorias: %s", exc)
        return []
