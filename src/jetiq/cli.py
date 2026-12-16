"""Командний рядок: `jetiq <команда>`. Результат друкується як JSON."""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from . import session
from .client import AuthRequired, JetIQClient, JetIQError


def _out(data: Any) -> None:
    if isinstance(data, list):
        data = [d.to_dict() if hasattr(d, "to_dict") else d for d in data]
    elif hasattr(data, "to_dict"):
        data = data.to_dict()
    json.dump(data, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


def _err(msg: str) -> None:
    print(msg, file=sys.stderr)


# -- вхід ----------------------------------------------------------------------

def _cmd_login(args: argparse.Namespace) -> int:
    import getpass

    login = args.login or os.environ.get("JETIQ_LOGIN")
    password = os.environ.get("JETIQ_PASSWORD") if args.password_env else None
    if not sys.stdin.isatty() and (not login or not password):
        _err(
            "Для введення пароля потрібен інтерактивний термінал. Запустіть `jetiq login` у Terminal\n"
            "або задайте JETIQ_LOGIN і JETIQ_PASSWORD та використайте `jetiq login --password-env`."
        )
        return 2
    if not login:
        login = input("Логін JetIQ: ").strip()
    if not password:
        password = getpass.getpass("Пароль JetIQ (введення приховане): ")
    if not login or not password:
        _err("Логін і пароль обов'язкові.")
        return 2
    remember = args.remember
    if remember is None and sys.stdin.isatty():
        answer = input("Зберегти пароль у системному сховищі (Keychain), щоб агент входив сам, коли сесія закінчиться? [Y/n] ")
        remember = answer.strip().lower() not in {"n", "no", "ні", "н"}
    try:
        state = session.login_and_save(login, password, remember=bool(remember))
    except session.LoginError as exc:
        _err(f"Помилка входу: {exc}")
        return 2
    profile = state.get("profile", {})
    who = profile.get("u_name") or login
    group = profile.get("gr_name") or ""
    _err(f"Вхід виконано: {who} {group}".rstrip())
    if state.get("remember"):
        _err("Пароль збережено в системному сховищі. Сесія оновлюватиметься автоматично.")
    elif remember:
        _err("Не вдалося зберегти пароль (немає keyring). Коли сесія закінчиться, повторіть `jetiq login`.")
    return 0


def _cmd_logout(_: argparse.Namespace) -> int:
    state = session.load_state()
    session.forget_password(state.get("login", ""))
    removed = session.clear_state()
    _err("Сесію і збережений пароль видалено." if removed else "Збереженої сесії немає.")
    return 0


def _cmd_status(_: argparse.Namespace) -> int:
    state = session.load_state()
    with JetIQClient() as client:
        if not client.has_session and session.stored_credentials() is None:
            _err("Сесії немає. Виконайте `jetiq login`.")
            return 2
        try:
            client.journals()
            ok = True
        except AuthRequired:
            ok = False
    auto = "так" if session.stored_credentials() else "ні"
    _err(f"Сесія: {'активна' if ok else 'недійсна'}. Користувач: {state.get('login', '-')}. Автоматичний повторний вхід: {auto}.")
    return 0 if ok else 2


# -- розбір аргументів ---------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="jetiq", description="Навчальні матеріали та журнали JetIQ (ВНТУ) з командного рядка.")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("login", help="увійти логіном і паролем JetIQ")
    s.add_argument("--login", help="логін JetIQ (інакше буде запит)")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--remember", dest="remember", action="store_true", default=None, help="зберегти пароль у Keychain")
    g.add_argument("--no-remember", dest="remember", action="store_false", help="не зберігати пароль")
    s.add_argument("--password-env", action="store_true", help="взяти пароль зі змінної JETIQ_PASSWORD")
    s.set_defaults(func=_cmd_login, local=True)

    s = sub.add_parser("status", help="перевірити сесію")
    s.set_defaults(func=_cmd_status, local=True)

    s = sub.add_parser("logout", help="видалити сесію і збережений пароль")
    s.set_defaults(func=_cmd_logout, local=True)

    s = sub.add_parser("profile", help="мій профіль (група, курс, семестр)")
    s.set_defaults(func=lambda a, c: _out(c.profile()))

    s = sub.add_parser("journals", help="мої дисципліни з журналами успішності")
    s.set_defaults(func=lambda a, c: _out(c.journals()))

    s = sub.add_parser("grades", help="оцінки з дисципліни")
    s.add_argument("card_id", type=int)
    s.set_defaults(func=lambda a, c: _out(c.journal(a.card_id)))

    s = sub.add_parser("uploads", help="Файл-Експрес: усі надіслані мною файли зі статусами")
    s.add_argument("--subject", help="фільтр за частиною назви дисципліни")
    s.set_defaults(func=_cmd_uploads)

    s = sub.add_parser("report", help="що здано і що ні по кожній поточній дисципліні")
    s.add_argument("--subject", help="фільтр за частиною назви дисципліни")
    s.set_defaults(func=lambda a, c: _out(c.submission_report(a.subject)))

    s = sub.add_parser("teachers", help="пошук викладачів у Файл-Експресі за прізвищем або ID")
    s.add_argument("query", help="прізвище (>=3 символи) або числовий ID")
    s.set_defaults(func=lambda a, c: _out(c.find_teachers(a.query)))

    s = sub.add_parser("send", help="надіслати роботу викладачеві через Файл-Експрес (за замовчуванням dry-run)")
    s.add_argument("file", help="шлях до локального файлу (< 64 МБ)")
    s.add_argument("--teacher", required=True, help="ПІБ, частина прізвища або ID викладача")
    s.add_argument("--subject", help="назва або частина назви дисципліни")
    s.add_argument("--type", dest="work_type", default="other", help="тип роботи: lab, pract, kurs-p, kurs-r, referate, other")
    s.add_argument("--num", type=int, help="номер роботи (1..16)")
    s.add_argument("--title", help="власний опис файлу замість автоматичного")
    s.add_argument("--allow-duplicate", action="store_true", help="дозволити повторне надсилання тієї самої роботи")
    s.add_argument("--confirm", action="store_true", help="виконати реальне надсилання (без цього лише перевірка)")
    s.set_defaults(func=_cmd_send)

    s = sub.add_parser("tests", help="мої результати тестування: середня оцінка, бал, спроби")
    s.add_argument("--search", help="фільтр за частиною назви тесту")
    s.set_defaults(func=lambda a, c: _out([r for r in c.test_results() if not a.search or a.search.lower() in r.title.lower()]))

    s = sub.add_parser("test-attempts", help="окремі спроби одного тесту")
    s.add_argument("test_code", help="код тесту з `jetiq tests`, напр. z_p1019n16")
    s.set_defaults(func=lambda a, c: _out(c.test_attempts(a.test_code)))

    s = sub.add_parser("subject-tests", help="тести дисципліни: які пройдено, а які ні")
    s.add_argument("card_id", type=int)
    s.set_defaults(func=lambda a, c: _out(c.subject_tests(a.card_id)))

    s = sub.add_parser("messages", help="мої повідомлення (лише читання)")
    s.set_defaults(func=lambda a, c: _out(c.messages()))

    s = sub.add_parser("markbook", help="залікова книжка")
    s.set_defaults(func=lambda a, c: _out(c.markbook()))

    s = sub.add_parser("faculties", help="список факультетів")
    s.set_defaults(func=lambda a, c: _out(c.faculties()))

    s = sub.add_parser("specialties", help="спеціальності факультету")
    s.add_argument("f_code", type=int)
    s.add_argument("--archived", action="store_true")
    s.set_defaults(func=lambda a, c: _out(c.specialties(a.f_code, archived=a.archived)))

    s = sub.add_parser("semesters", help="семестри спеціальності")
    s.add_argument("spec", type=int)
    s.add_argument("f_code", type=int)
    s.set_defaults(func=lambda a, c: _out(c.semesters(a.spec, a.f_code)))

    s = sub.add_parser("subjects", help="дисципліни семестру")
    s.add_argument("spec", type=int)
    s.add_argument("sem", type=int)
    s.add_argument("course", type=int)
    s.add_argument("--spring", action="store_true", help="весняний семестр")
    s.add_argument("--z", type=int, default=0, help="0 бакалаври, 1 заочники, 2 магістри")
    s.add_argument("--f-code", type=int, default=0)
    s.set_defaults(func=lambda a, c: _out(c.subjects(a.spec, a.sem, a.course, a.spring, a.z, a.f_code)))

    s = sub.add_parser("my-subjects", help="мої дисципліни з матеріалами")
    s.set_defaults(func=lambda a, c: _out(c.my_subjects()))

    s = sub.add_parser("materials", help="матеріали дисципліни")
    s.add_argument("card_id", type=int)
    s.set_defaults(func=lambda a, c: _out(c.materials(a.card_id)))

    s = sub.add_parser("download", help="завантажити матеріал")
    s.add_argument("card_id", type=int)
    s.add_argument("code", help="код матеріалу з `jetiq materials`")
    s.add_argument("-o", "--out", default=".", help="папка для збереження")
    s.add_argument("--overwrite", action="store_true")
    s.set_defaults(func=_cmd_download)
    return p


def _cmd_uploads(args: argparse.Namespace, client: JetIQClient) -> None:
    fe = client.file_express()
    uploads = fe.uploads
    if args.subject:
        q = args.subject.lower()
        uploads = [u for u in uploads if q in u.subject.lower()]
    _out(uploads)


def _cmd_send(args: argparse.Namespace, client: JetIQClient) -> None:
    _out(
        client.send_file_express(
            args.file,
            args.teacher,
            subject=args.subject,
            work_type=args.work_type,
            work_num=args.num,
            title=args.title,
            allow_duplicate=args.allow_duplicate,
            dry_run=not args.confirm,
        )
    )


def _cmd_download(args: argparse.Namespace, client: JetIQClient) -> None:
    card = client.materials(args.card_id)
    match = next((m for m in card.materials if m.code == args.code), None)
    if match is None:
        raise JetIQError(f"Матеріал {args.code} не знайдено в дисципліні {args.card_id}.")
    target_url = match.url
    if match.link_kind == "url" and match.url and "read_url.php" in match.url:
        info = client.resolve_material_url(match.url)
        resolved = info["resolved_url"]
        if "getfile.php" in resolved:
            target_url = resolved
        else:
            _out({"code": match.code, "title": match.title, "url": match.url, "resolved_url": resolved, "note": "це посилання, а не файл"})
            return
    elif match.link_kind != "file" or not match.url:
        _out({"code": match.code, "title": match.title, "url": match.url, "note": "це посилання, а не файл"})
        return
    path = client.download(target_url, args.out, overwrite=args.overwrite)
    _out({"code": match.code, "title": match.title, "path": str(path), "size": path.stat().st_size})


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if getattr(args, "local", False):
            return args.func(args)
        with JetIQClient() as client:
            args.func(args, client)
        return 0
    except (JetIQError, FileExistsError, ValueError) as exc:
        _err(f"Помилка: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
