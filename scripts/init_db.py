"""
Initialize the database: create tables + seed sources.
Usage:
  python scripts/init_db.py           # Create tables only
  python scripts/init_db.py --seed    # Create tables + seed sources
  python scripts/init_db.py --reset   # Drop all + recreate + seed
"""

import asyncio
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import engine, Base, init_db
from core.logging_config import configure_logging, get_logger

configure_logging(debug=True)
log = get_logger("init_db")


async def reset_db() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        log.info("db.tables_dropped")
    await init_db()


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", action="store_true", help="Seed sources after init")
    parser.add_argument("--reset", action="store_true", help="Drop all tables first")
    args = parser.parse_args()

    if args.reset:
        log.info("db.resetting")
        await reset_db()
    else:
        await init_db()

    if args.seed or args.reset:
        log.info("db.seeding_sources")
        from scripts.seed_sources import seed_sources
        await seed_sources()

    log.info("db.init_complete")


if __name__ == "__main__":
    asyncio.run(main())
