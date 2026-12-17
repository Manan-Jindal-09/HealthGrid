"""Model registry.

Import every model module here so ``Base.metadata`` knows about all tables.
Alembic's env.py imports this package, which is how autogenerate discovers
new tables. Each stage adds its models here.
"""

from app.database.base import Base
from app.database.models.patient import BloodGroup, Patient, PatientSex
from app.database.models.user import User

__all__ = ["Base", "BloodGroup", "Patient", "PatientSex", "User"]
