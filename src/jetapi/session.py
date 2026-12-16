"""Сесія JetIQ.

Вхід виконується через той самий JSON API, яким користуються мобільні застосунки JetIQ:
POST https://iq.vntu.edu.ua/b04213/curriculum/api.php з полями login і pwd (у тілі запиту).
Відповідь містить ідентифікатор сесії (PHPSESSID) і профіль студента.

Що зберігається на комп'ютері студента:
- ~/.jetapi/session.json (права 0600): сесія, логін і короткий профіль. Пароля тут немає.
- macOS Keychain / Windows Credential Manager / Secret Service (лише з `jetapi login --remember`):
  пароль, щоб JetAPI міг сам увійти знову, коли сесія закінчиться.

Альтернативи для середовищ без Keychain: змінні JETIQ_LOGIN і JETIQ_PASSWORD
(автоматичний вхід) або JETIQ_SESSION (готовий PHPSESSID).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import httpx

API_URL = "https://iq.vntu.edu.ua/b04213/curriculum/api.php"
SESSION_DIR = Path(os.environ.get("JETAPI_HOME", Path.home() / ".jetapi"))
SESSION_FILE = SESSION_DIR / "session.json"
KEYRING_SERVICE = "jetapi-jetiq"

PROFILE_FIELDS = (
    "id", "u_name", "u_login", "gr_id", "gr_name", "course_num", "spring",
    "sem_num", "d_id", "d_name", "spec_id", "f_id",
)


class LoginError(Exception):
    """Невірний логін або пароль, або JetIQ не видав сесію."""


def api_login(login: str, password: str, *, timeout: float = 30.0, user_agent: str = "JetAPI/0.1") -> dict[str, Any]:
    """Входить у JetIQ і повертає {"session": PHPSESSID, "profile": {...}}. Пароль ніде не зберігається."""
    try:
        resp = httpx.post(
            API_URL,
            data={"login": login, "pwd": password},
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            timeout=timeout,
        )
    except httpx.HTTPError as exc:
        raise LoginError(f"Не вдалося звернутися до JetIQ: {exc}") from exc
    if resp.status_code >= 400:
        raise LoginError(f"JetIQ відповів HTTP {resp.status_code}")
    try:
        raw = resp.json()
    except ValueError as exc:
        raise LoginError("JetIQ повернув не JSON на запит входу.") from exc
    sid = str(raw.get("session") or "")
    if not sid or "wrong" in sid.lower() or not raw.get("id"):
        raise LoginError("Невірний логін або пароль JetIQ.")
    cookie_sid = resp.cookies.get("PHPSESSID") or sid
    profile = {k: raw.get(k) for k in PROFILE_FIELDS if k in raw}
    return {"session": cookie_sid, "api_session": sid, "profile": profile}


# -- файл сесії ---------------------------------------------------------------

def load_state() -> dict[str, Any]:
    if SESSION_FILE.exists():
        try:
            return json.loads(SESSION_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    return {}


def save_state(state: dict[str, Any]) -> Path:
    SESSION_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(SESSION_DIR, 0o700)
    tmp = SESSION_FILE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(state, fh, ensure_ascii=False)
    os.replace(tmp, SESSION_FILE)
    return SESSION_FILE


def clear_state() -> bool:
    if SESSION_FILE.exists():
        SESSION_FILE.unlink()
        return True
    return False


def load_cookies() -> dict[str, str]:
    sid = os.environ.get("JETIQ_SESSION")
    if sid:
        return {"PHPSESSID": sid.strip()}
    state = load_state()
    if state.get("session"):
        return {"PHPSESSID": str(state["session"])}
    return {}


# -- пароль у системному сховищі ---------------------------------------------

def _keyring():
    try:
        import keyring  # type: ignore[import-not-found]
    except ImportError:
        return None
    return keyring


def remember_password(login: str, password: str) -> bool:
    kr = _keyring()
    if kr is None:
        return False
    kr.set_password(KEYRING_SERVICE, login, password)
    return True


def forget_password(login: str) -> None:
    kr = _keyring()
    if kr is None or not login:
        return
    try:
        kr.delete_password(KEYRING_SERVICE, login)
    except Exception:  # запису може не бути
        pass


def stored_credentials() -> tuple[str, str] | None:
    """Облікові дані для автоматичного повторного входу: змінні середовища або Keychain."""
    env_login, env_pwd = os.environ.get("JETIQ_LOGIN"), os.environ.get("JETIQ_PASSWORD")
    if env_login and env_pwd:
        return env_login, env_pwd
    login = load_state().get("login")
    kr = _keyring()
    if login and kr is not None:
        try:
            pwd = kr.get_password(KEYRING_SERVICE, login)
        except Exception:
            pwd = None
        if pwd:
            return login, pwd
    return None


def login_and_save(login: str, password: str, *, remember: bool) -> dict[str, Any]:
    result = api_login(login, password)
    state = {"login": login, "session": result["session"], "profile": result["profile"], "remember": remember}
    save_state(state)
    if remember:
        if not remember_password(login, password):
            state["remember"] = False
            save_state(state)
    return state


def relogin() -> dict[str, str] | None:
    """Повторний вхід зі збереженими обліковими даними. None, якщо їх немає."""
    creds = stored_credentials()
    if creds is None:
        return None
    state = load_state()
    result = api_login(*creds)
    state.update({"login": creds[0], "session": result["session"], "profile": result["profile"]})
    save_state(state)
    return {"PHPSESSID": result["session"]}
