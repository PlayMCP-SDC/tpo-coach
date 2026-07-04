"""clothing_items → AI 제품샷 생성 매니페스트.

clothing_items 는 category/subcategory/color(16색)/gender 를 이미 갖고 있어
라벨 JSON 조인이 필요 없다. 제품샷은 (category, subcategory, color) 가 같으면
사실상 동일하므로 그 distinct 조합당 1장만 생성한다(수백 장). 각 clothing_items
행은 자기 조합의 대표 이미지를 가리킨다.
"""

from __future__ import annotations

# 16색 한글 → 영어 (키 집합은 color_rules.NAMED_COLORS 와 일치 — 테스트가 강제)
COLOR16_EN: dict[str, str] = {
    "검정": "black", "흰색": "white", "회색": "grey", "남색": "navy",
    "파랑": "blue", "하늘색": "sky blue", "청록": "teal", "초록": "green",
    "카키": "khaki", "노랑": "yellow", "주황": "orange", "빨강": "red",
    "분홍": "pink", "보라": "purple", "갈색": "brown", "베이지": "beige",
}

# subcategory(71501 영문) → 프롬프트용 의류 명사
GARMENT_EN: dict[str, str] = {
    "shirt": "button-up shirt", "t-shirt": "t-shirt", "sweater": "knit sweater",
    "blouse": "blouse", "vest": "vest",
    "pants": "trousers", "skirt": "skirt",
    "coat": "coat", "jacket": "jacket", "jumper": "bomber jacket",
    "cardigan": "cardigan",
    "dress": "dress", "jumpsuit": "jumpsuit",
}


def item_key(category: str, subcategory: str, color: str) -> str:
    """이미지 파일명·R2 키·URL 의 단일 출처. ASCII 안정 키."""
    color_slug = COLOR16_EN[color].replace(" ", "-")
    return f"{category}_{subcategory}_{color_slug}"


def item_prompt(category: str, subcategory: str, color: str) -> str:
    """사람 없는 제품 카탈로그 컷 프롬프트."""
    garment = GARMENT_EN.get(subcategory, subcategory)
    color_en = COLOR16_EN[color]
    return (
        f"product photograph of a single {color_en} {garment}, "
        "isolated on a plain white background, ghost mannequin invisible "
        "mannequin effect, centered, front view, no person, no model, "
        "no face, studio lighting, photorealistic, high detail fabric "
        "texture, e-commerce catalog style"
    )
