"""Regenerate database/schema.sql from the Alembic migrations (offline SQL mode).

Run from backend/ with the project venv:

    .\\venv\\Scripts\\python.exe ..\\database\\generate_schema.py

schema.sql is a reference file for reading and reviews only. The Alembic
migrations in backend/alembic/versions remain the single source of truth.
(Plain `alembic upgrade head --sql > file` is avoided because Windows
PowerShell 5.1 writes redirected output as UTF-16.)
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
TARGET = ROOT / "database" / "schema.sql"
HEADER = (
    "-- HealthGrid database schema (GENERATED - do not edit by hand).\n"
    "-- Source of truth: backend/alembic/versions. Regenerate from backend/ with:\n"
    "--   .\\venv\\Scripts\\python.exe ..\\database\\generate_schema.py\n"
)


def main() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head", "--sql"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if result.returncode != 0:
        sys.exit(f"alembic failed:\n{result.stderr}")
    TARGET.write_text(HEADER + result.stdout, encoding="utf-8", newline="\n")
    print(f"Wrote {TARGET.relative_to(ROOT)} ({len(result.stdout.splitlines())} lines of SQL)")


if __name__ == "__main__":
    main()
