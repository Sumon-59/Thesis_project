# app/indexer.py
# Lightweight SQLite index for metadata (B-tree-backed).
# Lets you add/query docs by attributes like dtype/age/sex/owner/tags.

from __future__ import annotations
import sqlite3, time, json
from pathlib import Path
from typing import Iterable, List, Optional, Tuple, Dict, Any

DB_PATH = (Path(__file__).resolve().parent.parent / "offchain_index.db").as_posix()

def _conn():
    return sqlite3.connect(DB_PATH)

def init() -> None:
    with _conn() as c:
        c.execute("""
        CREATE TABLE IF NOT EXISTS meta(
            doc_id   TEXT PRIMARY KEY,
            owner    TEXT,
            age      INTEGER,
            sex      TEXT,
            dtype    TEXT,
            tags     TEXT,   -- JSON array string
            created  REAL
        )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_owner ON meta(owner)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_dtype ON meta(dtype)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_age   ON meta(age)")
        c.execute("CREATE INDEX IF NOT EXISTS idx_sex   ON meta(sex)")

def add(doc_id: str, owner: str,
        age: Optional[int] = None,
        sex: Optional[str] = None,
        dtype: Optional[str] = None,
        tags: Optional[Iterable[str]] = None) -> None:
    """
    Upsert a metadata row for doc_id.
    tags: iterable of strings (stored as JSON array)
    """
    tags_json = json.dumps(list(tags) if tags else [])
    with _conn() as c:
        c.execute("""REPLACE INTO meta(doc_id, owner, age, sex, dtype, tags, created)
                     VALUES(?,?,?,?,?,?,?)""",
                  (doc_id, owner, age, sex, dtype, tags_json, time.time()))

def get(doc_id: str) -> Optional[Dict[str, Any]]:
    with _conn() as c:
        row = c.execute("SELECT doc_id, owner, age, sex, dtype, tags, created FROM meta WHERE doc_id=?",
                        (doc_id,)).fetchone()
        if not row: return None
        return {
            "doc_id": row[0], "owner": row[1], "age": row[2], "sex": row[3],
            "dtype": row[4], "tags": json.loads(row[5] or "[]"), "created": row[6]
        }

def delete(doc_id: str) -> None:
    with _conn() as c:
        c.execute("DELETE FROM meta WHERE doc_id=?", (doc_id,))

def search(dtype: Optional[str] = None,
           sex: Optional[str] = None,
           age_min: Optional[int] = None,
           age_max: Optional[int] = None,
           owner: Optional[str] = None,
           tag: Optional[str] = None,
           limit: int = 200) -> List[str]:
    """
    Flexible query builder returning a list of doc_ids that match filters.
    """
    where, params = ["1=1"], []
    if dtype:
        where.append("dtype = ?"); params.append(dtype)
    if sex:
        where.append("sex = ?"); params.append(sex)
    if owner:
        where.append("owner = ?"); params.append(owner)
    if age_min is not None:
        where.append("age >= ?"); params.append(age_min)
    if age_max is not None:
        where.append("age <= ?"); params.append(age_max)
    if tag:
        # simple tag presence check using JSON text
        where.append("tags LIKE ?"); params.append(f'%"{tag}"%')

    sql = f"SELECT doc_id FROM meta WHERE {' AND '.join(where)} ORDER BY created DESC LIMIT ?"
    params.append(limit)
    with _conn() as c:
        return [r[0] for r in c.execute(sql, tuple(params)).fetchall()]

def list_all(limit: int = 100) -> List[Dict[str, Any]]:
    with _conn() as c:
        rows = c.execute("SELECT doc_id, owner, age, sex, dtype, tags, created FROM meta ORDER BY created DESC LIMIT ?",
                         (limit,)).fetchall()
    out = []
    for r in rows:
        out.append({
            "doc_id": r[0], "owner": r[1], "age": r[2], "sex": r[3],
            "dtype": r[4], "tags": json.loads(r[5] or "[]"), "created": r[6]
        })
    return out

# ---------- Self-test ----------
if __name__ == "__main__":
    init()
    add("doc-X", "hospital", age=55, sex="M", dtype="diabetes", tags=["lab", "hba1c"])
    add("doc-Y", "hospital", age=42, sex="F", dtype="cbc", tags=["lab"])
    print("one:", get("doc-X"))
    print("search dtype=diabetes:", search(dtype="diabetes"))
    print("search tag=lab:", search(tag="lab"))
    delete("doc-X"); delete("doc-Y")
    print("indexer self-test OK")
