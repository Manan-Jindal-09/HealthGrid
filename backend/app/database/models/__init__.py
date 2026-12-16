"""Model registry.

Import every model module here so ``Base.metadata`` knows about all tables.
Alembic's env.py imports this package, which is how autogenerate discovers
new tables. Modules add their models in later stages (users in Stage 2, ...).
"""

from app.database.base import Base

__all__ = ["Base"]
