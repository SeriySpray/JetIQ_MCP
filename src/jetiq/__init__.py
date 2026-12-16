"""JetIQ MCP: неофіційний клієнт навчальних матеріалів JetIQ (ВНТУ)."""

from .client import AuthRequired, JetIQClient, JetIQError
from .models import Faculty, Journal, Material, Semester, Specialty, Subject, SubjectCard, Teacher

__all__ = [
    "AuthRequired",
    "Faculty",
    "JetIQClient",
    "JetIQError",
    "Journal",
    "Material",
    "Semester",
    "Specialty",
    "Subject",
    "SubjectCard",
    "Teacher",
]
__version__ = "0.1.0"
