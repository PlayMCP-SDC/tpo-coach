"""독립 하의(bottom) 카탈로그 저장소 (`items_bottom.db` / `bottom_items`).

outfits `clothing.db` 와는 완전히 분리된 read-only SQLite 싱글턴이다.
K-Fashion `clothing_items` 를 재사용하지 않는다 — `bottom_items` 는
AI 생성 제품샷을 파일명 규약으로 적재한 독립 카탈로그(source='items-gen').
soft delete: deleted_at 이 NULL 인 활성 행만 조회한다.
"""

from __future__ import annotations

import os
import sqlite3
from itertools import zip_longest
from pathlib import Path

from playmcp_server.db.season import SEASON_DB, SEASONS
from playmcp_server.models import ClothingItem


def _bottom_item(row: sqlite3.Row) -> ClothingItem:
    return ClothingItem(
        id=row["id"], name=row["id"], category=row["category"],
        gender=row["gender"], subcategory=row["subcategory"],
        color=row["color"], colors=None, label_color=None,
        season=row["season"], length=row["length"], shot=None,
        image_url=row["image_url"],
        src_path=None, width=None, height=None,
        source=row["source"], created_at=row["created_at"],
        updated_at=row["updated_at"], deleted_at=row["deleted_at"],
    )


class SQLiteBottomRepository:
    """SQLite 기반 구현. 주어진 연결을 그대로 쓴다(`bottom_items` 전용)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row
        self._conn = conn

    def find_bottoms(
        self,
        colors: list[str],
        *,
        gender: str | None = None,
        limit: int = 5,
        season: str | None = None,
    ) -> list[ClothingItem]:
        """색 목록에 맞는 하의를 색별 라운드로빈으로 반환(다양성 확보).

        colors 순서대로 색당 무작위 표본을 뽑아 인터리브한다 → 한 색이 독점하지
        않고 여러 색이 골고루 섞인다. gender 는 '남성'|'여성' 일 때만 필터
        ('공용' 포함). bottom_items 의 gender 는 '공용'|'여성' 뿐이라
        gender='남성' 은 사실상 '공용'(바지)만 반환한다 — 의도된 동작.
        season 이 주어지면(한글, 예: '여름') SEASON_DB 로 저장값에 매핑해
        season 컬럼(단일값)을 필터한다. None/빈 문자열/미지원 값이면 필터
        없음(기존 동작).
        """
        if not colors or limit <= 0:
            return []
        pools: list[list[ClothingItem]] = []
        for c in colors:
            where = ["deleted_at IS NULL", "color = ?"]
            params: list[object] = [c]
            if gender in ("남성", "여성"):
                where.append("gender IN (?, '공용')")
                params.append(gender)
            if season in SEASONS:
                where.append("season = ?")
                params.append(SEASON_DB[season])
            sql = (
                "SELECT * FROM bottom_items WHERE "
                + " AND ".join(where)
                + " ORDER BY RANDOM() LIMIT ?"
            )
            params.append(limit)
            pools.append([_bottom_item(r) for r in self._conn.execute(sql, params)])
        out: list[ClothingItem] = [
            it for grp in zip_longest(*pools) for it in grp if it is not None
        ]
        return out[:limit]


# 기본 DB 경로: 패키지 내부 data/items_bottom.db. 환경변수로 재정의 가능.
_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "items_bottom.db"

_repo: SQLiteBottomRepository | None = None


def _db_path() -> Path:
    return Path(os.environ.get("BOTTOM_DB_PATH", str(_DEFAULT_DB)))


# SQLite 파일 헤더 매직 (16바이트 헤더 중 앞 15바이트).
_SQLITE_MAGIC = b"SQLite format 3"


def get_bottom_repository() -> SQLiteBottomRepository:
    """프로세스 단위 read-only 하의 저장소 싱글턴을 돌려준다.

    DB 파일이 없거나 SQLite 파일이 아니면 즉시 실패한다(fail-fast).
    후자는 LFS 포인터·손상 다운로드를 첫 쿼리 전에 명확히 잡기 위함.
    """
    global _repo
    if _repo is None:
        path = _db_path()
        if not path.exists():
            raise FileNotFoundError(
                f"bottom DB 가 없습니다: {path}. "
                "`python -m playmcp_server.db.fetch_db "
                "--manifest src/playmcp_server/data/items_bottom_manifest.json "
                "--dest src/playmcp_server/data/items_bottom.db` 로 내려받으세요."
            )
        with path.open("rb") as f:
            magic = f.read(len(_SQLITE_MAGIC))
        if magic != _SQLITE_MAGIC:
            raise ValueError(
                f"SQLite DB 가 아닙니다: {path} — LFS 포인터나 손상 다운로드일 "
                "수 있습니다. `python -m playmcp_server.db.fetch_db "
                "--manifest src/playmcp_server/data/items_bottom_manifest.json "
                "--dest src/playmcp_server/data/items_bottom.db` 로 다시 "
                "내려받으세요."
            )
        conn = sqlite3.connect(
            f"file:{path}?mode=ro&immutable=1",
            uri=True,
            check_same_thread=False,
        )
        _repo = SQLiteBottomRepository(conn)
    return _repo


def reset_bottom_repository() -> None:
    """싱글턴을 초기화한다(테스트·재로딩용)."""
    global _repo
    if _repo is not None:
        _repo._conn.close()
    _repo = None
