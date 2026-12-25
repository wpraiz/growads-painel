"""
GrowAds Painel — Settings Router
========================================
CRUD endpoints for tenant settings (Brand Profile, WP Credentials).

Endpoints:
    GET  /api/v1/settings/brand           → Read brand profile
    POST /api/v1/settings/brand           → Create/update brand profile
    GET  /api/v1/settings/wp-credentials  → Read WP creds (password masked)
    POST /api/v1/settings/wp-credentials  → Save WP creds (password encrypted)
"""

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from core.errors import api_error
from db import get_session_dep
from models import BrandProfile, WPCredentials
from auth import get_current_uid
from services.url_validation import BlockedAddress, InsecureAddress, check_secure, check_url
from services.wordpress import PLUGIN_URL, WordPressClient, WordPressError
import crypto

logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api/v1/settings", tags=["settings"])


# ─── Request/Response Schemas ────────────────────────────────────

class BrandProfileRequest(BaseModel):
    """Request to save brand profile."""
    brand_name: str = Field(default="", max_length=100)
    tone_of_voice: str = Field(default="profissional e acessível", max_length=300)
    target_audience: str = Field(default="", max_length=500)
    competitors: list[str] = Field(default_factory=list)
    guidelines: str = Field(default="", max_length=2000)


class WPCredentialsRequest(BaseModel):
    """Request to save WordPress credentials."""
    wp_url: str = Field(..., max_length=500, description="WordPress site URL")
    wp_user: str = Field(..., max_length=150, description="WordPress username")
    wp_app_password: str = Field(..., max_length=200, description="WordPress Application Password")

    @field_validator("wp_url")
    @classmethod
    def validate_wp_url(cls, v: str) -> str:
        """Validate URL format (scheme + hostname). Full SSRF check at request time."""
        from urllib.parse import urlparse
        v = v.strip().rstrip("/")
        parsed = urlparse(v)
        if parsed.scheme not in ("http", "https"):
            raise ValueError("URL must use http or https")
        if not parsed.hostname:
            raise ValueError("URL must have a valid hostname")
        return v


# ─── Brand Profile ───────────────────────────────────────────────

@router.get("/brand", summary="Get brand profile")
async def get_brand(
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Read the brand profile for a tenant. Uses authenticated uid as tenant_id."""
    tenant_id = uid
    result = await session.execute(
        select(BrandProfile).where(BrandProfile.tenant_id == tenant_id)
    )
    profile = result.scalar_one_or_none()

    if not profile:
        return {
            "brand_name": "",
            "tone_of_voice": "profissional e acessível",
            "target_audience": "",
            "competitors": [],
            "guidelines": "",
            "is_configured": False,
        }

    data = profile.to_dict()
    data["is_configured"] = bool(profile.brand_name)
    return data


@router.post("/brand", summary="Save brand profile")
async def save_brand(
    request: BrandProfileRequest,
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Create or update the brand profile. Uses authenticated uid as tenant_id."""
    tenant_id = uid
    result = await session.execute(
        select(BrandProfile).where(BrandProfile.tenant_id == tenant_id)
    )
    profile = result.scalar_one_or_none()

    if profile:
        # Update existing
        profile.brand_name = request.brand_name
        profile.tone_of_voice = request.tone_of_voice
        profile.target_audience = request.target_audience
        profile.competitors = request.competitors
        profile.guidelines = request.guidelines
    else:
        # Create new
        profile = BrandProfile(
            tenant_id=tenant_id,
            brand_name=request.brand_name,
            tone_of_voice=request.tone_of_voice,
            target_audience=request.target_audience,
            competitors=request.competitors,
            guidelines=request.guidelines,
        )
        session.add(profile)

    await session.flush()
    return {"status": "saved", **profile.to_dict()}


# ─── WordPress Credentials ──────────────────────────────────────

@router.get("/wp-credentials", summary="Get WP credentials (password masked)")
async def get_wp_credentials(
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Read WP credentials. Password is NEVER returned to the frontend."""
    tenant_id = uid
    result = await session.execute(
        select(WPCredentials).where(WPCredentials.tenant_id == tenant_id)
    )
    creds = result.scalar_one_or_none()

    if not creds:
        return {
            "wp_url": "",
            "wp_user": "",
            "wp_app_password": "",
            "is_configured": False,
            "is_connected": False,
        }

    return creds.to_dict(mask_password=True)


@router.post("/wp-credentials", summary="Save WP credentials")
async def save_wp_credentials(
    request: WPCredentialsRequest,
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """Save WP credentials. Password is encrypted with Fernet AES before storage."""
    tenant_id = uid
    try:
        await check_url(request.wp_url)
        await check_secure(request.wp_url)
    except InsecureAddress as exc:
        raise api_error(400, "WP_HTTP_INSECURE", str(exc))
    except BlockedAddress as exc:
        raise api_error(400, "WP_URL_BLOCKED", str(exc))
    result = await session.execute(
        select(WPCredentials).where(WPCredentials.tenant_id == tenant_id)
    )
    creds = result.scalar_one_or_none()

    # A tela devolve "••••••••" quando a senha não foi trocada. A senha guardada só
    # vale para o mesmo endereço e usuário: senão ela iria para outro site.
    if request.wp_app_password.startswith("••") and creds and creds.wp_app_password_encrypted:
        if (request.wp_url.strip().rstrip("/"), request.wp_user) != (creds.wp_url.strip().rstrip("/"), creds.wp_user):
            raise api_error(
                400, "WP_PASSWORD_REQUIRED", "O endereço ou o usuário mudou: digite a senha de aplicativo de novo."
            )
        encrypted_password = creds.wp_app_password_encrypted
    else:
        encrypted_password = crypto.encrypt(request.wp_app_password)

    if creds:
        creds.wp_url = request.wp_url
        creds.wp_user = request.wp_user
        creds.wp_app_password_encrypted = encrypted_password
        creds.is_connected = False  # Reset until tested
    else:
        creds = WPCredentials(
            tenant_id=tenant_id,
            wp_url=request.wp_url,
            wp_user=request.wp_user,
            wp_app_password_encrypted=encrypted_password,
            is_connected=False,
        )
        session.add(creds)

    await session.flush()
    return {
        "status": "saved",
        "wp_url": creds.wp_url,
        "wp_user": creds.wp_user,
        "is_configured": True,
    }


@router.post("/wp-credentials/test", summary="Test WP connection (server-side)")
async def test_wp_credentials(
    uid: str = Depends(get_current_uid),
    session: AsyncSession = Depends(get_session_dep, scope="function"),
):
    """
    Testa o site guardado. A senha é decifrada só aqui.
    Diz também se o plugin WPRaiz Content API Tool está ativo e, sem ele, recomenda.
    """
    creds = (
        await session.execute(select(WPCredentials).where(WPCredentials.tenant_id == uid))
    ).scalar_one_or_none()

    if not creds or not creds.wp_app_password_encrypted:
        return {"is_configured": False, "is_connected": False, "error": "Nenhum site conectado."}

    result = {
        "wp_url": creds.wp_url, "is_configured": True, "is_connected": False,
        "plugin_active": False, "plugin_version": "", "recommend_plugin": False,
        "plugin_url": PLUGIN_URL,
    }
    try:
        password = crypto.decrypt(creds.wp_app_password_encrypted)
        info = await WordPressClient(creds.wp_url, creds.wp_user, password).test_connection()
    except (ValueError, WordPressError) as exc:
        creds.is_connected = False
        return {**result, "error": str(exc)}

    creds.is_connected = True
    return {
        **result,
        "is_connected": True,
        "plugin_active": info["plugin_active"],
        "plugin_version": info["plugin_version"],
        "recommend_plugin": not info["plugin_active"],
    }
