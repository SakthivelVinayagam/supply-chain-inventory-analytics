"""SQLAlchemy connection for the local PostgreSQL database."""

import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine


def create_db_engine() -> Engine:
    """Read environment settings, with existing variables taking precedence."""
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    required = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise ValueError(f"Missing database settings: {', '.join(missing)}")
    url = URL.create(
        "postgresql+psycopg2",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        host=os.environ["DB_HOST"],
        port=int(os.environ["DB_PORT"]),
        database=os.environ["DB_NAME"],
        query={"sslmode": os.getenv("DB_SSLMODE", "prefer")},
    )
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 5})
