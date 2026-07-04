"""도구·저장소가 공유하는 경량 타입."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Outfit:
    """K-Fashion 셋업(코디) 한 건. 부위별 카테고리·기장은 없으면 None."""

    id: str
    image_url: str
    style: str
    substyle: str | None = None
    top_category: str | None = None
    top_length: str | None = None
    top_sleeve: str | None = None
    top_material: str | None = None
    top_warmth: str | None = None
    bottom_category: str | None = None
    bottom_length: str | None = None
    bottom_material: str | None = None
    bottom_warmth: str | None = None
    outer_category: str | None = None
    outer_length: str | None = None
    outer_sleeve: str | None = None
    outer_material: str | None = None
    outer_warmth: str | None = None
    dress_category: str | None = None
    dress_length: str | None = None
    dress_sleeve: str | None = None
    dress_material: str | None = None
    dress_warmth: str | None = None
    gender: str | None = None
    top_color: str | None = None
    bottom_color: str | None = None
    outer_color: str | None = None
    dress_color: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    deleted_at: str | None = None


@dataclass(frozen=True)
class ClothingItem:
    """개별 의류 한 점 (AI-Hub 71501). 없는 값은 None."""

    id: str
    name: str
    category: str
    gender: str
    subcategory: str | None = None
    color: str | None = None
    colors: str | None = None
    label_color: str | None = None
    season: str | None = None
    length: str | None = None
    shot: str | None = None
    image_url: str | None = None
    src_path: str | None = None
    width: int | None = None
    height: int | None = None
    source: str | None = None
    created_at: str | None = None
    updated_at: str | None = None
    deleted_at: str | None = None
