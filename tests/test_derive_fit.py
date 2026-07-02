"""derive_fit — 기존 DB 에 fit 컬럼 파생(멱등) 검증."""

import sqlite3

from playmcp_server.db import derive_fit, schema


def _conn_with(rows: list[dict]) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    schema.init_schema(conn)
    for r in rows:
        cols = {k: v for k, v in r.items() if k != "_id"}
        keys = ["id", "image_url", "style", *cols.keys()]
        ph = ",".join("?" * len(keys))
        conn.execute(
            f"INSERT INTO outfits ({','.join(keys)}) VALUES ({ph})",
            [r["_id"], f"u/{r['_id']}", "모던", *cols.values()],
        )
    conn.commit()
    return conn


def test_derive_populates_fit_columns() -> None:
    conn = _conn_with([
        {"_id": "a", "top_category": "티셔츠", "top_sleeve": "반팔",
         "top_warmth": "시원"},
        {"_id": "b", "outer_category": "패딩"},
    ])
    dist = derive_fit.derive(conn)
    got = dict(conn.execute(
        "SELECT id, summer_fit || winter_fit || springfall_fit FROM outfits"
    ).fetchall())
    # a: 여름 1군 / 겨울 부적합(반팔) / 봄가을 1군
    assert got["a"] == "101"
    # b: 여름 부적합(아우터) / 겨울 적합·2군(아우터, 라벨 결측) / 봄가을 부적합(패딩)
    assert got["b"] == "020"
    assert dist["summer_fit"] == {0: 1, 1: 1}


def test_derive_idempotent() -> None:
    conn = _conn_with([
        {"_id": "a", "top_category": "티셔츠", "top_sleeve": "반팔"},
    ])
    d1 = derive_fit.derive(conn)
    d2 = derive_fit.derive(conn)  # 두 번 실행해도 동일 (ALTER 재시도 없음)
    assert d1 == d2


def test_derive_adds_columns_to_legacy_db() -> None:
    # fit 컬럼이 없는 구버전 스키마에도 ALTER 로 추가된다
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE outfits ("
        "id TEXT PRIMARY KEY, image_url TEXT, style TEXT,"
        "top_category TEXT, top_sleeve TEXT, top_warmth TEXT,"
        "bottom_category TEXT, bottom_warmth TEXT, bottom_length TEXT,"
        "outer_category TEXT, outer_sleeve TEXT, outer_warmth TEXT,"
        "outer_material TEXT,"
        "dress_category TEXT, dress_sleeve TEXT, dress_warmth TEXT,"
        "dress_length TEXT, deleted_at TEXT)"
    )
    conn.execute(
        "INSERT INTO outfits (id, image_url, style, top_category, top_sleeve)"
        " VALUES ('x', 'u/x', '모던', '티셔츠', '반팔')"
    )
    conn.commit()
    derive_fit.derive(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(outfits)")}
    assert {"summer_fit", "winter_fit", "springfall_fit"} <= cols
    row = conn.execute("SELECT summer_fit FROM outfits").fetchone()
    assert row[0] == 2  # 상의 존재 + 보온 결측 → 2군
