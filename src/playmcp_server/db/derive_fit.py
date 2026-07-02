"""기존 outfits DB 에 계절 적합(fit) 컬럼을 파생한다(멱등).

CLI:  python -m playmcp_server.db.derive_fit [--db <경로>]   # 기본: 동봉 DB

컬럼이 없으면 ALTER TABLE 로 추가하고, 전 행을 db/season_fit.py 규칙으로
갱신한 뒤 조회용 인덱스를 만든다. 완료 후 계절별 0/1/2 분포를 stderr 로
출력한다(빌드타임 감사 지점). 원천 JSON 재파싱은 필요 없다 — 규칙 입력이
전부 기존 컬럼이다.
"""

from __future__ import annotations

import argparse
import logging
import sqlite3
import sys
from pathlib import Path

from playmcp_server.db.season_fit import (
    springfall_fit,
    summer_fit,
    winter_fit,
)

logger = logging.getLogger("playmcp_server.db.derive_fit")

_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "clothing.db"

_FIT_FUNCS = {
    "summer_fit": summer_fit,
    "winter_fit": winter_fit,
    "springfall_fit": springfall_fit,
}

_INDEX_SQL = (
    "CREATE INDEX IF NOT EXISTS idx_outfits_{col} "
    "ON outfits(style, {col}) WHERE deleted_at IS NULL"
)


def derive(conn: sqlite3.Connection) -> dict[str, dict[int, int]]:
    """fit 3컬럼을 추가(없으면)·갱신하고 계절별 값 분포를 돌려준다."""
    conn.row_factory = sqlite3.Row
    have = {r[1] for r in conn.execute("PRAGMA table_info(outfits)")}
    for col in _FIT_FUNCS:
        if col not in have:
            conn.execute(f"ALTER TABLE outfits ADD COLUMN {col} INTEGER")
    updates = [
        (summer_fit(row), winter_fit(row), springfall_fit(row), row["id"])
        for row in conn.execute("SELECT * FROM outfits")
    ]
    conn.executemany(
        "UPDATE outfits SET summer_fit = ?, winter_fit = ?, "
        "springfall_fit = ? WHERE id = ?",
        updates,
    )
    for col in _FIT_FUNCS:
        conn.execute(_INDEX_SQL.format(col=col))
    conn.commit()
    return {
        col: dict(
            conn.execute(
                f"SELECT {col}, COUNT(*) FROM outfits GROUP BY {col}"
            ).fetchall()
        )
        for col in _FIT_FUNCS
    }


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    parser = argparse.ArgumentParser(description="outfits DB 계절 fit 파생")
    parser.add_argument("--db", default=str(_DEFAULT_DB))
    args = parser.parse_args()
    path = Path(args.db)
    if not path.exists():
        raise SystemExit(f"outfits DB 가 없습니다: {path}")
    conn = sqlite3.connect(path)
    try:
        dist = derive(conn)
    finally:
        conn.close()
    for col, d in dist.items():
        logger.info("%s 분포: %s", col, d)


if __name__ == "__main__":
    main()
