"""osu! OAuth 登录与会话。

参考 otdb / OCLR：授权码换 token 后只取 /api/v2/me 的身份信息，
不保存用户的 access token；本站会话用 Django session 记录 osu 用户 id。
"""

import secrets

import requests
from django.conf import settings
from django.utils.deprecation import MiddlewareMixin

from .models import OsuUser


class OsuUserMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.osu_user = None
        uid = request.session.get("osu_user_id")
        if uid:
            request.osu_user = OsuUser.objects.filter(id=uid).first()


def oauth_configured() -> bool:
    return bool(settings.OSU_CLIENT_ID and settings.OSU_CLIENT_SECRET)


def authorization_url(state: str) -> str:
    from urllib.parse import urlencode

    query = urlencode(
        {
            "client_id": settings.OSU_CLIENT_ID,
            "redirect_uri": settings.OSU_REDIRECT_URI,
            "response_type": "code",
            "scope": "identify",
            "state": state,
        }
    )
    return f"https://osu.ppy.sh/oauth/authorize?{query}"


def new_state() -> str:
    return secrets.token_urlsafe(32)


def exchange_identity(code: str) -> dict:
    resp = requests.post(
        "https://osu.ppy.sh/oauth/token",
        data={
            "client_id": settings.OSU_CLIENT_ID,
            "client_secret": settings.OSU_CLIENT_SECRET,
            "code": code,
            "grant_type": "authorization_code",
            "redirect_uri": settings.OSU_REDIRECT_URI,
        },
        headers={"Accept": "application/json"},
        timeout=10,
    )
    if not resp.ok:
        raise ValueError("osu! 授权失败")
    token = resp.json()["access_token"]
    identity = requests.get(
        "https://osu.ppy.sh/api/v2/me",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
        timeout=10,
    )
    if not identity.ok:
        raise ValueError("osu! 用户信息获取失败")
    return identity.json()


def login_identity(request, identity: dict) -> OsuUser:
    user, _ = OsuUser.objects.update_or_create(
        id=identity["id"],
        defaults={
            "username": identity["username"],
            "avatar_url": identity.get("avatar_url") or "",
        },
    )
    _record_tth_baseline(user)
    request.session["osu_user_id"] = user.id
    request.session.set_expiry(settings.SESSION_COOKIE_AGE)
    return user


def _record_tth_baseline(user: OsuUser):
    """首次登录时记录 TTH 基线快照，用于后续日/周增长计算。失败不影响登录。"""
    if user.tth_records.exists():
        return
    try:
        from .gacha import record_tth
        from .osu_api import get_user_total_hits

        hits = get_user_total_hits(user.id)
        if hits is not None:
            record_tth(user, hits)
    except Exception:
        pass
