"""SQLite 스키마 — K-Fashion 셋업(코디) 레퍼런스.

한 행 = 한 이미지(셋업). 부위(상의/하의/아우터/원피스)별 카테고리·기장을
고정 컬럼으로 담는다(부위당 의류 최대 1개). 개별 의류(garments)는 별도
테이블에 독립 소스로 저장한다.

soft delete: deleted_at 이 NULL 이면 활성 행. 인덱스는 활성 행만 대상으로 한다.
"""

from __future__ import annotations

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS outfits (
    id          TEXT PRIMARY KEY,   -- 이미지 식별자(= 버킷 객체 키 stem, 전역 고유)
    image_url   TEXT NOT NULL,      -- 버킷 공개 URL ("{base}/{id}.jpg")
    style       TEXT NOT NULL,      -- 스타일 (STYLES)
    substyle    TEXT,               -- 서브스타일 (SUBSTYLES)

    -- 구성: 부위별 카테고리 + 기장 + 소매기장 + 소재(원값) + 보온등급(파생).
    -- sleeve 는 상의/아우터/원피스만(하의엔 소매기장 없음).
    top_category    TEXT, top_length    TEXT, top_sleeve  TEXT,
    top_material    TEXT, top_warmth    TEXT,
    bottom_category TEXT, bottom_length TEXT,
    bottom_material TEXT, bottom_warmth TEXT,
    outer_category  TEXT, outer_length  TEXT, outer_sleeve TEXT,
    outer_material  TEXT, outer_warmth  TEXT,
    dress_category  TEXT, dress_length  TEXT, dress_sleeve TEXT,
    dress_material  TEXT, dress_warmth  TEXT,

    is_complete INTEGER,            -- 완성 코디 여부(원피스 or 상의+하의)

    -- AI 생성 이미지 병합 컬럼(manifest 출처). 원본 K-Fashion 행은 NULL.
    gender       TEXT,              -- 남성|여성 (생성 모델 성별)
    top_color    TEXT, bottom_color TEXT,   -- 슬롯별 대표색(우리 16색)
    outer_color  TEXT, dress_color  TEXT,

    -- 계절 적합(파생): 0 부적합 / 1 적합·1군 / 2 적합·2군. NULL = 미파생.
    -- 규칙·값 의미: db/season_fit.py
    summer_fit     INTEGER,
    winter_fit     INTEGER,
    springfall_fit INTEGER,

    created_at  TEXT,               -- 파일 생성일자(JSON)
    updated_at  TEXT,               -- 마지막 변경 시각
    deleted_at  TEXT                -- soft delete (NULL = 활성)
);
CREATE INDEX IF NOT EXISTS idx_outfits_style
  ON outfits(style) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_substyle
  ON outfits(substyle) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_summer_fit
  ON outfits(style, summer_fit) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_winter_fit
  ON outfits(style, winter_fit) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_outfits_springfall_fit
  ON outfits(style, springfall_fit) WHERE deleted_at IS NULL;

-- 개별 의류(garments) — AI-Hub 71501 '의류 통합 데이터'. 한 행 = 옷 1점.
CREATE TABLE IF NOT EXISTS clothing_items (
    id            TEXT PRIMARY KEY,   -- dataset.id (전역 고유)
    name          TEXT NOT NULL,      -- dataset.name (원본 파일 stem)
    category      TEXT NOT NULL,      -- top|bottom|outer|dress
    subcategory   TEXT,               -- shirt|pants|skirt ...
    gender        TEXT NOT NULL,      -- 남성|여성|공용
    color         TEXT,               -- 대표색(라벨 기준 primary, 우리 16색)
    colors        TEXT,               -- 정규화 복합색 ',흰색,파랑,' (LIKE 매칭)
    label_color   TEXT,               -- 원본 라벨색 원문 (예: 'Blue,White')
    season        TEXT,               -- spring_fall|summer|winter | NULL
    length        TEXT,               -- 숏|미디|롱 | NULL (필터용, 종류별 경계 정규화)
    shot          TEXT,               -- wear|front|back
    image_url     TEXT,               -- 버킷 공개 URL 또는 객체 키('{id}.jpg')
    src_path      TEXT,               -- 원천 이미지 상대경로(크롭·업로드용)
    width         INTEGER,
    height        INTEGER,
    source        TEXT,               -- 'k-fashion-71501'
    created_at    TEXT,
    updated_at    TEXT,
    deleted_at    TEXT                 -- soft delete (NULL = 활성)
);
CREATE INDEX IF NOT EXISTS idx_items_cat_color
  ON clothing_items(category, color) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_items_gender
  ON clothing_items(gender) WHERE deleted_at IS NULL;

-- 복합 색상 비율 (task 2). extract_colors 결과. 한 아이템당 N행.
CREATE TABLE IF NOT EXISTS item_colors (
    item_id  TEXT NOT NULL,           -- clothing_items.id
    rank     INTEGER NOT NULL,        -- 1 = 대표 (비율 내림차순)
    hex      TEXT NOT NULL,
    name     TEXT NOT NULL,           -- 우리 16색 이름
    ratio    REAL NOT NULL,           -- 0~1
    PRIMARY KEY (item_id, rank)
);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """주어진 연결에 테이블·인덱스를 생성한다(멱등)."""
    conn.executescript(SCHEMA)
