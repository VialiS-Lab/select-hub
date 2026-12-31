# VialiS Select — 생필품·여행 준비물

데이터 분리형 정적 큐레이션 사이트 MVP입니다.
HTML을 손대지 않고 `data/products.json`에 항목을 추가하면 카드가 늘어나고, **탭(생필품 / 여행 준비물 2탭 분리) · 탭 안 소분류 목록화(섹션 그룹 + 소분류 칩)**·제휴사 필터·검색·정렬·더 보기가 자동으로 동작합니다.

- 디자인: **C안 · 에디토리얼 매거진형(29CM / 오늘의집 계열)** — 화이트 배경, 모던 고딕 **Pretendard Variable 자체 호스팅**(워드마크 `VIALIS SELECT`까지 전부 같은 고딕으로 통일), 고대비 블랙/차콜, 여백과 정렬 중심. **기본 보기는 컴팩트 리스트형(1행 1상품, 작은 60px 썸네일, 모바일 첫 화면에 상품 3개 이상 + 4번째 걸침)**이고, 툴바 정렬 옆 토글(`리스트`/`카드`)로 기존 2열(모바일)·4열(데스크톱) 카드형으로 전환할 수 있습니다.
- 탭 안 목록화: 기본 최신순에서는 상품이 **소분류(group) 섹션 헤더**(예: `욕실·세탁 6`) 아래로 묶여 표시되고, 탭 바로 아래 **소분류 칩(전체 + 각 소분류)**으로 한 소분류만 바로 좁혀 볼 수 있습니다. 검색·제휴사 필터에서는 매칭되는 섹션만 남고 빈 섹션은 숨깁니다. 가격순 정렬(`price_asc`/`price_desc`)에서는 소분류 구분 없이 전체 가격순 평면 목록입니다.
- 상단 공정위 표시: 헤더 직하 1~2줄 슬림 띠(`disclosure.short_text`, 확정형·3사 명시) + 페이지 하단 3사 상세 문구.
- 빈 배너 슬롯(`banner.mode: "empty"`)은 자리를 만들지 않고 완전히 숨김(`mode: "active"`일 때만 표시).
- 빌드 도구 없음 (순수 HTML/CSS/JS, 외부 CDN·트래커·외부 이미지·외부 폰트 요청 0건 — Pretendard 웹폰트도 자체 호스팅)
- GitHub Pages 브랜치 배포 / Cloudflare Pages 무료 호스팅 그대로 호환
- 제휴 승인 전에는 모든 카드가 `status: "draft"` + `price_status: "sample"`이며, **상태 배지 "준비중"·"예시·제휴 승인 전" 배지·빈 그래프·기준일 미확인** 상태로만 표시됩니다. 실제 제휴 `url`과 실측 `price_history`가 쌓인 `active` 상품에서만 링크("상품 보기 ↗")와 가격 스파크라인·변동 배지·기준일이 열립니다.

---

## 1. 폴더 구조

```
select-hub/
├─ index.html              화면 뼈대 (인앱 바·마스트헤드·공정위 슬림 띠·배너 슬롯·카테고리 필·소분류 칩·툴바·가격 안내·그리드·하단 공정위 상세·푸터)
├─ styles.css              디자인 토큰(:root 변수)과 모바일 우선 스타일 (스파크라인·변동 배지·가격 이력 스타일 포함)
├─ app.js                  데이터 로드·필터·검색·정렬·페이지네이션·URL 파라미터 동기화·가격 추적 렌더링
├─ data/
│  ├─ config.json          브랜드명·소개·문의 메일·인앱 안내·공정위 문구·가격 안내/라벨·배너·카테고리(2탭+subcategories)·제휴사·정렬·페이지 크기
│  └─ products.json        상품 목록 (여기만 늘리면 됨)
├─ assets/
│  ├─ favicon.svg
│  ├─ icons/*.svg          로컬 라인 아이콘 14종 (타사 이미지·로고 없음)
│  └─ fonts/               Pretendard Variable 자체 호스팅 (공식 Dynamic Subset 중 17청크 449KB + LICENSE.txt)
├─ scripts/
│  ├─ add_product.py       상품 추가·활성화·실측 가격 기록·검증 CLI
│  └─ verify_browser.py    Playwright headless Chromium 실측 검증·스크린샷 생성
├─ preview-*.png           검증 스크린샷
├─ _headers                Cloudflare Pages 응답 헤더 (/assets/fonts/* 1년 캐시)
└─ README.md
```

---

## 2. 로컬에서 미리 보기

`fetch()`로 JSON을 읽기 때문에 파일을 더블클릭(`file://`)하면 동작하지 않습니다. 로컬 서버로 여세요.

```bash
cd work/select-hub
python3 -m http.server 8000
# 브라우저에서 http://localhost:8000 접속
```

- 모바일 폭 확인: 브라우저 개발자도구 → 기기 모드 → 390px
- 딥링크 파라미터 지원: `?tab=essentials`, `?tab=travel`, `?group=bath-laundry`, `?partner=coupang`, `?q=어댑터`, `?sort=price_asc`, `?view=grid` (조합 가능, `view` 생략 시 기본 리스트 보기 · `tab` 생략 시 첫 탭 `essentials`=생필품 · 다른 탭의 `group` 값은 무시되고 전체로 시작)

---

## 3. 상품 추가 방법

### 3-1. CLI 사용 (권장)

```bash
cd work/select-hub

# 1) 검증만 하기
python3 scripts/add_product.py validate

# 2) 목록 요약 (가격 상태·이력 건수·추세·기준일 포함)
python3 scripts/add_product.py list

# 3) 새 상품 추가 (기본 상태는 draft → "준비중"+"예시·제휴 승인 전" 배지, 링크 없음)
#    --group 은 그 카테고리의 소분류(subcategories) 중 하나 (필수)
python3 scripts/add_product.py add \
  --category essentials \
  --group bath-laundry \
  --name "3겹 롤화장지 30롤" \
  --partner coupang \
  --reason "3겹·30m×30롤 기준" \
  --price 18900 \
  --price-note "30m·30롤 기준가" \
  --tags "대용량,소모품" \
  --icon roll

# 4) 제휴 승인 후 실제 링크를 넣어 활성화 (status=active, url 저장)
python3 scripts/add_product.py activate essentials-001 --url "https://link.coupang.com/a/실제발급링크"

# 5) 활성화한 상품에 실측 가격 기록 (여기서부터 가격 추적 시작)
python3 scripts/add_product.py record-price essentials-001 --price 17900 --date 2026-12-31 --note "쿠폰 미적용 기준가"
python3 scripts/add_product.py record-price essentials-001 --price 17400 --date 2027-01-07
#   → price 17400, checked_at 2027-01-07, price_history 2건, price_trend "down" 자동 계산
#   → 같은 날짜 기록은 --replace로만 덮어쓰기
```

- `--id`를 생략하면 `카테고리id-번호` 형식으로 자동 부여됩니다 (예: `essentials-001` · `travel-009`). 기존 샘플 13개의 id는 `living-001`~`living-013` 그대로 유지됩니다.
- `--price`는 생략 가능(카드에 "가격 확인 중"으로 표시).
- `--reason`은 카드에 보이는 **한 줄 스펙·기준 요약**입니다. 공백 포함 16자 이내를 권장(넘으면 경고) — 390px 2열 카드에서 줄바꿈 없이 자연스럽게 읽히도록.
- `--icon`은 `assets/icons/`의 파일명(확장자 제외). 없는 아이콘을 적으면 카테고리 기본 아이콘으로 대체됩니다.
- `--category` / `--partner`는 `data/config.json`의 `categories` / `partners` id 중 하나여야 합니다. 카테고리 id(2탭): `essentials`(생필품) · `travel`(여행 준비물). 예전 `saving`(생활비)·`living`은 없어졌고 넣으면 거부됩니다.
- `--group`은 **필수**이며 해당 카테고리의 `subcategories` id 중 하나여야 합니다. 생필품: `bath-laundry`(욕실·세탁) · `kitchen-food`(주방·식료품) · `home-goods`(생활 잡화) / 여행 준비물: `packing`(수납·패킹) · `power`(전자·충전) · `convenience`(휴대·편의).
- `--price-status`는 `sample`(예시) | `verified`(실측). 생략 시 `draft`는 `sample`, `active`는 `--checked-at`이 있으면 `verified`.
- `--checked-at YYYY-MM-DD`는 실측 기준일입니다. **`draft` 상품에는 넣을 수 없습니다**(거부).
- `--price-note`는 가격 기준 메모(80자 이하, 예: "쿠폰 미적용 기준가")로 `price_note`에 저장됩니다.
- `status: "active"`인데 `url`이 없거나 `http(s)://`가 아니면 저장을 거부합니다(종료 코드 1).
- `record-price`는 **`status: "active"` 상품에만** 기록할 수 있습니다. `draft` 샘플에는 실측 이력을 넣을 수 없습니다(종료 코드 1).
  - 기록할 때마다 `price_history`에 `{ "date": "YYYY-MM-DD", "price": 정수 }`가 날짜 오름차순으로 누적되고, `price`(현재가)·`checked_at`(마지막 기준일)·`price_trend`(자동 계산)·`price_status: "verified"`가 함께 갱신됩니다.
  - 같은 날짜가 이미 있으면 거부하고, 덮어쓰려면 `--replace`를 붙입니다.
- 공통 옵션 `--data / --config`로 다른 파일을 지정할 수 있습니다. 예: `python3 scripts/add_product.py validate --data /tmp/products.json`

### 3-2. JSON 직접 편집

`data/products.json`의 `products` 배열에 아래 형식으로 추가합니다. (저장 전후로 `python3 scripts/add_product.py validate` 실행 권장)

```json
{
  "id": "essentials-001",
  "category": "essentials",
  "group": "bath-laundry",
  "name": "상품명",
  "partner": "naver",
  "reason": "스펙·기준 요약 (16자 이내)",
  "price": 9900,
  "price_status": "sample",
  "checked_at": null,
  "price_history": [],
  "price_trend": "none",
  "tags": ["대용량", "소모품"],
  "icon": "box",
  "url": null,
  "status": "draft",
  "added_at": "2026-12-31"
}
```

실측 가격이 쌓인 `active` 상품 예시:

```json
{
  "id": "essentials-001",
  "status": "active",
  "url": "https://link.coupang.com/a/실제발급링크",
  "price": 17400,
  "price_status": "verified",
  "price_note": "쿠폰 미적용 기준가",
  "checked_at": "2027-01-07",
  "price_history": [
    { "date": "2026-12-31", "price": 17900 },
    { "date": "2027-01-07", "price": 17400 }
  ],
  "price_trend": "down"
}
```

| 필드 | 필수 | 설명 |
|---|---|---|
| `id` | ✔ | 고유 id. 소문자·숫자·하이픈 (`essentials-001` · 기존 샘플은 `living-001`~`living-013`) |
| `category` | ✔ | `config.json`의 카테고리 id (`essentials` 생필품 \| `travel` 여행 준비물 — 2탭, `saving`/`living` 없음) |
| `group` | ✔ | 그 카테고리의 소분류 id (`config.json`의 `categories[].subcategories`): 생필품 `bath-laundry` 욕실·세탁 \| `kitchen-food` 주방·식료품 \| `home-goods` 생활 잡화 / 여행 준비물 `packing` 수납·패킹 \| `power` 전자·충전 \| `convenience` 휴대·편의 |
| `name` | ✔ | 상품명 (60자 이하) |
| `partner` | ✔ | 제휴사 id (`coupang` \| `naver` \| `oliveyoung`) |
| `reason` | ✔ | 카드에 보이는 한 줄 스펙·기준 요약 (공백 포함 16자 이내 권장, 90자 초과 오류) |
| `price` | – | 참고/현재 가격(원, 정수) 또는 `null`. `null`이면 "가격 확인 중" |
| `price_status` | – | `sample`(예시, `draft` 기본값) \| `verified`(실측). `draft`는 `verified` 불가 |
| `price_note` | – | 가격 기준 메모 (문자열, 80자 이하) |
| `checked_at` | – | 가격 확인 기준일 `YYYY-MM-DD` 또는 `null`. `draft`는 반드시 `null` |
| `price_history` | – | `[{ "date": "YYYY-MM-DD", "price": 18900 }]` 날짜 오름차순. `draft`는 반드시 `[]` |
| `price_trend` | – | `flat` \| `down` \| `up` \| `none`. `price_history` 2건 이상이면 마지막 두 건에서 자동 계산한 값과 일치해야 함(UI도 이력으로 자동 계산) |
| `tags` | – | 검색에 쓰이는 태그 배열 |
| `icon` | – | `assets/icons`의 아이콘 이름. 없으면 카테고리 기본값 |
| `url` | 조건부 | 실제 제휴 링크. `status: "active"`면 필수, `http://` 또는 `https://` |
| `status` | ✔ | `draft`(준비중 배지·링크 없음) \| `active`("상품 보기 ↗" 링크 활성) |
| `added_at` | ✔ | 추가일 `YYYY-MM-DD` (최신순 정렬 기준) |

> 카드의 상태 규칙: `status`가 `active`이고 `url`이 `http(s)`일 때만 카드 하단에 "상품 보기 ↗" 링크가 열립니다(새 창, `rel="noopener noreferrer sponsored"`). 그 외에는 썸네일 우상단에 "준비중" 배지가 붙고 링크는 없습니다.

### 3-3. 가격 추적(미니 폴센트 1단계) 표시 규칙

| 카드 가격 영역 상태 | 조건 | 표시 |
|---|---|---|
| **예시 (sample)** | `draft`이거나 `price_status: "sample"` | 가격 옆 `예시·제휴 승인 전` 배지(활성 상품이면 `예시 가격·미확인`), 빈 점선 그래프, `기준일 미확인`. 스파크라인·등락률·가격 이력 없음 |
| **추적 준비 (pending)** | `active` + `verified`지만 `price_history` 1건 이하 | `추적 준비` 배지, 빈 그래프, `기준일 YYYY-MM-DD`, 이력 1건이면 `가격 이력 1건` 접기/펼치기 |
| **추적 중 (tracked)** | `active` + `price_status != "sample"` + `price_history` 2건 이상 | 로컬 인라인 SVG 가격 그래프(점 `circle` + 연결선 `polyline` + 옅은 면적 `polygon`, 마지막 점 강조) + `▼ 하락 x.x%` / `▲ 상승 x.x%` / `유지` 배지 + `기준일 YYYY-MM-DD` + `가격 이력 N건` 펼침(날짜+요일·가격 최신순, `price_note`, 전체 날짜+요일 확장 그래프) |

- 등락률은 **직전 기록 대비** 마지막 기록의 변화율입니다.
- `price_history`가 2건 이상이면 저장된 `price_trend`와 무관하게 이력에서 자동 계산한 값을 사용합니다(데이터가 진실).
- **`draft` 샘플은 절대 실제 최저가나 실측 가격 이력을 지어내지 않습니다.** `draft`에 `price_history`·`checked_at`·`price_trend != "none"`·`price_status: "verified"`가 들어오면 `validate`가 거부합니다.
- 그래프는 외부 라이브러리·이미지 없이 `app.js`가 인라인 SVG로 그리고, 데이터가 없으면 장식용 빈 점선 SVG만 둡니다.
  - 카드 인라인 그래프: 각 이력 지점에 점(`circle`, 마지막 현재 지점은 더 크게)을 찍고 선(`polyline`)으로 잇고 옅은 면적(`polygon`)을 채웁니다. 색은 하락=그린, 상승=레드, 유지=슬레이트/그레이.
  - 하단 X축: 지점마다 `MM/DD` + `(요일)` 두 줄 라벨. 요일은 `new Date('YYYY-MM-DD' + 'T00:00:00')`(로컬 자정 기준)으로 계산해 UTC 밀림이 없습니다.
  - 지점이 5개 이하면 모든 지점에 라벨, 6개 이상이면 겹침 방지를 위해 인라인은 시작·중간·끝 3개 지점만 표시합니다. `<details>` 펼침 안의 목록과 확장 그래프에는 **모든 지점의 전체 날짜+요일(`2026-12-31(목)`)**이 빠짐없이 표시됩니다(확장 그래프는 겹치면 여러 줄로 번갈아 배치).

---

## 4. `data/config.json` 설정 항목

| 키 | 하는 일 |
|---|---|
| `site.title`, `site.description` | 브라우저 탭 제목·메타 설명 |
| `brand.name`, `brand.subtitle`, `brand.tagline` | 상단 워드마크·제목·한 줄 소개 |
| `brand.preview_note` | 툴바 우측 미리보기 안내 캡션(한 줄, 비우면 숨김) |
| `contact.email`, `contact.button_label`, `contact.mail_subject` | 협업 문의 버튼(mailto, 헤더 우측 텍스트 링크·푸터) |
| `inapp_banner.enabled`, `.text` | 인앱 브라우저 우회 안내 바 (슬림 1줄, 닫으면 브라우저에 기억됨) |
| `disclosure.short_text` | 헤더 직하 공정위 슬림 띠 문구 (확정형 표현·3사 명시, 비우면 띠 숨김) |
| `disclosure.title`, `.intro`, `.items[]` | 페이지 하단 상세 공정위 문구 (제휴사별 문구 전문 각각 관리) |
| `price_notice.text` | 툴바 아래 가격·재고 기준 안내 문구 (기본: `표시 가격은 변동될 수 있으며, 최종 가격·재고는 이동한 판매처에서 확인하세요.`) |
| `price_labels.*` | 가격 추적 배지·캡션 문구 (`sample`, `sample_active`, `sample_note`, `pending`, `down`, `up`, `flat`, `checked_prefix`, `unchecked`, `history`) |
| `banner.*` | 협업 배너 슬롯. `mode: "empty"`면 **렌더링하지 않고 숨김**, `mode: "active"` + `image`/`url`이면 배너 링크 표시 |
| `categories[]` | 탭 구성 — **2탭**: `essentials`(생필품) · `travel`(여행 준비물) (`id`, `label`, `description`, `default_icon`, `tint`, `subcategories[{id,label}]` — 소분류 순서가 기본 최신순 그룹 목록의 섹션 순서이며, C안에서는 썸네일 배경이 공통 `#F4F3F0`이라 `tint`는 참고 값) |
| `partners[]` | 제휴사 필터 칩·카드 배지 (`id`, `label`, `tone`) |
| `status_labels` | 상태 표시 문구 (`draft`: 준비중, `active`: 판매중) |
| `sort.options`, `sort.default` | 정렬 옵션 |
| `pagination.page_size` | 한 번에 보여줄 카드 수 (현재 24 — 생필품 13·여행 준비물 8이 한 번에 다 보임, "더 보기"로 이어서 표시) |
| `footer.note`, `footer.copyright` | 하단 안내·저작권 (`footer.note`에 가격 변동 안내 문구 포함) |

### 배너를 실제로 채우려면

```json
"banner": {
  "enabled": true,
  "mode": "active",
  "image": "assets/banner-partner.png",
  "url": "https://파트너-사이트-주소",
  "alt": "배너 설명",
  "headline": "협업 배너 자리 — 입점·제휴 문의"
}
```

현재 상태(`mode: "empty"`)는 가짜 업체명·가짜 할인 없이 **배너 슬롯 자체를 렌더링하지 않습니다**(DOM 숨김·높이 0). `mode: "active"`와 유효한 `image`/`url`을 넣을 때만 공정위 띠 아래·카테고리 필 위에 표시됩니다.

### 디자인 색·서체 바꾸기

`styles.css` 맨 위 `:root` 변수(`--bg`, `--thumb`, `--ink`, `--muted`, `--line`, `--font` 등)만 바꾸면 전체 톤이 바뀝니다.

#### Pretendard 웹폰트(자체 호스팅)

- 출처: **orioncactus/pretendard v1.3.9** — `dist/web/variable/pretendardvariable-dynamic-subset.css`(가변 `wght 45–920`, `unicode-range` 청크). 라이선스는 SIL OFL 1.1이며 전문은 `assets/fonts/LICENSE.txt`.
- 이 사이트 문자 집합에 쓰이는 **17청크**(`assets/fonts/PretendardVariable.subset.{13,70,73,78,79–91}.woff2`, 합계 449KB)만 두었습니다. 상용 한글 1,360자 + 라틴·숫자·기호를 덮어, 모바일 첫 화면 기준 **14청크 360KB**만 전송됩니다(나머지는 쓰이지 않아 요청되지 않음).
- `styles.css` 상단에 그 17청크의 `@font-face`(family `Pretendard Variable`)가 원본 그대로(경로만 `assets/fonts/…`) 들어 있습니다. 나머지 희귀 음절 범위는 스택의 다음 폰트로 자연 대체됩니다.
- **새 상품·문구에 Pretendard가 필요한 청크가 빠졌다면**: 공식 `pretendardvariable-dynamic-subset.css`에서 해당 `subset.N.woff2`를 `assets/fonts/`에 복사하고 그 `@font-face` 블록을 `styles.css` 상단에 추가합니다(같은 경로 규칙).
- `index.html`에서 핵심 청크 하나(`subset.91.woff2`: 라틴·숫자·최빈도 한글)를 `<link rel="preload" as="font" crossorigin>`로 먼저 받습니다.
- 서체 변경 시 `verify_browser.py`의 `document.fonts` loaded 검증·전 요소 `font-family` 통일 검증·자체 호스팅(전송 KB) 검증이 함께 갱신됩니다.

### 카드 상태 규칙 (C안)

| 상태 | 썸네일 | 정보 영역 |
|---|---|---|
| `draft` 또는 `url` 없음 | 좌상단 제휴사 태그 · 우상단 '준비중' 배지 · 아이콘 흐리게 | 카테고리 힌트 → 상품명 → 가격 + `예시·제휴 승인 전` 배지 → 한 줄 스펙 문구 → 빈 그래프 + `기준일 미확인`, 링크 없음 |
| `active` + `http(s)` url | 좌상단 제휴사 태그(배지 없음) · 아이콘 선명하게 | 위와 동일 + 가격 추적 상태(예시 가격·미확인 / 추적 준비 / 스파크라인+변동 배지+기준일+가격 이력) + 하단 "상품 보기 ↗" 링크(`target="_blank" rel="noopener noreferrer sponsored"`) |

---

## 5. 무료 호스팅 배포 절차

### A. GitHub Pages — 브랜치 직접 배포 (Actions 사용 안 함)

1. 새 저장소(또는 `VialiS-Lab.github.io` 저장소)에 이 폴더의 파일을 그대로 올립니다.
   ```bash
   cd work/select-hub
   git init
   git add .
   git commit -m "VialiS Select MVP"
   git branch -M main
   git remote add origin https://github.com/<계정>/<저장소>.git
   git push -u origin main
   ```
2. 저장소 → **Settings → Pages → Build and deployment**
   - Source: **Deploy from a branch**
   - Branch: **main** / **/ (root)** → Save
3. 1~2분 뒤 `https://<계정>.github.io/<저장소>/` (또는 `https://<계정>.github.io/`) 에서 열립니다.
   - Actions 워크플로가 없으므로 Actions storage를 쓰지 않습니다.
   - 상품을 추가할 때는 `data/products.json`만 수정해 commit·push하면 됩니다.

### B. Cloudflare Pages (무료)

- **Git 연동**: Cloudflare 대시보드 → Workers & Pages → Create → Pages → Connect to Git → 저장소 선택 →
  - Framework preset: `None`
  - Build command: (비움)
  - Build output directory: `/`
- **직접 업로드**: `npx wrangler pages deploy . --project-name=vialis-select` (또는 대시보드 Direct Upload에 폴더 드래그)
- 배포 주소(현재): `https://select-hub-473.pages.dev` — GitHub `VialiS-Lab/select-hub` main 브랜치에 push하면 자동 빌드·배포(빌드 명령 없음, Cloudflare Pages 무료 티어).

### C. 참고: 인포크링크 등 멀티링크와 함께

스레드 프로필에는 이 사이트 주소 1개만 걸고, 문의·배너는 사이트 안에서 받는 구조(벤치마크와 동일)를 권장합니다.

---

## 6. 운영 가드레일 — 배포 전/운영 시 필수 체크리스트

> 제휴·광고 표시와 데이터 정합성에 직결되는 항목입니다. 배포 전과 운영 중 매번 확인하세요.

- [ ] **스레드 등 유입 글 작성 시 본문 상단 또는 첫 답글에 대가성 문구 표기 필수**
  - 예: "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다." (그 글에 실제로 쓰는 제휴사 기준 확정형 문구로 표기)
  - 사이트 밖(스레드·X 등)에서 링크를 배포할 때도 본문 상단/첫 답글에서 대가성 표시가 바로 보이게 합니다.
- [ ] **쿠팡 파트너스 활동 채널(스레드 계정·Cloudflare 도메인) 모두 등록 필수**
  - 쿠팡 파트너스 대시보드의 활동 채널(매체) 목록에 유입 글을 올리는 스레드 계정과 실제 배포 도메인(Cloudflare Pages 도메인 포함)을 모두 등록합니다. 등록되지 않은 채널의 링크는 수수료가 지급되지 않을 수 있습니다.
- [ ] **네이버 브랜드커넥트 통계·정산 실적은 외부 캡처·공개 금지**
  - 대시보드 수치·정산 화면을 스크린샷으로 캡처해 SNS·블로그·커뮤니티 등에 공개하지 않습니다.
- [ ] **`draft` 상태 상품은 실제 제휴 링크 발급·실측 가격 입력 전까지 비노출 또는 샘플 명시**
  - `draft` 카드는 링크가 없고 `예시·제휴 승인 전` 배지·빈 그래프·`기준일 미확인`만 표시합니다. 실제 링크(`activate`)와 실측 가격(`record-price`) 없이 `active`로 바꾸지 않습니다.
- [ ] **쿠팡 `robots.txt` 차단 준수 및 타 가격추적 서비스(폴센트 등) 그래프·링크 무단 복제 금지**
  - 쿠팡 등 판매처 페이지의 `robots.txt`가 차단하면 자동 수집하지 않습니다(가격은 직접 확인 후 `record-price`로 기록).
  - 폴센트 등 다른 가격추적 서비스의 그래프·이미지·링크·데이터를 무단으로 복제·임베드하지 않습니다. 스파크라인은 이 사이트가 가진 `price_history`만으로 직접 그립니다.

---

## 7. 제휴 3사 승인 후 체크리스트

승인 전에는 절대 가짜 링크·가짜 평점·가짜 후기·가짜 가격 이력을 넣지 않습니다. 아래를 승인 순서대로 처리하세요.

- [ ] **쿠팡 파트너스** 승인 → 사이트 URL·활동 채널 등록 → 상품별 파트너스 링크 발급
  - [ ] `add_product.py activate <id> --url "<쿠팡 발급 링크>"` 로 활성화 (`status: "active"`)
  - [ ] `add_product.py record-price <id> --price <실측가> --date <기준일>` 로 실측 가격 이력 시작 (`price_status: "verified"`, 기준일·추세 자동)
  - [ ] 상단 공정위 문구의 쿠팡 문장을 최신 쿠팡 안내 기준으로 확인:
        "이 포스팅은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."
- [ ] **네이버 쇼핑 커넥트** 승인 → 링크 발급 → 동일하게 활성화·가격 기록
  - [ ] 네이버 안내 문구 확인:
        "이 포스팅은 네이버 쇼핑 커넥트 활동의 일환으로, 판매 발생 시 수수료를 제공받습니다."
- [ ] **올리브영 쇼핑 큐레이터** 승인 → 링크 발급 → 동일하게 활성화·가격 기록
  - [ ] 올리브영 활동 가이드 문구 확인:
        "이 포스팅은 올리브영 쇼핑 큐레이터 활동의 일환으로, 구매 시 일정 금액의 수수료를 제공받습니다."
- [ ] **공정위 표시 점검**: 대가성 문구가 페이지 첫 화면(스크롤 전 상단)에 보이고, 본문과 구분되게 표시되는지 확인. 문구는 `config.json`에서 각 사 최신 가이드에 맞춰 수정. 상단 슬림 띠(`disclosure.short_text`, 확정형·3사 명시)는 훼손하지 않습니다.
- [ ] **실제 링크 동작 점검**: 모바일(스레드·인스타 인앱 브라우저 포함)에서 카드 → 상품 페이지 이동 → 제휴 파라미터 유지 확인. 인앱에서 안 열리면 상단 안내 바 문구 유지.
- [ ] **가격·재고 안내 유지**: `price_notice.text` 문구("표시 가격은 변동될 수 있으며, 최종 가격·재고는 이동한 판매처에서 확인하세요.")가 툴바 아래와 푸터에 보이는지 확인.
- [ ] **상품 정보 정합성**: 상품명·가격·구성이 실제 판매 페이지와 일치하는지 확인. 가격이 바뀌면 `record-price`로 새 날짜를 기록(또는 `price`를 `null`로 변경) — `price`는 마지막 `price_history` 가격과 같아야 `validate`를 통과합니다.
- [ ] **이미지·로고 규칙**: 타사 상품 이미지·로고를 무단으로 쓰지 않음. 카드 썸네일은 로컬 아이콘 유지(직접 촬영·제공 이미지로 바꿀 때만 `assets/`에 넣고 경로 교체).
- [ ] **`python3 scripts/add_product.py validate`** 통과 후 commit·push → 배포 주소에서 새 카드 확인.
- [ ] (선택) 링크 클릭 수·판매는 각 제휴사 대시보드에서 확인 — 사이트에는 가짜 방문자 수·후기를 표시하지 않음.

---

## 8. 동작 메모

- **탭**: `생필품`(`essentials`) / `여행 준비물`(`travel`) **2개** 알약형 필(`생활비` 탭은 없음). 탭을 누르면 그 카테고리의 상품만 따로 표시되며, 첫 화면은 첫 탭(`생필품`)이 기본입니다. 전환 시 스크롤이 결과 상단으로 이동.
- **소분류 목록화**: 기본 `최신순`에서는 현재 탭의 상품이 `group`(소분류)별 섹션 헤더(예: `욕실·세탁 6`) 아래로 묶여 표시됩니다. 섹션 순서는 `config.json`의 `categories[].subcategories` 순서. 탭 바로 아래 **소분류 칩**(`전체` + 각 소분류 + 개수)을 누르면 해당 소분류만 바로 좁혀 보이며, 선택 시 스크롤이 결과 상단으로 이동합니다. 검색·제휴사 필터와 함께 쓰면 매칭되는 섹션만 남고 빈 섹션은 그리지 않습니다. `낮은/높은 가격순`으로 바꾸면 소분류 구분 없이 전체 가격순 평면 목록이 됩니다(최신순으로 돌리면 섹션 목록화 복원). 탭을 바꾸면 소분류 선택은 `전체`로 초기화됩니다.
- **검색**: 상품명·스펙 문구·태그·제휴사명·소분류명을 공백 단위 AND 조건으로 필터 (입력 후 140ms 디바운스).
- **제휴사 필터**: `전체` / `쿠팡` / `네이버` / `올리브영`.
- **정렬**: `최신순`(added_at 내림차순, 소분류 섹션 목록화) / `낮은 가격순` / `높은 가격순`(평면 전체 가격순, 가격 미정 상품은 뒤로).
- **보기 전환(리스트/카드)**: 툴바 정렬 옆 아이콘 토글. **기본값은 `list`(컴팩트 리스트형, 1행 1상품, 썸네일 60px·데스크톱 64px, 데스크톱은 2열 행)** — 한 화면에 상품이 많이 보이도록 밀도를 높였습니다(모바일 390×844 첫 화면 3개 이상 완전 노출+4번째 걸침, 데스크톱 6개 완전 노출). `grid`를 누르면 기존 2열(데스크톱 4열) 카드형으로 전환. `?view=grid` 딥링크로만 카드형으로 시작하며, 주소에 view 파라미터가 없으면 항상 리스트 보기로 시작합니다(선택은 localStorage에 저장하지 않음). 소분류 섹션 목록화는 두 보기 모두에 적용됩니다.
  - 리스트 행 구성: 좌측 60×60 정사각 썸네일(+좌상단 제휴사 도트 배지) · 중앙 상품명·한 줄 스펙·가격+변동 배지·미니 가격 그래프(점+선+면적, 하단 날짜·요일 라벨)·가격 이력 펼침 · 우상단 `active`은 `보기 ↗` 미니 버튼 / `draft`은 `준비중` 미니 태그.
- **더 보기**: 페이지 크기(현재 24)씩 추가 표시, 남은 개수 표시.
- **URL 동기화**: 탭·소분류(`group`)·필터·검색어·정렬·보기(`view=grid`일 때만)가 주소 파라미터와 동기화되어 링크 공유·딥링크 가능.
- **접근성**: 탭 `role="tab"` + 좌우 방향키 이동, 필터 칩·소분류 칩 `aria-pressed`, 결과 수 `aria-live`, 소분류 섹션은 `h2.group-title`, 가격 그래프 `role="img"` + `aria-label`(날짜·요일·가격 추이), 빈 그래프 `aria-hidden`.
- **인앱 안내 바**: 닫으면 `localStorage`에 기억되어 다시 보이지 않음(키: `vialis-select.inapp-dismissed`).

---

## 9. 화면 검증 스크립트 (선택)

Playwright(headless Chromium)로 레이아웃·공정위 표시·가격 추적 상태·2탭·소분류 섹션 목록화(섹션 순서·개수·소속·헤더 위치)·소분류 칩·검색·필터·정렬·더 보기·빈 결과·딥링크(`?tab`·`?group`)·인앱 안내 닫기·active 링크/배너 렌더링·**Pretendard 웹폰트 로드(`document.fonts` loaded, 400/500/600/700/800 check, 워드마크 포함 전 요소 `font-family` 통일, 자체 호스팅 전송량, `tabular-nums`)**·콘솔 에러 0건·외부 요청 0건·`add_product.py` 검증(`validate`/`add --group`/`activate`/`record-price`/`saving`·`living`·잘못된 `group` 거부)까지 자동 점검하고 `preview-*.png` 스크린샷을 다시 만듭니다.

```bash
cd work/select-hub
python3 -m http.server 8765 --bind 127.0.0.1 &
python3 scripts/verify_browser.py http://127.0.0.1:8765
```

> 참고: 일부 샌드박스 환경에서는 headless Chromium이 시스템 라이브러리(`libnspr4.so`, `libdbus-1.so.3` 등)를 못 찾을 수 있습니다. 그때는 해당 라이브러리 폴더를 `LD_LIBRARY_PATH`에 지정해 실행하세요.

| 스크린샷 | 내용 |
|---|---|
| `preview-mobile-top.png` | 모바일 390×844 첫 화면(기본 **리스트 뷰**: 생필품 탭 — 소분류 칩 + `욕실·세탁 6` 섹션 헤더 아래 상품 목록, 공정위 슬림 띠·가격 안내·정렬/보기 토글) |
| `preview-mobile.png` | 모바일 390px 전체 페이지(카드 그리드 뷰로 전환한 상태, 생필품 탭 — 소분류 섹션 목록화) |
| `preview-mobile-travel.png` | 모바일 여행 준비물 탭 전체 페이지(리스트 뷰 — 수납·패킹 3 / 전자·충전 2 / 휴대·편의 3) |
| `preview-mobile-mid.png` | 모바일 390×844 최하단(3사 상세 공정위 문구·가격 변동 안내 푸터) |
| `preview-mobile-active-sample.png` | `active` 전환 시 상품 보기 링크 활성 상태(실측 이력 없음 → `예시 가격·미확인`·빈 그래프, 실제 데이터는 draft 유지) |
| `preview-price-demo.png` | **가격 그래프 fixture**(응답 가로채기, 리스트 뷰): 하락(▼ 5.3%)·상승(▲ 7.8%)·유지·추적 준비 4종 — 점+선+면적, 하단 날짜·요일 축 |
| `preview-price-demo-history.png` | 같은 fixture에서 `가격 이력` 펼침(전체 날짜+요일 확장 그래프 · 날짜+요일·가격 최신순 목록 · `price_note`) |
| `preview-price-demo-many.png` | 이력 6건 카드: 인라인은 시작·중간·끝만 라벨(겹침 방지) · 펼침에는 전체 날짜+요일 6개(여러 줄)와 목록 |
| `preview-desktop.png`, `preview-desktop-full.png` | 데스크톱 1280×800 기본 **리스트 뷰**(2열 컴팩트 행, 첫 화면 6개 완전 노출, 소분류 섹션) |
| `preview-desktop-grid.png` | 데스크톱 1280×800 카드(grid) 뷰(중앙 1120px·4열 그리드) |
| `preview-desktop-price-demo.png` | 데스크톱 1280×800 그래프 fixture(미국 서부 시간대에서도 요일 동일 — UTC 밀림 방지, 펼침 3건·6건 포함) |

> `preview-price-demo*.png`는 브라우저 응답(`data/products.json`)만 가로채 만든 시연용 이미지입니다. 테스트 종료 후 실제 `data/products.json`은 21개 전부 `draft`·`price_status: "sample"`·`price_history: []`·`checked_at: null` 상태 그대로입니다.
