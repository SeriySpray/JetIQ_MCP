"""Структури даних, які повертає JetIQ MCP."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class _Base:
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class Faculty(_Base):
    f_code: int
    name: str


@dataclass
class Specialty(_Base):
    spec: int
    f_code: int
    code: str
    abbr: str
    name: str
    groups: list[str] = field(default_factory=list)
    resources_full_time: int | None = None
    resources_part_time: int | None = None


@dataclass
class Semester(_Base):
    spec: int
    f_code: int
    sem: int
    course: int
    spring: bool
    z: int
    study_form: str
    title: str
    subjects_count: int | None = None


@dataclass
class Teacher(_Base):
    name: str
    teacher_id: int | None = None
    depart_id: int | None = None


@dataclass
class Subject(_Base):
    card_id: int
    name: str
    teachers: list[Teacher] = field(default_factory=list)
    department: str = ""
    group: str = "основні"


@dataclass
class Material(_Base):
    code: str
    title: str
    section: str = ""
    authors: str = ""
    type: str = ""
    kind: str = ""
    date: str = ""
    rating: int | None = None
    url: str | None = None
    """Повне посилання для завантаження (getfile.php) або перегляду (read_url.php)."""
    link_kind: str | None = None
    """'file' для getfile.php, 'url' для read_url.php, 'test' для тесту, None якщо посилання немає."""
    test_code: str | None = None
    """Код тесту (для link_kind == 'test'), за ним зіставляються результати з test_results()."""


@dataclass
class Journal(_Base):
    card_id: int
    subject: str
    sem: int | None = None
    teacher: str = ""
    control_form: str = ""
    scale: int | None = None


@dataclass
class Upload(_Base):
    """Файл, надісланий викладачеві через Файл-Експрес."""

    date: str
    description: str
    subject: str
    work_type: str = ""
    work_num: int | None = None
    note: str = ""
    teacher: str = ""
    teacher_full: str = ""
    file_name: str = ""
    file_id: int | None = None
    size: str = ""
    status: str = ""
    """«Прочитаний», «Надісланий» (ще не переглянутий) або «Відхилений»."""
    teacher_response: str = ""


@dataclass
class FileExpress(_Base):
    subjects: list[str]
    """Поточні дисципліни студента зі списку у формі надсилання."""
    work_types: list[str]
    uploads: list[Upload]
    subject_ids: dict[str, str] = field(default_factory=dict)
    """Відповідність «назва дисципліни -> value з select[name=work_subj]»."""
    work_type_codes: dict[str, str] = field(default_factory=dict)
    """Відповідність «код типу (lab, pract, ...) -> назва з select[name=work_type]»."""


@dataclass
class TestResult(_Base):
    """Підсумок по одному тесту зі сторінки «Мої результати»."""

    title: str
    test_code: str
    avg_grade: float | None = None
    """Середня оцінка за 5-бальною шкалою по всіх спробах."""
    avg_score: float | None = None
    """Середній бал зі 100."""
    attempts: int = 0
    interrupted: int = 0


@dataclass
class TestAttempt(_Base):
    date: str
    grade: float | None = None
    score: float | None = None
    """Бали зі 100. IP-адресу спроби свідомо не зберігаємо."""


@dataclass
class SubjectCard(_Base):
    card_id: int
    title: str
    info: str
    teachers: list[str]
    materials: list[Material]
