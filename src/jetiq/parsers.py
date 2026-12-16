"""Розбір HTML-сторінок JetIQ. Тільки чисті функції: HTML на вході, моделі на виході."""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup, Tag

from .models import (
    FileExpress,
    Faculty,
    Material,
    Semester,
    Specialty,
    Subject,
    SubjectCard,
    Teacher,
    TestAttempt,
    TestResult,
    Upload,
)

LOGIN_MARKERS = ("Потрібна реєстрація", "Реєстрація користувача з Інтернет")

STUDY_FORMS = {0: "бакалаври", 1: "заочники", 2: "магістри"}


def _soup(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, "html.parser")


def _text(node: Tag | None) -> str:
    if node is None:
        return ""
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def _qs(href: str) -> dict[str, str]:
    return {k: v[0] for k, v in parse_qs(urlparse(href).query).items()}


def _int(value: str | None) -> int | None:
    if value is None:
        return None
    m = re.search(r"-?\d+", value)
    return int(m.group()) if m else None


def html_to_text(fragment: str) -> str:
    """Текст повідомлення без HTML-тегів, з переносами рядків."""
    if "<" not in fragment:
        return fragment.strip()
    soup = _soup(fragment)
    for br in soup.find_all("br"):
        br.replace_with("\n")
    return re.sub(r"[ \t]+", " ", soup.get_text()).strip()


def needs_login(html: str) -> bool:
    """JetIQ відповідає HTTP 200 навіть без сесії, тому перевіряємо текст сторінки."""
    return any(marker in html for marker in LOGIN_MARKERS)


def find_my_subjects_link(html: str, base_url: str) -> str | None:
    """Посилання «Матеріали моїх дисциплін» зі сторінки кабінету студента."""
    soup = _soup(html)
    for a in soup.find_all("a", href=re.compile(r"subj2\.php")):
        if "моїх дисциплін" in _text(a).lower():
            return urljoin(base_url, a["href"])
    a = soup.find("a", href=re.compile(r"subj2\.php"))
    return urljoin(base_url, a["href"]) if a else None


WORK_TYPES = ("Лабораторна робота", "Практична робота", "Курсовий проєкт", "Курсова робота", "Реферат", "Інше")
_DESC_RE = re.compile(
    r"^(?P<type>" + "|".join(map(re.escape, WORK_TYPES)) + r")\s*(?P<num>\d+)?\s*-\s*(?P<subject>.+)$"
)


def _split_subject(raw: str, known: list[str]) -> tuple[str, str]:
    """Відділяє назву дисципліни від приписки студента в дужках."""
    raw = raw.replace('\\"', '"').strip()
    for name in sorted(known, key=len, reverse=True):
        if raw.startswith(name):
            return name, raw[len(name):].strip(" ()")
    m = re.match(r"^(.*?)\s*\((.*)\)\s*$", raw)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return raw, ""


def parse_file_express(html: str) -> FileExpress:
    """Сторінка Файл-Експресу: перелік надісланих файлів і поточних дисциплін.

    Посилання на видалення файлів свідомо ігноруються.
    """
    soup = _soup(html)
    subjects: list[str] = []
    subject_ids: dict[str, str] = {}
    sel = soup.find("select", attrs={"name": "work_subj"})
    if sel is not None:
        for opt in sel.find_all("option"):
            name = _text(opt)
            if name and not name.startswith("(") and name != "Інша":
                subjects.append(name)
                val = str(opt.get("value") or "").strip()
                if val:
                    subject_ids[name] = val
    work_types: list[str] = []
    work_type_codes: dict[str, str] = {}
    sel = soup.find("select", attrs={"name": "work_type"})
    if sel is not None:
        for o in sel.find_all("option"):
            label = _text(o)
            if label and not label.startswith("("):
                work_types.append(label)
                code = str(o.get("value") or "").strip()
                if code:
                    work_type_codes[code] = label

    uploads: list[Upload] = []
    table = soup.find("table", class_="table-bordered")
    for tr in table.find_all("tr") if table else []:
        cells = tr.find_all("td", recursive=False)
        if len(cells) < 6:
            continue
        desc_cell = cells[1]
        response = ""
        small = desc_cell.find("small")
        if small is not None:
            response = re.sub(r"^Відповідь викладача:\s*", "", _text(small))
            small.extract()
        description = _text(desc_cell).replace('\\"', '"')
        work_type, work_num, subject_raw = "", None, description
        m = _DESC_RE.match(description)
        if m:
            work_type = m.group("type")
            work_num = int(m.group("num")) if m.group("num") else None
            subject_raw = m.group("subject")
        elif ":" in description:
            work_type, subject_raw = (part.strip() for part in description.split(":", 1))
        # «Презентація з предмету: Політологія (тема)»: тип до двокрапки, тема йде в примітку.
        subject, note = _split_subject(subject_raw, subjects)
        link = tr.find("a", href=re.compile(r"getfile\.php\?id=\d+"))
        file_id = _int(_qs(link["href"]).get("id")) if link else None
        status_icon = tr.find("i", class_="file-status")
        uploads.append(
            Upload(
                date=_text(cells[0]),
                description=description,
                subject=subject,
                work_type=work_type,
                work_num=work_num,
                note=note,
                teacher=_text(cells[2]),
                teacher_full=cells[2].get("title", "") or _text(cells[2]),
                file_name=_text(link) if link else "",
                file_id=file_id,
                size=_text(cells[5]) if len(cells) > 5 else "",
                status=(status_icon.get("title") or status_icon.get("alt") or "") if status_icon else "",
                teacher_response=response,
            )
        )
    return FileExpress(
        subjects=subjects,
        work_types=work_types,
        uploads=uploads,
        subject_ids=subject_ids,
        work_type_codes=work_type_codes,
    )


def parse_faculties(html: str) -> list[Faculty]:
    soup = _soup(html)
    select = soup.find("select", attrs={"name": "f_code"})
    result: list[Faculty] = []
    if select is None:
        return result
    for opt in select.find_all("option"):
        code = _int(opt.get("value"))
        if code is None or code < 0:
            continue
        result.append(Faculty(f_code=code, name=_text(opt).rstrip(". ")))
    return result


def parse_specialties(html: str) -> list[Specialty]:
    soup = _soup(html)
    result: list[Specialty] = []
    for a in soup.find_all("a", href=re.compile(r"sem2\.php\?")):
        row = a.find_parent("tr")
        if row is None:
            continue
        cells = row.find_all("td")
        if len(cells) < 5:
            continue
        q = _qs(a["href"])
        groups = [g.strip() for g in _text(cells[4]).split(",") if g.strip()]
        result.append(
            Specialty(
                spec=int(q["spec"]),
                f_code=int(q.get("f_code", 0)),
                code=_text(cells[1]),
                abbr=_text(cells[2]),
                name=_text(a).rstrip(". "),
                groups=groups,
                resources_full_time=_int(_text(cells[5])) if len(cells) > 5 else None,
                resources_part_time=_int(_text(cells[6])) if len(cells) > 6 else None,
            )
        )
    return result


def parse_semesters(html: str) -> list[Semester]:
    soup = _soup(html)
    result: list[Semester] = []
    for a in soup.find_all("a", href=re.compile(r"subj2\.php\?")):
        q = _qs(a["href"])
        if "sem" not in q or "spec" not in q:
            continue
        count = None
        holder = a.find_parent(class_="brow")
        if holder is not None:
            p = holder.find("p")
            count = _int(_text(p)) if p else None
        z = int(q.get("z", 0))
        result.append(
            Semester(
                spec=int(q["spec"]),
                f_code=int(q.get("f_code", 0)),
                sem=int(q["sem"]),
                course=int(q.get("course", 0)),
                spring=q.get("spring") == "1",
                z=z,
                study_form=STUDY_FORMS.get(z, str(z)),
                title=_text(a),
                subjects_count=count,
            )
        )
    return result


def parse_subjects(html: str) -> list[Subject]:
    soup = _soup(html)
    result: list[Subject] = []
    seen: set[int] = set()
    for a in soup.find_all("a", href=re.compile(r"by2\.php\?card_id=\d+")):
        row = a.find_parent("tr")
        if row is None:
            continue
        card_id = int(_qs(a["href"])["card_id"])
        if card_id in seen:
            continue
        seen.add(card_id)
        cells = row.find_all("td", recursive=False)
        teachers: list[Teacher] = []
        for t in row.find_all("a", href=re.compile(r"mode=teacher")):
            tq = _qs(t["href"])
            teachers.append(
                Teacher(name=_text(t), teacher_id=_int(tq.get("t_id")), depart_id=_int(tq.get("id")))
            )
        # Таблиці розділені заголовком <h4>, наприклад «Інші» (вибіркові дисципліни).
        heading = row.find_previous("h4")
        group = _text(heading).lower() if heading else "основні"
        result.append(
            Subject(
                card_id=card_id,
                name=_text(a).rstrip(". "),
                teachers=teachers,
                department=_text(cells[-1]) if len(cells) >= 4 else "",
                group=group or "основні",
            )
        )
    return result


_LINK_RE = re.compile(r"(getfile\.php|read_url\.php|go2test\.php)")


def _innermost_rows(soup: BeautifulSoup) -> list[Tag]:
    return [tr for tr in soup.find_all("tr") if tr.find("tr") is None]


def parse_subject_card(html: str, card_id: int, base_url: str) -> SubjectCard:
    """Картка дисципліни by2.php: заголовок, викладачі та таблиця матеріалів з розділами."""
    soup = _soup(html)
    title = ""
    for tag in ("h1", "h2", "h3"):
        node = soup.find(tag)
        if node and _text(node):
            title = _text(node)
            break
    if not title and soup.title:
        title = _text(soup.title).removeprefix("ННР:").strip()

    page_text = soup.get_text("\n", strip=True)
    info_match = re.search(r"ID\s*:\s*\d+[^\n]*", page_text)
    info = re.sub(r"\s+", " ", info_match.group()).strip() if info_match else ""

    teachers: list[str] = []
    for a in soup.find_all(onclick=re.compile(r"on_off_a")):
        name = _text(a)
        if name and name not in teachers:
            teachers.append(name)

    materials: list[Material] = []
    section = ""
    for tr in _innermost_rows(soup):
        cells = tr.find_all(["td", "th"], recursive=False)
        if not cells:
            continue
        code = _text(cells[0])
        if not re.fullmatch(r"\d{3,}", code):
            continue
        texts = [_text(c) for c in cells]
        link = cells[1].find("a", href=_LINK_RE) if len(cells) > 1 else None
        is_section = "tl" in (tr.get("class") or []) or (link is None and len(cells) > 1 and cells[1].find("b") is not None)
        if is_section:
            # Рядок-розділ, наприклад «1 КОМУНІКАЦІЇ».
            section = texts[1] if len(texts) > 1 else ""
            continue

        def col(i: int) -> str:
            return texts[i] if len(texts) > i else ""

        url = urljoin(base_url, link["href"]) if link is not None else None
        link_kind = None
        if link is not None:
            href = link["href"]
            link_kind = "test" if "go2test.php" in href else "file" if "getfile.php" in href else "url"
        materials.append(
            Material(
                code=code,
                title=col(1),
                section=section,
                authors=col(3),
                type=col(4).lower(),
                kind=col(5),
                date=col(6),
                rating=_int(col(7)) if col(7) else None,
                url=url,
                link_kind=link_kind,
                test_code=_qs(link["href"]).get("test_code") if link_kind == "test" else None,
            )
        )
    return SubjectCard(card_id=card_id, title=title, info=info, teachers=teachers, materials=materials)


def _num(value: str) -> float | None:
    value = value.strip().replace(",", ".")
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _test_code(ndoc: str) -> str:
    """ndoc має вигляд «11524469~z_p1019n16» або «*z_p823n9»; код тесту — частина з z_p..."""
    m = re.search(r"z_p\d+n\d+", ndoc)
    return m.group(0) if m else ndoc


def _cell(row: Tag, label: str) -> Tag | None:
    return row.find("td", attrs={"data-label": label})


def parse_test_results(html: str) -> list[TestResult]:
    """Таблиця «Результати тестування» на сторінці «Мої результати» (view_srs_log.php)."""
    soup = _soup(html)
    results: list[TestResult] = []
    for tr in soup.find_all("tr"):
        title_td = _cell(tr, "Назва тесту")
        if title_td is None:
            continue
        link = tr.find("a", href=re.compile(r"view_sr_st\.php"))
        code = _test_code(_qs(link["href"]).get("ndoc", "")) if link else ""
        grade, score = _cell(tr, "Сер. оцінка"), _cell(tr, "Сер. бал")
        attempts, interrupted = _cell(tr, "Разів"), _cell(tr, "Перервано")
        results.append(
            TestResult(
                title=_text(title_td),
                test_code=code,
                avg_grade=_num(_text(grade)) if grade else None,
                avg_score=_num(_text(score)) if score else None,
                attempts=_int(_text(attempts)) or 0 if attempts else 0,
                interrupted=_int(_text(interrupted)) or 0 if interrupted else 0,
            )
        )
    return results


def parse_test_attempts(html: str) -> list[TestAttempt]:
    """Сторінка спроб одного тесту (view_sr_st.php). Колонку IP пропускаємо."""
    soup = _soup(html)
    attempts: list[TestAttempt] = []
    for tr in soup.find_all("tr"):
        date = _cell(tr, "Дата/час")
        if date is None:
            continue
        grade, score = _cell(tr, "Оцінка"), _cell(tr, "Балів (100)")
        attempts.append(
            TestAttempt(
                date=_text(date),
                grade=_num(_text(grade)) if grade else None,
                score=_num(_text(score)) if score else None,
            )
        )
    return attempts


def find_test_attempts_link(html: str, test_code: str) -> str | None:
    """Посилання на спроби тесту з «Моїх результатів» (у ньому є службовий login студента)."""
    soup = _soup(html)
    for a in soup.find_all("a", href=re.compile(r"view_sr_st\.php")):
        if _test_code(_qs(a["href"]).get("ndoc", "")) == test_code:
            return a["href"]
    return None
