"""Database initialisation CLI.

    python -m app.utils.init_db            # migrate to latest schema + seed (idempotent)
    python -m app.utils.init_db --reset    # drop the SQLite file first, then migrate + seed
"""
from __future__ import annotations

import argparse
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.core.config import BACKEND_DIR, settings


def migrate() -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(cfg, "head")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--reset", action="store_true", help="delete the SQLite database before initialising")
    ap.add_argument("--no-history", action="store_true", help="do not pre-run templates to populate history")
    args = ap.parse_args()
    url = settings.database_url
    if args.reset and url.startswith("sqlite:///"):
        db_file = Path(url[len("sqlite:///"):])
        from app.core.database import engine

        engine.dispose()
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(db_file) + suffix)
            if p.exists():
                p.unlink()
        print(f"Removed {db_file}")
    print("Applying migrations ...")
    migrate()
    print("Seeding metadata, users, sample CLMS data and demo templates ...")
    from app.core.database import SessionLocal
    from app.utils.seed import seed_all

    with SessionLocal() as db:
        seed_all(db, with_history=not args.no_history)
    print("Done. Log in with admin / Admin@123")


if __name__ == "__main__":
    main()
