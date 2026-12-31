#!/usr/bin/env python3
"""select-hub 브라우저 실측 검증 (Playwright headless Chromium) — C안 에디토리얼 매거진형 + 미니 폴센트 1단계 기준.

로컬 서버가 떠 있는 상태에서 실행:
  python3 -m http.server 8765 --directory work/select-hub &
  python3 work/select-hub/scripts/verify_browser.py http://127.0.0.1:8765

검증:
  · 모바일 390×844 첫 화면: 인앱 안내 1줄 → 헤더 → 공정위 슬림 띠(헤더 직하, 3사 명시·확정형) → 카테고리 필(2탭) → 소분류 칩 → 툴바 → 가격 안내 → 기본 컴팩트 리스트(첫 화면 상품 3개 이상 완전 노출·60px 썸네일·소분류 섹션) → 툴바 보기 토글로 카드(2열)·리스트 전환 확인
  · 빈 배너 슬롯(mode: empty) 미렌더링, 카드 1행(2장) 이상 완전 노출 + 2행 상단 노출(bounding box 실측)
  · draft 샘플: '예시·제휴 승인 전' 배지 · '기준일 미확인' · 빈 그래프(SVG)만 표시, 데이터 스파크라인·가격 이력 없음, 최저가/후기성 문구 0건
  · 카드 한 줄 스펙 문구: 공백 포함 16자 이내 · 말줄임/잘림 없음(2탭 전수: 생필품 13 · 여행 준비물 8)
  · 가격 스파크라인 fixture(응답 가로채기, 하락·상승·유지·이력 1건·이력 6건): 점(circle)+선(polyline)+면적(polygon)·마지막 점 강조·변동 배지·기준일·하단 X축 날짜+요일 라벨(요일 정확·겹침 0) · 가격 이력 확장(details)의 목록과 확장 그래프에는 전체 날짜+요일 표시 · 종료 후 실제 products.json은 draft 그대로
  · 시간대 America/Los_Angeles에서도 요일 라벨 동일(UTC 밀림 방지) — 데스크톱 1280×800 그래프 fixture
  · 카드/상단/푸터 가격·재고 기준 안내 문구
  · 2탭 분리: 상부 탭 생필품(essentials) · 여행 준비물(travel)을 각각 눌러 그 카테고리 상품만 표시(개수·id·상품명·카테고리 힌트 일치) · 390px 한 줄 노출 · `생활비`(saving) 탭 없음
  · 소분류 목록화: 기본 최신순에서는 탭 안 상품이 소분류(group) 섹션 헤더(예: 욕실·세탁 6) 아래로 묶여 표시되고 섹션 순서·개수·소속 상품이 데이터와 일치 · 섹션 헤더는 자기 섹션 상품 위에만 표시(겹침 0) · 소분류 칩(전체+각 소분류)을 누르면 해당 소분류로 좁힘 · 검색·제휴사 필터 시 매칭 섹션만 남고 빈 섹션 숨김 · 가격순 정렬은 소분류 구분 없이 전체 가격순(평면 목록) · 딥링크 ?group=
  · 탭 전환, 검색, 제휴사 필터, 정렬, 더 보기(24개씩, fixture), 빈 결과·초기화, 딥링크, 인앱 바 닫기(localStorage)
  · active 상품 카드(링크·sponsored·준비중 배지 없음), active 배너 렌더링 분기
  · 하단 3사 상세 공정위 문구·푸터
  · 데스크톱 1280×800: 중앙 max-width 1120px, 4열 그리드, 첫 화면 카드 노출
  · 콘솔 error/warning 0 · pageerror 0 · requestfailed 0 · 외부 요청 0
  · scripts/add_product.py validate / add / activate / record-price / 잘못된 데이터 거부 (임시 파일)
스크린샷: preview-mobile-top / preview-mobile-travel / preview-mobile-mid / preview-desktop / preview-desktop-full /
          preview-mobile(full) / preview-mobile-active-sample / preview-price-demo / preview-price-demo-history
"""
from __future__ import annotations

import datetime
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

KO_DOW = ["월", "화", "수", "목", "금", "토", "일"]


def ko_wd(datestr: str) -> str:
    y, m, d = map(int, datestr.split("-"))
    return KO_DOW[datetime.date(y, m, d).weekday()]


def overlapping_pairs(labels, tol: float = 0.5):
    out = []
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = labels[i], labels[j]
            if max(a["left"], b["left"]) < min(a["right"], b["right"]) - tol and max(a["top"], b["top"]) < min(a["bottom"], b["bottom"]) - tol:
                out.append((a["text"], b["text"]))
    return out

ROOT = Path(__file__).resolve().parent.parent
BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8765").rstrip("/")

# 2탭(essentials=생필품 · travel=여행 준비물) + 소분류(subcategories/group) 기준값은 실제 데이터 파일에서 읽는다.
CONFIG = json.loads((ROOT / "data" / "config.json").read_text(encoding="utf-8"))
PRODUCTS = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))["products"]
CATS = CONFIG["categories"]
CAT_IDS = [c["id"] for c in CATS]
CAT_LABEL = {c["id"]: c["label"] for c in CATS}
CAT_PRODUCT_IDS = {c["id"]: [p["id"] for p in PRODUCTS if p.get("category") == c["id"]] for c in CATS}
CAT_PRODUCT_NAMES = {c["id"]: [p["name"] for p in PRODUCTS if p.get("category") == c["id"]] for c in CATS}
SUBS = {c["id"]: [s["id"] for s in c.get("subcategories", [])] for c in CATS}
SUB_LABEL = {c["id"]: {s["id"]: s["label"] for s in c.get("subcategories", [])} for c in CATS}


def group_ids(cid: str, gid: str) -> list[str]:
    return [p["id"] for p in PRODUCTS if p.get("category") == cid and p.get("group") == gid]


def grouped_ids(cid: str) -> list[str]:
    """최신순 그룹 보기에서 기대되는 카드 순서(소분류 설정 순서 × 상품 파일 순서)."""
    out: list[str] = []
    for gid in SUBS[cid]:
        out.extend(group_ids(cid, gid))
    return out


def grouped_names(cid: str) -> list[str]:
    by_id = {p["id"]: p["name"] for p in PRODUCTS}
    return [by_id[pid] for pid in grouped_ids(cid)]


GROUP_EXPECT = {
    cid: [(gid, SUB_LABEL[cid][gid], len(group_ids(cid, gid))) for gid in SUBS[cid]]
    for cid in CAT_IDS
}
FIRST = next(p for p in PRODUCTS if p.get("category") == CAT_IDS[0])
FIRST_PARTNER_LABEL = next((x["label"] for x in CONFIG["partners"] if x["id"] == FIRST.get("partner")), str(FIRST.get("partner")))

PRICE_NOTICE = "표시 가격은 변동될 수 있으며, 최종 가격·재고는 이동한 판매처에서 확인하세요."
FORBIDDEN_IN_SAMPLES = ("최저가", "최저", "후기", "리뷰", "평점", "★", "만족", "체험", "사용해", "써 봤", "써봤", "남긴", "후회", "추천")

results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" — {detail}" if detail else ""))


def attach(page, bucket):
    page.on("console", lambda msg: bucket["console"].append({"type": msg.type, "text": msg.text}) if msg.type in ("error", "warning") else None)
    page.on("pageerror", lambda exc: bucket["pageerrors"].append(str(exc)))
    page.on("requestfailed", lambda req: bucket["failed"].append({"url": req.url, "error": req.failure}))
    page.on("request", lambda req: bucket["requests"].append(req.url))


CARDS_INFO_JS = """() => {
  return [...document.querySelectorAll('#grid .card')].map(c => {
    const q = s => c.querySelector(s);
    const nameEl = q('.card-name');
    const reasonEl = q('.card-reason');
    const sparkEl = q('.spark');
    const trackEl = q('.price-track');
    const trendEl = q('.trend');
    const captionEl = q('.price-caption');
    const polyEl = q('.spark--data polyline');
    const priceEl = q('.price .price-value');
    const nameRect = nameEl ? nameEl.getBoundingClientRect() : null;
    const reasonRect = reasonEl ? reasonEl.getBoundingClientRect() : null;
    return {
      id: c.dataset.id,
      kicker: q('.card-kicker') ? q('.card-kicker').textContent : '',
      name: nameEl ? nameEl.textContent : '',
      nameClipped: nameEl ? (nameEl.scrollHeight > nameEl.clientHeight + 1 || nameEl.scrollWidth > nameEl.clientWidth + 1) : true,
      nameTextOverflow: nameEl ? getComputedStyle(nameEl).textOverflow : null,
      nameHeight: nameRect ? +nameRect.height.toFixed(1) : null,
      reason: reasonEl ? reasonEl.textContent : '',
      reasonLen: reasonEl ? Array.from(reasonEl.textContent.trim()).length : 0,
      reasonClipped: reasonEl ? (reasonEl.scrollWidth > reasonEl.clientWidth + 1 || reasonEl.scrollHeight > reasonEl.clientHeight + 1) : true,
      reasonTextOverflow: reasonEl ? getComputedStyle(reasonEl).textOverflow : null,
      reasonWhiteSpace: reasonEl ? getComputedStyle(reasonEl).whiteSpace : null,
      reasonHeight: reasonRect ? +reasonRect.height.toFixed(1) : null,
      price: priceEl ? priceEl.textContent : '',
      trend: trendEl ? trendEl.textContent.trim() : '',
      trendClass: trendEl ? trendEl.className : '',
      priceState: trackEl ? trackEl.dataset.priceState : null,
      sparkClass: sparkEl ? sparkEl.getAttribute('class') : '',
      sparkRole: sparkEl ? sparkEl.getAttribute('role') : null,
      sparkLabel: sparkEl ? (sparkEl.getAttribute('aria-label') || '') : '',
      hasDataSpark: !!q('.spark--data'),
      hasPolyline: !!polyEl,
      polyPoints: polyEl ? polyEl.getAttribute('points').trim().split(/\\s+/).length : 0,
      hasEmptySpark: !!q('.spark--empty'),
      caption: captionEl ? captionEl.textContent : '',
      hasDetails: !!q('details.price-history'),
      detailsSummary: q('details.price-history summary') ? q('details.price-history summary').textContent.trim() : '',
      detailsCount: c.querySelectorAll('details.price-history li').length,
      links: c.querySelectorAll('a').length,
      isDraft: c.classList.contains('is-draft'),
    };
  });
}"""


def cards_info(page):
    return page.evaluate(CARDS_INFO_JS)


GRAPH_JS = """() => {
  const rectOf = el => { const r = el.getBoundingClientRect(); return {left:+r.left.toFixed(1), right:+r.right.toFixed(1), top:+r.top.toFixed(1), bottom:+r.bottom.toFixed(1), width:+r.width.toFixed(1), height:+r.height.toFixed(1)}; };
  return [...document.querySelectorAll('#grid .card')].map(c => {
    const spark = c.querySelector('.price-track .spark');
    const isData = !!c.querySelector('.price-track .spark--data');
    const circles = isData ? [...spark.querySelectorAll('circle')] : [];
    const labels = isData ? [...spark.querySelectorAll('text')].map(t => ({text: t.textContent, cls: t.getAttribute('class'), ...rectOf(t)})) : [];
    const det = c.querySelector('details.price-history');
    let detInfo = null;
    if (det) {
      const ex = det.querySelector('.spark--expanded');
      const rows = [...det.querySelectorAll('li')].map(li => li.innerText.replace(/\\s+/g, ' ').trim());
      let exLabels = [], exCircles = 0, exRect = null, exOverflow = null, exPolygon = false;
      if (ex) {
        exRect = rectOf(ex);
        exCircles = ex.querySelectorAll('circle').length;
        exPolygon = !!ex.querySelector('polygon.spark-area');
        exLabels = [...ex.querySelectorAll('text')].map(t => ({text: t.textContent, cls: t.getAttribute('class'), ...rectOf(t)}));
        exOverflow = ex.scrollWidth > ex.clientWidth + 1;
      }
      detInfo = {open: det.open, rows, exCircles, exLabels, exRect, exOverflow, exPolygon};
    }
    return {
      id: c.dataset.id,
      isData,
      circleCount: circles.length,
      firstR: circles.length ? parseFloat(circles[0].getAttribute('r')) : 0,
      lastR: circles.length ? parseFloat(circles[circles.length - 1].getAttribute('r')) : 0,
      hasPolygon: isData ? !!spark.querySelector('polygon.spark-area') : false,
      labels,
      sparkRect: isData ? rectOf(spark) : null,
      cardRect: rectOf(c),
      cardOverflow: c.scrollWidth > c.clientWidth + 1,
      det: detInfo,
    };
  });
}"""


def graph_info(page):
    return page.evaluate(GRAPH_JS)


def inline_label_texts(gc):
    return [l["text"] for l in gc["labels"]]


def label_problems(gc):
    """라벨 겹침 쌍 · 그래프(카드) 밖으로 넘친 라벨 목록"""
    bad = overlapping_pairs(gc["labels"])
    boundary = gc["sparkRect"] or gc["cardRect"]
    outside = [l["text"] for l in gc["labels"] if l["left"] < boundary["left"] - 0.5 or l["right"] > boundary["right"] + 0.5]
    return bad, outside


VIEW_JS = """() => {
  const vh = window.innerHeight;
  const grid = document.getElementById('grid');
  const cards = [...grid.querySelectorAll('.card')];
  const rect = el => el.getBoundingClientRect();
  const first = cards[0] || null;
  const thumb = first ? first.querySelector('.thumb') : null;
  const tr = thumb ? rect(thumb) : null;
  const btn = v => document.querySelector('.view-btn[data-view="' + v + '"]');
  const visible = cards.filter(c => { const r = rect(c); return r.top >= 0 && r.bottom <= vh; });
  const nameEl = first ? first.querySelector('.card-name') : null;
  const badgeEl = first ? first.querySelector('.badge') : null;
  const rowStatusEl = first ? first.querySelector('.row-status') : null;
  const br = badgeEl ? rect(badgeEl) : null;
  const nameRect = nameEl ? rect(nameEl) : null;
  return {
    isList: grid.classList.contains('is-list'),
    dataView: grid.dataset.view || null,
    cols: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
    visibleCount: visible.length,
    visibleIds: visible.map(c => c.dataset.id),
    thumbW: tr ? +tr.width.toFixed(1) : null,
    thumbH: tr ? +tr.height.toFixed(1) : null,
    thumbRatio: tr ? +(tr.height / tr.width).toFixed(3) : null,
    badge: br ? { w: +br.width.toFixed(1), h: +br.height.toFixed(1) } : null,
    rowStatusShown: rowStatusEl ? (getComputedStyle(rowStatusEl).display !== 'none') : false,
    rowStatusText: rowStatusEl ? rowStatusEl.textContent : null,
    kickerShown: first ? getComputedStyle(first.querySelector('.card-kicker')).display !== 'none' : null,
    firstTop: first ? +rect(first).top.toFixed(1) : null,
    firstBottom: first ? +rect(first).bottom.toFixed(1) : null,
    firstHeight: first ? +rect(first).height.toFixed(1) : null,
    nameClipped: nameEl ? (nameEl.scrollWidth > nameEl.clientWidth + 1 || nameEl.scrollHeight > nameEl.clientHeight + 1) : null,
    listPressed: btn('list') ? btn('list').getAttribute('aria-pressed') : null,
    gridPressed: btn('grid') ? btn('grid').getAttribute('aria-pressed') : null,
    scrollW: document.documentElement.scrollWidth,
    vw: window.innerWidth,
    gridTop: +rect(grid).top.toFixed(1),
  };
}"""


def view_state(page):
    return page.evaluate(VIEW_JS)


def card_state(page):
    return page.evaluate(
        """() => {
          const cards = [...document.querySelectorAll('#grid .card')];
          return {
            count: cards.length,
            ids: cards.map(c => c.dataset.id),
            names: cards.map(c => c.querySelector('.card-name').textContent),
            prices: cards.map(c => (c.querySelector('.price strong').textContent || '')),
            countText: document.getElementById('result-count').textContent.trim(),
            moreHidden: document.getElementById('more-btn').hidden,
            moreText: document.getElementById('more-btn').textContent.trim(),
            emptyHidden: document.getElementById('empty-box').hidden,
            gridHidden: document.getElementById('grid').hidden,
            activeTab: (document.querySelector('.tab[aria-selected="true"]') || {}).dataset?.category || null,
            activeChip: (document.querySelector('.chip[aria-pressed="true"]') || {}).dataset?.partner || null,
            activeGroup: (document.querySelector('#subtabs .subchip[aria-pressed="true"]') || {}).dataset?.group || null,
            sortValue: document.getElementById('sort').value,
          };
        }"""
    )


def body_text_all(page) -> str:
    return page.locator("body").inner_text()


def groups_info(page):
    return page.evaluate(
        """() => {
          const grid = document.getElementById('grid');
          const sections = [...grid.querySelectorAll('.group')].map(sec => {
            const head = sec.querySelector('.group-head');
            const hr = head ? head.getBoundingClientRect() : null;
            const cards = [...sec.querySelectorAll('.card')];
            const rects = cards.map(c => c.getBoundingClientRect());
            return {
              group: sec.dataset.group,
              title: head && head.querySelector('.group-title') ? head.querySelector('.group-title').textContent : '',
              count: head && head.querySelector('.group-count') ? parseInt(head.querySelector('.group-count').textContent, 10) : 0,
              ids: cards.map(c => c.dataset.id),
              headTop: hr ? +hr.top.toFixed(1) : null,
              headBottom: hr ? +hr.bottom.toFixed(1) : null,
              firstCardTop: rects.length ? +rects[0].top.toFixed(1) : null,
              lastCardBottom: rects.length ? +rects[rects.length - 1].bottom.toFixed(1) : null,
            };
          });
          return {
            grouped: grid.classList.contains('is-grouped'),
            headCount: grid.querySelectorAll('.group-head').length,
            sectionCount: sections.length,
            sections,
          };
        }"""
    )


def subtab_info(page):
    return page.evaluate(
        """() => {
          const nav = document.getElementById('subtabs');
          return {
            hidden: !!nav.hidden,
            items: [...nav.querySelectorAll('.subchip')].map(s => {
              const r = s.getBoundingClientRect();
              return {
                group: s.dataset.group,
                label: s.textContent.trim(),
                name: s.childNodes.length ? s.childNodes[0].textContent.trim() : '',
                count: parseInt((s.querySelector('.subchip-count') || {}).textContent || '0', 10),
                pressed: s.getAttribute('aria-pressed') === 'true',
                rect: { left: +r.left.toFixed(1), right: +r.right.toFixed(1), top: +r.top.toFixed(1), width: +r.width.toFixed(1) },
              };
            }),
          };
        }"""
    )


def check_grouped(page, cid: str, where: str, expected_ids=None):
    """현재 화면이 cid 탭의 소분류 섹션 목록화와 정확히 일치하는지 검사한다."""
    gi = groups_info(page)
    expected = GROUP_EXPECT[cid]
    got = [(s["group"], s["title"], s["count"]) for s in gi["sections"]]
    ids_ok = all(s["ids"] == group_ids(cid, s["group"]) for s in gi["sections"])
    order_ok = all(
        s["headBottom"] is not None and s["firstCardTop"] is not None and s["headBottom"] <= s["firstCardTop"] + 0.5
        for s in gi["sections"]
    )
    stacked = all(
        gi["sections"][i]["lastCardBottom"] <= gi["sections"][i + 1]["headTop"] + 0.5
        for i in range(len(gi["sections"]) - 1)
    )
    flat_ids = [pid for s in gi["sections"] for pid in s["ids"]]
    want_ids = grouped_ids(cid) if expected_ids is None else expected_ids
    check(f"{where}: 소분류 섹션 목록화 = {len(expected)}개 섹션 {[(l, n) for _, l, n in expected]} · 섹션별 소속·순서 일치 · 헤더가 섹션 상품 위·섹션 간 겹침 0",
          gi["grouped"] and gi["sectionCount"] == len(expected) and got == expected and ids_ok
          and order_ok and stacked and flat_ids == want_ids and sum(s["count"] for s in gi["sections"]) == len(want_ids),
          f"grouped={gi['grouped']} / {[(s['title'], s['count']) for s in gi['sections']]} / ids={flat_ids[:4]}… / 헤더-카드 간격 {order_ok} / 섹션 누적 {stacked}")
    return gi


def tab_info(page):
    return page.evaluate(
        """() => [...document.querySelectorAll('#tabs .tab')].map(t => {
          const r = t.getBoundingClientRect();
          return {
            id: t.dataset.category,
            label: (t.querySelector('.tab-label') || {}).textContent || '',
            count: parseInt((t.querySelector('.tab-count') || {}).textContent || '0', 10),
            selected: t.getAttribute('aria-selected') === 'true',
            rect: { left: +r.left.toFixed(1), right: +r.right.toFixed(1), top: +r.top.toFixed(1), width: +r.width.toFixed(1) },
          };
        })"""
    )


def layout_metrics(page):
    return page.evaluate(
        """() => {
          const vw = window.innerWidth, vh = window.innerHeight;
          const rect = el => { if (!el) return null; const b = el.getBoundingClientRect();
            return { top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), left:+b.left.toFixed(1), right:+b.right.toFixed(1),
                     width:+b.width.toFixed(1), height:+b.height.toFixed(1) }; };
          const lineCount = el => {
            if (!el) return 0;
            const range = document.createRange(); range.selectNodeContents(el);
            const tops = new Set([...range.getClientRects()].map(r => Math.round(r.top)));
            return tops.size;
          };
          const q = s => document.querySelector(s);
          const strip = q('#disclosure-top');
          const cards = [...document.querySelectorAll('#grid .card')].map((c, i) => {
            const r = rect(c);
            return { i, name: c.querySelector('.card-name').textContent, top:r.top, bottom:r.bottom, left:r.left, width:r.width };
          });
          const first = q('#grid .card');
          const thumb = first ? first.querySelector('.thumb') : null;
          const badge = first ? first.querySelector('.badge') : null;
          const status = first ? first.querySelector('.chip-status') : null;
          const fr = rect(first), br = rect(badge), sr = rect(status), tr = rect(thumb);
          const notice = q('#price-notice');
          return {
            vw, vh,
            scrollW: document.documentElement.scrollWidth,
            inapp: rect(q('#inapp-banner')), inappLines: lineCount(q('#inapp-text')),
            masthead: rect(q('.masthead')), wordmark: rect(q('#brand-name')), sub: rect(q('#brand-subtitle')), mail: rect(q('#mail-top')),
            strip: rect(strip), stripHidden: strip ? strip.hidden : true,
            stripLines: lineCount(q('#disclosure-short')),
            stripBg: strip ? getComputedStyle(strip).backgroundColor : null,
            bodyBg: getComputedStyle(document.body).backgroundColor,
            stripColor: getComputedStyle(q('#disclosure-short')).color,
            bannerHidden: q('#banner').hidden, bannerHtml: q('#banner').innerHTML, bannerH: q('#banner').offsetHeight,
            notice: rect(notice), noticeHidden: notice ? notice.hidden : true, noticeText: notice ? notice.textContent.trim() : '',
            tabsWrap: rect(q('#tabs-wrap')), tabRadius: getComputedStyle(q('.tab')).borderRadius,
            subtabs: rect(q('#subtabs')),
            toolbar: rect(q('#toolbar')), meta: rect(q('.toolbar-meta')), grid: rect(q('#grid')),
            cards,
            visibleCards: cards.filter(c => c.top >= 0 && c.bottom <= vh),
            firstCard: fr ? {
              ...fr, draft: first.classList.contains('is-draft'), links: first.querySelectorAll('a').length,
              hasBtn: !!first.querySelector('.card-btn'),
              kicker: first.querySelector('.card-kicker')?.textContent || '',
              name: first.querySelector('.card-name')?.textContent || '',
              price: first.querySelector('.price strong')?.textContent || '',
              reason: first.querySelector('.card-reason')?.textContent || '',
              trend: first.querySelector('.trend')?.textContent.trim() || '',
              caption: first.querySelector('.price-caption')?.textContent || '',
              sparkClass: first.querySelector('.spark')?.getAttribute('class') || '',
              badge: badge?.textContent.trim() || '',
              badgePos: br ? { dxLeft:+(br.left - fr.left).toFixed(1), dyTop:+(br.top - fr.top).toFixed(1) } : null,
              status: status?.textContent.trim() || '',
              statusPos: sr ? { dxRight:+(fr.right - sr.right).toFixed(1), dyTop:+(sr.top - fr.top).toFixed(1) } : null,
              thumbRatio: tr ? +(tr.height / tr.width).toFixed(3) : null,
              thumbBg: thumb ? getComputedStyle(thumb).backgroundColor : null,
              nameFont: getComputedStyle(first.querySelector('.card-name')).fontSize,
              nameWeight: getComputedStyle(first.querySelector('.card-name')).fontWeight,
              priceFont: getComputedStyle(first.querySelector('.price strong')).fontSize,
              priceWeight: getComputedStyle(first.querySelector('.price strong')).fontWeight,
            } : null,
            bodyFont: getComputedStyle(document.body).fontFamily,
            wordmarkFont: getComputedStyle(q('#brand-name')).fontFamily,
          };
        }"""
    )


FONTS_JS = """async () => {
  await document.fonts.ready;
  const faces = [...document.fonts].filter(f => /Pretendard/i.test(f.family));
  const loaded = faces.filter(f => f.status === 'loaded');
  const specs = {
    w400: '400 16px "Pretendard Variable"',
    w500: '500 13px "Pretendard Variable"',
    w600: '600 13px "Pretendard Variable"',
    w700: '700 15px "Pretendard Variable"',
    w800: '800 14px "Pretendard Variable"',
  };
  const checks = {};
  for (const k of Object.keys(specs)) checks[k] = document.fonts.check(specs[k], '가나다 ABC 123');
  const fam = sel => { const el = document.querySelector(sel); return el ? getComputedStyle(el).fontFamily : null; };
  const fams = {
    body: fam('body'),
    wordmark: fam('#brand-name'),
    footerBrand: fam('#footer-brand'),
    tab: fam('#tabs .tab'),
    subchip: fam('#subtabs .subchip'),
    chip: fam('#partner-chips .chip'),
    search: fam('#search'),
    sort: fam('#sort'),
    cardName: fam('#grid .card .card-name'),
    cardReason: fam('#grid .card .card-reason'),
    price: fam('#grid .card .price strong'),
    badge: fam('#grid .card .badge'),
    rowStatus: fam('#grid .card .row-status'),
    status: fam('#grid .card .chip-status'),
    moreBtn: fam('#more-btn'),
    footer: fam('.footer'),
    disclosure: fam('#disclosure-short'),
  };
  const tnum = sel => { const el = document.querySelector(sel); return el ? getComputedStyle(el).fontVariantNumeric : null; };
  const nums = {
    price: tnum('#grid .card .price strong'),
    tabCount: tnum('#tabs .tab .tab-count'),
    subchipCount: tnum('#subtabs .subchip .subchip-count'),
    groupCount: tnum('#grid .group .group-count'),
    resultCount: tnum('#result-count'),
    rowStatus: tnum('#grid .card .row-status'),
  };
  const wmEl = document.querySelector('#brand-name');
  const wm = wmEl ? getComputedStyle(wmEl) : null;
  const wordmark = wm ? { weight: wm.fontWeight, letterSpacing: wm.letterSpacing, fontSize: wm.fontSize, transform: wm.textTransform, family: wm.fontFamily } : null;
  const fontRes = performance.getEntriesByType('resource')
    .filter(e => /\\/assets\\/fonts\\//.test(e.name))
    .map(e => ({ name: e.name.split('/').pop(), transfer: e.transferSize, encoded: e.encodedBodySize, status: e.responseStatus, duration: +e.duration.toFixed(1) }));
  let cssFontFaces = 0;
  const externalSrc = [];
  for (const sheet of document.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch (e) { continue; }
    for (const r of rules) {
      if (r.type === 5) {
        cssFontFaces++;
        const src = r.style.getPropertyValue('src') || '';
        if (/https?:\\/\\//i.test(src)) externalSrc.push(src.slice(0, 80));
      }
    }
  }
  const fontLinks = [...document.querySelectorAll('link[href]')].map(l => l.getAttribute('href')).filter(h => /fonts\\.(googleapis|gstatic)|jsdelivr|unpkg|cdn/i.test(h));
  return {
    faces: faces.length,
    loaded: loaded.length,
    loadedFamilies: [...new Set(loaded.map(f => f.family))],
    checks, fams, nums, wordmark, fontRes, cssFontFaces, externalSrc, fontLinks,
  };
}"""


def fonts_info(page):
    return page.evaluate(FONTS_JS)


def run():
    bucket = {"console": [], "pageerrors": [], "failed": [], "requests": []}

    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ================= 모바일 390×844 =================
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        attach(page, bucket)
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector("#grid .card")

        s0 = card_state(page)
        check("모바일 초기 렌더: 첫 탭 '생필품'(essentials) 선택", s0["activeTab"] == "essentials" and s0["activeTab"] == CAT_IDS[0], str(s0["activeTab"]))
        tabs0 = tab_info(page)
        check("2탭 분리 UI: 상부 카테고리 필 = [생필품 13 · 여행 준비물 8] · 3탭(생활비) 없음 · 한 줄 · 390px 가로 넘침 없음",
              [t["label"] for t in tabs0] == [CAT_LABEL[c] for c in CAT_IDS] == ["생필품", "여행 준비물"]
              and [t["count"] for t in tabs0] == [len(CAT_PRODUCT_IDS[c]) for c in CAT_IDS] == [13, 8]
              and [t["selected"] for t in tabs0] == [True, False]
              and len({round(t["rect"]["top"]) for t in tabs0}) == 1
              and all(0 <= t["rect"]["left"] and t["rect"]["right"] <= 390 for t in tabs0)
              and "saving" not in CAT_IDS and "생활비" not in body_text_all(page),
              "; ".join(f"{t['label']} {t['count']}개 [{t['rect']['left']}~{t['rect']['right']}]" for t in tabs0))
        check("모바일 초기 카드: 생필품 탭 상품 13개 전부 · 더 보기 숨김(페이지 크기 24 이상) · 표시 문구에 '생활비' 없음",
              s0["count"] == len(CAT_PRODUCT_IDS["essentials"]) == 13 and s0["ids"] == grouped_ids("essentials")
              and s0["names"] == grouped_names("essentials") and s0["moreHidden"]
              and s0["countText"].strip() == "총 13개 상품"
              and "생활비" not in body_text_all(page),
              f"카드 {s0['count']}개 / ids={s0['ids']} / {s0['countText']}")
        check("제휴사 필터 초기값 전체 · 기본 정렬 최신순 · 소분류 칩 초기 선택 '전체'",
              s0["activeChip"] == "all" and s0["sortValue"] == "latest" and s0["activeGroup"] == "all",
              f"chip={s0['activeChip']} / sort={s0['sortValue']} / group={s0['activeGroup']}")

        # --- 소분류 목록화: 생필품 탭 = 욕실·세탁 6 · 주방·식료품 5 · 생활 잡화 2 ---
        check_grouped(page, "essentials", "생필품 탭(기본 최신순)")
        st0 = subtab_info(page)
        want_sub0 = [("all", "전체", 13)] + [(g, l, n) for g, l, n in GROUP_EXPECT["essentials"]]
        got_sub0 = [(s["group"], s["name"], s["count"]) for s in st0["items"]]
        check("소분류 칩(생필품): [전체 13 · 욕실·세탁 6 · 주방·식료품 5 · 생활 잡화 2] · 탭 바로 아래 한 줄 · 390px 가로 넘침 없음 · '전체'만 눌림",
              (not st0["hidden"]) and got_sub0 == want_sub0
              and [s["pressed"] for s in st0["items"]] == [True, False, False, False]
              and len({round(s["rect"]["top"]) for s in st0["items"]}) == 1
              and all(0 <= s["rect"]["left"] and s["rect"]["right"] <= 390 for s in st0["items"]),
              "; ".join(f"{s['label']} pressed={s['pressed']} [{s['rect']['left']}~{s['rect']['right']}]" for s in st0["items"]))

        # --- 기본 보기: 컴팩트 리스트(list) ---
        lv = view_state(page)
        check("모바일 기본 보기 = 컴팩트 리스트(list): #grid.is-list · 토글 list 눌림/grid 안 눌림 · 1열",
              lv["isList"] and lv["dataView"] == "list" and lv["cols"] == 1
              and lv["listPressed"] == "true" and lv["gridPressed"] == "false",
              f"isList={lv['isList']} / data-view={lv['dataView']} / cols={lv['cols']} / list={lv['listPressed']} grid={lv['gridPressed']}")
        check("모바일 리스트 첫 화면(390×844): 생필품 목록 3개 이상 완전 노출 · 작은 정사각 썸네일 56~64px · 가로 넘침 없음 · '준비중' 태그 · 섹션 헤더 노출",
              lv["visibleCount"] >= 3 and 56 <= lv["thumbW"] <= 64 and abs(lv["thumbW"] - lv["thumbH"]) <= 1
              and lv["scrollW"] <= 390 and lv["rowStatusShown"] and lv["rowStatusText"] == "준비중"
              and lv["kickerShown"] is False and lv["nameClipped"] is False,
              f"완전 노출 {lv['visibleCount']}개(첫 행 {lv['firstTop']}~{lv['firstBottom']}, 높이 {lv['firstHeight']}px) / 썸네일 {lv['thumbW']}×{lv['thumbH']} / ids={lv['visibleIds'][:6]} / scrollW={lv['scrollW']}")
        page.mouse.move(2, 2)
        page.wait_for_timeout(150)
        page.screenshot(path=str(ROOT / "preview-mobile-top.png"), full_page=False)

        # 뷰 전환 토글: 카드(grid)로 전환
        page.click('.view-btn[data-view="grid"]')
        page.wait_for_timeout(200)
        gvv = view_state(page)
        check("뷰 전환 토글 → 카드(grid): is-list 해제 · 2열 그리드 · 토글 상태 반전 · url view=grid",
              (not gvv["isList"]) and gvv["dataView"] == "grid" and gvv["cols"] == 2
              and gvv["listPressed"] == "false" and gvv["gridPressed"] == "true" and "view=grid" in page.url
              and gvv["rowStatusShown"] is False,
              f"isList={gvv['isList']} / cols={gvv['cols']} / grid={gvv['gridPressed']} / url={page.url}")

        m = layout_metrics(page)
        cards = cards_info(page)

        # --- 타이포·톤 ---
        check("본문 폰트: 모던 고딕 스택(Pretendard Variable 최우선 · Apple SD Gothic Neo · Noto Sans KR, 세리프 없음)",
              "Pretendard Variable" in m["bodyFont"] and "Pretendard" in m["bodyFont"] and "Apple SD Gothic Neo" in m["bodyFont"] and "Noto Sans KR" in m["bodyFont"]
              and "Georgia" not in m["bodyFont"] and "Georgia" not in m["wordmarkFont"]
              and "Pretendard Variable" in m["wordmarkFont"],
              m["bodyFont"][:120])

        # --- Pretendard 웹폰트 실제 로드·통일·자체 호스팅 ---
        fi = fonts_info(page)
        font_res = fi["fontRes"]
        font_bytes = sum((r["encoded"] or 0) for r in font_res)
        check("웹폰트 Pretendard Variable 실제 loaded: document.fonts에 Pretendard family 로드 · 400/500/600/700/800 웨이트 check 모두 true",
              fi["loaded"] >= 10 and all(fi["checks"].values()) and "Pretendard Variable" in fi["loadedFamilies"],
              f"@font-face {fi['faces']}개 중 loaded {fi['loaded']}개 / families={fi['loadedFamilies']} / checks={fi['checks']}")
        bad_fam = [k for k, v in fi["fams"].items() if not v or not v.startswith('"Pretendard Variable"')]
        bad_serif = [k for k, v in fi["fams"].items() if v and ("Georgia" in v or "serif" in v.lower().replace("sans-serif", ""))]
        check("타이포 통일: 본문·워드마크·푸터 브랜드·탭·소분류 칩·제휴사 칩·검색·정렬·상품명·가격·배지·상태·버튼·공정위 띠 모두 최상위 'Pretendard Variable' (세리프/명조 0)",
              not bad_fam and not bad_serif,
              f"미적용 {bad_fam or '없음'} / 세리프 {bad_serif or '없음'} / 확인 {len(fi['fams'])}종")
        check("Pretendard 자체 호스팅: 폰트 요청 전부 로컬 /assets/fonts/PretendardVariable.subset.*.woff2(200) · 전송 합계 700KB 이하 · CSS @font-face src 전부 로컬 · 외부 폰트 link 0건",
              len(font_res) >= 10 and all(r["name"].startswith("PretendardVariable.subset.") and r["name"].endswith(".woff2") and r["status"] == 200 for r in font_res)
              and font_bytes <= 700_000 and fi["cssFontFaces"] >= 17 and len(fi["externalSrc"]) == 0 and len(fi["fontLinks"]) == 0,
              f"폰트 요청 {len(font_res)}건 / 전송 {font_bytes / 1024:.1f}KB / @font-face {fi['cssFontFaces']}개 / 외부 src {fi['externalSrc'] or 0} / 외부 링크 {fi['fontLinks'] or 0}")
        check("숫자 정렬: 가격·탭 개수·소분류 개수·섹션 개수·결과 수·상태 배지 font-variant-numeric = tabular-nums",
              all(v == "tabular-nums" for v in fi["nums"].values()),
              json.dumps(fi["nums"], ensure_ascii=False))
        wm = fi["wordmark"] or {}
        wm_ls = float((wm.get("letterSpacing") or "0px").replace("px", ""))
        check("워드마크 'VIALIS SELECT': Pretendard Variable · 800 · uppercase · letter-spacing 0.07em(14px에서 0.98px) · 세리프 없음",
              (wm.get("family") or "").startswith('"Pretendard Variable"') and wm.get("weight") == "800" and wm.get("transform") == "uppercase"
              and abs(wm_ls - 0.98) <= 0.05 and "serif" not in (wm.get("family") or "").lower().replace("sans-serif", ""),
              json.dumps(wm, ensure_ascii=False))

        check("배경 화이트 · 상단 공정위 띠는 다른 배경색으로 구분",
              m["bodyBg"] == "rgb(255, 255, 255)" and m["stripBg"] != m["bodyBg"] and m["stripColor"] != "rgb(17, 17, 17)",
              f"body={m['bodyBg']} / strip={m['stripBg']} / strip글자={m['stripColor']}")

        # --- 인앱 안내 바 (슬림 1줄) ---
        inapp_txt = page.locator("#inapp-text").inner_text()
        check("인앱 안내 바: 1줄 · 높이 32~36px · 문구",
              page.locator("#inapp-banner").is_visible() and "외부 브라우저에서 열기" in inapp_txt
              and m["inappLines"] == 1 and 28 <= m["inapp"]["height"] <= 36,
              f"'{inapp_txt}' / 높이 {m['inapp']['height']}px / {m['inappLines']}줄")

        # --- 헤더 ---
        check("헤더 1줄: VIALIS SELECT + 부제목(h1) + 협업 문의(mailto) · 높이 40~56px",
              "VIALIS SELECT" in page.locator("#brand-name").inner_text().upper()
              and page.locator("#brand-subtitle").inner_text() == CONFIG["brand"]["subtitle"]
              and page.locator("#brand-subtitle").inner_text() == "생필품·여행 준비물"
              and "vialis.lab@gmail.com" in (page.locator("#mail-top").get_attribute("href") or "")
              and "협업" in page.locator("#mail-top").inner_text()
              and 40 <= m["masthead"]["height"] <= 56
              and abs(m["wordmark"]["top"] - m["mail"]["top"]) < 12,
              f"워드마크 '{page.locator('#brand-name').inner_text()}' / 부제 '{page.locator('#brand-subtitle').inner_text()}' / 버튼 '{page.locator('#mail-top').inner_text().strip()}' / 헤더 높이 {m['masthead']['height']}px")

        # --- 상단 공정위 슬림 띠 (훼손 금지: 확정형·3사 명시 그대로) ---
        strip_text = page.locator("#disclosure-short").inner_text()
        check("상단 공정위 띠: 보이고 · 헤더 직하 · 1~2줄 · 높이 36~52px",
              (not m["stripHidden"]) and abs(m["strip"]["top"] - m["masthead"]["bottom"]) <= 1.5
              and 1 <= m["stripLines"] <= 2 and 36 <= m["strip"]["height"] <= 52,
              f"top {m['strip']['top']} (헤더 bottom {m['masthead']['bottom']}) / 높이 {m['strip']['height']}px / {m['stripLines']}줄")
        check("상단 공정위 띠 문구: 3사 명시 · 확정형 표현 · 조건부 표현 금지",
              all(k in strip_text for k in ["광고", "제휴 링크 포함", "쿠팡 파트너스", "네이버 쇼핑 커넥트", "올리브영", "수수료를 제공받습니다"])
              and "받을 수 있음" not in strip_text and "수수료를 받을 수" not in strip_text
              and "큐레이터" in strip_text,
              strip_text)
        check("상단 띠 → 카테고리 필 → 소분류 칩 → 툴바 → 가격 안내 → 그리드 순서",
              m["strip"]["bottom"] <= m["tabsWrap"]["top"] + 0.5 <= m["subtabs"]["top"] + 0.5 <= m["toolbar"]["top"] + 0.5
              and m["toolbar"]["bottom"] <= m["notice"]["top"] + 0.5
              and m["notice"]["bottom"] <= m["grid"]["top"] + 0.5,
              f"strip {m['strip']['bottom']} ≤ tabs {m['tabsWrap']['top']} ≤ subtabs {m['subtabs']['top']} ≤ toolbar {m['toolbar']['top']} / toolbar {m['toolbar']['bottom']} ≤ notice {m['notice']['top']} ≤ grid {m['grid']['top']}")

        # --- 빈 배너 슬롯 숨김 ---
        body_text = page.locator("body").inner_text()
        check("빈 배너 슬롯(mode: empty) 완전히 숨김: hidden · innerHTML 빈값 · 높이 0 · 문구 없음",
              m["bannerHidden"] and m["bannerHtml"] == "" and m["bannerH"] == 0 and "협업 배너 자리" not in body_text and "배너 자리" not in body_text,
              f"hidden={m['bannerHidden']} / innerHTML len={len(m['bannerHtml'])} / 높이 {m['bannerH']}px")

        # --- 가격·재고 기준 안내 ---
        check("가격·재고 기준 안내: 툴바 아래·그리드 위에 노출(정확한 문구)",
              (not m["noticeHidden"]) and m["noticeText"] == PRICE_NOTICE and 14 <= m["notice"]["height"] <= 56,
              f"'{m['noticeText']}' / 높이 {m['notice']['height']}px")

        # --- 첫 화면 카드 노출 (bounding box 실측) ---
        vis = m["visibleCards"]
        rows = {}
        for c in m["cards"]:
            rows.setdefault(c["top"], []).append(c)
        row_tops = sorted(rows)
        row_desc = "; ".join(
            f"{i+1}행 top {rows[t][0]['top']} bottom {rows[t][0]['bottom']} ({len(rows[t])}장: " + ", ".join(c["name"] for c in rows[t]) + ")"
            for i, t in enumerate(row_tops[:2])
        )
        check("첫 화면(390×844) 안에 2열 카드 1행(2장) 이상 완전 노출 (y < 844)",
              len(vis) >= 2 and len(rows[row_tops[0]]) == 2 and all(c["top"] < 844 and c["bottom"] <= 844 for c in vis[:2]),
              f"완전 노출 {len(vis)}개 / {row_desc}")
        second_top = row_tops[1] if len(row_tops) > 1 else None
        check("2행 카드도 첫 화면 하단에 걸쳐 노출(자연스러운 이어짐)",
              second_top is not None and second_top < 844,
              f"2행 top {second_top} < 844")
        check("첫 화면: 공정위 띠(top<130) · 카테고리 필 · 검색 · 카드 순으로 한 화면에 들어옴",
              m["strip"]["top"] < 130 and m["strip"]["bottom"] <= 150 and m["firstCard"]["top"] < 420,
              f"strip top {m['strip']['top']} / tabs bottom {m['tabsWrap']['bottom']} / toolbar bottom {m['toolbar']['bottom']} / 카드 top {m['firstCard']['top']}")

        # --- 카드 구조 ---
        fc = m["firstCard"]
        check("카드: 4:5 썸네일(#F4F3F0) · 제휴사 태그 좌상단 · '준비중' 배지 우상단",
              abs(fc["thumbRatio"] - 1.25) <= 0.02 and fc["thumbBg"] == "rgb(244, 243, 240)"
              and fc["badge"] == FIRST_PARTNER_LABEL and fc["badgePos"]["dxLeft"] <= 14 and fc["badgePos"]["dyTop"] <= 14
              and fc["status"] == "준비중" and fc["statusPos"]["dxRight"] <= 14 and fc["statusPos"]["dyTop"] <= 14,
              f"썸네일 비율 {fc['thumbRatio']} (4:5=1.25) / 배지 '{fc['badge']}' 좌 {fc['badgePos']['dxLeft']}·상 {fc['badgePos']['dyTop']} / 상태 '{fc['status']}' 우여백 {fc['statusPos']['dxRight']}·상 {fc['statusPos']['dyTop']}")
        check("카드 정보 순서: 카테고리 힌트 → 상품명 → 가격+변동 배지 → 스펙 문구 → 스파크라인+기준일",
              fc["kicker"] == CAT_LABEL["essentials"] and fc["name"] == FIRST["name"] and fc["price"] == f"{FIRST['price']:,}원"
              and fc["reason"] == FIRST["reason"] and fc["trend"] == "예시·제휴 승인 전" and fc["caption"] == "기준일 미확인"
              and 13 <= float(fc["nameFont"].replace("px", "")) <= 14 and int(fc["nameWeight"]) == 500
              and 14 <= float(fc["priceFont"].replace("px", "")) <= 15 and int(fc["priceWeight"]) == 700,
              f"'{fc['kicker']}' / '{fc['name']}' {fc['nameFont']} w{fc['nameWeight']} / '{fc['price']}' {fc['priceFont']} w{fc['priceWeight']} / '{fc['reason']}' / '{fc['trend']}' / '{fc['caption']}'")
        check("draft 카드: 비활성 버튼 없음 · 링크 없음 · is-draft",
              fc["draft"] and fc["links"] == 0 and not fc["hasBtn"],
              f"draft={fc['draft']} links={fc['links']} hasBtn={fc['hasBtn']}")
        check("카테고리 필: 알약형 라운드(≥100px)", m["tabRadius"] in ("999px",) or float(m["tabRadius"].replace("px", "")) >= 100, f"border-radius {m['tabRadius']}")

        # --- 가격 추적: draft 샘플은 데이터 스파크라인·등락 배지를 절대 지어내지 않는다 ---
        check(f"draft 샘플 전 카드({len(cards)}): '예시·제휴 승인 전' 배지 · '기준일 미확인' · 빈 그래프(SVG) 안내 · 데이터 스파크라인/가격 이력 없음",
              all(c["trend"] == "예시·제휴 승인 전" and "trend--sample" in c["trendClass"]
                  and c["priceState"] == "sample" and c["caption"] == "기준일 미확인"
                  and (not c["hasDataSpark"]) and (not c["hasPolyline"]) and c["hasEmptySpark"] and c["hasEmptySpark"] == (c["sparkClass"] == "spark spark--empty")
                  and (not c["hasDetails"]) and c["detailsCount"] == 0
                  for c in cards),
              "; ".join(f"{c['id']}:{c['trend']}/{c['priceState']}/{c['sparkClass']}/{c['caption']}" for c in cards[:3]) + f" … 총 {len(cards)}장")
        check("draft 샘플 첫 카드: 스파크라인은 장식용 빈 점선(SVG)이며 가격 수치·날짜 라벨 없음",
              cards[0]["sparkRole"] in (None, "") and cards[0]["sparkLabel"] == "" and cards[0]["hasEmptySpark"],
              f"role={cards[0]['sparkRole']!r} aria-label={cards[0]['sparkLabel']!r} class={cards[0]['sparkClass']!r}")

        # --- draft 샘플에 가짜 최저가/후기성·경험 암시 문구 없음 ---
        hits = [w for w in FORBIDDEN_IN_SAMPLES if w in body_text]
        check("draft 샘플 화면에 가짜 최저가·후기성/경험 암시 문구 없음",
              not hits, ("검출: " + ", ".join(hits)) if hits else "검출 0건")

        # --- 모바일 390px 2열 카드: 설명 16자 이내 · 말줄임/잘림 없음 ---
        def text_checks(card_list, where: str):
            too_long = [(c["id"], c["reasonLen"], c["reason"]) for c in card_list if c["reasonLen"] > 16 or c["reasonLen"] == 0]
            clipped = [c["id"] for c in card_list if c["reasonClipped"]]
            ellipsis = [c["id"] for c in card_list if (c["reasonTextOverflow"] == "ellipsis") or (c["reasonWhiteSpace"] == "nowrap")]
            check(f"{where} 카드 스펙 설명: 공백 포함 16자 이내 · 말줄임/잘림 없음 (전수 {len(card_list)}장)",
                  not too_long and not clipped and not ellipsis,
                  f"최대 {max(c['reasonLen'] for c in card_list)}자 / 초과 {too_long or '없음'} / 잘림 {clipped or '없음'} / ellipsis {ellipsis or '없음'}")
            name_clipped = [c["id"] for c in card_list if c["nameClipped"] or c["nameTextOverflow"] == "ellipsis"]
            check(f"{where} 카드 제목: 말줄임/잘림 없음 (전수 {len(card_list)}장)",
                  not name_clipped,
                  f"잘림 {name_clipped or '없음'} / 최대 높이 {max(c['nameHeight'] for c in card_list)}px")

        text_checks(cards, "생필품 탭")

        # 스크린샷 (카드 보기 전체) → 리스트로 복귀해 이후 기능 검증
        page.mouse.move(2, 2)
        page.screenshot(path=str(ROOT / "preview-mobile.png"), full_page=True)
        page.click('.view-btn[data-view="list"]')
        page.wait_for_timeout(200)
        bl = view_state(page)
        check("뷰 전환 토글 → 리스트 복귀: is-list·1열·토글 상태·url ?view 제거·썸네일 56~64px",
              bl["isList"] and bl["cols"] == 1 and bl["listPressed"] == "true" and bl["gridPressed"] == "false"
              and "view=grid" not in page.url and 56 <= bl["thumbW"] <= 64,
              f"isList={bl['isList']} / thumb {bl['thumbW']}×{bl['thumbH']} / url={page.url}")

        # --- 2탭 분리 + 소분류 목록화: 상부 탭(생필품·여행 준비물)을 각각 눌러 그 탭 상품만 따로 표시되는지 ---
        for cid in ["travel", "essentials"]:
            page.click(f'.tab[data-category="{cid}"]')
            page.wait_for_timeout(220)
            st = card_state(page)
            tc = cards_info(page)
            tabs_now = tab_info(page)
            others = sum(len(CAT_PRODUCT_IDS[o]) for o in CAT_IDS if o != cid)
            leaked = [c["id"] for c in tc if c["id"] not in CAT_PRODUCT_IDS[cid]]
            check(f"탭 '{CAT_LABEL[cid]}' 클릭 → '{CAT_LABEL[cid]}' 상품만 {len(CAT_PRODUCT_IDS[cid])}개 표시 (다른 탭 상품 {others}개는 0)",
                  st["activeTab"] == cid and st["count"] == len(CAT_PRODUCT_IDS[cid]) == len(tc)
                  and st["ids"] == grouped_ids(cid) and st["names"] == grouped_names(cid)
                  and not leaked and st["moreHidden"] and not st["gridHidden"]
                  and all(c["kicker"] == CAT_LABEL[cid] for c in tc)
                  and [t["selected"] for t in tabs_now] == [t["id"] == cid for t in tabs_now]
                  and st["countText"].strip() == f"총 {len(CAT_PRODUCT_IDS[cid])}개 상품"
                  and st["activeGroup"] == "all",
                  f"{st['countText']} / ids={st['ids']} / 선택 탭={st['activeTab']} / 다른 탭 혼입={leaked or '없음'}")
            text_checks(tc, f"{CAT_LABEL[cid]} 탭")
            check_grouped(page, cid, f"탭 '{CAT_LABEL[cid]}' 목록화")
            sti = subtab_info(page)
            want_sub = [("all", "전체", len(CAT_PRODUCT_IDS[cid]))] + [(g, l, n) for g, l, n in GROUP_EXPECT[cid]]
            check(f"탭 '{CAT_LABEL[cid]}' 소분류 칩 = {[l for _, l, _ in want_sub]} · 탭 전환 시 '전체' 기본 · 한 줄 · 390px 안",
                  [(s["group"], s["name"], s["count"]) for s in sti["items"]] == want_sub
                  and [s["pressed"] for s in sti["items"]] == [True] + [False] * len(GROUP_EXPECT[cid])
                  and len({round(s["rect"]["top"]) for s in sti["items"]}) == 1
                  and all(0 <= s["rect"]["left"] and s["rect"]["right"] <= 390 for s in sti["items"]),
                  "; ".join(f"{s['label']} pressed={s['pressed']}" for s in sti["items"]))

        # --- 탭 전환: 여행 준비물 (검색·필터 기준 탭) ---
        page.click('.tab[data-category="travel"]')
        page.wait_for_timeout(200)
        s2 = card_state(page)
        check("탭 전환(여행 준비물): 8개 · activeTab=travel · 더 보기 숨김", s2["activeTab"] == "travel" and s2["count"] == 8 and s2["moreHidden"], f"{s2['countText']} / 카드 {s2['count']}개")
        travel_cards = cards_info(page)
        travel_body = page.locator("body").inner_text()
        hits_travel = [w for w in FORBIDDEN_IN_SAMPLES if w in travel_body]
        check("여행 탭 draft 샘플에도 가짜 최저가·후기성 문구 없음", not hits_travel, ("검출: " + ", ".join(hits_travel)) if hits_travel else "검출 0건")
        check("여행 탭 카드도 '예시·제휴 승인 전' + 빈 그래프 안내만 표시",
              all(c["trend"] == "예시·제휴 승인 전" and c["priceState"] == "sample" and not c["hasDataSpark"] and c["hasEmptySpark"] and c["caption"] == "기준일 미확인" for c in travel_cards),
              f"{len(travel_cards)}장 전수")
        page.evaluate("window.scrollTo(0, 0)")
        page.mouse.move(2, 2)
        page.wait_for_timeout(250)
        page.screenshot(path=str(ROOT / "preview-mobile-travel.png"), full_page=True)

        # --- 소분류 칩: 누르면 해당 소분류 목록으로 바로 좁힘 ---
        page.click('#subtabs .subchip[data-group="power"]')
        page.wait_for_timeout(220)
        sc1 = card_state(page)
        gc1 = groups_info(page)
        check("소분류 칩 '전자·충전' 클릭: 전자·충전 2개만 · 섹션 1개(전자·충전 2) · 칩 눌림 · url group=power",
              sc1["count"] == 2 and sc1["ids"] == group_ids("travel", "power") and sc1["activeGroup"] == "power"
              and gc1["grouped"] and [s["group"] for s in gc1["sections"]] == ["power"]
              and gc1["sections"][0]["count"] == 2 and "group=power" in page.url
              and [s["pressed"] for s in subtab_info(page)["items"]] == [False, False, True, False],
              f"{sc1['names']} / url={page.url}")
        page.click('#subtabs .subchip[data-group="all"]')
        page.wait_for_timeout(220)
        sc2 = card_state(page)
        check("소분류 칩 '전체' 클릭: 여행 준비물 8개·3섹션 복귀 · url group 제거",
              sc2["count"] == 8 and sc2["activeGroup"] == "all" and groups_info(page)["sectionCount"] == 3 and "group=" not in page.url,
              f"{sc2['countText']} / url={page.url}")

        # --- 검색 ---
        page.fill("#search", "어댑터")
        page.wait_for_timeout(350)
        s3 = card_state(page)
        g3 = groups_info(page)
        check("검색 '어댑터' (여행 탭): 1개 '만능 여행용 변환 어댑터' · 매칭 섹션(전자·충전)만 남고 빈 섹션 숨김",
              s3["count"] == 1 and "어댑터" in s3["names"][0]
              and [s["group"] for s in g3["sections"]] == ["power"] and g3["sections"][0]["ids"] == ["travel-003"],
              f"{s3['names']} / 섹션 {[(s['title'], s['count']) for s in g3['sections']]} / {s3['countText']}")
        page.click("#search-clear")
        page.wait_for_timeout(200)
        s3b = card_state(page)
        check("검색 지우기: 8개·3섹션 복귀", s3b["count"] == 8 and page.locator("#search-clear").is_hidden() and groups_info(page)["sectionCount"] == 3, s3b["countText"])

        # --- 제휴사 필터 (여행 탭: 쿠팡) ---
        page.click('.chip[data-partner="coupang"]')
        page.wait_for_timeout(200)
        s4 = card_state(page)
        g4 = groups_info(page)
        check("필터 '쿠팡' (여행 탭): 3개 · 매칭 섹션만(수납·패킹 1 + 전자·충전 2, 휴대·편의 숨김)",
              s4["count"] == 3 and s4["activeChip"] == "coupang"
              and [(s["group"], s["count"]) for s in g4["sections"]] == [("packing", 1), ("power", 2)]
              and all(len(s["ids"]) == s["count"] and s["count"] > 0 for s in g4["sections"]),
              f"{s4['names']} / 섹션 {[(s['title'], s['count']) for s in g4['sections']]}")

        # --- 정렬 ---
        page.select_option("#sort", "price_asc")
        page.wait_for_timeout(200)
        s5 = card_state(page)
        g5s = groups_info(page)
        check("정렬 낮은 가격순: 소분류 구분 없이 전체 가격순(평면 목록) · 8,900원 압축팩이 첫 카드",
              s5["prices"][0] == "8,900원" and "압축팩" in s5["names"][0]
              and (not g5s["grouped"]) and g5s["headCount"] == 0 and g5s["sectionCount"] == 0,
              f"{s5['names']} / {s5['prices']} / grouped={g5s['grouped']}")
        page.select_option("#sort", "price_desc")
        page.wait_for_timeout(200)
        s6 = card_state(page)
        check("정렬 높은 가격순: 24,900원 보조배터리가 첫 카드 · 소분류 헤더 없음", s6["prices"][0] == "24,900원" and "보조배터리" in s6["names"][0] and groups_info(page)["headCount"] == 0, f"{s6['names']} / {s6['prices']}")
        page.select_option("#sort", "latest")
        page.click('.chip[data-partner="all"]')
        page.wait_for_timeout(200)
        check("최신순 복귀 → 소분류 섹션 목록화 복원", groups_info(page)["grouped"] and groups_info(page)["sectionCount"] == 3,
              str([(s["title"], s["count"]) for s in groups_info(page)["sections"]]))

        page.select_option("#sort", "price_desc")
        page.wait_for_timeout(200)
        s7 = card_state(page)
        check("가격 미정 상품은 정렬에서 맨 뒤", s7["names"][-1] == "기내용 캐리어 20인치" and s7["prices"][-1] == "가격 확인 중", f"첫:{s7['names'][0]} / 끝:{s7['names'][-1]} ({s7['prices'][-1]})")
        page.select_option("#sort", "latest")
        page.wait_for_timeout(200)

        # --- 생필품 탭 검색·필터 조합 ---
        page.click('.tab[data-category="essentials"]')
        page.wait_for_timeout(250)
        page.fill("#search", "대용량")
        page.wait_for_timeout(350)
        s8 = card_state(page)
        g8 = groups_info(page)
        check("생필품 탭 검색 '대용량': 6개 (화장지·세탁세제·섬유유연제·주방세제·멸균우유·지퍼백) · 매칭 섹션만(욕실·세탁 3 + 주방·식료품 3)",
              s8["count"] == 6 and [(s["group"], s["count"]) for s in g8["sections"]] == [("bath-laundry", 3), ("kitchen-food", 3)],
              f"{s8['count']}개: {s8['names']} / 섹션 {[(s['title'], s['count']) for s in g8['sections']]}")
        page.click('.chip[data-partner="coupang"]')
        page.wait_for_timeout(200)
        s9 = card_state(page)
        g9 = groups_info(page)
        check("검색+필터 조합('대용량'+쿠팡): 4개 · 매칭 섹션만(욕실·세탁 3 + 주방·식료품 1: 지퍼백)",
              s9["count"] == 4 and [(s["group"], s["count"]) for s in g9["sections"]] == [("bath-laundry", 3), ("kitchen-food", 1)],
              f"{s9['names']} / 섹션 {[(s['title'], s['count']) for s in g9['sections']]}")

        # --- 빈 결과 → 초기화 ---
        page.fill("#search", "존재하지않는검색어xyz")
        page.wait_for_timeout(350)
        s10 = card_state(page)
        check("빈 결과: 빈 상태 박스 노출", not s10["emptyHidden"] and s10["count"] == 0 and s10["gridHidden"], page.locator("#empty-box .state-title").inner_text())
        page.click("#reset-filters")
        page.wait_for_timeout(250)
        s11 = card_state(page)
        check("필터 초기화: 생필품 13개·소분류 3섹션 복귀(소분류 칩도 전체)",
              s11["count"] == 13 and s11["activeChip"] == "all" and s11["activeGroup"] == "all"
              and page.locator("#search").input_value() == "" and groups_info(page)["sectionCount"] == 3,
              s11["countText"])

        # --- 하단 3사 상세 공정위 문구·푸터 (스크린샷) ---
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        page.mouse.move(2, 2)
        page.wait_for_timeout(350)
        bottom = page.evaluate(
            """() => {
              const vh = window.innerHeight;
              const r = s => { const e = document.querySelector(s); const b = e.getBoundingClientRect(); return {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), hidden:e.hidden}; };
              const d = document.getElementById('disclosure');
              return {
                vh, detail: r('#disclosure'), footer: r('.footer'),
                detailText: d.innerText, hasTag: !!d.querySelector('.disclosure-tag'),
                footerText: document.querySelector('.footer').innerText,
                mailHref: document.getElementById('mail-bottom').getAttribute('href'),
              };
            }"""
        )
        page.screenshot(path=str(ROOT / "preview-mobile-mid.png"), full_page=False)
        check("하단 상세 공정위 문구: 3사 전문 모두 + '경제적 이해관계 표시' 태그",
              not bottom["detail"]["hidden"]
              and all(k in bottom["detailText"] for k in ["쿠팡 파트너스 활동의 일환으로", "네이버 쇼핑 커넥트 활동의 일환으로", "올리브영 쇼핑 큐레이터 활동의 일환으로", "제휴 링크 안내", "구매 가격에는 영향이 없습니다"])
              and bottom["hasTag"],
              f"{len(bottom['detailText'])}자 / top {bottom['detail']['top']}")
        check("하단: 상세 공정위 영역 → 푸터 순서 · 스크롤 끝에서 둘 다 화면 안",
              bottom["detail"]["bottom"] <= bottom["footer"]["top"] + 0.5 and bottom["detail"]["top"] >= 0 and bottom["footer"]["bottom"] <= bottom["vh"] + 0.5,
              f"detail top {bottom['detail']['top']} bottom {bottom['detail']['bottom']} / footer top {bottom['footer']['top']} bottom {bottom['footer']['bottom']} (vh {bottom['vh']})")
        check("푸터: 브랜드 · 가격 변동 안내 문구 · 협업 문의 메일 링크",
              "VIALIS SELECT" in bottom["footerText"].upper() and "vialis.lab@gmail.com" in bottom["footerText"]
              and "vialis.lab@gmail.com" in (bottom["mailHref"] or "") and PRICE_NOTICE in bottom["footerText"],
              f"mailto={bottom['mailHref'][:60]} / 안내문구={'있음' if PRICE_NOTICE in bottom['footerText'] else '없음'}")
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_timeout(200)

        # --- URL 파라미터 딥링크 ---
        page.goto(BASE + "/?tab=travel&partner=naver&sort=price_asc", wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        s12 = card_state(page)
        check("딥링크 파라미터(?tab=travel&partner=naver&sort=price_asc) 복원", s12["activeTab"] == "travel" and s12["activeChip"] == "naver" and s12["sortValue"] == "price_asc", f"{s12['countText']} / {s12['names']}")

        # 생필품 탭 딥링크 (?tab=essentials)
        page.goto(BASE + "/?tab=essentials", wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        s12b = card_state(page)
        check("딥링크 ?tab=essentials: 생필품 탭 13개·소분류 3섹션 · activeTab=essentials",
              s12b["activeTab"] == "essentials" and s12b["count"] == 13 and s12b["ids"] == grouped_ids("essentials")
              and groups_info(page)["sectionCount"] == 3,
              f"{s12b['countText']} / ids={s12b['ids'][:3]}…")

        # 소분류 딥링크 (?tab=travel&group=packing)
        page.goto(BASE + "/?tab=travel&group=packing", wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        s12c = card_state(page)
        g12c = groups_info(page)
        check("딥링크 ?tab=travel&group=packing: 수납·패킹 3개만·섹션 1개·칩 '수납·패킹' 눌림",
              s12c["activeTab"] == "travel" and s12c["activeGroup"] == "packing" and s12c["count"] == 3
              and s12c["ids"] == group_ids("travel", "packing")
              and [(s["group"], s["title"], s["count"]) for s in g12c["sections"]] == [("packing", "수납·패킹", 3)]
              and [s["pressed"] for s in subtab_info(page)["items"]] == [False, True, False, False],
              f"{s12c['names']} / group={s12c['activeGroup']} / url={page.url}")

        # 다른 탭의 소분류 id는 무시하고 전체로 시작(방어)
        page.goto(BASE + "/?tab=essentials&group=packing", wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        s12d = card_state(page)
        check("딥링크 ?tab=essentials&group=packing(다른 탭 전용 소분류): 무시되고 생필품 전체 13개·전체 칩으로 시작",
              s12d["activeTab"] == "essentials" and s12d["count"] == 13 and s12d["activeGroup"] == "all"
              and groups_info(page)["sectionCount"] == 3,
              f"{s12d['countText']} / group={s12d['activeGroup']}")

        # --- 인앱 안내 닫기 → 새로고침 후에도 유지 ---
        page.goto(BASE + "/", wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        page.click("#inapp-close")
        visible_after_close = page.locator("#inapp-banner").is_visible()
        page.reload(wait_until="networkidle")
        page.wait_for_selector("#grid .card")
        visible_after_reload = page.locator("#inapp-banner").is_visible()
        check("인앱 안내 닫기 → 새로고침 후 숨김 유지(localStorage)", (not visible_after_close) and (not visible_after_reload), f"닫은 직후 표시={visible_after_close}, 새로고침 후 표시={visible_after_reload}")
        ctx.close()

        # ================= active 상품 카드 (실측 이력 없음 → 예시 가격·미확인) =================
        ctx2 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page2 = ctx2.new_page()
        attach(page2, bucket)

        def patch_products(route):
            resp = route.fetch()
            data = resp.json()
            target = next(p for p in data["products"] if p.get("id") == "living-001")
            target["status"] = "active"
            target["url"] = "https://example.com/affiliate/demo-living-001"
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data, ensure_ascii=False))

        page2.route("**/data/products.json", patch_products)
        page2.goto(BASE + "/", wait_until="networkidle")
        page2.wait_for_selector("#grid .card")
        active_card = page2.evaluate(
            """() => {
              const c = document.querySelector('#grid .card');
              const btn = c.querySelector('.card-btn');
              const trend = c.querySelector('.trend');
              const track = c.querySelector('.price-track');
              const spark = c.querySelector('.spark');
              return {
                tag: btn ? btn.tagName : null, href: btn ? btn.getAttribute('href') : null, target: btn ? btn.getAttribute('target') : null,
                rel: btn ? btn.getAttribute('rel') : null, text: btn ? btn.textContent.trim() : null,
                draftClass: c.classList.contains('is-draft'), chip: !!c.querySelector('.chip-status'),
                badge: (c.querySelector('.badge') || {}).textContent?.trim(),
                trend: trend ? trend.textContent.trim() : '', priceState: track ? track.dataset.priceState : null,
                sparkClass: spark ? spark.getAttribute('class') : '', hasDataSpark: !!c.querySelector('.spark--data'),
              };
            }"""
        )
        check("active 상품: <a> 링크 · 새 창 · sponsored · '준비중' 배지 없음",
              active_card["tag"] == "A" and active_card["href"] == "https://example.com/affiliate/demo-living-001" and active_card["target"] == "_blank"
              and "sponsored" in (active_card["rel"] or "") and "noopener" in (active_card["rel"] or "")
              and active_card["chip"] is False and active_card["draftClass"] is False,
              json.dumps(active_card, ensure_ascii=False))
        check("active지만 실측 이력 없음: 스파크라인 미렌더 · '예시 가격·미확인' 안내(가짜 그래프 없음)",
              active_card["trend"] == "예시 가격·미확인" and active_card["priceState"] == "sample"
              and (not active_card["hasDataSpark"]) and active_card["sparkClass"] == "spark spark--empty",
              f"trend='{active_card['trend']}' / state={active_card['priceState']} / spark={active_card['sparkClass']}")
        page2.locator("#grid .card").first.scroll_into_view_if_needed()
        page2.wait_for_timeout(250)
        page2.screenshot(path=str(ROOT / "preview-mobile-active-sample.png"), full_page=False)
        ctx2.close()

        # ================= 가격 스파크라인 fixture (price_history 2건 이상) =================
        ctx5 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page5 = ctx5.new_page()
        attach(page5, bucket)

        def patch_price_demo(route):
            resp = route.fetch()
            data = resp.json()
            ps = data["products"]
            # 가격 그래프 fixture 5장(생필품 living-001~005)이 소분류 그룹 보기에서도 첫 5장으로 오도록
            # 응답 가로채기 한정으로 모두 같은 소분류(bath-laundry)로 묶는다(뒤의 생필품은 kitchen-food로 보내 뒤로).
            for i, prod in enumerate(ps):
                if prod.get("category") == "essentials":
                    prod["group"] = "bath-laundry" if i < 5 else "kitchen-food"
            ps[0].update({
                "status": "active", "url": "https://example.com/affiliate/demo-living-001",
                "price_status": "verified", "checked_at": "2026-12-31", "price": 17900, "price_trend": "down",
                "price_note": "쿠폰 미적용 기준가",
                "price_history": [
                    {"date": "2026-11-30", "price": 19900},
                    {"date": "2026-12-15", "price": 18900},
                    {"date": "2026-12-31", "price": 17900},
                ],
            })
            ps[1].update({
                "status": "active", "url": "https://example.com/affiliate/demo-living-002",
                "price_status": "verified", "checked_at": "2026-12-31", "price": 13900, "price_trend": "up",
                "price_history": [
                    {"date": "2026-12-01", "price": 12900},
                    {"date": "2026-12-31", "price": 13900},
                ],
            })
            ps[2].update({
                "status": "active", "url": "https://example.com/affiliate/demo-living-003",
                "price_status": "verified", "checked_at": "2026-12-31", "price": 15900, "price_trend": "flat",
                "price_history": [
                    {"date": "2026-12-01", "price": 15900},
                    {"date": "2026-12-31", "price": 15900},
                ],
            })
            ps[3].update({
                "status": "active", "url": "https://example.com/affiliate/demo-living-004",
                "price_status": "verified", "checked_at": "2026-12-20", "price": 14500, "price_trend": "none",
                "price_history": [{"date": "2026-12-20", "price": 14500}],
            })
            ps[4].update({
                "status": "active", "url": "https://example.com/affiliate/demo-living-005",
                "price_status": "verified", "checked_at": "2026-12-31", "price": 18900, "price_trend": "down",
                "price_history": [
                    {"date": "2026-10-20", "price": 21900},
                    {"date": "2026-11-05", "price": 21500},
                    {"date": "2026-11-19", "price": 20900},
                    {"date": "2026-12-03", "price": 21100},
                    {"date": "2026-12-18", "price": 19900},
                    {"date": "2026-12-31", "price": 18900},
                ],
            })
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data, ensure_ascii=False))

        page5.route("**/data/products.json", patch_price_demo)
        page5.goto(BASE + "/", wait_until="networkidle")
        page5.wait_for_selector("#grid .card")
        demo = cards_info(page5)
        g5 = graph_info(page5)
        d0, d1, d2, d3, d4 = demo[0], demo[1], demo[2], demo[3], demo[4]
        g0, g1, g2, g3, g4 = g5[0], g5[1], g5[2], g5[3], g5[4]

        check("스파크라인 fixture(하락): SVG polyline 3점 · '▼ 하락 5.3%' · '기준일 2026-12-31' · 현재가 17,900원 · role=img aria-label",
              d0["hasDataSpark"] and d0["hasPolyline"] and d0["polyPoints"] == 3 and d0["sparkClass"] == "spark spark--data spark--down"
              and d0["trend"] == "▼ 하락 5.3%" and "trend--down" in d0["trendClass"]
              and d0["caption"] == "기준일 2026-12-31" and d0["price"] == "17,900원" and d0["priceState"] == "tracked"
              and d0["sparkRole"] == "img" and "가격 추이 3건" in d0["sparkLabel"] and d0["priceState"] != "sample",
              json.dumps({k: d0[k] for k in ("price", "trend", "caption", "sparkClass", "polyPoints", "sparkLabel")}, ensure_ascii=False))
        check("스파크라인 fixture(상승): polyline 2점 · '▲ 상승 7.8%' · 현재가 13,900원",
              d1["hasDataSpark"] and d1["hasPolyline"] and d1["polyPoints"] == 2 and d1["sparkClass"] == "spark spark--data spark--up"
              and d1["trend"] == "▲ 상승 7.8%" and d1["caption"] == "기준일 2026-12-31" and d1["price"] == "13,900원",
              json.dumps({k: d1[k] for k in ("price", "trend", "caption", "sparkClass", "polyPoints")}, ensure_ascii=False))
        check("스파크라인 fixture(유지): polyline 2점(수평) · '유지' · 현재가 15,900원",
              d2["hasDataSpark"] and d2["hasPolyline"] and d2["polyPoints"] == 2 and d2["sparkClass"] == "spark spark--data spark--flat"
              and d2["trend"] == "유지" and d2["caption"] == "기준일 2026-12-31" and d2["price"] == "15,900원",
              json.dumps({k: d2[k] for k in ("price", "trend", "caption", "sparkClass", "polyPoints")}, ensure_ascii=False))
        check("가격 이력 1건 fixture(active·verified): 스파크라인 미렌더(빈 그래프) · '추적 준비' · '기준일 2026-12-20' · 이력 1건",
              (not d3["hasDataSpark"]) and d3["hasEmptySpark"] and d3["trend"] == "추적 준비" and "trend--pending" in d3["trendClass"]
              and d3["caption"] == "기준일 2026-12-20" and d3["price"] == "14,500원" and d3["priceState"] == "pending" and d3["detailsCount"] == 1
              and g3["circleCount"] == 0 and g3["labels"] == [],
              json.dumps({k: d3[k] for k in ("price", "trend", "caption", "sparkClass", "detailsSummary")}, ensure_ascii=False))
        check("fixture 카드의 스펙 설명도 16자 이내 · 잘림 없음 · 데이터 그래프는 로컬 인라인 SVG(외부 참조 없음)",
              all(1 <= c["reasonLen"] <= 16 and not c["reasonClipped"] for c in demo[:5])
              and page5.evaluate("""() => [...document.querySelectorAll('.spark--data')].every(s => !s.querySelector('image, use, a') && !s.getAttribute('href') && !s.getAttribute('xlink:href'))"""),
              f"하락={d0['sparkClass']} / 상승={d1['sparkClass']} / 유지={d2['sparkClass']}")

        # ---- 그래프 업그레이드: 점(circle) + 선(polyline) + 면적(polygon) + 하단 날짜·요일 축 ----
        check("요일 계산 기준 확인(테스트 기대값): 2026-12-31→목 · 2026-12-15→화 · 2026-11-30→월",
              ko_wd("2026-12-31") == "목" and ko_wd("2026-12-15") == "화" and ko_wd("2026-11-30") == "월",
              f"{ko_wd('2026-12-31')}/{ko_wd('2026-12-15')}/{ko_wd('2026-11-30')}")

        d0_bad, d0_out = label_problems(g0)
        check("가격 그래프(3건·하락): 점(circle) 3개 == 이력 3건 · 마지막 점 더 큼(r) · 선(polyline)·면적(polygon) 모두 있음",
              g0["circleCount"] == 3 and g0["lastR"] > g0["firstR"] > 0 and g0["hasPolygon"]
              and d0["hasPolyline"] and d0["polyPoints"] == 3,
              f"circle {g0['circleCount']}개 (r {g0['firstR']}→{g0['lastR']}) / polygon={g0['hasPolygon']} / polyline {d0['polyPoints']}점")
        check("가격 그래프(3건) X축 라벨: 11/30(월)·12/15(화)·12/31(목) — 요일 정확 · 라벨 겹침 0건 · 그래프 밖 넘침 0건",
              inline_label_texts(g0) == ["11/30", "(월)", "12/15", "(화)", "12/31", "(목)"]
              and not d0_bad and not d0_out and not g0["cardOverflow"],
              f"라벨 {inline_label_texts(g0)} / 겹침 {d0_bad or '없음'} / 넘침 {d0_out or '없음'} / 카드 가로넘침 {g0['cardOverflow']}")
        d1_bad, d1_out = label_problems(g1)
        check("가격 그래프(2건·상승): 점 2개 · X축 라벨 12/01(화)·12/31(목) · 겹침/넘침 0건",
              g1["circleCount"] == 2 and g1["lastR"] > g1["firstR"] > 0 and g1["hasPolygon"] and d1["polyPoints"] == 2
              and inline_label_texts(g1) == ["12/01", "(화)", "12/31", "(목)"] and not d1_bad and not d1_out and not g1["cardOverflow"],
              f"circle {g1['circleCount']}개 / 라벨 {inline_label_texts(g1)} / 겹침 {d1_bad or '없음'}")
        d2_bad, d2_out = label_problems(g2)
        check("가격 그래프(2건·유지): 점 2개(수평) · X축 라벨 12/01(화)·12/31(목) · 겹침/넘침 0건",
              g2["circleCount"] == 2 and g2["hasPolygon"] and d2["polyPoints"] == 2
              and inline_label_texts(g2) == ["12/01", "(화)", "12/31", "(목)"] and not d2_bad and not d2_out and not g2["cardOverflow"],
              f"circle {g2['circleCount']}개 / 라벨 {inline_label_texts(g2)} / 겹침 {d2_bad or '없음'}")

        # 6개 이상 이력: 인라인은 시작·중간·끝 3개 지점만 라벨(겹침 방지), 펼침에서는 전부 표시
        dates6 = ["2026-10-20", "2026-11-05", "2026-11-19", "2026-12-03", "2026-12-18", "2026-12-31"]
        exp6_inline = [x for ds in (dates6[0], dates6[3], dates6[5]) for x in (ds[5:7] + "/" + ds[8:10], "(" + ko_wd(ds) + ")")]
        exp6_full = [f"{ds}({ko_wd(ds)})" for ds in dates6]
        d4_bad, d4_out = label_problems(g4)
        check("가격 그래프(6건): 점 6개 == 이력 6건 · 인라인은 시작·중간·끝 3개 지점만 날짜+요일 라벨(겹침 0건 · 넘침 0건)",
              g4["circleCount"] == 6 and g4["lastR"] > g4["firstR"] > 0 and g4["hasPolygon"] and d4["polyPoints"] == 6
              and inline_label_texts(g4) == exp6_inline and not d4_bad and not d4_out and not g4["cardOverflow"],
              f"circle {g4['circleCount']}개 / 라벨 {inline_label_texts(g4)} / 기대 {exp6_inline} / 겹침 {d4_bad or '없음'}")

        grid_top = page5.evaluate("document.getElementById('grid').getBoundingClientRect().top + window.pageYOffset")
        page5.evaluate(f"window.scrollTo(0, {max(0, grid_top - 48)})")
        page5.wait_for_timeout(250)
        page5.screenshot(path=str(ROOT / "preview-price-demo.png"), full_page=False)

        # 가격 이력 확장(details) 열기 — 3건 카드
        page5.locator("#grid .card").nth(0).locator("details.price-history summary").click()
        page5.wait_for_timeout(200)
        hist = page5.evaluate(
            """() => {
              const d = document.querySelector('#grid .card details.price-history');
              return {
                open: d.open,
                rows: [...d.querySelectorAll('li')].map(li => li.innerText.replace(/\\s+/g, ' ').trim()),
                note: (d.querySelector('.ph-note') || {}).textContent || '',
              };
            }"""
        )
        g5_open = graph_info(page5)
        gd0 = g5_open[0]["det"]
        check("가격 이력 확장(details) 목록: 3건 날짜+요일·가격 최신순(2026-12-31(목)/2026-12-15(화)/2026-11-30(월)) · price_note 표시",
              hist["open"] and hist["rows"] == ["2026-12-31(목) 17,900원", "2026-12-15(화) 18,900원", "2026-11-30(월) 19,900원"]
              and hist["note"] == "쿠폰 미적용 기준가",
              json.dumps(hist, ensure_ascii=False))
        ex0_labels = [l["text"] for l in gd0["exLabels"]]
        ex0_bad = overlapping_pairs(gd0["exLabels"])
        ex0_out = [l["text"] for l in gd0["exLabels"] if gd0["exRect"] and (l["left"] < gd0["exRect"]["left"] - 0.5 or l["right"] > gd0["exRect"]["right"] + 0.5)]
        check("펼침 안 확장 그래프(3건): 점 3개·면적·선 · 모든 지점 전체 날짜+요일 라벨 3개(빠짐없음) · 겹침/넘침 0건",
              gd0["exCircles"] == 3 and gd0["exPolygon"] and ex0_labels == ["2026-11-30(월)", "2026-12-15(화)", "2026-12-31(목)"]
              and not ex0_bad and not ex0_out and not gd0["exOverflow"] and not g5_open[0]["cardOverflow"]
              and gd0["exRect"]["left"] >= g5_open[0]["cardRect"]["left"] - 0.5 and gd0["exRect"]["right"] <= g5_open[0]["cardRect"]["right"] + 0.5,
              f"circle {gd0['exCircles']}개 / 라벨 {ex0_labels} / 겹침 {ex0_bad or '없음'} / 넘침 {ex0_out or '없음'}")
        page5.wait_for_timeout(150)
        page5.screenshot(path=str(ROOT / "preview-price-demo-history.png"), full_page=False)

        # 6건 카드 펼침: 확장 그래프에 6개 전체 날짜+요일 · 목록 6건
        card4 = page5.locator("#grid .card").nth(4)
        card4.locator("details.price-history summary").click()
        card4.scroll_into_view_if_needed()
        page5.wait_for_timeout(200)
        g5_open4 = graph_info(page5)[4]["det"]
        ex4_labels = [l["text"] for l in g5_open4["exLabels"]]
        ex4_bad = overlapping_pairs(g5_open4["exLabels"])
        ex4_out = [l["text"] for l in g5_open4["exLabels"] if g5_open4["exRect"] and (l["left"] < g5_open4["exRect"]["left"] - 0.5 or l["right"] > g5_open4["exRect"]["right"] + 0.5)]
        rows4 = g5_open4["rows"]
        check("6건 카드 펼침: 확장 그래프에 전체 날짜+요일 6개 빠짐없이 · 목록 6건 모두 날짜+요일 · 겹침 0건",
              g5_open4["exCircles"] == 6 and sorted(ex4_labels) == sorted(exp6_full) and len(ex4_labels) == 6
              and not ex4_bad and not ex4_out and not g5_open4["exOverflow"]
              and len(rows4) == 6 and all(f"{ds}({ko_wd(ds)})" in r for ds, r in zip(sorted(dates6, reverse=True), rows4)),
              f"확장 라벨 {ex4_labels} / 목록 {rows4} / 겹침 {ex4_bad or '없음'}")
        page5.wait_for_timeout(150)
        page5.screenshot(path=str(ROOT / "preview-price-demo-many.png"), full_page=False)
        ctx5.close()

        # ================= 더 보기(페이지네이션) fixture — 생필품 28개(기존 13 + 임시 15) =================
        ctx7 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page7 = ctx7.new_page()
        attach(page7, bucket)

        def patch_many_essentials(route):
            resp = route.fetch()
            data = resp.json()
            base = next(p for p in data["products"] if p.get("id") == "living-001")
            for i in range(15):
                clone = dict(base)
                clone["id"] = f"essentials-9{i:02d}"
                clone["name"] = f"임시 생필품 상품 {i + 1}"
                data["products"].append(clone)
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data, ensure_ascii=False))

        page7.route("**/data/products.json", patch_many_essentials)
        page7.goto(BASE + "/", wait_until="networkidle")
        page7.wait_for_selector("#grid .card")
        p0 = card_state(page7)
        check("더 보기(페이지 크기 24): 생필품 28개 fixture → 첫 24개 · 소분류 섹션 유지(욕실·세탁 17 + 주방·식료품 5 + 생활 잡화 2) · '더 보기 4개 남음'",
              p0["count"] == 24 and (not p0["moreHidden"]) and "더 보기" in p0["moreText"] and "4개 남음" in p0["moreText"]
              and [(s["group"], s["count"]) for s in groups_info(page7)["sections"]] == [("bath-laundry", 17), ("kitchen-food", 5), ("home-goods", 2)],
              f"카드 {p0['count']}개 / 버튼 '{p0['moreText']}' / 섹션 {[(s['title'], s['count']) for s in groups_info(page7)['sections']]}")
        page7.click("#more-btn")
        page7.wait_for_timeout(200)
        p1 = card_state(page7)
        check("더 보기 클릭 → 28개로 증가 · 3섹션 완성(주방·식료품 5) · 버튼 숨김",
              p1["count"] == 28 and p1["moreHidden"]
              and [(s["group"], s["count"]) for s in groups_info(page7)["sections"]] == [("bath-laundry", 21), ("kitchen-food", 5), ("home-goods", 2)],
              f"카드 {p1['count']}개 / 섹션 {[(s['title'], s['count']) for s in groups_info(page7)['sections']]}")
        ctx7.close()

        # ================= 데스크톱 1280×800 그래프 fixture (+ 미국 서부 시간대 UTC 밀림 방지 확인) =================
        ctx6 = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1, timezone_id="America/Los_Angeles")
        page6 = ctx6.new_page()
        attach(page6, bucket)
        page6.route("**/data/products.json", patch_price_demo)
        page6.goto(BASE + "/", wait_until="networkidle")
        page6.wait_for_selector("#grid .card")
        gd = graph_info(page6)
        dd = cards_info(page6)
        check("데스크톱 1280×800 fixture(LA 시간대 UTC-8): 점 수 3·2·2·0·6개 일치 · 요일 라벨이 한국(America/Seoul)과 동일(목/화/월) — UTC 밀림 0",
              [x["circleCount"] for x in gd[:5]] == [3, 2, 2, 0, 6]
              and inline_label_texts(gd[0]) == ["11/30", "(월)", "12/15", "(화)", "12/31", "(목)"]
              and inline_label_texts(gd[4]) == exp6_inline
              and all(x["hasPolygon"] for x in gd[:3] + gd[4:5]),
              f"circle {[x['circleCount'] for x in gd[:5]]} / 3건 라벨 {inline_label_texts(gd[0])} / 6건 라벨 {inline_label_texts(gd[4])}")
        desk_problems = []
        for gc in gd[:5]:
            bad, out = label_problems(gc)
            if bad or out or gc["cardOverflow"]:
                desk_problems.append({"id": gc["id"], "overlap": bad, "outside": out, "cardOverflow": gc["cardOverflow"]})
        check("데스크톱 fixture: 인라인 그래프 라벨 겹침·가로 넘침 0건(전수 5장) · scrollWidth<=clientWidth",
              not desk_problems, json.dumps(desk_problems, ensure_ascii=False) if desk_problems else "겹침/넘침 0건")
        page6.locator("#grid .card").nth(0).locator("details.price-history summary").click()
        page6.locator("#grid .card").nth(4).locator("details.price-history summary").click()
        page6.wait_for_timeout(200)
        gd_open = graph_info(page6)
        exd0 = gd_open[0]["det"]
        exd4 = gd_open[4]["det"]
        exd0_labels = [l["text"] for l in exd0["exLabels"]]
        exd4_labels = [l["text"] for l in exd4["exLabels"]]
        desk_open_bad = (overlapping_pairs(exd0["exLabels"]) + overlapping_pairs(exd4["exLabels"])
                         + ([l["text"] for l in exd0["exLabels"] + exd4["exLabels"] if l["left"] < gd_open[0]["cardRect"]["left"] - 0.5 or l["right"] > gd_open[4]["cardRect"]["right"] + 0.5]))
        check("데스크톱 펼침 확장 그래프: 3건·6건 모두 전체 날짜+요일 라벨(3개/6개) · 겹침/넘침 0건 · 카드 가로넘침 0건",
              exd0_labels == ["2026-11-30(월)", "2026-12-15(화)", "2026-12-31(목)"] and sorted(exd4_labels) == sorted(exp6_full)
              and exd0["exCircles"] == 3 and exd4["exCircles"] == 6 and not desk_open_bad
              and not exd0["exOverflow"] and not exd4["exOverflow"]
              and not gd_open[0]["cardOverflow"] and not gd_open[4]["cardOverflow"],
              f"3건 {exd0_labels} / 6건 {exd4_labels} / 문제 {desk_open_bad or '없음'}")
        page6.evaluate("window.scrollTo(0, 0)")
        page6.wait_for_timeout(200)
        page6.screenshot(path=str(ROOT / "preview-desktop-price-demo.png"), full_page=True)
        ctx6.close()

        real = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
        check("가격 fixture는 응답 가로채기만 사용 — 실제 data/products.json은 draft·이력 0건 상태 그대로 원복",
              len(real["products"]) == 21 and all(
                  p.get("status") == "draft" and p.get("price_status") == "sample" and p.get("price_history") == []
                  and p.get("checked_at") is None and p.get("price_trend") == "none" for p in real["products"]),
              f"상품 {len(real['products'])}개 / draft {sum(1 for p in real['products'] if p.get('status') == 'draft')}개 / 이력 보유 {sum(1 for p in real['products'] if p.get('price_history'))}개")

        # ================= active 배너 분기 =================
        ctx4 = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
        page4 = ctx4.new_page()
        attach(page4, bucket)

        def patch_config(route):
            resp = route.fetch()
            data = resp.json()
            data["banner"]["mode"] = "active"
            data["banner"]["image"] = "assets/favicon.svg"
            data["banner"]["url"] = "https://example.com/partner-banner"
            data["banner"]["alt"] = "예시 배너"
            route.fulfill(status=200, content_type="application/json", body=json.dumps(data, ensure_ascii=False))

        page4.route("**/data/config.json", patch_config)
        page4.goto(BASE + "/", wait_until="networkidle")
        page4.wait_for_selector("#grid .card")
        banner_active = page4.evaluate(
            """() => {
              const b = document.getElementById('banner');
              const r = b.getBoundingClientRect();
              const a = b.querySelector('a.banner-link');
              return { hidden: b.hidden, isActive: b.classList.contains('is-active'), height:+r.height.toFixed(1), top:+r.top.toFixed(1),
                       href: a ? a.getAttribute('href') : null, rel: a ? a.getAttribute('rel') : null, imgSrc: (b.querySelector('img') || {}).getAttribute?.('src') };
            }"""
        )
        check("banner.mode=active: 배너 슬롯 표시 · sponsored 링크 · 이미지",
              (not banner_active["hidden"]) and banner_active["isActive"] and banner_active["href"] == "https://example.com/partner-banner"
              and "sponsored" in (banner_active["rel"] or "") and banner_active["imgSrc"] == "assets/favicon.svg" and banner_active["height"] > 0,
              json.dumps(banner_active, ensure_ascii=False))
        ctx4.close()

        # ================= 데스크톱 1280×800 =================
        ctx3 = browser.new_context(viewport={"width": 1280, "height": 800}, device_scale_factor=1)
        page3 = ctx3.new_page()
        attach(page3, bucket)
        page3.goto(BASE + "/", wait_until="networkidle")
        page3.wait_for_selector("#grid .card")

        d0 = card_state(page3)
        check("데스크톱 기본 진입: 생필품 탭 13개·소분류 3섹션 · 상부 2탭 라벨 [생필품, 여행 준비물]",
              d0["activeTab"] == "essentials" and d0["count"] == 13 and d0["ids"] == grouped_ids("essentials")
              and [t["label"] for t in tab_info(page3)] == ["생필품", "여행 준비물"]
              and [s["group"] for s in groups_info(page3)["sections"]] == ["bath-laundry", "kitchen-food", "home-goods"],
              f"{d0['countText']} / activeTab={d0['activeTab']}")
        page3.wait_for_timeout(150)

        dl = view_state(page3)
        check("데스크톱 1280×800 기본 리스트 뷰: 2열 컴팩트 행 · 첫 화면 상품 6개 이상 완전 노출 · 썸네일 56~64px · 가로 스크롤 없음",
              dl["isList"] and dl["cols"] == 2 and dl["visibleCount"] >= 6 and dl["scrollW"] <= 1280
              and 56 <= dl["thumbW"] <= 64 and dl["listPressed"] == "true",
              f"isList={dl['isList']} / cols={dl['cols']} / 완전 노출 {dl['visibleCount']}개 / 썸네일 {dl['thumbW']}×{dl['thumbH']} / scrollW={dl['scrollW']}")
        page3.mouse.move(2, 2)
        page3.wait_for_timeout(150)
        page3.screenshot(path=str(ROOT / "preview-desktop.png"), full_page=False)
        page3.screenshot(path=str(ROOT / "preview-desktop-full.png"), full_page=True)

        page3.click('.view-btn[data-view="grid"]')
        page3.wait_for_timeout(200)
        d = page3.evaluate(
            """() => {
              const vh = window.innerHeight;
              const r = s => { const b = document.querySelector(s).getBoundingClientRect(); return {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), width:+b.width.toFixed(1), height:+b.height.toFixed(1)}; };
              const cards = [...document.querySelectorAll('#grid .card')].map(c => { const b = c.getBoundingClientRect(); return {top:+b.top.toFixed(1), bottom:+b.bottom.toFixed(1), width:+b.width.toFixed(1)}; });
              const range = document.createRange(); range.selectNodeContents(document.getElementById('disclosure-short'));
              const lines = new Set([...range.getClientRects()].map(x => Math.round(x.top))).size;
              return {
                vh, scrollW: document.documentElement.scrollWidth,
                app: r('#app'), strip: r('#disclosure-top'), stripLines: lines, tabs: r('#tabs-wrap'), toolbar: r('#toolbar'), grid: r('#grid'),
                cols: getComputedStyle(document.getElementById('grid')).gridTemplateColumns.split(' ').length,
                cards, visible: cards.filter(c => c.top >= 0 && c.bottom <= vh).length,
                inView: cards.filter(c => c.top < vh && c.bottom > 0).length,
                firstRowTop: cards[0].top, firstRowBottom: cards[0].bottom,
              };
            }"""
        )
        check("데스크톱 1280×800 카드(grid) 전환: 중앙 max-width 1120px · 4열 그리드 · 소분류 섹션 유지",
              abs(d["app"]["width"] - 1120) <= 1 and d["cols"] == 4 and groups_info(page3)["grouped"]
              and groups_info(page3)["sectionCount"] == 3,
              f"앱 폭 {d['app']['width']}px / 그리드 {d['cols']}열 / 카드 폭 {d['cards'][0]['width']}px / 섹션 {groups_info(page3)['sectionCount']}개")
        check("데스크톱: 가로 스크롤 없음 · 공정위 띠 1줄 · 첫 화면에 첫 행 카드 4장 노출(상단이 화면 안, 섹션 헤더 아래)",
              d["scrollW"] <= 1280 and d["stripLines"] == 1 and d["inView"] >= 4 and d["firstRowTop"] < 800,
              f"scrollWidth {d['scrollW']} / 띠 {d['stripLines']}줄 / 화면과 겹치는 카드 {d['inView']}장 · 완전 노출 {d['visible']}장 (1행 top {d['firstRowTop']} bottom {d['firstRowBottom']})")
        d_cards = cards_info(page3)
        d_notice = page3.locator("#price-notice").inner_text().strip()
        check("데스크톱 카드: '예시·제휴 승인 전' 배지 · 빈 그래프 · 스펙 16자 이내 · 잘림 없음 · 가격 안내 노출",
              len(d_cards) == len(CAT_PRODUCT_IDS["essentials"]) == 13 and all(c["trend"] == "예시·제휴 승인 전" and not c["hasDataSpark"] and c["hasEmptySpark"]
                                         and 1 <= c["reasonLen"] <= 16 and not c["reasonClipped"] and not c["nameClipped"] for c in d_cards)
              and d_notice == PRICE_NOTICE,
              f"카드 {len(d_cards)}장 / 최대 설명 {max(c['reasonLen'] for c in d_cards)}자 / 안내 '{d_notice}'")
        page3.mouse.move(2, 2)
        page3.screenshot(path=str(ROOT / "preview-desktop-grid.png"), full_page=False)
        ctx3.close()

        browser.close()

    # ================= add_product.py 검증 =================
    script = ROOT / "scripts" / "add_product.py"
    r = subprocess.run([sys.executable, str(script), "validate"], capture_output=True, text=True)
    check("add_product.py validate: 21개 상품 통과", r.returncode == 0 and "[OK] 21개" in r.stdout, (r.stdout.strip().splitlines() or [""])[-1])

    def run_cli(*args):
        return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True)

    with tempfile.TemporaryDirectory() as td:
        tmp_data = Path(td) / "products.json"
        shutil.copyfile(ROOT / "data" / "products.json", tmp_data)

        r_add = run_cli("add", "--data", str(tmp_data), "--category", "essentials", "--group", "bath-laundry", "--name", "검증용 임시 상품", "--partner", "naver",
                        "--reason", "임시 스펙 기준", "--price", "1000", "--tags", "임시", "--icon", "box", "--price-note", "쿠폰 미적용 기준가")
        added = json.loads(tmp_data.read_text(encoding="utf-8"))
        newp = added["products"][-1]
        check("add_product.py add(임시·--group bath-laundry): 22개 · essentials-001 · group=bath-laundry · draft · price_status=sample · checked_at null · price_history [] · price_trend none",
              r_add.returncode == 0 and len(added["products"]) == 22 and newp.get("id") == "essentials-001" and newp.get("status") == "draft"
              and newp.get("group") == "bath-laundry" and list(newp.keys())[:3] == ["id", "category", "group"]
              and newp.get("price_status") == "sample" and newp.get("checked_at") is None and newp.get("price_history") == []
              and newp.get("price_trend") == "none" and newp.get("price_note") == "쿠폰 미적용 기준가",
              f"id={newp.get('id')} / group={newp.get('group')} / {(r_add.stdout.strip().splitlines() or [''])[-1]}")

        r_no_group = run_cli("add", "--data", str(tmp_data), "--category", "essentials", "--name", "그룹 없음", "--partner", "naver", "--reason", "임시")
        check("add_product.py add: --group 없으면 거부(종료 코드 2, argparse 필수 인자)",
              r_no_group.returncode == 2 and "--group" in r_no_group.stderr,
              (r_no_group.stderr.strip().splitlines() or [""])[-1][:140])

        r_bad_group = run_cli("add", "--data", str(tmp_data), "--category", "essentials", "--group", "packing", "--name", "잘못된 그룹", "--partner", "naver", "--reason", "임시")
        check("add_product.py add: category에 없는 group(essentials+packing)은 거부(종료 코드 2, 가능 목록 안내)",
              r_bad_group.returncode == 2 and "packing" in r_bad_group.stderr and "bath-laundry" in r_bad_group.stderr,
              (r_bad_group.stderr.strip().splitlines() or [""])[-1][:140])

        r_draft_checked = run_cli("add", "--data", str(tmp_data), "--category", "essentials", "--group", "bath-laundry", "--name", "임시2", "--partner", "naver",
                                  "--reason", "임시", "--price", "1000", "--checked-at", "2026-12-31")
        check("add_product.py add: draft에 checked_at(실측 기준일) 넣으면 거부(종료 코드 1)",
              r_draft_checked.returncode == 1 and "checked_at" in r_draft_checked.stdout,
              (r_draft_checked.stdout.strip().splitlines() or [""])[-1])

        r_draft_price = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9000", "--date", "2026-12-31")
        check("add_product.py record-price: draft 상품에는 실측 가격 기록 거부(종료 코드 1)",
              r_draft_price.returncode == 1 and "active" in r_draft_price.stdout,
              (r_draft_price.stdout.strip().splitlines() or [""])[-1])

        r_act = run_cli("activate", "essentials-001", "--data", str(tmp_data), "--url", "https://example.com/aff/014")
        act = json.loads(tmp_data.read_text(encoding="utf-8"))["products"][-1]
        check("add_product.py activate(임시): active 전환 · url 저장",
              r_act.returncode == 0 and act["status"] == "active" and act["url"] == "https://example.com/aff/014",
              f"status={act['status']} url={act['url']}")

        r_bad = run_cli("activate", "living-001", "--data", str(tmp_data), "--url", "not-a-url")
        check("add_product.py activate: 잘못된 url 거부(종료 코드 1)", r_bad.returncode == 1, (r_bad.stdout.strip().splitlines() or [""])[-1])

        def read_new():
            return json.loads(tmp_data.read_text(encoding="utf-8"))["products"][-1]

        r_p1 = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "10000", "--date", "2026-12-20", "--note", "쿠폰 미적용 기준가")
        p1 = read_new()
        check("record-price 1건째: price_history 1건 · 현재가 10,000원 · verified · checked_at 2026-12-20 · trend none",
              r_p1.returncode == 0 and p1["price"] == 10000 and p1["price_status"] == "verified" and p1["checked_at"] == "2026-12-20"
              and p1["price_trend"] == "none" and p1["price_history"] == [{"date": "2026-12-20", "price": 10000}] and p1["price_note"] == "쿠폰 미적용 기준가",
              (r_p1.stdout.strip().splitlines() or [""])[-1])

        r_p2 = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9500", "--date", "2026-12-31")
        p2 = read_new()
        check("record-price 2건째: 하락 자동 계산(down) · 현재가 9,500원 · 기준일 2026-12-31 · 이력 2건",
              r_p2.returncode == 0 and p2["price"] == 9500 and p2["price_trend"] == "down" and p2["checked_at"] == "2026-12-31"
              and len(p2["price_history"]) == 2 and p2["price_history"][-1] == {"date": "2026-12-31", "price": 9500},
              (r_p2.stdout.strip().splitlines() or [""])[-1])

        r_p3 = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9900", "--date", "2027-01-05")
        p3 = read_new()
        check("record-price 3건째: 상승 자동 계산(up)", r_p3.returncode == 0 and p3["price_trend"] == "up" and p3["price"] == 9900,
              (r_p3.stdout.strip().splitlines() or [""])[-1])

        r_p4 = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9900", "--date", "2027-01-06")
        p4 = read_new()
        check("record-price 4건째: 동일가 유지(flat) · 기준일 2027-01-06", r_p4.returncode == 0 and p4["price_trend"] == "flat" and p4["checked_at"] == "2027-01-06",
              (r_p4.stdout.strip().splitlines() or [""])[-1])

        r_dup = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9700", "--date", "2027-01-06")
        check("record-price: 같은 날짜 중복 기록은 거부(종료 코드 1, --replace 안내)",
              r_dup.returncode == 1 and "--replace" in r_dup.stdout and len(read_new()["price_history"]) == 4,
              (r_dup.stdout.strip().splitlines() or [""])[-1])

        r_rep = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9700", "--date", "2027-01-06", "--replace")
        p5 = read_new()
        check("record-price --replace: 같은 날짜 덮어쓰기 · 하락(down) 재계산 · 이력 4건 유지",
              r_rep.returncode == 0 and p5["price"] == 9700 and p5["price_trend"] == "down" and len(p5["price_history"]) == 4
              and p5["price_history"][-1] == {"date": "2027-01-06", "price": 9700},
              (r_rep.stdout.strip().splitlines() or [""])[-1])

        r_bad_date = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "9700", "--date", "2026-13-40")
        check("record-price: 잘못된 날짜 형식 거부(종료 코드 1)", r_bad_date.returncode == 1, (r_bad_date.stdout.strip().splitlines() or [""])[-1])

        r_neg = run_cli("record-price", "essentials-001", "--data", str(tmp_data), "--price", "-5", "--date", "2027-01-07")
        check("record-price: 음수 가격 거부(종료 코드 1)", r_neg.returncode == 1, (r_neg.stdout.strip().splitlines() or [""])[-1])

        r_val = run_cli("validate", "--data", str(tmp_data))
        check("add_product.py validate(임시 파일 22개): 통과", r_val.returncode == 0 and "[OK] 22개" in r_val.stdout, (r_val.stdout.strip().splitlines() or [""])[-1])

        # price_trend가 이력과 어긋나면 검증 실패
        tampered = json.loads(tmp_data.read_text(encoding="utf-8"))
        for prod in tampered["products"]:
            if prod["id"] == "essentials-001":
                prod["price_trend"] = "flat"
        tmp_data.write_text(json.dumps(tampered, ensure_ascii=False, indent=2), encoding="utf-8")
        r_trend = run_cli("validate", "--data", str(tmp_data))
        check("validate: price_trend가 price_history 계산값과 다르면 오류(종료 코드 1)",
              r_trend.returncode == 1 and "price_trend" in r_trend.stdout,
              (next((ln for ln in r_trend.stdout.splitlines() if "price_trend" in ln), "") or "")[:120])

        # draft 샘플에 실측 이력을 심으면 검증 실패
        tampered2 = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
        tampered2["products"][0]["price_history"] = [{"date": "2026-12-01", "price": 18900}]
        tmp_data.write_text(json.dumps(tampered2, ensure_ascii=False, indent=2), encoding="utf-8")
        r_dhist = run_cli("validate", "--data", str(tmp_data))
        check("validate: draft 상품에 price_history를 넣으면 오류(종료 코드 1)",
              r_dhist.returncode == 1 and "price_history" in r_dhist.stdout,
              (next((ln for ln in r_dhist.stdout.splitlines() if "price_history" in ln), "") or "")[:120])

        # price가 마지막 이력 가격과 다르면 검증 실패 (active)
        tampered3 = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
        tampered3["products"][0].update({"status": "active", "url": "https://example.com/aff/001", "price_status": "verified",
                                         "checked_at": "2026-12-31", "price": 18900, "price_trend": "down",
                                         "price_history": [{"date": "2026-12-01", "price": 19900}, {"date": "2026-12-31", "price": 17900}]})
        tmp_data.write_text(json.dumps(tampered3, ensure_ascii=False, indent=2), encoding="utf-8")
        r_mis = run_cli("validate", "--data", str(tmp_data))
        check("validate: active 상품의 price가 마지막 price_history 가격과 다르면 오류(종료 코드 1)",
              r_mis.returncode == 1 and "price_history" in r_mis.stdout,
              (next((ln for ln in r_mis.stdout.splitlines() if "price_history" in ln), "") or "")[:120])

    # ================= 2탭(essentials·travel) + group CLI 검증 / saving·living 거부 =================
    with tempfile.TemporaryDirectory() as td2:
        tmp2 = Path(td2) / "products.json"
        shutil.copyfile(ROOT / "data" / "products.json", tmp2)
        added_ids = {}
        for cat, grp in (("essentials", "kitchen-food"), ("travel", "packing")):
            rr = run_cli("add", "--data", str(tmp2), "--category", cat, "--group", grp, "--name", f"{cat} 임시 상품", "--partner", "naver", "--reason", "임시")
            added_ids[cat] = json.loads(tmp2.read_text(encoding="utf-8"))["products"][-1].get("id") if rr.returncode == 0 else f"ERR({rr.returncode})"
        check("add_product.py 2탭 카테고리 추가 가능 · 자동 id essentials-001 / travel-009 · group 저장",
              added_ids == {"essentials": "essentials-001", "travel": "travel-009"}
              and json.loads(tmp2.read_text(encoding="utf-8"))["products"][-1].get("group") == "packing",
              str(added_ids))
        r_old_saving = run_cli("add", "--data", str(tmp2), "--category", "saving", "--group", "bath-laundry", "--name", "옛 생활비 탭", "--partner", "naver", "--reason", "임시")
        r_old_living = run_cli("add", "--data", str(tmp2), "--category", "living", "--group", "bath-laundry", "--name", "옛 카테고리", "--partner", "naver", "--reason", "임시")
        check("add_product.py: 제거된 'saving'(생활비)·'living' 카테고리는 거부(종료 코드 2, 알 수 없는 category)",
              r_old_saving.returncode == 2 and "saving" in r_old_saving.stderr and "essentials, travel" in r_old_saving.stderr
              and r_old_living.returncode == 2 and "living" in r_old_living.stderr,
              (r_old_saving.stderr.strip().splitlines() or [""])[-1][:120] + " / " + (r_old_living.stderr.strip().splitlines() or [""])[-1][:80])
        r_val2 = run_cli("validate", "--data", str(tmp2))
        check("add_product.py validate: 2탭 추가 후 23개 통과", r_val2.returncode == 0 and "[OK] 23개" in r_val2.stdout, (r_val2.stdout.strip().splitlines() or [""])[-1])

        # 저장된 상품의 category/group을 옛 값으로 바꾸면 validate가 거부
        for bad_field, bad_value, needle in (("category", "saving", "category"), ("group", "bathroom", "group"), ("group", "packing", "group")):
            tam = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
            tam["products"][0][bad_field] = bad_value
            bad_file = Path(td2) / f"bad-{bad_value}.json"
            bad_file.write_text(json.dumps(tam, ensure_ascii=False, indent=2), encoding="utf-8")
            rb = run_cli("validate", "--data", str(bad_file))
            check(f"validate: 상품 {bad_field}='{bad_value}' → 오류(종료 코드 1, {needle})",
                  rb.returncode == 1 and f"알 수 없는 {needle}" in rb.stdout,
                  (next((ln for ln in rb.stdout.splitlines() if "알 수 없는" in ln), "") or "")[:120])

    # 실제 데이터가 임시 테스트로 오염되지 않았는지 재확인
    final_real = json.loads((ROOT / "data" / "products.json").read_text(encoding="utf-8"))
    check("테스트 후 실제 data/products.json: 21개 · draft · price_history 0건 유지(임시 테스트 데이터 없음)",
          len(final_real["products"]) == 21 and all(p.get("status") == "draft" and p.get("price_history") == [] for p in final_real["products"])
          and sorted(p.name for p in ROOT.joinpath("data").glob("*")) == ["config.json", "products.json"],
          f"상품 {len(final_real['products'])}개 / data 폴더: {sorted(p.name for p in (ROOT / 'data').glob('*'))}")

    dist = {c: sum(1 for p in final_real["products"] if p.get("category") == c) for c in CAT_IDS}
    group_dist = {(c, g): sum(1 for p in final_real["products"] if p.get("category") == c and p.get("group") == g) for c in CAT_IDS for g in SUBS[c]}
    want_group_dist = {(cid, gid): n for cid in CAT_IDS for gid, _, n in GROUP_EXPECT[cid]}
    check("실제 data/products.json 2탭 분포: essentials 13 · travel 8 / 소분류 분포 [욕실·세탁 6 · 주방·식료품 5 · 생활 잡화 2 / 수납·패킹 3 · 전자·충전 2 · 휴대·편의 3] · saving 0 · group 누락 0",
          CAT_IDS == ["essentials", "travel"] and [CAT_LABEL[c] for c in CAT_IDS] == ["생필품", "여행 준비물"]
          and [len(SUBS[c]) for c in CAT_IDS] == [3, 3]
          and dist == {"essentials": 13, "travel": 8} and group_dist == want_group_dist
          and all(p.get("category") in CAT_IDS and p.get("group") in SUBS.get(p.get("category"), []) for p in final_real["products"])
          and not any(p.get("category") == "saving" for p in final_real["products"]),
          f"분포 {dist} / 소분류 {group_dist}")

    cfg_raw = (ROOT / "data" / "config.json").read_text(encoding="utf-8")
    check("config.json에서 생활비·saving 카테고리 제거 · 제목/부제/소개는 생필품·여행 준비물 기준 · 공정위 문구 원문 유지",
          len(CONFIG["categories"]) == 2 and "saving" not in [c["id"] for c in CONFIG["categories"]]
          and "생활비" not in cfg_raw and "생활비" not in (ROOT / "index.html").read_text(encoding="utf-8")
          and CONFIG["site"]["title"] == "VialiS Select · 생필품·여행 준비물"
          and CONFIG["brand"]["subtitle"] == "생필품·여행 준비물"
          and CONFIG["disclosure"]["short_text"] == "광고 · 제휴 링크 포함 — 쿠팡 파트너스·네이버 쇼핑 커넥트·올리브영 큐레이터 활동으로 구매 시 일정액의 수수료를 제공받습니다.",
          f"tabs={[c['label'] for c in CONFIG['categories']]} / title='{CONFIG['site']['title']}' / '생활비' 등장 config={cfg_raw.count('생활비')}")

    # ================= 요청/오류 정리 =================
    external = [u for u in bucket["requests"] if not u.startswith(BASE) and not u.startswith("data:")]
    check("외부 요청 0건 (모든 요청이 로컬 BASE)",
          len(external) == 0,
          f"총 요청 {len(bucket['requests'])}건 / 외부 {len(external)}건" + (f" — {external[:3]}" if external else ""))

    print("\n== 콘솔/오류 수집 ==")
    print("console error/warning:", json.dumps(bucket["console"], ensure_ascii=False))
    print("pageerror:", json.dumps(bucket["pageerrors"], ensure_ascii=False))
    print("requestfailed:", json.dumps(bucket["failed"], ensure_ascii=False))

    check("JS 콘솔 에러·경고 0건 · 페이지 에러 0건 · 실패 요청 0건",
          len(bucket["console"]) == 0 and len(bucket["pageerrors"]) == 0 and len(bucket["failed"]) == 0,
          f"console={len(bucket['console'])}, pageerror={len(bucket['pageerrors'])}, failed={len(bucket['failed'])}")

    failed = [r for r in results if not r[1]]
    print(f"\n== 결과: {len(results) - len(failed)}/{len(results)} PASS ==")
    for name, _, detail in failed:
        print(f"  FAIL: {name} — {detail}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(run())
