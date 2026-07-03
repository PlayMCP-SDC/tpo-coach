"""이미지 생성 매니페스트 빌더 — style×season 셀 균형 표본 + 라벨 조인 + 프롬프트.

clothing.db 에서 셀(style 23 × season 3)당 최대 N행을 뽑고, 행 id 로
K-Fashion 라벨 JSON 을 조인해 슬롯별 색상·프린트·넥라인·핏을 병합한 뒤
Z-Image-Turbo 용 영어 프롬프트와 16색 정규화 컬럼을 담은 CSV 를 만든다.

사용:
  python3 scripts/build_gen_manifest.py [--per-cell 33] [--out .../manifest.csv]
"""

from __future__ import annotations

import argparse
import collections
import csv
import glob
import hashlib
import json
import os
import random
import sqlite3
import sys

DB = os.path.join(
    os.path.dirname(__file__), "..", "src", "playmcp_server", "data", "clothing.db"
)
LABEL_ROOTS = [
    "/Users/doo._.hyun/Study/Project/DressUp/014.KFashion/01.데이터/1.Training/라벨링데이터_modify/라벨링데이터",
    "/Users/doo._.hyun/Study/Project/DressUp/014.KFashion/01.데이터/2.Validation/라벨링데이터_modify/라벨링데이터",
    "/Users/doo._.hyun/Study/Project/DressUp/New_sample/라벨링데이터",
]
DEFAULT_OUT = "/Users/doo._.hyun/Study/Project/DressUp/Ai-image/manifest.csv"

# 봄가을을 먼저 순회 — 겸용 행이 많아 늦게 돌면 "이미 확보됨"으로 계산돼
# 봄가을 귀속(중립 프롬프트) 행이 거의 안 생긴다. 간절기 룩이 풀의 중심이 되도록.
SEASON_FIT_COLS = {
    "봄가을": "springfall_fit",
    "여름": "summer_fit",
    "겨울": "winter_fit",
}
SEASON_EN = {"여름": "lightweight summer", "겨울": "warm winter", "봄가을": ""}

STYLE_EN = {
    "레트로": "retro vintage", "로맨틱": "romantic", "리조트": "resort wear",
    "매니시": "mannish tailored", "모던": "modern minimal",
    "밀리터리": "military inspired", "섹시": "bodycon chic",
    "소피스트케이티드": "sophisticated elegant", "스트리트": "streetwear",
    "스포티": "sporty athleisure", "아방가르드": "avant-garde",
    "오리엔탈": "oriental fusion",
    "웨스턴": "western", "젠더리스": "genderless unisex", "컨트리": "country rustic",
    "클래식": "classic formal", "키치": "kitsch playful", "톰보이": "tomboy casual",
    "펑크": "punk", "페미닌": "feminine", "프레피": "preppy",
    "히피": "bohemian hippie", "힙합": "hip-hop baggy",
    # DB 표기 변형
    "키치/키덜트": "kitsch playful",
}

CAT_EN = {
    "티셔츠": "t-shirt", "블라우스": "blouse", "니트웨어": "knit sweater",
    "셔츠": "button-up shirt", "탑": "top", "후드티": "hoodie", "브라탑": "bra top",
    "팬츠": "trousers", "청바지": "jeans", "스커트": "skirt",
    "래깅스": "leggings", "조거팬츠": "jogger pants",
    "재킷": "jacket", "가디건": "cardigan", "코트": "coat", "베스트": "vest",
    "점퍼": "bomber jumper", "패딩": "puffer jacket", "짚업": "zip-up jacket",
    "드레스": "dress", "점프수트": "jumpsuit",
}
LEN_EN = {
    "크롭": "cropped", "노멀": "", "롱": "long", "하프": "half-length",
    "미니": "mini", "미디": "midi", "니렝스": "knee-length",
    "발목": "ankle-length", "맥시": "maxi",
}
SLEEVE_EN = {
    "긴팔": "long-sleeve", "반팔": "short-sleeve", "7부소매": "three-quarter-sleeve",
    "민소매": "sleeveless", "캡": "cap-sleeve", "없음": "",
}
# '우븐'은 직역(woven) 시 라탄 짜임으로 오해석 → 생략
MAT_EN = {
    "우븐": "", "저지": "jersey", "니트": "knitted", "시폰": "chiffon",
    "린넨": "linen", "실크": "silk", "울/캐시미어": "wool", "레이스": "lace",
    "데님": "denim", "플리스": "fleece", "헤어 니트": "fuzzy knit",
    "가죽": "leather", "스웨이드": "suede", "코듀로이": "corduroy",
    "벨벳": "velvet", "트위드": "tweed", "패딩": "padded", "무스탕": "shearling",
    "비닐/PVC": "glossy vinyl", "네오프렌": "neoprene", "자카드": "jacquard",
    "메시": "mesh", "퍼": "fur",
}
COLOR_EN = {
    "화이트": "white", "블랙": "black", "그레이": "grey", "실버": "silver grey",
    "네이비": "navy", "블루": "blue", "스카이블루": "sky blue", "민트": "mint",
    "그린": "green", "카키": "khaki", "옐로우": "yellow", "골드": "gold",
    "오렌지": "orange", "레드": "red", "와인": "burgundy", "핑크": "pink",
    "라벤더": "lavender", "퍼플": "purple", "브라운": "brown", "베이지": "beige",
    "네온": "neon green",
}
# 라벨 색 → 우리 16색 (DB 컬럼용 정규화)
COLOR_16 = {
    "화이트": "흰색", "블랙": "검정", "그레이": "회색", "실버": "회색",
    "네이비": "남색", "블루": "파랑", "스카이블루": "하늘색", "민트": "청록",
    "그린": "초록", "카키": "카키", "옐로우": "노랑", "골드": "노랑",
    "오렌지": "주황", "레드": "빨강", "와인": "빨강", "핑크": "분홍",
    "라벤더": "보라", "퍼플": "보라", "브라운": "갈색", "베이지": "베이지",
    "네온": "초록",
}
PRINT_EN = {
    "무지": "", "체크": "check pattern", "스트라이프": "striped", "도트": "polka dot",
    "플로럴": "floral print", "호피": "leopard print", "그래픽": "graphic print",
    "레터링": "lettering print", "카무플라쥬": "camouflage", "페이즐리": "paisley",
    "아가일": "argyle", "그라데이션": "gradient", "타이다이": "tie-dye",
    "지브라": "zebra print", "깅엄": "gingham", "하운즈 투스": "houndstooth",
    "뱀피": "snake print", "지그재그": "zigzag pattern", "믹스": "mixed print",
}
NECK_EN = {
    "라운드넥": "crew neck", "브이넥": "v-neck", "유넥": "u-neck",
    "홀터넥": "halter neck", "오프숄더": "off-shoulder", "원 숄더": "one-shoulder",
    "스퀘어넥": "square neck", "터틀넥": "turtleneck", "보트넥": "boat neck",
    "노카라": "collarless", "후드": "hooded", "스위트하트": "sweetheart neckline",
}
FIT_EN = {
    "노멀": "", "타이트": "slim-fit", "루즈": "loose-fit", "오버사이즈": "oversized",
    "스키니": "skinny", "와이드": "wide-leg", "벨보텀": "bell-bottom", "배기": "baggy",
}

FEMALE_MARKERS = {"드레스", "스커트", "블라우스", "브라탑", "점프수트"}
SLOTS = (("상의", "top"), ("하의", "bottom"), ("아우터", "outer"), ("원피스", "dress"))


def find_label(obj):
    """라벨 JSON 트리에서 '라벨링' dict 를 찾는다."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == "라벨링":
                return v
            r = find_label(v)
            if r is not None:
                return r
    return None


def build_label_index() -> dict[str, str]:
    idx: dict[str, str] = {}
    for root in LABEL_ROOTS:
        for p in glob.glob(os.path.join(root, "*", "*.json")):
            idx.setdefault(os.path.splitext(os.path.basename(p))[0], p)
    return idx


def slot_attrs(lab: dict, ko_slot: str) -> dict:
    v = lab.get(ko_slot) if lab else None
    if isinstance(v, list) and v and isinstance(v[0], dict) and v[0]:
        return v[0]
    return {}


def _one(val) -> str | None:
    """라벨 값이 list 면 첫 항목."""
    if isinstance(val, list):
        return val[0] if val else None
    return val


def piece(db_cat, db_len, db_sleeve, db_mat, attrs) -> str | None:
    """슬롯 1개 → 프롬프트 조각. DB 필드 우선, 라벨로 색·프린트·넥라인·핏 보강."""
    if not db_cat:
        return None
    color = attrs.get("색상")
    sub = attrs.get("서브색상")
    words = [
        COLOR_EN.get(color, ""),
        FIT_EN.get(_one(attrs.get("핏")) or "", ""),
        LEN_EN.get(db_len or "", ""),
        SLEEVE_EN.get(db_sleeve or "", ""),
    ]
    for m in (db_mat or "").split(","):
        words.append(MAT_EN.get(m.strip(), ""))
    words.append(PRINT_EN.get(_one(attrs.get("프린트")) or "", ""))
    words.append(CAT_EN.get(db_cat, db_cat))
    neck = NECK_EN.get(attrs.get("넥라인") or "", "")
    out = " ".join(w for w in words if w)
    if neck:
        out += f" with {neck}"
    if sub and sub in COLOR_EN:
        out += f", {COLOR_EN[sub]} accents"
    return out


def build_prompt(row, lab, season: str, gender: str, view: str) -> str:
    pieces = [
        piece(
            row[f"{col}_category"],
            row[f"{col}_length"],
            None if col == "bottom" else row[f"{col}_sleeve"],
            row[f"{col}_material"],
            slot_attrs(lab, ko),
        )
        for ko, col in SLOTS
    ]
    outfit = ", ".join(p for p in pieces if p)
    style = STYLE_EN.get(row["style"], row["style"])
    season_word = SEASON_EN[season]
    outfit_word = f"{season_word} outfit" if season_word else "outfit"
    model_word = "male model" if gender == "남성" else "female model"
    if view == "front":
        framing = (
            f"single anonymous {model_word}, front view, photo framed from the "
            "neck down to below the shoes, head and face completely out of frame "
            "above the shoulders, the entire outfit fully visible including "
            "footwear, standing pose facing the camera"
        )
    else:
        framing = (
            f"single anonymous {model_word} photographed from behind, "
            "no face visible, standing pose"
        )
    return (
        f"full body fashion lookbook photograph, Korean {style} style "
        f"{outfit_word}: {outfit}. "
        f"{framing}, plain light grey studio background, soft natural lighting, "
        "photorealistic, high detail fabric texture"
    )


def norm16(attrs) -> str:
    c = attrs.get("색상")
    return COLOR_16.get(c, "") if c else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-cell", type=int, default=33)
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    print("라벨 인덱스 구축 중...", file=sys.stderr)
    label_idx = build_label_index()
    print(f"라벨 파일 {len(label_idx):,}개 인덱싱", file=sys.stderr)

    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    styles = [
        r[0]
        for r in con.execute("SELECT DISTINCT style FROM outfits ORDER BY style")
    ]

    def look_signature(row, lab) -> tuple:
        """같은 룩의 중복 촬영컷 판별용 — 스타일+카테고리+색상+프린트만 본다.

        K-Fashion 은 동일 코디를 여러 컷(연속 id)으로 담는데, 컷마다 세부
        주석(기장·소매·핏)이 미세하게 달라 정밀 비교로는 못 걸러낸다. 룩의
        시각적 정체성을 결정하는 거친 속성만 비교한다 — 다른 룩이 약간
        과하게 합쳐질 수 있으나 유사 이미지 중복 생성보다 낫다.
        """
        db_part = tuple(
            row[k] for k in (
                "style", "top_category", "bottom_category",
                "outer_category", "dress_category",
            )
        )
        lab_part = tuple(
            (COLOR_16.get(a.get("색상") or "", None), str(_one(a.get("프린트"))))
            for a in (slot_attrs(lab, s) for s, _ in SLOTS)
        )
        return db_part + lab_part

    def row_colors(row, lab) -> list[str]:
        """행의 슬롯별 16색 목록 (존재 슬롯만)."""
        out = []
        for ko_slot, col in SLOTS:
            if row[f"{col}_category"]:
                c = norm16(slot_attrs(lab, ko_slot))
                if c:
                    out.append(c)
        return out

    picked: dict[str, dict] = {}  # id -> {row, lab, season(첫 셀)}
    seen_sigs: set[tuple] = set()
    color_counts: collections.Counter = collections.Counter()  # 색 가중 표본용
    rng = random.Random(42)
    for style in styles:
        for season, fit_col in SEASON_FIT_COLS.items():
            # 이미 뽑힌 행 중 이 셀을 만족하는 수를 센다
            have = sum(
                1 for p in picked.values()
                if p["row"]["style"] == style
                and p["row"][fit_col] and p["row"][fit_col] >= 1
            )
            need = args.per_cell - have
            if need <= 0:
                continue
            # 겨울은 후보 조회부터 아우터 룩 우선 — 셀 내 아우터 풀 자체가
            # 작으면 취득 단계 쿼터(75%)가 폴백돼 버리기 때문.
            outer_first = ", (outer_category IS NULL)" if season == "겨울" else ""
            rows = con.execute(
                f"SELECT * FROM outfits WHERE style=? AND deleted_at IS NULL "
                f"AND is_complete=1 AND {fit_col}>=1 "
                f"ORDER BY ({fit_col}<>1){outer_first}, RANDOM() LIMIT ?",
                (style, need * 10),  # 색 선택 여지 + 라벨 누락 대비 여유 표본
            ).fetchall()
            # 후보의 라벨을 읽고 (fit 1군 우선, 희소색 점수 내림차순) 정렬
            candidates = []
            for row in rows:
                if row["id"] in picked or row["id"] not in label_idx:
                    continue
                try:
                    with open(label_idx[row["id"]]) as lf:
                        lab = find_label(json.load(lf)) or {}
                except (OSError, json.JSONDecodeError):
                    continue
                candidates.append((row, lab))
            fit1 = [c for c in candidates if c[0][fit_col] == 1]
            fit2 = [c for c in candidates if c[0][fit_col] != 1]
            taken = 0
            taken_outer = 0
            # 겨울 셀은 아우터 룩 최소 75% — 니트 단독 룩(실내룩)이 절반을
            # 차지하는 원본 분포를 겨울 룩북 감각으로 보정한다.
            outer_ratio = 0.75 if season == "겨울" else 0.0
            for group in (fit1, fit2):
                while group and taken < need:
                    pool = group
                    if outer_ratio and taken_outer < outer_ratio * (taken + 1):
                        outer_pool = [c for c in group if c[0]["outer_category"]]
                        if outer_pool:
                            pool = outer_pool
                    # 덜 뽑힌 색을 포함한 룩 우선 (동적 가중 → 분포가 스스로 펴짐)
                    pool.sort(
                        key=lambda c: sum(
                            1.0 / (1 + color_counts[col]) for col in row_colors(*c)
                        ) + rng.random() * 1e-6,
                        reverse=True,
                    )
                    row, lab = pool[0]
                    group.remove(pool[0])
                    sig = look_signature(row, lab)
                    if sig in seen_sigs:
                        continue
                    seen_sigs.add(sig)
                    picked[row["id"]] = {"row": row, "lab": lab, "season": season}
                    color_counts.update(row_colors(row, lab))
                    taken += 1
                    if row["outer_category"]:
                        taken_outer += 1

    print(f"표본 {len(picked):,}행 선정", file=sys.stderr)

    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    n_female = n_male = n_dup = 0
    seen_prompts: set[str] = set()
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "id", "style", "substyle", "season", "gender", "view",
            "top_color", "bottom_color", "outer_color", "dress_color",
            "seed", "filename", "prompt",
        ])
        for oid, p in sorted(picked.items()):
            row = p["row"]
            lab = p["lab"]
            cats = {row["top_category"], row["bottom_category"], row["dress_category"]}
            if cats & FEMALE_MARKERS:
                gender = "여성"
            else:
                gender = "남성" if (n_male <= n_female) else "여성"
            if gender == "남성":
                n_male += 1
            else:
                n_female += 1
            view = "front"
            prompt = build_prompt(row, lab, p["season"], gender, view)
            if prompt in seen_prompts:  # 어휘 병합('우븐' 생략 등) 잔여 중복 차단
                n_dup += 1
                continue
            seen_prompts.add(prompt)
            seed = int(hashlib.sha256(oid.encode()).hexdigest()[:8], 16)
            w.writerow([
                oid, row["style"], row["substyle"], p["season"], gender, view,
                norm16(slot_attrs(lab, "상의")), norm16(slot_attrs(lab, "하의")),
                norm16(slot_attrs(lab, "아우터")), norm16(slot_attrs(lab, "원피스")),
                seed, f"{row['style']}/{p['season']}/{gender}_{view}_{oid}.png", prompt,
            ])
    print(
        f"완료 → {args.out} "
        f"(여성 {n_female} / 남성 {n_male}, 프롬프트 중복 제외 {n_dup})",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
