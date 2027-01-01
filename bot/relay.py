from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from .config import (
    CURRENCY,
    CURRENCY_CODE,
    MONEY_STATUS,
    PARENT_ID,
    RELAY_BASE_URL,
    RELAY_TIMEOUT_SECONDS,
    settings,
)

log = logging.getLogger(__name__)

PROXIED_PATHS = {
    "/api/signin",
    "/api/register-player",
    "/api/deposit-to-player",
    "/api/withdraw-from-player",
}


class RelayError(Exception):
    """خطأ مُصنّف من الوسيط أو من iChancy، بلا أي تسريب للأسرار."""

    def __init__(
        self,
        message: str,
        *,
        kind: str = "relay",
        status: int | None = None,
        upstream_status: int | None = None,
        operation_id: str | None = None,
        details: str = "",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.status = status
        self.upstream_status = upstream_status
        self.operation_id = operation_id
        self.details = details


@dataclass
class RelayResponse:
    status: int
    data: Any
    upstream_status: int | None = None
    ok: bool = True
    error_text: str = ""
    operation_id: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


def _jwt_exp(token: str) -> float | None:
    """قراءة وقت انتهاء JWT بدون التحقق من التوقيع (للعلم فقط)."""
    try:
        part = token.split(".")[1]
        part += "=" * (-len(part) % 4)
        payload = json.loads(base64.urlsafe_b64decode(part))
        exp = payload.get("exp")
        return float(exp) if exp else None
    except Exception:
        return None


def _safe_text(value: Any, limit: int = 500) -> str:
    text = str(value or "").strip()
    # إخفاء أي توكنات أو مفاتيح قد تظهر في نص الاستجابة
    text = re.sub(r"[A-Za-z0-9_-]{35,}", "[محجوب]", text)
    return text[:limit]


def _extract_notifications(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    parts: list[str] = []
    for item in data.get("notification") or []:
        if isinstance(item, dict):
            content = _safe_text(item.get("content"), 220)
            if content:
                parts.append(content)
    if not parts and isinstance(data.get("error"), str):
        parts.append(_safe_text(data["error"], 220))
    result = data.get("result")
    if not parts and isinstance(result, str) and result.strip():
        parts.append(_safe_text(result, 220))
    return " • ".join(dict.fromkeys(parts))


def _upstream_ok(path: str, data: Any) -> bool:
    if path not in PROXIED_PATHS:
        return True
    if not isinstance(data, dict):
        return False
    if data.get("status") is False:
        return False
    result = data.get("result")
    if result is False or result is None:
        return False
    if isinstance(result, (list, dict, str)) and len(result) == 0:
        return False
    for item in data.get("notification") or []:
        if isinstance(item, dict) and str(item.get("status", "")).lower() == "error":
            return False
    return True


class RelayClient:
    """عميل متوافق مع كل مسارات YouChancy Relay API في API.md."""

    def __init__(self, session: aiohttp.ClientSession | None = None) -> None:
        self._session = session
        self._owns_session = session is None
        self._relay_key = settings.relay_key
        self._agent_username = settings.agent_username
        self._agent_password = settings.agent_password
        self._access_token: str | None = None
        self._refresh_token: str | None = None
        self._token_exp: float | None = None
        self._signin_lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        return RELAY_BASE_URL

    def configure(
        self,
        *,
        relay_key: str | None = None,
        agent_username: str | None = None,
        agent_password: str | None = None,
    ) -> None:
        """تحديث الأسرار في ذاكرة العملية فقط (تُفقد عند إعادة التشغيل)."""
        if relay_key is not None:
            self._relay_key = relay_key.strip()
            settings.relay_key = self._relay_key
        if agent_username is not None:
            self._agent_username = agent_username.strip()
            settings.agent_username = self._agent_username
        if agent_password is not None:
            self._agent_password = agent_password.strip()
            settings.agent_password = self._agent_password

    def clear_tokens(self) -> None:
        self._access_token = None
        self._refresh_token = None
        self._token_exp = None

    def creds_status(self) -> dict[str, bool]:
        return settings.secrets_set()

    @property
    def token_status(self) -> str:
        if not self._access_token:
            return "غير مسجّل الدخول"
        if self._token_exp:
            left = int(self._token_exp - time.time())
            if left <= 0:
                return "منتهي الصلاحية (سيُجدّد تلقائياً)"
            return f"نشط (~{left // 60} دقيقة متبقية)"
        return "نشط (صلاحية غير معروفة)"

    async def _get_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=RELAY_TIMEOUT_SECONDS)
            self._session = aiohttp.ClientSession(timeout=timeout)
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        if self._session and self._owns_session and not self._session.closed:
            await self._session.close()

    def _headers(
        self,
        *,
        auth: bool,
        bot_account_id: str | None,
        idempotency_key: str | None,
        json_body: bool,
        require_relay_key: bool = True,
    ) -> dict[str, str]:
        if not self._relay_key and require_relay_key:
            raise RelayError(
                "مفتاح الوسيط (RELAY_KEY) غير مضبوط. اطلب من المدير ضبطه عبر /setkey أو متغير البيئة.",
                kind="config",
            )
        headers = {
            "Accept": "application/json",
            "User-Agent": "ichancy-telegram-bot/1.0",
        }
        if self._relay_key:
            headers["X-Relay-Key"] = self._relay_key
        if json_body:
            headers["Content-Type"] = "application/json"
        if bot_account_id:
            headers["X-Bot-Account-Id"] = bot_account_id
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if auth:
            if not self._access_token:
                raise RelayError(
                    "لا يوجد توكن iChancy. نفّذ /signin أولاً بعد ضبط بيانات الوكيل.",
                    kind="auth",
                )
            headers["Authorization"] = f"Bearer {self._access_token}"
        return headers

    async def signin(self) -> RelayResponse:
        """تسجيل دخول الوكيل عبر /api/signin وحفظ التوكنات في الذاكرة."""
        if not self._agent_username or not self._agent_password:
            raise RelayError(
                "بيانات دخول الوكيل غير مضبوطة. اطلب من المدير ضبطها عبر /setagent أو متغيرات البيئة.",
                kind="config",
            )
        session = await self._get_session()
        url = f"{self.base_url}/api/signin"
        try:
            async with session.post(
                url,
                json={"username": self._agent_username, "password": self._agent_password},
                headers=self._headers(auth=False, bot_account_id=None, idempotency_key=None, json_body=True),
            ) as resp:
                raw = await resp.text()
                try:
                    data = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    data = {"raw": _safe_text(raw, 200)}
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            raise RelayError("تعذر الاتصال بوسيط iChancy أثناء تسجيل الدخول.", kind="timeout") from exc

        upstream = _int_header(resp.headers.get("X-Upstream-Status"))
        ok = 200 <= resp.status < 300 and _upstream_ok("/api/signin", data)
        if not ok:
            raise RelayError(
                "فشل تسجيل دخول الوكيل في iChancy. تحقق من اسم المستخدم وكلمة المرور ومن حالة IP الخروج (CA).",
                kind="auth",
                status=resp.status,
                upstream_status=upstream,
                details=_extract_notifications(data),
            )
        result = data.get("result") if isinstance(data, dict) else None
        if not isinstance(result, dict) or not result.get("accessToken"):
            raise RelayError("استجابة الدخول لا تحتوي على accessToken.", kind="auth", status=resp.status)

        self._access_token = str(result["accessToken"])
        self._refresh_token = str(result.get("refreshToken") or "")
        self._token_exp = _jwt_exp(self._access_token)
        log.info("iChancy signin succeeded (token expires: %s)", self._token_exp)
        return RelayResponse(status=resp.status, data={"signed_in": True}, upstream_status=upstream, ok=True)

    async def ensure_access_token(self, *, force: bool = False) -> None:
        if not force and self._access_token:
            if self._token_exp is None or self._token_exp - time.time() > 120:
                return
        async with self._signin_lock:
            if not force and self._access_token:
                if self._token_exp is None or self._token_exp - time.time() > 120:
                    return
            await self.signin()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, Any] | None = None,
        auth: bool = False,
        bot_account_id: str | None = None,
        idempotency_key: str | None = None,
        _retried_auth: bool = False,
    ) -> RelayResponse:
        session = await self._get_session()
        url = f"{self.base_url}{path}"
        if auth:
            await self.ensure_access_token()
        headers = self._headers(
            auth=auth,
            bot_account_id=bot_account_id,
            idempotency_key=idempotency_key,
            json_body=body is not None,
            require_relay_key=(path != "/api/health"),
        )
        try:
            async with session.request(method, url, json=body, headers=headers) as resp:
                raw = await resp.text()
                try:
                    data = json.loads(raw) if raw else {}
                except json.JSONDecodeError:
                    data = {"raw": _safe_text(raw, 200)}
                upstream = _int_header(resp.headers.get("X-Upstream-Status"))
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            # لا تُعاد المحاولة أبداً للعمليات المالية بعد timeout (حسب API.md)
            raise RelayError(
                "تعذر الاتصال بالوسيط أو انتهت المهلة. لا تُعد إرسال العملية قبل فحص /operation و /balance.",
                kind="timeout",
            ) from exc

        ok = 200 <= resp.status < 300 and _upstream_ok(path, data)
        op_id = _extract_operation_id(data, idempotency_key)
        error_text = _extract_notifications(data)
        response = RelayResponse(
            status=resp.status,
            data=data,
            upstream_status=upstream,
            ok=ok,
            error_text=error_text,
            operation_id=op_id,
            headers=dict(resp.headers),
        )

        # إعادة تسجيل الدخول مرة واحدة فقط عند رفض التوكن بوضوح (401 من iChancy/الوسيط)
        if (
            auth
            and not ok
            and resp.status == 401
            and not _retried_auth
            and "Invalid relay key" not in error_text
            and self._agent_username
            and self._agent_password
        ):
            log.info("Access token rejected (401); re-signing in once")
            self.clear_tokens()
            await self.ensure_access_token(force=True)
            return await self._request(
                method,
                path,
                body=body,
                auth=auth,
                bot_account_id=bot_account_id,
                idempotency_key=idempotency_key,
                _retried_auth=True,
            )

        return response

    def require_success(self, resp: RelayResponse, *, action: str) -> Any:
        """يرفع RelayError برسالة عربية مفهومة عند أي فشل، أو يعيد البيانات."""
        if resp.ok:
            return resp.data

        kind = "relay"
        msg = f"فشل {action} (HTTP {resp.status})"
        if resp.status == 401:
            kind = "auth"
            if resp.upstream_status is not None:
                msg = "توكن iChancy غير صالح أو منتهي. جرّب /signin لتجديده."
            else:
                msg = "مفتاح الوسيط (RELAY_KEY) غير صحيح."
        elif resp.status == 409:
            kind = "insufficient"
            msg = "الرصيد المحلي غير كافٍ أو توجد عملية قيد التنفيذ. افحص /balance ثم /operation."
        elif resp.status == 502:
            kind = "upstream"
            msg = "تعذر الوصول إلى iChancy أو انتهت المهلة. لا تُعد الإرسال؛ افحص /operation و /balance أولاً."
        elif resp.status == 503:
            kind = "pending"
            msg = "العملية معلّقة وتحتاج مطابقة (reconciliation). لا تُعد إرسالها قبل الفحص."
        elif resp.status == 403:
            kind = "auth"
            msg = "تم رفض الطلب من iChancy (قد يكون IP الخروج محجوباً). افحص /egress."
        elif resp.upstream_status is not None:
            msg = f"رفضت iChancy {action} (Upstream {resp.upstream_status})."

        if resp.error_text:
            msg += f"\nالتفاصيل: {resp.error_text}"
        if resp.operation_id:
            msg += f"\nمعرّف العملية: `{resp.operation_id}`"

        raise RelayError(
            msg,
            kind=kind,
            status=resp.status,
            upstream_status=resp.upstream_status,
            operation_id=resp.operation_id,
            details=resp.error_text,
        )

    # ---------------- المسارات ----------------

    async def health(self) -> dict[str, Any]:
        resp = await self._request("GET", "/api/health")
        return self.require_success(resp, action="فحص الخدمة")

    async def egress(self) -> dict[str, Any]:
        resp = await self._request("GET", "/api/egress")
        return self.require_success(resp, action="فحص عنوان الخروج")

    async def signin_with_creds(self, username: str, password: str) -> dict[str, Any]:
        """تسجيل دخول ببيانات يُدخلها المدير مباشرة (تُحفظ في الذاكرة فقط)."""
        self.configure(agent_username=username, agent_password=password)
        self.clear_tokens()
        return (await self.signin()).data

    async def get_account(self, bot_account_id: str) -> dict[str, Any]:
        resp = await self._request("GET", "/api/account", bot_account_id=bot_account_id)
        return self.require_success(resp, action="قراءة الرصيد")

    async def create_account(self, bot_account_id: str) -> dict[str, Any]:
        resp = await self._request("POST", "/api/account", bot_account_id=bot_account_id)
        return self.require_success(resp, action="إنشاء الحساب المحلي")

    async def register_player(
        self,
        *,
        login: str,
        email: str,
        password: str,
        bot_account_id: str | None = None,
    ) -> dict[str, Any]:
        player: dict[str, Any] = {
            "email": email,
            "password": password,
            "parentId": PARENT_ID,
            "login": login,
        }
        if bot_account_id:
            player["botAccountId"] = bot_account_id
        resp = await self._request(
            "POST",
            "/api/register-player",
            body={"player": player},
            auth=True,
            bot_account_id=bot_account_id,
            idempotency_key=f"reg-{bot_account_id or login}-{login}",
        )
        return self.require_success(resp, action="إنشاء اللاعب")

    async def deposit_to_player(
        self,
        *,
        amount: float,
        player_id: str,
        comment: str,
        bot_account_id: str,
    ) -> dict[str, Any]:
        if amount <= 0:
            raise ValueError("مبلغ الإيداع يجب أن يكون أكبر من صفر")
        body = {
            "amount": amount,
            "comment": comment,
            "playerId": str(player_id),
            "currencyCode": CURRENCY_CODE,
            "currency": CURRENCY,
            "moneyStatus": MONEY_STATUS,
        }
        resp = await self._request(
            "POST",
            "/api/deposit-to-player",
            body=body,
            auth=True,
            bot_account_id=bot_account_id,
            idempotency_key=comment,
        )
        return self.require_success(resp, action="الإيداع")

    async def withdraw_from_player(
        self,
        *,
        amount: float,
        player_id: str,
        comment: str,
        bot_account_id: str,
    ) -> dict[str, Any]:
        if amount <= 0:
            raise ValueError("مبلغ السحب يجب أن يكون أكبر من صفر")
        body = {
            "amount": -amount,
            "comment": comment,
            "playerId": str(player_id),
            "currencyCode": CURRENCY_CODE,
            "currency": CURRENCY,
            "moneyStatus": MONEY_STATUS,
        }
        resp = await self._request(
            "POST",
            "/api/withdraw-from-player",
            body=body,
            auth=True,
            bot_account_id=bot_account_id,
            idempotency_key=comment,
        )
        return self.require_success(resp, action="السحب")

    async def get_operation(self, operation_id: str, bot_account_id: str) -> dict[str, Any]:
        from urllib.parse import quote

        resp = await self._request(
            "GET",
            f"/api/operation?operationId={quote(operation_id, safe='')}",
            bot_account_id=bot_account_id,
        )
        return self.require_success(resp, action="فحص العملية")

    async def reconcile_operation(
        self,
        *,
        operation_id: str,
        direction: str,
        outcome: str,
        upstream_status: int,
        upstream_body: str,
        bot_account_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "operationId": operation_id,
            "direction": direction,
            "outcome": outcome,
            "upstreamStatus": upstream_status,
            "upstreamBody": upstream_body,
        }
        if reason:
            body["reason"] = reason
        resp = await self._request(
            "POST",
            "/api/reconcile-operation",
            body=body,
            bot_account_id=bot_account_id,
            idempotency_key=f"reconcile-{operation_id}-{outcome}",
        )
        return self.require_success(resp, action="مطابقة العملية")


def _int_header(value: str | None) -> int | None:
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def _extract_operation_id(data: Any, fallback: str | None) -> str | None:
    if isinstance(data, dict):
        for key in ("operationId", "operation_id", "id"):
            val = data.get(key)
            if val and isinstance(val, (str, int)):
                return str(val)
    return fallback


relay = RelayClient()
