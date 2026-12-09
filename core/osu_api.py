"""osu! API v2 服务端客户端。

client credentials token 只保存在本模块内，不会下发到浏览器。
谱面查询走 GET /beatmaps，带 mod 的星数走 POST /beatmaps/{id}/attributes。
"""

import threading
import time

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .models import SR_MODS

_session = requests.Session()
_session.mount(
    "https://",
    HTTPAdapter(
        max_retries=Retry(total=2, backoff_factor=0.5, status_forcelist=[502, 503])
    ),
)

_token = {"value": None, "expires_at": 0.0}
_lock = threading.Lock()


class OsuApiError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


def _client_token() -> str:
    if not settings.OSU_CLIENT_ID or not settings.OSU_CLIENT_SECRET:
        raise OsuApiError(
            "服务器未配置 osu! API 凭据（OSU_CLIENT_ID / OSU_CLIENT_SECRET）。", 503
        )
    with _lock:
        if _token["value"] and _token["expires_at"] > time.time() + 30:
            return _token["value"]
        resp = _session.post(
            "https://osu.ppy.sh/oauth/token",
            data={
                "client_id": settings.OSU_CLIENT_ID,
                "client_secret": settings.OSU_CLIENT_SECRET,
                "grant_type": "client_credentials",
                "scope": "public",
            },
            headers={"Accept": "application/json"},
            timeout=10,
        )
        if not resp.ok:
            raise OsuApiError("osu! API 认证失败，请稍后重试。")
        data = resp.json()
        _token["value"] = data["access_token"]
        _token["expires_at"] = time.time() + data["expires_in"]
        return _token["value"]


def _get(path: str, **kwargs):
    resp = _session.get(
        f"https://osu.ppy.sh/api/v2{path}",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {_client_token()}",
            "x-api-version": "20220705",
        },
        timeout=15,
        **kwargs,
    )
    if resp.status_code == 429:
        raise OsuApiError("osu! API 请求过于频繁，请稍后再试。", 429)
    if not resp.ok:
        raise OsuApiError("osu! 暂时无法返回谱面数据。")
    return resp.json()


def _post(path: str, payload: dict):
    resp = _session.post(
        f"https://osu.ppy.sh/api/v2{path}",
        json=payload,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {_client_token()}",
            "x-api-version": "20220705",
        },
        timeout=15,
    )
    if resp.status_code == 429:
        raise OsuApiError("osu! API 请求过于频繁，请稍后再试。", 429)
    if not resp.ok:
        raise OsuApiError("osu! 暂时无法计算谱面难度。")
    return resp.json()


def get_beatmaps(ids: list[int]) -> dict[int, dict]:
    """批量获取谱面元数据，返回 {beatmap_id: data}。"""
    unique = sorted({i for i in ids if isinstance(i, int) and i > 0})
    result = {}
    for i in range(0, len(unique), 50):
        batch = unique[i : i + 50]
        params = [("ids[]", str(bid)) for bid in batch]
        data = _get("/beatmaps", params=params)
        for b in data.get("beatmaps", []):
            result[b["id"]] = b
    return result


def get_star_rating(beatmap_id: int, mods: list[str]) -> float | None:
    """按 mods 计算星数；无 SR 相关 mod 时返回 None（调用方用基础星数）。"""
    sr_mods = [m for m in mods if m in SR_MODS]
    if not sr_mods:
        return None
    data = _post(
        f"/beatmaps/{beatmap_id}/attributes",
        {"mods": sr_mods, "ruleset": "osu"},
    )
    return (data.get("attributes") or {}).get("star_rating")


def get_user_total_hits(user_id: int) -> int | None:
    """查询用户的 total_hits（TTH）；查不到返回 None。"""
    data = _get(f"/users/{user_id}/osu", params={"key": "id"})
    return (data.get("statistics") or {}).get("total_hits")
