"""HTTP-клієнт JetIQ."""

from __future__ import annotations

import mimetypes
import re
import time
from pathlib import Path
from typing import Any, Callable, TypeVar
from urllib.parse import parse_qs, unquote, urljoin, urlparse

import httpx

from . import parsers, session
from .models import (
    FileExpress,
    Faculty,
    Journal,
    Semester,
    Specialty,
    Subject,
    SubjectCard,
    TestAttempt,
    TestResult,
    Upload,
)

T = TypeVar("T")
API_URL = session.API_URL


def _maybe_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None

PUBLIC_BASE = "https://jetiq.vntu.edu.ua/method/"
AUTH_BASE = "https://iq.vntu.edu.ua/method/"
CABINET_URL = "https://iq.vntu.edu.ua/b04213/stud_cab/index.php"
FILE_EXPRESS_URL = "https://iq.vntu.edu.ua/b04213/file2teacher/"
RESULTS_URL = "https://iq.vntu.edu.ua/b04213/stud_cab/view_srs_log.php"
USER_AGENT = "JetIQ-MCP/0.1"
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
WORK_TYPE_LABELS: dict[str, str] = {
    "lab": "Лабораторна робота",
    "pract": "Практична робота",
    "kurs-p": "Курсовий проєкт",
    "kurs-r": "Курсова робота",
    "referate": "Реферат",
    "other": "Інше",
}


class JetIQError(Exception):
    """Загальна помилка JetIQ MCP."""


class AuthRequired(JetIQError):
    """Сесії немає або вона закінчилась."""

    def __init__(self, message: str | None = None) -> None:
        super().__init__(
            message
            or "Потрібна сесія JetIQ. Виконайте `jetiq login` у терміналі (логін і пароль JetIQ)."
        )


class JetIQClient:
    """Клієнт для каталогу навчальних матеріалів JetIQ.

    Публічні методи (faculties, specialties, semesters, subjects) працюють без входу.
    my_subjects, materials і download потребують сесії студента.
    """

    def __init__(
        self,
        cookies: dict[str, str] | None = None,
        *,
        timeout: float = 30.0,
        min_interval: float = 0.5,
        auto_relogin: bool = True,
    ) -> None:
        self._auto_relogin = auto_relogin and cookies is None
        self._cookies = cookies if cookies is not None else session.load_cookies()
        self._min_interval = min_interval
        self._last_request = 0.0
        self._http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            timeout=timeout,
            follow_redirects=True,
        )

    # -- службове ---------------------------------------------------------

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> "JetIQClient":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def has_session(self) -> bool:
        return bool(self._cookies)

    def _throttle(self) -> None:
        wait = self._min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _request(self, method: str, url: str, *, auth: bool, **kwargs) -> httpx.Response:
        if auth and not self._cookies:
            raise AuthRequired()
        self._throttle()
        cookies = self._cookies if auth else None
        # Сесією керуємо самі (self._cookies). Cookie, які JetIQ ставить у відповідях (наприклад,
        # новий анонімний PHPSESSID після закінчення сесії), не повинні жити в сховищі httpx:
        # інакше після автоматичного входу запит іде з двома PHPSESSID і сервер бере старий.
        self._http.cookies.clear()
        try:
            resp = self._http.request(method, url, cookies=cookies, **kwargs)
        except httpx.HTTPError as exc:
            raise JetIQError(f"Не вдалося звернутися до {url}: {exc}") from exc
        if resp.status_code >= 400:
            raise JetIQError(f"JetIQ відповів HTTP {resp.status_code} на {url}")
        return resp

    def _html(self, method: str, url: str, *, auth: bool, **kwargs) -> str:
        resp = self._request(method, url, auth=auth, **kwargs)
        html = resp.text
        if auth and parsers.needs_login(html):
            raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
        return html

    # -- публічний каталог -------------------------------------------------

    def faculties(self) -> list[Faculty]:
        return parsers.parse_faculties(self._html("GET", PUBLIC_BASE + "index2.php", auth=False))

    def specialties(self, f_code: int, *, archived: bool = False) -> list[Specialty]:
        data = {"f_code": str(f_code)}
        if archived:
            data["arc"] = "on"
        html = self._html("POST", PUBLIC_BASE + "index2.php", auth=False, data=data)
        return parsers.parse_specialties(html)

    def semesters(self, spec: int, f_code: int) -> list[Semester]:
        html = self._html("GET", PUBLIC_BASE + "sem2.php", auth=False, params={"spec": spec, "f_code": f_code})
        return parsers.parse_semesters(html)

    def subjects(self, spec: int, sem: int, course: int, spring: bool, z: int = 0, f_code: int = 0) -> list[Subject]:
        params = {
            "spec": spec,
            "sem": sem,
            "course": course,
            "spring": int(spring),
            "z": z,
            "f_code": f_code,
        }
        return parsers.parse_subjects(self._html("GET", PUBLIC_BASE + "subj2.php", auth=False, params=params))

    def subjects_for(self, semester: Semester) -> list[Subject]:
        return self.subjects(semester.spec, semester.sem, semester.course, semester.spring, semester.z, semester.f_code)

    # -- потребує сесії -----------------------------------------------------

    def _cabinet(self) -> str:
        """Головна сторінка кабінету. Без сесії JetIQ перенаправляє на my.vntu.edu.ua."""
        if not self._cookies:
            raise AuthRequired()
        self._throttle()
        try:
            resp = self._http.get(CABINET_URL, cookies=self._cookies, follow_redirects=False)
        except httpx.HTTPError as exc:
            raise JetIQError(f"Не вдалося звернутися до кабінету JetIQ: {exc}") from exc
        if resp.status_code in (301, 302, 303, 307, 308) or parsers.needs_login(resp.text):
            raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
        if resp.status_code >= 400:
            raise JetIQError(f"Кабінет JetIQ відповів HTTP {resp.status_code}")
        return resp.text

    def check_session(self) -> bool:
        try:
            self._cabinet()
        except AuthRequired:
            return False
        return True

    def _authed(self, fn: Callable[[], T]) -> T:
        """Виконує дію з сесією; якщо сесія закінчилась, один раз входить знову зі збереженими даними."""
        try:
            return fn()
        except AuthRequired:
            if not self._auto_relogin:
                raise
            try:
                cookies = session.relogin()
            except session.LoginError as exc:
                raise AuthRequired(f"Автоматичний вхід не вдався: {exc} Виконайте `jetiq login`.") from exc
            if not cookies:
                raise
            self._cookies = cookies
            return fn()

    def _api(self, params: dict[str, Any]) -> Any:
        resp = self._request("GET", API_URL, auth=True, params={**params, "session": self._cookies.get("PHPSESSID", "")})
        text = resp.text.strip()
        if not text or text.startswith("<") or parsers.needs_login(text):
            raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise JetIQError("JetIQ API повернув не JSON.") from exc
        if isinstance(data, dict) and str(data.get("session", "")).lower().startswith("wrong"):
            raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
        return data

    def profile(self) -> dict[str, Any]:
        """Короткий профіль студента, отриманий під час входу (група, курс, семестр, кафедра)."""
        return session.load_state().get("profile", {})

    def journals(self) -> list[Journal]:
        """Журнали успішності: дисципліни поточного семестру з card_id і формою контролю."""
        def run() -> list[Journal]:
            data = self._api({"action": "journ_list"})
            items = list(data.values()) if isinstance(data, dict) else list(data or [])
            return [
                Journal(
                    card_id=int(i.get("card_id")),
                    subject=str(i.get("subject", "")),
                    sem=_maybe_int(i.get("sem")),
                    teacher=str(i.get("t_name", "")),
                    control_form=str(i.get("f_control", "")),
                    scale=_maybe_int(i.get("scale")),
                )
                for i in items
                if isinstance(i, dict) and i.get("card_id") is not None
            ]
        return self._authed(run)

    def messages(self) -> list[dict[str, Any]]:
        """Повідомлення в JetIQ (лише читання): текст, від кого, чи від викладача, час."""
        def run() -> list[dict[str, Any]]:
            data = self._api({"get_mess": 1})
            items = list(data.values()) if isinstance(data, dict) else list(data or [])
            return [
                {
                    "id": i.get("msg_id"),
                    "from_id": i.get("id_from"),
                    "from_teacher": str(i.get("is_t_from")) == "1",
                    "time": i.get("time"),
                    "body": parsers.html_to_text(i.get("body") or ""),
                }
                for i in items
                if isinstance(i, dict)
            ]
        return self._authed(run)

    def file_express(self) -> FileExpress:
        """Файл-Експрес: усі файли, надіслані викладачам, зі статусом і відповіддю викладача."""
        def run() -> FileExpress:
            resp = self._request("GET", FILE_EXPRESS_URL, auth=True, follow_redirects=False)
            if resp.status_code in (301, 302, 303, 307, 308) or parsers.needs_login(resp.text):
                raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
            return parsers.parse_file_express(resp.text)
        return self._authed(run)

    def submission_report(self, subject: str | None = None) -> list[dict[str, Any]]:
        """Що здано по кожній поточній дисципліні: роботи за типами й номерами, статуси, пропущені номери.

        JetIQ не публікує перелік обов'язкових робіт, тому «пропущені» означає номери, яких немає
        між 1 і найбільшим надісланим номером того самого типу.
        """
        fe = self.file_express()
        names = fe.subjects or sorted({u.subject for u in fe.uploads})
        if subject:
            q = subject.lower()
            names = [n for n in names if q in n.lower()]
        return [_subject_report(name, [u for u in fe.uploads if u.subject == name]) for name in names]

    def find_teachers(self, query: str) -> list[dict[str, str]]:
        """Пошук викладачів у Файл-Експресі за прізвищем (>=3 символи) або числовим ID."""
        q = query.strip()
        if not q:
            raise JetIQError("Вкажіть прізвище (>=3 символи) або числовий ID викладача.")
        is_num = q.isdigit()
        if not is_num and len(q) < 3:
            raise JetIQError("Запит для пошуку викладача має містити щонайменше 3 символи.")
        payload = {"n": "1", "getlnm": q} if is_num else {"getlnm": q}
        url = urljoin(FILE_EXPRESS_URL, "login.php")

        def run() -> list[dict[str, str]]:
            resp = self._request("POST", url, data=payload, auth=True, follow_redirects=False)
            if resp.status_code in (301, 302, 303, 307, 308) or parsers.needs_login(resp.text):
                raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
            try:
                data = resp.json()
            except ValueError:
                return []
            if not isinstance(data, list):
                return []
            return [
                {"id": str(item["id"]), "name": str(item["t_name"]).strip()}
                for item in data
                if isinstance(item, dict) and item.get("id") and item.get("t_name")
            ]

        return self._authed(run)

    def send_file_express(
        self,
        file_path: str | Path,
        teacher: str | int,
        *,
        subject: str | None = None,
        work_type: str = "other",
        work_num: int | None = None,
        title: str | None = None,
        allow_duplicate: bool = False,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """Надсилає файл викладачеві через Файл-Експрес (або готує перевірку при dry_run=True)."""
        path = Path(file_path).expanduser()
        if not path.exists() or not path.is_file():
            raise JetIQError(f"Файл не знайдено: {path}")
        size = path.stat().st_size
        if size <= 0:
            raise JetIQError(f"Файл порожній: {path}")
        if size > MAX_UPLOAD_BYTES:
            raise JetIQError(f"Файл перевищує ліміт 64 МБ ({size} байт): {path}")

        if work_num is not None and not (1 <= work_num <= 16):
            raise JetIQError(f"Номер роботи має бути від 1 до 16, отримано: {work_num}")

        fe = self.file_express()
        wtype_code, wtype_label = _resolve_work_type(work_type, fe.work_type_codes or WORK_TYPE_LABELS)
        subj_id, subj_name = _resolve_subject(subject, fe)
        tid, tname = self._resolve_teacher(str(teacher))
        final_title = _format_upload_title(wtype_code, wtype_label, work_num, subj_name, title)
        if not final_title:
            raise JetIQError("Не вдалося сформувати опис файлу (title): вкажіть предмет, тип роботи або title.")

        duplicates = _find_duplicates(fe.uploads, subj_name, wtype_label, work_num, final_title)
        if duplicates and not allow_duplicate:
            last = duplicates[0]
            raise JetIQError(
                f"Робота вже надсилалась ({last.date}, статус «{last.status}», файл {last.file_name}). "
                "Щоб надіслати повторно, явно вкажіть allow_duplicate=True."
            )

        summary: dict[str, Any] = {
            "dry_run": dry_run,
            "sent": False,
            "teacher": {"id": tid, "name": tname},
            "subject": {"id": subj_id, "name": subj_name or "Інша"},
            "work_type": wtype_code,
            "work_type_label": wtype_label,
            "work_num": work_num,
            "title": final_title,
            "file": {"path": str(path.resolve()), "name": path.name, "size": size},
            "duplicate_override": bool(duplicates and allow_duplicate),
        }
        if dry_run:
            return summary

        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        content = path.read_bytes()
        form_data = {
            "card_id": "0",
            "res_id": "0",
            "tid": "",
            "lid": tid,
            "file_base64": "",
            "file_size": "",
            "file_mime": "",
            "file_name": "",
            "lnm": tname,
            "work_type": wtype_code,
            "work_num": str(work_num) if work_num is not None else "",
            "work_subj": subj_id,
            "title": final_title,
            "new": "Надіслати",
        }
        post_url = urljoin(FILE_EXPRESS_URL, "index.php")
        before_ids = {u.file_id for u in fe.uploads if u.file_id is not None}

        def run() -> FileExpress:
            try:
                resp = self._request(
                    "POST",
                    post_url,
                    data=form_data,
                    files={"myfile": (path.name, content, mime)},
                    headers={"Referer": FILE_EXPRESS_URL},
                    auth=True,
                    follow_redirects=True,
                )
            except JetIQError:
                # Деякі гілки file2teacher/index.php відповідають 403 вже після збереження файлу —
                # звіряємо фактичний список у Файл-Експресі перед тим, як вважати відправку невдалою.
                after_check = self.file_express()
                if any(
                    u.file_id not in before_ids
                    and u.description == final_title
                    and tname.split()[0] in (u.teacher_full or u.teacher)
                    for u in after_check.uploads
                ):
                    return after_check
                raise
            if parsers.needs_login(resp.text):
                raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
            if "table-bordered" in resp.text:
                return parsers.parse_file_express(resp.text)
            return self.file_express()

        after = self._authed(run)
        matched = next(
            (
                u
                for u in after.uploads
                if u.file_id not in before_ids
                and u.description == final_title
                and tname.split()[0] in (u.teacher_full or u.teacher)
            ),
            None,
        )
        if matched is None:
            matched = next(
                (u for u in after.uploads if u.description == final_title and tname.split()[0] in (u.teacher_full or u.teacher)),
                None,
            )
        if matched is None:
            raise JetIQError(
                "Сервер прийняв запит, але новий запис не знайдено у списку Файл-Експресу. "
                "Перевірте my_uploads перед повторною спробою."
            )
        summary["sent"] = True
        summary["upload"] = matched.to_dict()
        return summary

    def _resolve_teacher(self, query: str) -> tuple[str, str]:
        matches = self.find_teachers(query)
        if not matches:
            raise JetIQError(f"Викладача за запитом '{query}' не знайдено.")
        q_low = query.strip().lower()
        exact = [m for m in matches if m["name"].lower() == q_low or m["id"] == query.strip()]
        if len(exact) == 1:
            return exact[0]["id"], exact[0]["name"]
        if len(matches) == 1:
            return matches[0]["id"], matches[0]["name"]
        variants = "; ".join(f"{m['name']} (id={m['id']})" for m in matches[:10])
        raise JetIQError(f"Знайдено кілька викладачів за запитом '{query}': {variants}. Уточніть ПІБ або ID.")

    def _results_page(self) -> str:
        resp = self._request("GET", RESULTS_URL, auth=True, follow_redirects=False)
        if resp.status_code in (301, 302, 303, 307, 308) or parsers.needs_login(resp.text):
            raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
        return resp.text

    def test_results(self) -> list[TestResult]:
        """Усі пройдені тести зі сторінки «Мої результати»: середня оцінка, середній бал, кількість спроб."""
        return self._authed(lambda: parsers.parse_test_results(self._results_page()))

    def test_attempts(self, test_code: str) -> list[TestAttempt]:
        """Окремі спроби одного тесту (дата, оцінка, бали). test_code береться з test_results()."""
        def run() -> list[TestAttempt]:
            href = parsers.find_test_attempts_link(self._results_page(), test_code)
            if href is None:
                return []
            html = self._html("GET", urljoin(RESULTS_URL, href), auth=True)
            return parsers.parse_test_attempts(html)
        return self._authed(run)

    def subject_tests(self, card_id: int) -> list[dict[str, Any]]:
        """Тести з картки дисципліни, зіставлені з моїми результатами: що пройдено, а що ні."""
        card = self.materials(card_id)
        results = {r.test_code: r for r in self.test_results()}
        out: list[dict[str, Any]] = []
        for m in card.materials:
            if m.link_kind != "test" or not m.test_code:
                continue
            r = results.get(m.test_code)
            out.append(
                {
                    "title": m.title,
                    "section": m.section,
                    "test_code": m.test_code,
                    "taken": r is not None and r.attempts > 0,
                    "attempts": r.attempts if r else 0,
                    "interrupted": r.interrupted if r else 0,
                    "avg_grade": r.avg_grade if r else None,
                    "avg_score": r.avg_score if r else None,
                }
            )
        return out

    def markbook(self) -> Any:
        """Залікова книжка: підсумкові оцінки за попередні семестри (як віддає JetIQ)."""
        return self._authed(lambda: self._api({"markbook": 1}))

    def journal(self, card_id: int) -> dict[str, Any]:
        """Оцінки з дисципліни: бали за модулями, сумарний бал, ECTS, рейтинг (як віддає JetIQ)."""
        return self._authed(lambda: self._api({"action": "journ_view", "card_id": card_id}))

    def my_subjects(self) -> list[Subject]:
        """Дисципліни студента (посилання «Матеріали моїх дисциплін» з кабінету)."""
        def run() -> list[Subject]:
            link = parsers.find_my_subjects_link(self._cabinet(), CABINET_URL)
            if link is None:
                raise JetIQError("У кабінеті не знайдено посилання «Матеріали моїх дисциплін».")
            return parsers.parse_subjects(self._html("GET", link, auth=True))
        return self._authed(run)

    def materials(self, card_id: int) -> SubjectCard:
        url = AUTH_BASE + "by2.php"

        def run() -> SubjectCard:
            html = self._html("GET", url, auth=True, params={"card_id": card_id})
            return parsers.parse_subject_card(html, card_id, base_url=url)
        return self._authed(run)

    def download(self, url: str, dest_dir: str | Path = ".", *, overwrite: bool = False) -> Path:
        """Завантажує файл матеріалу. `url` береться з Material.url після materials()."""
        return self._authed(lambda: self._download(url, dest_dir, overwrite=overwrite))

    def resolve_material_url(self, url: str) -> dict[str, Any]:
        """Розкриває посилання read_url.php у кінцевий URL (без завантаження зовнішнього ресурсу)."""
        parsed = urlparse(url)
        if parsed.hostname not in {"iq.vntu.edu.ua", "jetiq.vntu.edu.ua"} or "read_url.php" not in parsed.path:
            return {"url": url, "resolved_url": url, "kind": "direct"}

        def run() -> dict[str, Any]:
            resp = self._request("GET", url, auth=True, follow_redirects=False)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location") or ""
                if not loc:
                    raise JetIQError("JetIQ повернув порожній редірект для read_url.php.")
                target = urljoin(url, loc)
                if parsers.needs_login(resp.text):
                    raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
                return {"url": url, "resolved_url": target, "kind": "redirect"}
            if parsers.needs_login(resp.text):
                raise AuthRequired("Сесія JetIQ недійсна або закінчилась.")
            text = parsers.html_to_text(resp.text)
            return {"url": url, "resolved_url": url, "kind": "html", "text": text[:1000]}

        return self._authed(run)

    def _download(self, url: str, dest_dir: str | Path, *, overwrite: bool) -> Path:
        parsed = urlparse(url)
        if parsed.hostname not in {"iq.vntu.edu.ua", "jetiq.vntu.edu.ua"} or "getfile.php" not in parsed.path:
            raise JetIQError("Завантажувати можна лише посилання getfile.php з JetIQ, отримані через materials().")
        if not self._cookies:
            raise AuthRequired()
        dest = Path(dest_dir)
        dest.mkdir(parents=True, exist_ok=True)
        self._throttle()
        with self._http.stream("GET", url, cookies=self._cookies) as resp:
            if resp.status_code >= 400:
                raise JetIQError(f"JetIQ відповів HTTP {resp.status_code} на завантаження файлу")
            ctype = resp.headers.get("content-type", "")
            if ctype.startswith("text/html"):
                body = resp.read().decode(resp.encoding or "utf-8", errors="replace")
                if parsers.needs_login(body):
                    raise AuthRequired("Сесія JetIQ недійсна або закінчилась. Повторіть `jetiq login`.")
                raise JetIQError("Замість файлу JetIQ повернув HTML-сторінку.")
            name = _filename(resp.headers.get("content-disposition"), url)
            target = dest / name
            if target.exists() and not overwrite:
                raise FileExistsError(f"Файл уже існує: {target}")
            tmp = target.with_name(target.name + ".part")
            with open(tmp, "wb") as fh:
                for chunk in resp.iter_bytes():
                    fh.write(chunk)
            tmp.replace(target)
        return target


def _date_key(value: str) -> tuple[int, ...]:
    m = re.match(r"(\d\d)\.(\d\d)\.(\d{4})\s+(\d\d):(\d\d)", value)
    if not m:
        return (0,)
    d, mo, y, h, mi = map(int, m.groups())
    return (y, mo, d, h, mi)


def _subject_report(name: str, uploads: list[Upload]) -> dict[str, Any]:
    # Роботи з номером групуються за номером; без номера — за темою з приписки (або описом).
    by_type: dict[str, dict[int | str, list[Upload]]] = {}
    for u in uploads:
        key: int | str = u.work_num if u.work_num is not None else (u.note or u.description)
        by_type.setdefault(u.work_type or "Інше", {}).setdefault(key, []).append(u)
    works: list[dict[str, Any]] = []
    missing: dict[str, list[int]] = {}
    for wtype, groups in by_type.items():
        numbers = sorted(n for n in groups if isinstance(n, int))
        if numbers:
            gaps = [n for n in range(1, numbers[-1] + 1) if n not in groups]
            if gaps:
                missing[wtype] = gaps
        for key, items in sorted(groups.items(), key=lambda kv: (not isinstance(kv[0], int), str(kv[0]).zfill(4))):
            items.sort(key=lambda u: _date_key(u.date))
            last = items[-1]
            works.append(
                {
                    "type": wtype,
                    "num": key if isinstance(key, int) else None,
                    "status": last.status,
                    "teacher_response": last.teacher_response,
                    "last_sent": last.date,
                    "attempts": len(items),
                    "file": last.file_name,
                    "note": last.note,
                }
            )
    statuses = [w["status"] for w in works]
    return {
        "subject": name,
        "uploads": len(uploads),
        "works": works,
        "read": statuses.count("Прочитаний"),
        "waiting": statuses.count("Надісланий"),
        "rejected": [w for w in works if w["status"] == "Відхилений"],
        "missing_numbers": missing,
        "nothing_sent": not uploads,
    }


def _resolve_work_type(work_type: str, available: dict[str, str]) -> tuple[str, str]:
    q = (work_type or "other").strip()
    q_low = q.lower()
    if q_low in available:
        return q_low, available[q_low]
    for code, label in available.items():
        if label.lower() == q_low or q_low in label.lower():
            return code, label
    variants = ", ".join(f"{k} ({v})" for k, v in available.items())
    raise JetIQError(f"Невідомий тип роботи '{work_type}'. Доступні: {variants}")


def _resolve_subject(subject: str | None, fe: FileExpress) -> tuple[str, str]:
    if not subject or not subject.strip():
        return "-1", ""
    q = subject.strip()
    if q == "-1" or q.lower() == "інша":
        return "-1", ""
    for name, sid in fe.subject_ids.items():
        if sid == q or name.lower() == q.lower():
            return sid, name
    q_low = q.lower()
    matches = [(name, fe.subject_ids.get(name, "-1")) for name in fe.subjects if q_low in name.lower()]
    if len(matches) == 1:
        return matches[0][1], matches[0][0]
    if len(matches) > 1:
        names = ", ".join(m[0] for m in matches)
        raise JetIQError(f"Запит '{subject}' збігається з кількома дисциплінами: {names}")
    avail = ", ".join(fe.subjects) if fe.subjects else "список порожній"
    raise JetIQError(f"Дисципліну '{subject}' не знайдено серед поточних: {avail}")


def _format_upload_title(
    work_type_code: str,
    work_type_label: str,
    work_num: int | None,
    subject_name: str,
    custom_title: str | None = None,
) -> str:
    if custom_title and custom_title.strip():
        return custom_title.strip()
    no_num = "kurs" in work_type_code or "referate" in work_type_code
    title = ""
    if work_type_code != "other":
        title = work_type_label
        if work_num is not None and not no_num:
            title += f" {work_num}"
    if subject_name:
        if title:
            title += f" - {subject_name}"
        else:
            title = f"Файл з предмету: {subject_name}"
    return title


def _find_duplicates(
    uploads: list[Upload],
    subject_name: str,
    work_type_label: str,
    work_num: int | None,
    title: str,
) -> list[Upload]:
    active = [u for u in uploads if u.status != "Відхилений"]
    if subject_name and work_num is not None:
        return [
            u
            for u in active
            if u.subject == subject_name and u.work_type == work_type_label and u.work_num == work_num
        ]
    return [u for u in active if u.description == title]


def _filename(disposition: str | None, url: str) -> str:
    name = None
    if disposition:
        m = re.search(r"filename\*\s*=\s*[^']*''([^;]+)", disposition)
        if m:
            name = unquote(m.group(1))
        else:
            m = re.search(r'filename\s*=\s*"?([^";]+)"?', disposition)
            if m:
                name = m.group(1)
    if not name:
        q = parse_qs(urlparse(url).query)
        name = (q.get("fname") or [None])[0] or Path(urlparse(url).path).name or "material"
    name = Path(name.replace("\\", "/")).name.strip() or "material"
    return re.sub(r'[<>:"|?*\x00-\x1f]', "_", name)
