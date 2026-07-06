"""셋업(코디) 저장소.

도구는 OutfitRepository Protocol 에만 의존한다(백엔드 교체 가능).
지금은 SQLiteOutfitRepository 하나만 구현한다(하나의 read-only db 파일).
soft delete: deleted_at 이 NULL 인 활성 행만 조회한다.
"""

from __future__ import annotations

import os
import sqlite3
from itertools import zip_longest
from pathlib import Path
from typing import Protocol

from playmcp_server.db.season import SEASONS, season_order_by
from playmcp_server.db.season_fit import SEASON_FIT_COLS
from playmcp_server.models import ClothingItem, Outfit

# 한국어 계절 → clothing_items.season 저장값 (build_items.SEASON_MAP 와 동일 값,
# 이쪽은 season.py 의 한국어 계절 키(SEASONS)로 조회하므로 별도 매핑을 둔다).
_SEASON_DB: dict[str, str] = {
    "봄가을": "spring_fall", "여름": "summer", "겨울": "winter",
}


class OutfitRepository(Protocol):
    """셋업 조회 인터페이스."""

    def get_outfit(self, outfit_id: str) -> Outfit | None: ...

    def find_outfits(
        self,
        *,
        style: str | None = None,
        substyle: str | None = None,
        category: str | None = None,
        limit: int = 20,
    ) -> list[Outfit]: ...

    def sample_outfits(
        self,
        *,
        style: str,
        n: int,
        season: str | None = None,
        gender: str | None = None,
    ) -> list[Outfit]: ...

    def find_bottoms(
        self,
        colors: list[str],
        *,
        gender: str | None = None,
        season: str | None = None,
        limit: int = 5,
    ) -> list[ClothingItem]: ...

    def find_tops(
        self,
        colors: list[str],
        *,
        gender: str | None = None,
        season: str | None = None,
        limit: int = 5,
    ) -> list[ClothingItem]: ...


def _outfit(row: sqlite3.Row) -> Outfit:
    # 신규 5컬럼(gender/부위별 색)은 구 DB(마이그레이션 전)에 없을 수 있어 방어적 접근.
    keys = row.keys()
    return Outfit(
        id=row["id"],
        image_url=row["image_url"],
        style=row["style"],
        substyle=row["substyle"],
        top_category=row["top_category"],
        top_length=row["top_length"],
        top_sleeve=row["top_sleeve"],
        top_material=row["top_material"],
        top_warmth=row["top_warmth"],
        bottom_category=row["bottom_category"],
        bottom_length=row["bottom_length"],
        bottom_material=row["bottom_material"],
        bottom_warmth=row["bottom_warmth"],
        outer_category=row["outer_category"],
        outer_length=row["outer_length"],
        outer_sleeve=row["outer_sleeve"],
        outer_material=row["outer_material"],
        outer_warmth=row["outer_warmth"],
        dress_category=row["dress_category"],
        dress_length=row["dress_length"],
        dress_sleeve=row["dress_sleeve"],
        dress_material=row["dress_material"],
        dress_warmth=row["dress_warmth"],
        gender=row["gender"] if "gender" in keys else None,
        top_color=row["top_color"] if "top_color" in keys else None,
        bottom_color=row["bottom_color"] if "bottom_color" in keys else None,
        outer_color=row["outer_color"] if "outer_color" in keys else None,
        dress_color=row["dress_color"] if "dress_color" in keys else None,
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        deleted_at=row["deleted_at"],
    )


def _item(row: sqlite3.Row) -> ClothingItem:
    return ClothingItem(
        id=row["id"], name=row["name"], category=row["category"],
        gender=row["gender"], subcategory=row["subcategory"],
        color=row["color"], colors=row["colors"], label_color=row["label_color"],
        season=row["season"], length=row["length"], shot=row["shot"],
        image_url=row["image_url"],
        src_path=row["src_path"], width=row["width"], height=row["height"],
        source=row["source"], created_at=row["created_at"],
        updated_at=row["updated_at"], deleted_at=row["deleted_at"],
    )


class SQLiteOutfitRepository:
    """SQLite 기반 구현. 주어진 연결을 그대로 쓴다 (outfits + clothing_items)."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        conn.row_factory = sqlite3.Row
        self._conn = conn

    def get_item(self, item_id: str) -> ClothingItem | None:
        row = self._conn.execute(
            "SELECT * FROM clothing_items WHERE id = ? AND deleted_at IS NULL",
            (item_id,),
        ).fetchone()
        return _item(row) if row else None

    def _find_by_category_and_colors(
        self,
        category: str,
        colors: list[str],
        *,
        gender: str | None = None,
        season: str | None = None,
        limit: int = 5,
    ) -> list[ClothingItem]:
        """색 목록에 맞는 category 의류를 색별 라운드로빈으로 반환(다양성 확보).

        colors 순서대로 색당 무작위 표본을 뽑아 인터리브한다 → 한 색이 독점하지
        않고 여러 색이 골고루 섞인다. gender 는 '남성'|'여성' 일 때만 필터('공용' 포함).
        season 은 유효한 한국어 계절(SEASONS)일 때만 필터(그 외엔 필터 없음 —
        하위 호환).
        """
        if not colors or limit <= 0:
            return []
        season_db = _SEASON_DB.get(season) if season in SEASONS else None
        pools: list[list[ClothingItem]] = []
        for c in colors:
            where = ["category = ?", "deleted_at IS NULL", "color = ?"]
            params: list[object] = [category, c]
            if gender in ("남성", "여성"):
                where.append("gender IN (?, '공용')")
                params.append(gender)
            if season_db:
                where.append("season = ?")
                params.append(season_db)
            sql = (
                "SELECT * FROM clothing_items WHERE "
                + " AND ".join(where)
                + " ORDER BY RANDOM() LIMIT ?"
            )
            params.append(limit)
            pools.append([_item(r) for r in self._conn.execute(sql, params)])
        out: list[ClothingItem] = [
            it for grp in zip_longest(*pools) for it in grp if it is not None
        ]
        return out[:limit]

    def find_bottoms(
        self,
        colors: list[str],
        *,
        gender: str | None = None,
        season: str | None = None,
        limit: int = 5,
    ) -> list[ClothingItem]:
        """색 목록에 맞는 하의를 색별 라운드로빈으로 반환(다양성 확보)."""
        return self._find_by_category_and_colors(
            "bottom", colors, gender=gender, season=season, limit=limit
        )

    def find_tops(
        self,
        colors: list[str],
        *,
        gender: str | None = None,
        season: str | None = None,
        limit: int = 5,
    ) -> list[ClothingItem]:
        """색 목록에 맞는 상의를 색별 라운드로빈으로 반환(다양성 확보)."""
        return self._find_by_category_and_colors(
            "top", colors, gender=gender, season=season, limit=limit
        )

    def get_outfit(self, outfit_id: str) -> Outfit | None:
        row = self._conn.execute(
            "SELECT * FROM outfits WHERE id = ? AND deleted_at IS NULL",
            (outfit_id,),
        ).fetchone()
        return _outfit(row) if row else None

    def find_outfits(
        self,
        *,
        style: str | None = None,
        substyle: str | None = None,
        category: str | None = None,
        limit: int = 20,
    ) -> list[Outfit]:
        where = ["deleted_at IS NULL"]
        params: list[object] = []
        if style is not None:
            where.append("style = ?")
            params.append(style)
        if substyle is not None:
            where.append("substyle = ?")
            params.append(substyle)
        if category is not None:
            # 카테고리는 부위별 컬럼에 흩어져 있어 4개 중 하나라도 일치하면 포함.
            where.append(
                "(top_category = ? OR bottom_category = ? "
                "OR outer_category = ? OR dress_category = ?)"
            )
            params += [category] * 4
        sql = (
            "SELECT * FROM outfits WHERE "
            + " AND ".join(where)
            + " ORDER BY id LIMIT ?"
        )
        params.append(limit)
        return [_outfit(r) for r in self._conn.execute(sql, params)]

    def sample_outfits(
        self,
        *,
        style: str,
        n: int,
        season: str | None = None,
        gender: str | None = None,
    ) -> list[Outfit]:
        # 완성 코디만 추천(항상). NULL 은 통과 — 실 DB 는 0/1, 테스트 편의.
        where = (
            "style = ? AND deleted_at IS NULL "
            "AND (is_complete IS NULL OR is_complete = 1)"
        )
        params: list[object] = [style]
        if gender in ("남성", "여성"):
            # outfits 엔 clothing_items 의 '공용' 개념이 없어 등호 비교.
            where += " AND gender = ?"
            params.append(gender)
        order = "RANDOM()"
        fit_col = SEASON_FIT_COLS.get(season) if season else None
        if fit_col:
            # 파생된 계절 적합 컬럼(0/1/2)으로 필터, 1군(값 1) 우선.
            where += f" AND {fit_col} >= 1"
            order = f"({fit_col} <> 1)"
            order_expr, op = season_order_by(season)
            if order_expr:
                order += ", " + order_expr
                params.extend(op)
            else:
                order += ", RANDOM()"
        # SQLite 는 음수 LIMIT 을 "무제한"으로 취급 → 방어적 클램프.
        params.append(max(0, n))
        rows = self._conn.execute(
            f"SELECT * FROM outfits WHERE {where} ORDER BY {order} LIMIT ?",
            params,
        )
        return [_outfit(r) for r in rows]


# 기본 DB 경로: 패키지 내부 data/clothing.db. 환경변수로 재정의 가능.
_DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "clothing.db"

_repo: SQLiteOutfitRepository | None = None


def _db_path() -> Path:
    return Path(os.environ.get("CLOTHING_DB_PATH", str(_DEFAULT_DB)))


# SQLite 파일 헤더 매직 (16바이트 헤더 중 앞 15바이트).
_SQLITE_MAGIC = b"SQLite format 3"


def get_repository() -> SQLiteOutfitRepository:
    """프로세스 단위 read-only 저장소 싱글턴을 돌려준다.

    DB 파일이 없거나 SQLite 파일이 아니면 즉시 실패한다(fail-fast).
    후자는 LFS 포인터·손상 다운로드를 첫 쿼리 전에 명확히 잡기 위함.
    """
    global _repo
    if _repo is None:
        path = _db_path()
        if not path.exists():
            raise FileNotFoundError(
                f"outfits DB 가 없습니다: {path}. "
                "`python -m playmcp_server.db.fetch_db` 로 내려받거나 "
                "`python -m playmcp_server.db.build_db --src ...` 로 생성하세요."
            )
        with path.open("rb") as f:
            magic = f.read(len(_SQLITE_MAGIC))
        if magic != _SQLITE_MAGIC:
            raise ValueError(
                f"SQLite DB 가 아닙니다: {path} — LFS 포인터나 손상 다운로드일 "
                "수 있습니다. `python -m playmcp_server.db.fetch_db` 로 다시 "
                "내려받으세요."
            )
        conn = sqlite3.connect(
            f"file:{path}?mode=ro&immutable=1",
            uri=True,
            check_same_thread=False,
        )
        _repo = SQLiteOutfitRepository(conn)
    return _repo


def reset_repository() -> None:
    """싱글턴을 초기화한다(테스트·재로딩용)."""
    global _repo
    if _repo is not None:
        _repo._conn.close()
    _repo = None
