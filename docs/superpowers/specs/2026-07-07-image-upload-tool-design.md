# 사용자 이미지 업로드 도구 + /upload 페이지 개선 설계

- 날짜: 2026-07-07
- 상태: 승인됨 (브레인스토밍 합의)
- 범위: 텍스트 전용 호스트(카카오톡)에서 사용자가 사진 URL을 얻는 경로를 도구로 노출 + 기존 `/upload` 페이지 가독성 개선
- 범위 밖: R2 영구 업로드 전환(임시 10분 TTL 유지), 업로드 바이너리를 도구로 직접 수신(MCP 제약상 불가), 다중 인스턴스 store

## 1. 배경 · 문제

`recommend_bottoms`/`recommend_tops`는 색이 필요하고, 이미지를 못 보는 호스트는
`extract_color`에 이미지 URL을 넘겨야 한다. 그 URL은 기존 HTTP 라우트
`/upload`(메모리 store, 10분 TTL, streamable-http에서만 마운트)가 발급한다.

문제: **그 `/upload` 페이지 주소를 사용자에게 안내하는 경로가 없다.** 도구·프롬프트·
리소스 어디에도 링크가 노출되지 않아, 텍스트 전용 호스트 사용자는 사진 URL을 얻을
방법이 사실상 없다. 또 기존 `/upload` 페이지는 폼 한 줄 + `<code>` 결과라 투박하다.

## 2. 목표 / 비목표

**목표**: (1) 사용자에게 `/upload` 진입 링크를 안내하는 MCP 도구 추가. (2) `/upload`
페이지를 모바일 우선 · 복사 버튼 포함으로 가독성 개선.

**비목표**: 이미지 바이너리를 도구로 직접 받기(MCP는 JSON 문자열 입력만 — 불가),
영구 저장, 프라이버시 정책 변경(10분 TTL·EXIF 제거·바이트 미로깅 유지).

## 3. 설계

### 3.1 새 도구 `request_image_upload` (`tools/color.py`)

- **입력**: 없음(주입되는 `Context`만). 사용자·LLM이 넘길 인자 없음.
- **반환(정상)**: 마크다운 안내 — 업로드 페이지 링크 `{base}/upload` + 3단계 안내
  (열기 → 사진 업로드 → 나온 링크를 채팅에 붙여넣기 · 약 10분 후 만료).
- **반환(폴백)**: base URL을 못 구하면(로컬 stdio·요청 컨텍스트 없음) — "이 환경에선
  사진 업로드가 지원되지 않으니, 옷의 대표색을 직접 알려주세요(16색 중 하나)."
- **annotations**: `title`, `readOnlyHint=True`, `destructiveHint=False`,
  `idempotentHint=True`, `openWorldHint=False`.
- **description**: 영문, "TPO Coach" 포함, ≤1024자. 용도 = 이미지를 직접 못 보는
  호스트가 사진 색 분석을 위해 업로드 링크를 얻는 것. 이미지를 볼 수 있으면 이 도구
  없이 색을 직접 판단하라는 fallback 성격 명시.
- **등록**: `color.register_tools(mcp)` 안에 추가(같은 이미지-색 흐름, 이미
  `web.upload` import 중). 총 도구 수는 여전히 ≤20.

### 3.2 base URL 해석 — 동적 기본, env override

기본은 요청에서 동적으로 구하고, `PUBLIC_BASE_URL` env가 설정돼 있으면 그것이
동적 결과를 덮어쓴다(override). `web/upload.py`에 순수 함수
`resolve_public_base(request) -> str | None`를 두고 도구가 호출한다. 결정 순서:

1. **env `PUBLIC_BASE_URL`이 있으면 그것**(있을 때만 override — 수동 지정·프록시 교정용).
2. 없으면 **요청 헤더에서 동적 추출**(무설정 기본 경로): `X-Forwarded-Proto`(없으면
   요청 scheme) + `X-Forwarded-Host`(없으면 `Host`) → `f"{proto}://{host}"`.
   ← 배포 주소가 바뀌어도 자동으로 맞는다.
3. 요청도 없으면(stdio·컨텍스트 없음) `None` → 도구는 폴백 문구.

도구는 `Context`에서 `ctx.request_context.request`(Starlette Request, HTTP 전송에서
채워짐)를 얻어 넘긴다. 없으면(stdio) `None`.

> 참고: SDK는 forwarded 헤더 처리를 안 하므로 우리가 직접 읽는다. 인그레스가
> `X-Forwarded-*`를 세팅하는지는 **배포 후 실측 확인** 항목.
> `PUBLIC_BASE_URL`은 서버 자신의 공개 루트이며, R2 버킷 도메인인 기존
> `IMAGE_URL_BASE`와 다르다(혼동 금지).

### 3.3 `/upload` 페이지 개선 (`web/upload.py`)

인라인 CSS/JS, 외부 의존 0, 모바일 우선. 기존 라우트 계약(`GET/POST /upload`,
`GET /i/{token}`)·store·TTL·이미지 처리 로직은 그대로.

- 폼 화면: 카드 레이아웃, 큰 터치 버튼, "① 사진 선택 → ② 업로드" 흐름, 시스템 폰트.
- 결과 화면: 발급된 이미지 URL을 **복사 버튼**(클립보드 JS)과 함께 박스로, "이 링크를
  채팅에 붙여넣으세요 · 약 10분 후 자동 만료·삭제" 문구.

## 4. 에러 / 폴백

- base URL 미해석 → 도구는 색 직접 입력을 요청하는 폴백 문구(에러 아님).
- 업로드 만료/부재 → 기존 `extract_color`의 `_NOT_FOUND` 경로 유지.
- 헤더 스푸핑: `PUBLIC_BASE_URL` env가 설정돼 있으면 항상 우선하므로 헤더 신뢰가
  걱정되는 배포는 env로 고정하면 된다.

## 5. 테스트

- `resolve_public_base`: env 우선 / forwarded 헤더 / Host 폴백 / 아무것도 없음(None) 분기.
- 도구 `request_image_upload`: base 있을 때 `/upload` 링크 포함, 없을 때 폴백 문구;
  등록·annotations 확인.
- `/upload` 페이지: `GET /upload` 200 + 핵심 요소(파일 입력·업로드 버튼) 포함,
  POST 결과 HTML에 복사 버튼·만료 안내 포함(기존 라우트 테스트 유지·보강).

## 6. 배포 메모

- `.env.example`에 `PUBLIC_BASE_URL`(선택, 미설정 시 동적) 주석 추가.
- 배포 후 `X-Forwarded-*` 세팅 여부 실측 → 안 되면 `PUBLIC_BASE_URL` 고정.
