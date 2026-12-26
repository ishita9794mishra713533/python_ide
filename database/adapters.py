"""Database Adapters (Module 7): SQLite (built-in), MySQL, PostgreSQL & Supabase via SQLAlchemy."""

from __future__ import annotations

import importlib.util
import sqlite3
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Tuple


class DatabaseAdapter(ABC):
    """Common interface for database-specific adapters."""

    @abstractmethod
    def connect(self, target: str) -> Tuple[bool, str]: ...

    @abstractmethod
    def get_schema(self) -> Dict[str, List[Dict[str, Any]]]: ...

    @abstractmethod
    def get_foreign_keys(self) -> List[Tuple[str, str, str, str]]: ...

    @abstractmethod
    def execute_query(self, sql: str) -> Tuple[bool, List[str], List[tuple], str]: ...

    @abstractmethod
    def disconnect(self) -> None: ...


class SQLiteAdapter(DatabaseAdapter):
    """Built-in SQLite adapter (zero external dependencies)."""

    def __init__(self):
        self.conn: sqlite3.Connection | None = None
        self.db_path: str = ""

    def connect(self, target: str) -> Tuple[bool, str]:
        try:
            self.disconnect()
            self.conn = sqlite3.connect(target)
            self.db_path = target
            return True, f"Connected to SQLite: {Path(target).name}"
        except Exception as e:
            return False, str(e)

    def get_schema(self) -> Dict[str, List[Dict[str, Any]]]:
        if not self.conn:
            return {}
        out: Dict[str, List[Dict[str, Any]]] = {}
        rows = self.conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()
        for (tbl,) in rows:
            cols = self.conn.execute(f'PRAGMA table_info("{tbl}")').fetchall()
            out[tbl] = [{"name": c[1], "type": c[2], "pk": bool(c[5]), "notnull": bool(c[3])} for c in cols]
        return out

    def get_foreign_keys(self) -> List[Tuple[str, str, str, str]]:
        """Return list of (src_table, src_col, dst_table, dst_col)."""
        if not self.conn:
            return []
        fks: List[Tuple[str, str, str, str]] = []
        for tbl in self.get_schema().keys():
            for row in self.conn.execute(f'PRAGMA foreign_key_list("{tbl}")').fetchall():
                fks.append((tbl, row[3], row[2], row[4]))
        return fks

    def execute_query(self, sql: str) -> Tuple[bool, List[str], List[tuple], str]:
        if not self.conn:
            return False, [], [], "Not connected."
        try:
            cur = self.conn.execute(sql)
            if cur.description:
                cols = [d[0] for d in cur.description]
                return True, cols, cur.fetchall(), "OK"
            self.conn.commit()
            return True, [], [], f"Affected {cur.rowcount} row(s)."
        except Exception as e:
            return False, [], [], str(e)

    def disconnect(self) -> None:
        if self.conn:
            self.conn.close()
        self.conn = None
        self.db_path = ""


class SQLAlchemyAdapter(DatabaseAdapter):
    """Adapter for MySQL, PostgreSQL, and Supabase Postgres via SQLAlchemy."""

    SUPPORTED_DIALECTS = {
        "mysql": "mysql+pymysql://user:pass@localhost:3306/dbname",
        "postgresql": "postgresql+psycopg2://user:pass@localhost:5432/dbname",
        "supabase": "postgresql+psycopg2://postgres:pass@db.<ref>.supabase.co:5432/postgres?sslmode=require",
    }

    def __init__(self):
        self.engine = None

    def connect(self, target: str) -> Tuple[bool, str]:
        if importlib.util.find_spec("sqlalchemy") is None:
            return False, "SQLAlchemy not installed (pip install sqlalchemy)."
        try:
            from sqlalchemy import create_engine, text

            eng = create_engine(target, pool_pre_ping=True)
            with eng.connect() as conn:
                conn.execute(text("SELECT 1"))
            self.engine = eng
            return True, "Connected via SQLAlchemy."
        except Exception as e:
            return False, str(e)

    def get_schema(self) -> Dict[str, List[Dict[str, Any]]]:
        if not self.engine:
            return {}
        from sqlalchemy import inspect

        insp = inspect(self.engine)
        out: Dict[str, List[Dict[str, Any]]] = {}
        for tbl in insp.get_table_names():
            pks = set(insp.get_pk_constraint(tbl).get("constrained_columns", []))
            out[tbl] = [{"name": c["name"], "type": str(c["type"]), "pk": c["name"] in pks, "notnull": not c.get("nullable", True)} for c in insp.get_columns(tbl)]
        return out

    def get_foreign_keys(self) -> List[Tuple[str, str, str, str]]:
        if not self.engine:
            return []
        from sqlalchemy import inspect

        insp = inspect(self.engine)
        fks: List[Tuple[str, str, str, str]] = []
        for tbl in insp.get_table_names():
            for fk in insp.get_foreign_keys(tbl):
                for lc, rc in zip(fk.get("constrained_columns", []), fk.get("referred_columns", [])):
                    fks.append((tbl, lc, fk.get("referred_table", ""), rc))
        return fks

    def execute_query(self, sql: str) -> Tuple[bool, List[str], List[tuple], str]:
        if not self.engine:
            return False, [], [], "Not connected."
        from sqlalchemy import text

        try:
            with self.engine.begin() as conn:
                res = conn.execute(text(sql))
                if res.returns_rows:
                    return True, list(res.keys()), [tuple(r) for r in res.fetchall()], "OK"
                return True, [], [], f"Affected {res.rowcount} row(s)."
        except Exception as e:
            return False, [], [], str(e)

    def disconnect(self) -> None:
        if self.engine:
            self.engine.dispose()
        self.engine = None


def nl_to_sql_offline(question: str, schema: Dict[str, List[Dict[str, Any]]]) -> str:
    """Fast rule-based Natural Language -> SQL helper when no LLM key is active."""
    low = question.lower().strip()
    tables = list(schema.keys())
    target = next((t for t in tables if t.lower() in low), tables[0] if tables else "your_table")
    if any(w in low for w in ("count", "how many", "total")):
        return f'SELECT COUNT(*) AS total FROM "{target}";'
    if "schema" in low or "columns" in low:
        cols = ", ".join(c["name"] for c in schema.get(target, []))
        return f"-- Columns in {target}: {cols or '(none)'}\nSELECT * FROM \"{target}\" LIMIT 10;"
    if "delete" in low:
        return f'-- Review WHERE clause carefully before executing!\nDELETE FROM "{target}" WHERE id = 1;'
    if "create" in low:
        return f'CREATE TABLE IF NOT EXISTS "{target}" (\n    id INTEGER PRIMARY KEY AUTOINCREMENT,\n    name TEXT NOT NULL\n);'
    return f'SELECT * FROM "{target}" LIMIT 25;'
