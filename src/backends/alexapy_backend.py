from __future__ import annotations

import asyncio
import importlib
import inspect
from pathlib import Path
from typing import Any, Callable, Optional

from src.backends.base import AlexaBackend
from src.errors import ApiError, AuthError
from src.models import AlexaDevice, AlexaRoutine


def _maybe_await(value: Any, loop: Optional[asyncio.AbstractEventLoop] = None) -> Any:
    if inspect.isawaitable(value):
        if loop is not None:
            asyncio.set_event_loop(loop)
            return loop.run_until_complete(value)
        return asyncio.run(value)
    return value


class AlexapyBackend(AlexaBackend):
    """Best-effort adapter for alexapy across version differences."""

    def __init__(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._patch_importlib_metadata()
        try:
            self._alexapy = importlib.import_module("alexapy")
        except Exception as exc:  # pragma: no cover - import-time environment specific
            raise AuthError(
                "alexapy failed to import. Reinstall dependencies with "
                "`pip install -e .` (or `pip install 'aiohttp>=3.8.4,<3.10'`). "
                f"Underlying error: {exc}"
            ) from exc

        self._login: Optional[Any] = None
        self._api = getattr(self._alexapy, "AlexaAPI", None)

    @staticmethod
    def _patch_importlib_metadata() -> None:
        """
        alexapy<=1.26 expects missing metadata keys to return None, but newer
        importlib_metadata raises KeyError. Patch behavior to preserve compatibility.
        """
        try:
            from importlib_metadata import _adapters  # type: ignore
        except Exception:
            return

        original = getattr(_adapters.Message, "__getitem__", None)
        if original is None or getattr(_adapters.Message, "_wifi_control_patched", False):
            return

        def _safe_getitem(self: Any, item: str) -> Any:
            return self.get(item)

        _adapters.Message.__getitem__ = _safe_getitem  # type: ignore[assignment]
        _adapters.Message._wifi_control_patched = True  # type: ignore[attr-defined]

    def authenticate(
        self, email: str, region: str, session_data: Optional[dict[str, Any]]
    ) -> dict[str, Any]:
        if not session_data:
            raise AuthError(
                "No persisted Alexa session found. Run `alexa login --cookie ... --csrf ...` first."
            )

        self._login = self._build_login(email=email, region=region, session_data=session_data)
        return self._export_session(session_data)

    def _build_login(self, email: str, region: str, session_data: dict[str, Any]) -> Any:
        login_cls = getattr(self._alexapy, "AlexaLogin", None)
        if login_cls is None:
            raise AuthError("alexapy.AlexaLogin is not available in installed alexapy version.")

        signature = inspect.signature(login_cls)
        params = signature.parameters

        def _outputpath(relative: str) -> str:
            runtime_root = Path.cwd() / ".runtime"
            full = runtime_root / relative
            full.parent.mkdir(parents=True, exist_ok=True)
            return str(full)

        kwargs = {}
        if "url" in params:
            kwargs["url"] = self._region_to_domain(region)
        if "email" in params:
            kwargs["email"] = email
        if "debug" in params:
            kwargs["debug"] = False

        # Compatibility with alexapy versions requiring constructor args that are
        # unused for cookie-based auth.
        if "password" in params:
            kwargs["password"] = session_data.get("password", "")
        if "outputpath" in params:
            kwargs["outputpath"] = _outputpath
        if "otp_secret" in params:
            kwargs["otp_secret"] = session_data.get("otp_secret", "")
        if "oauth" in params:
            kwargs["oauth"] = session_data.get("oauth")
        if "uuid" in params:
            kwargs["uuid"] = session_data.get("uuid")
        if "oauth_login" in params:
            kwargs["oauth_login"] = session_data.get("oauth_login", True)

        try:
            login = login_cls(**kwargs)
        except TypeError as exc:
            raise AuthError("Unable to initialize alexapy login object for this library version.") from exc

        cookie = session_data.get("cookie")
        csrf = session_data.get("csrf")
        if cookie is None or csrf is None:
            raise AuthError("Persisted session is missing cookie/csrf fields.")

        cookie_dict = self._parse_cookie_header(cookie)
        if "csrf" not in cookie_dict and csrf:
            cookie_dict["csrf"] = str(csrf)
        try:
            loaded = self._inject_cookies(login, cookie_dict, region)
        except Exception:
            if hasattr(login, "close"):
                _maybe_await(login.close(), self._loop)
            raise

        if hasattr(login, "csrf"):
            login.csrf = csrf
        elif hasattr(login, "_csrf"):
            login._csrf = csrf
        if hasattr(login, "_headers") and isinstance(login._headers, dict):
            login._headers["csrf"] = csrf

        if not loaded:
            raise AuthError("Unable to load cookies into alexapy session.")

        # For cookie/csrf login flows we should avoid oauth fallback paths used
        # by test_loggedin(); they can invalidate an otherwise valid browser session.
        # Instead, mark session active and refresh csrf best-effort.
        if hasattr(login, "status") and isinstance(login.status, dict):
            login.status["login_successful"] = True
        if hasattr(login, "_headers") and isinstance(login._headers, dict):
            login._headers["csrf"] = str(csrf)
        if hasattr(login, "get_csrf"):
            try:
                _maybe_await(login.get_csrf(), self._loop)
            except Exception:
                # If csrf discovery fails, proceed with provided csrf and let
                # actual API calls report actionable auth errors.
                pass
        if hasattr(login, "save_cookiefile"):
            try:
                _maybe_await(login.save_cookiefile(), self._loop)
            except Exception:
                pass

        return login

    @staticmethod
    def _region_to_domain(region: str) -> str:
        mapping = {
            "us": "amazon.com",
            "ca": "amazon.ca",
            "uk": "amazon.co.uk",
            "de": "amazon.de",
            "in": "amazon.in",
            "jp": "amazon.co.jp",
            "au": "amazon.com.au",
        }
        return mapping.get(region.lower(), "amazon.com")

    def _call_api(self, names: list[str], *args: Any, **kwargs: Any) -> Any:
        if self._api is not None:
            for name in names:
                func = getattr(self._api, name, None)
                if func is None:
                    continue
                return _maybe_await(func(*args, **kwargs), self._loop)

        if self._login is not None:
            for name in names:
                func = getattr(self._login, name, None)
                if callable(func):
                    return _maybe_await(func(*args, **kwargs), self._loop)

        raise ApiError(f"No backend method found for {names}")

    def list_devices(self) -> list[AlexaDevice]:
        raw = self._call_api(["get_devices", "devices"], self._login)
        items = raw.get("devices", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ApiError("Unexpected device payload returned by backend.")

        devices: list[AlexaDevice] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            device_id = (
                item.get("serialNumber")
                or item.get("deviceSerialNumber")
                or item.get("id")
                or item.get("deviceId")
            )
            name = item.get("accountName") or item.get("name") or "unknown"
            device_type = item.get("deviceType") or item.get("deviceFamily") or "unknown"
            if device_id:
                devices.append(AlexaDevice(device_id=str(device_id), name=str(name), device_type=str(device_type)))
        return devices

    def list_routines(self) -> list[AlexaRoutine]:
        items = self._raw_automations()

        routines: list[AlexaRoutine] = []
        for item in items:
            routine_id = item.get("automationId") or item.get("id")
            name = item.get("name") or item.get("automationName") or "unnamed"
            if routine_id:
                routines.append(AlexaRoutine(routine_id=str(routine_id), name=str(name)))
        return routines

    def send_announcement(self, device_ids: list[str], text: str) -> str:
        known = {d.device_id for d in self.list_devices()}
        missing = [d for d in device_ids if d not in known]
        if missing:
            raise ApiError(
                "Unknown target device id(s): "
                + ", ".join(missing)
                + ". Run `alexa devices` and update config/devices.json."
            )
        # Bind API context to the requested speaker when possible; using virtual
        # devices (e.g. "Everywhere") as context can lead to silent no-op sends.
        api = self._build_device_api(preferred_serial=device_ids[0])
        result = _maybe_await(api.send_announcement(message=text, targets=device_ids), self._loop)
        if isinstance(result, dict):
            return str(result.get("requestId") or result.get("messageId") or "ok")
        return "ok"

    def send_tts(self, device_ids: list[str], text: str) -> str:
        known = {d.device_id for d in self.list_devices()}
        missing = [d for d in device_ids if d not in known]
        if missing:
            raise ApiError(
                "Unknown target device id(s): "
                + ", ".join(missing)
                + ". Run `alexa devices` and update config/devices.json."
            )
        api = self._build_device_api(preferred_serial=device_ids[0])
        result = _maybe_await(api.send_tts(message=text, targets=device_ids), self._loop)
        if isinstance(result, dict):
            return str(result.get("requestId") or result.get("messageId") or "ok")
        return "ok"

    def trigger_routine(self, routine_id: str) -> str:
        api = self._build_device_api()
        automations = self._raw_automations()
        selected: Optional[dict[str, Any]] = None
        query = routine_id.casefold().strip()
        for automation in automations:
            aid = str(automation.get("automationId") or automation.get("id") or "").strip()
            name = str(automation.get("name") or automation.get("automationName") or "").strip()
            if aid == routine_id or name.casefold() == query:
                selected = automation
                break

        if selected is None:
            raise ApiError(f"Routine '{routine_id}' not found. Run `alexa routines`.")

        utterance = ""
        triggers = selected.get("triggers") if isinstance(selected.get("triggers"), list) else []
        for trig in triggers:
            payload = trig.get("payload") if isinstance(trig, dict) else None
            if not isinstance(payload, dict):
                continue
            value = payload.get("utterance")
            if isinstance(value, str) and value.strip():
                utterance = value.strip()
                break

        if not utterance:
            name = str(selected.get("name") or selected.get("automationName") or routine_id).strip()
            raise ApiError(
                f"Routine '{name}' cannot be triggered via alexapy because it has no voice utterance trigger."
            )

        result = _maybe_await(api.run_routine(utterance=utterance), self._loop)
        if isinstance(result, dict):
            return str(result.get("requestId") or result.get("result") or "ok")
        return "ok"

    def _raw_automations(self) -> list[dict[str, Any]]:
        raw = self._call_api(["get_automations", "get_routines", "routines"], self._login)
        if isinstance(raw, dict):
            items = raw.get("automations") or raw.get("routines") or []
        else:
            items = raw

        if not isinstance(items, list):
            raise ApiError("Unexpected routine payload returned by backend.")
        return [item for item in items if isinstance(item, dict)]

    def _export_session(self, fallback: dict[str, Any]) -> dict[str, Any]:
        cookie = fallback.get("cookie")
        csrf = fallback.get("csrf")
        if self._login is not None:
            cookie = getattr(self._login, "cookie", cookie)
            csrf = getattr(self._login, "csrf", csrf)
            if csrf is None:
                csrf = getattr(self._login, "_csrf", None)

        if not cookie or not csrf:
            raise AuthError("Unable to produce a valid session with cookie/csrf.")
        return {"cookie": cookie, "csrf": csrf}

    def _build_device_api(self, preferred_serial: Optional[str] = None) -> Any:
        if self._login is None:
            raise AuthError("Not authenticated.")
        if self._api is None:
            raise ApiError("AlexaAPI class is unavailable in installed alexapy.")
        known_devices = self.list_devices()
        if not known_devices:
            raise ApiError("No Alexa devices found in account.")
        raw_devices = self._call_api(["get_devices", "devices"], self._login)
        items = raw_devices.get("devices", raw_devices) if isinstance(raw_devices, dict) else raw_devices
        if not isinstance(items, list) or not items:
            raise ApiError("Unable to initialize Alexa API device context.")
        chosen = self._select_context_device(items, preferred_serial=preferred_serial)
        return self._api(self._device_adapter(chosen), self._login)

    def close(self) -> None:
        if self._login is not None and hasattr(self._login, "close"):
            _maybe_await(self._login.close(), self._loop)
        if self._loop is not None and not self._loop.is_closed():
            self._loop.close()

    @staticmethod
    def _parse_cookie_header(cookie: Any) -> dict[str, str]:
        if isinstance(cookie, dict):
            return {str(k): str(v) for k, v in cookie.items() if str(k).strip()}
        if not isinstance(cookie, str):
            return {}

        parsed: dict[str, str] = {}
        for segment in cookie.split(";"):
            token = segment.strip()
            if not token or "=" not in token:
                continue
            key, value = token.split("=", 1)
            key = key.strip()
            if key:
                parsed[key] = value.strip().strip('"')
        return parsed

    def _inject_cookies(self, login: Any, cookie_dict: dict[str, str], region: str) -> bool:
        if not cookie_dict:
            return False

        session = getattr(login, "session", None)
        if session is None or not hasattr(session, "cookie_jar"):
            return False

        domain = self._region_to_domain(region)
        targets = [
            f"https://amazon.com",
            f"https://www.amazon.com",
            f"https://{domain}",
            f"https://www.{domain}",
            f"https://alexa.{domain}",
        ]
        url_ctor = None
        try:
            from yarl import URL as yarl_url  # type: ignore

            url_ctor = yarl_url
        except Exception:
            url_ctor = None
        for target in targets:
            if url_ctor is not None:
                session.cookie_jar.update_cookies(cookie_dict, url_ctor(target))
            else:
                session.cookie_jar.update_cookies(cookie_dict)
        return True

    @staticmethod
    def _device_adapter(device: dict[str, Any]) -> Any:
        class _DeviceAdapter:
            def __init__(self, payload: dict[str, Any]):
                self.device_serial_number = payload.get("serialNumber") or payload.get("deviceSerialNumber") or ""
                self._device_type = payload.get("deviceType") or payload.get("deviceTypeId") or ""
                self._locale = payload.get("locale") or "en-US"
                self._device_family = payload.get("deviceFamily") or ""
                members = payload.get("clusterMembers") or payload.get("cluster_members") or []
                self._cluster_members = members if isinstance(members, list) else []

        return _DeviceAdapter(device)

    @staticmethod
    def _select_context_device(
        devices: list[dict[str, Any]], preferred_serial: Optional[str] = None
    ) -> dict[str, Any]:
        if preferred_serial:
            for dev in devices:
                serial = dev.get("serialNumber") or dev.get("deviceSerialNumber")
                if serial == preferred_serial:
                    return dev

        # Prefer physical Echo-like devices over virtual/group placeholders.
        skip_names = {"everywhere", "this device"}
        for dev in devices:
            name = str(dev.get("accountName") or dev.get("name") or "").strip().lower()
            if name in skip_names:
                continue
            return dev
        return devices[0]
