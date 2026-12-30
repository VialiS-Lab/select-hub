#!/usr/bin/env python3
"""VialiS Select 상품 관리 CLI.

data/products.json 을 검증하고, 상품을 추가하거나 제휴 링크를 활성화하고,
active 상품의 실측 가격 이력을 기록합니다(미니 폴센트 1단계).
직접 JSON 을 편집해도 되지만, 이 스크립트를 쓰면 필드 검사와 포맷 유지가 자동입니다.

카테고리(categories, data/config.json): essentials=생필품 | travel=여행 준비물 (2탭)
소분류(group): 각 카테고리의 subcategories 중 하나 (예: 욕실·세탁 bath-laundry, 주차·식료품 kitchen-food …)

사용 예:
  python3 scripts/add_product.py validate
  python3 scripts/add_product.py list
  python3 scripts/add_product.py add --category essentials --group bath-laundry --name "3겹 롤화장지 30롤" \
      --partner coupang --reason "3겹·30m×30롤 기준" --price 18900 \
      --tags "대용량,소모품" --icon roll --price-note "30m·30롤 기준가"
  python3 scripts/add_product.py activate essentials-001 --url "https://link.coupang.com/a/..."
  python3 scripts/add_product.py record-price essentials-001 --price 17900 --date 2026-12-31 --note "쿠폰 미적용가"
"""

from __future__ import annotations

import argparse
import copy
import datetime as _dt
import json
import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "products.json"
DEFAULT_CONFIG = ROOT / "data" / "config.json"

VALID_STATUS = ("draft", "active")
VALID_PRICE_STATUS = ("sample", "verified")
VALID_TRENDS = ("flat", "down", "up", "none")
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
ICON_RE = re.compile(r"^[a-z0-9_-]+$")
URL_RE = re.compile(r"^https?://\S+$", re.IGNORECASE)

REQUIRED_FIELDS = ("id", "category", "group", "name", "partner", "reason", "status", "added_at")
FIELD_ORDER = (
    "id", "category", "group", "name", "partner", "reason", "price", "price_status", "price_note",
    "checked_at", "price_history", "price_trend", "tags", "icon", "url", "status", "added_at",
)


class CliError(Exception):
    """사용자 입력/검증 오류."""


# --------------------------------------------------------------------------- #
# 입출력
# --------------------------------------------------------------------------- #

def load_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as fp:
            return json.load(fp)
    except FileNotFoundError:
        raise CliError(f"파일을 찾을 수 없습니다: {path}")
    except json.JSONDecodeError as exc:
        raise CliError(f"JSON 형식 오류({path}): {exc}")


def save_products(path: Path, data: dict) -> None:
    """들여쓰기 2칸·한글 그대로 유지, 임시 파일에 쓴 뒤 원자적으로 교체."""
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".products-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            fp.write(text)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def as_product_list(data: object) -> tuple[list, dict]:
    """products.json 이 배열이든 {"products": [...]} 든 목록을 꺼낸다."""
    if isinstance(data, list):
        return data, {"products": data}
    if isinstance(data, dict) and isinstance(data.get("products"), list):
        return data["products"], data
    raise CliError("products.json 구조가 올바르지 않습니다. 최상위는 {\"products\": [...]} 또는 배열이어야 합니다.")


def config_ids(config: dict) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """(카테고리 id 목록, 제휴사 id 목록, 카테고리별 소분류 id 목록)을 꺼낸다."""
    categories = config.get("categories") or []
    partners = config.get("partners") or []
    cat_ids = [str(c.get("id")) for c in categories if isinstance(c, dict) and c.get("id")]
    groups: dict[str, list[str]] = {}
    for c in categories:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        subs = c.get("subcategories") or []
        groups[str(c.get("id"))] = [str(s.get("id")) for s in subs if isinstance(s, dict) and s.get("id")]
    partner_ids = [str(p.get("id")) for p in partners if isinstance(p, dict) and p.get("id")]
    return cat_ids, partner_ids, groups


def iso_date(value: object) -> str | None:
    """YYYY-MM-DD 문자열이면 그대로, 아니면 None."""
    if not isinstance(value, str):
        return None
    s = value.strip()
    if len(s) != 10:
        return None
    try:
        return _dt.date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def compute_trend(history: object) -> str:
    """price_history(날짜 오름차순)의 마지막 두 건으로 추세를 계산한다."""
    if not isinstance(history, list) or len(history) < 2:
        return "none"
    prev, last = history[-2], history[-1]
    if not isinstance(prev, dict) or not isinstance(last, dict):
        return "none"
    p_prev, p_last = prev.get("price"), last.get("price")
    if not isinstance(p_prev, int) or isinstance(p_prev, bool) or not isinstance(p_last, int) or isinstance(p_last, bool):
        return "none"
    if p_last < p_prev:
        return "down"
    if p_last > p_prev:
        return "up"
    return "flat"


def order_product(product: dict) -> dict:
    """FIELD_ORDER 순서로 키를 정리하고 모르는 키는 뒤에 붙인다."""
    ordered = {k: product[k] for k in FIELD_ORDER if k in product}
    for k, v in product.items():
        if k not in ordered:
            ordered[k] = v
    return ordered


# --------------------------------------------------------------------------- #
# 검증
# --------------------------------------------------------------------------- #

def validate_product(product: object, categories: list[str], partners: list[str],
                     groups: dict[str, list[str]] | None = None) -> tuple[list[str], list[str]]:
    """상품 1개를 검사한다. (오류 목록, 경고 목록) 반환."""
    errors: list[str] = []
    warnings: list[str] = []
    groups = groups or {}

    if not isinstance(product, dict):
        return ["상품 항목이 객체가 아닙니다."], warnings

    pid = product.get("id")
    label = pid if isinstance(pid, str) and pid else "(id 없음)"

    for field in REQUIRED_FIELDS:
        value = product.get(field)
        if value is None or (isinstance(value, str) and not value.strip()):
            errors.append(f"{label}: 필수 필드 '{field}'가 비어 있습니다.")

    if isinstance(pid, str) and pid and not ID_RE.match(pid):
        errors.append(f"{label}: id는 소문자·숫자·하이픈만 쓸 수 있습니다. (예: essentials-001)")

    category = product.get("category")
    if isinstance(category, str) and category and categories and category not in categories:
        errors.append(f"{label}: 알 수 없는 category '{category}' (가능: {', '.join(categories)})")

    group = product.get("group")
    if isinstance(category, str) and category in categories and groups:
        allowed_groups = groups.get(category, [])
        if isinstance(group, str) and group and group not in allowed_groups:
            errors.append(f"{label}: 알 수 없는 group '{group}' (category '{category}' 가능: {', '.join(allowed_groups)})")
        elif allowed_groups and not (isinstance(group, str) and group):
            errors.append(f"{label}: group(소분류)이 비어 있습니다 (category '{category}' 가능: {', '.join(allowed_groups)})")

    partner = product.get("partner")
    if isinstance(partner, str) and partner and partners and partner not in partners:
        errors.append(f"{label}: 알 수 없는 partner '{partner}' (가능: {', '.join(partners)})")

    name = product.get("name")
    if isinstance(name, str) and len(name.strip()) > 60:
        errors.append(f"{label}: name이 너무 깁니다. 60자 이하로 줄여 주세요. (현재 {len(name.strip())}자)")

    reason = product.get("reason")
    if isinstance(reason, str) and len(reason.strip()) > 90:
        errors.append(f"{label}: reason(한 줄 스펙·기준 요약)이 너무 깁니다. 90자 이하로 줄여 주세요. (현재 {len(reason.strip())}자)")
    elif isinstance(reason, str) and len(reason.strip()) > 16:
        warnings.append(f"{label}: reason이 공백 포함 {len(reason.strip())}자입니다. 카드 한 줄 스펙 요약은 16자 이내를 권장합니다.")

    status = product.get("status")
    if status not in VALID_STATUS:
        errors.append(f"{label}: status 값이 올바르지 않습니다: {status!r} (draft | active)")

    url = product.get("url")
    if url is not None:
        if not isinstance(url, str) or not URL_RE.match(url.strip()):
            errors.append(f"{label}: url은 http:// 또는 https:// 로 시작해야 합니다: {url!r}")
    if status == "active" and (url is None or (isinstance(url, str) and not url.strip())):
        errors.append(f"{label}: status가 active면 url(제휴 링크)이 반드시 있어야 합니다.")

    price = product.get("price")
    if price is not None:
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            errors.append(f"{label}: price는 0 이상의 정수(원) 또는 null 이어야 합니다: {price!r}")

    # ---- 가격 추적(미니 폴센트 1단계): price_status·checked_at·price_history·price_trend·price_note ----
    price_status = product.get("price_status")
    if price_status is not None and price_status not in VALID_PRICE_STATUS:
        errors.append(f"{label}: price_status는 sample | verified 중 하나여야 합니다: {price_status!r}")

    price_note = product.get("price_note")
    if price_note is not None:
        if not isinstance(price_note, str):
            errors.append(f"{label}: price_note는 문자열이어야 합니다: {price_note!r}")
        elif len(price_note.strip()) > 80:
            errors.append(f"{label}: price_note가 너무 깁니다. 80자 이하로 줄여 주세요. (현재 {len(price_note.strip())}자)")

    checked_at_raw = product.get("checked_at")
    checked_at = None
    if checked_at_raw is not None:
        checked_at = iso_date(checked_at_raw)
        if not checked_at:
            errors.append(f"{label}: checked_at은 null 또는 YYYY-MM-DD 형식이어야 합니다: {checked_at_raw!r}")

    history = validate_history(product, label, errors)
    trend = product.get("price_trend")
    if trend is not None and trend not in VALID_TRENDS:
        errors.append(f"{label}: price_trend는 flat | down | up | none 중 하나여야 합니다: {trend!r}")
    computed = compute_trend(history)

    if status == "draft":
        if price_status == "verified":
            errors.append(f"{label}: draft 상품은 price_status를 verified로 둘 수 없습니다 (activate 후 record-price로 기록).")
        if checked_at:
            errors.append(f"{label}: draft 상품의 checked_at은 null이어야 합니다 (draft 샘플은 실측 기준일을 가질 수 없습니다).")
        if history:
            errors.append(f"{label}: draft 상품에는 실측 price_history를 넣을 수 없습니다 (activate 후 record-price 사용).")
        if trend not in (None, "none"):
            errors.append(f"{label}: draft 상품의 price_trend는 none이어야 합니다: {trend!r}")
    elif status == "active":
        if history and price_status == "sample":
            errors.append(f"{label}: price_history가 있으면 price_status는 verified여야 합니다.")
        if history:
            if price is None:
                errors.append(f"{label}: price_history가 있으면 price(현재가)가 있어야 합니다.")
            elif isinstance(price, int) and not isinstance(price, bool) and price != history[-1]["price"]:
                errors.append(f"{label}: price({price})가 price_history 마지막 가격({history[-1]['price']})과 다릅니다.")
            if checked_at and checked_at < history[-1]["date"]:
                errors.append(f"{label}: checked_at({checked_at})이 마지막 가격 기록일({history[-1]['date']})보다 앞섭니다.")
        if trend is not None and trend != computed:
            errors.append(f"{label}: price_trend({trend!r})가 price_history에서 계산한 값({computed!r})과 다릅니다.")
        elif trend is None and len(history) >= 2:
            warnings.append(f"{label}: price_trend가 비어 있습니다. 계산값은 '{computed}'입니다.")
        if price_status == "verified" and not checked_at:
            warnings.append(f"{label}: price_status가 verified인데 checked_at이 비어 있습니다.")

    tags = product.get("tags")
    if tags is not None:
        if not isinstance(tags, list) or any((not isinstance(t, str)) or not t.strip() for t in tags):
            errors.append(f"{label}: tags는 문자열 목록이어야 합니다.")

    icon = product.get("icon")
    if icon is not None and (not isinstance(icon, str) or not ICON_RE.match(icon)):
        errors.append(f"{label}: icon은 소문자·숫자·하이픈만 쓸 수 있습니다: {icon!r}")

    added_at = product.get("added_at")
    if isinstance(added_at, str) and added_at:
        try:
            _dt.date.fromisoformat(added_at)
        except ValueError:
            errors.append(f"{label}: added_at은 YYYY-MM-DD 형식이어야 합니다: {added_at!r}")

    if isinstance(name, str) and not reason:
        warnings.append(f"{label}: reason이 비어 있습니다.")

    return errors, warnings


def validate_history(product: dict, label: str, errors: list[str]) -> list[dict]:
    """price_history 구조를 검사하고, 유효한 항목만 [{date, price}]로 돌려준다."""
    history = product.get("price_history")
    if history is None:
        return []
    if not isinstance(history, list):
        errors.append(f"{label}: price_history는 배열이어야 합니다.")
        return []
    clean: list[dict] = []
    seen: set[str] = set()
    prev_date: str | None = None
    for idx, entry in enumerate(history):
        if not isinstance(entry, dict):
            errors.append(f"{label}: price_history[{idx}]는 {{date, price}} 객체여야 합니다.")
            continue
        d = iso_date(entry.get("date"))
        if not d:
            errors.append(f"{label}: price_history[{idx}].date는 YYYY-MM-DD 형식이어야 합니다: {entry.get('date')!r}")
        p = entry.get("price")
        valid_price = isinstance(p, int) and not isinstance(p, bool) and p >= 0
        if not valid_price:
            errors.append(f"{label}: price_history[{idx}].price는 0 이상의 정수여야 합니다: {p!r}")
        if d:
            if d in seen:
                errors.append(f"{label}: price_history에 같은 날짜({d})가 중복됩니다.")
            seen.add(d)
            if prev_date and d < prev_date:
                errors.append(f"{label}: price_history는 날짜 오름차순이어야 합니다 ({prev_date} 다음에 {d}).")
            prev_date = d
        if d and valid_price:
            clean.append({"date": d, "price": p})
    return clean


def validate_all(products: list, categories: list[str], partners: list[str], check_duplicates: bool = True,
                 groups: dict[str, list[str]] | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    seen_ids: dict[str, int] = {}
    seen_names: dict[str, str] = {}

    for idx, product in enumerate(products):
        p_errors, p_warnings = validate_product(product, categories, partners, groups)
        prefix = f"[{idx + 1}번째] "
        errors.extend(prefix + e for e in p_errors)
        warnings.extend(prefix + w for w in p_warnings)

        if not isinstance(product, dict):
            continue
        pid = product.get("id")
        if isinstance(pid, str) and pid:
            if pid in seen_ids:
                errors.append(f"[중복] id '{pid}'가 {seen_ids[pid] + 1}번째와 {idx + 1}번째에 중복됩니다.")
            else:
                seen_ids[pid] = idx
        if check_duplicates:
            name = product.get("name")
            if isinstance(name, str) and name.strip():
                key = name.strip().lower()
                if key in seen_names:
                    warnings.append(f"[중복 의심] 상품명 '{name.strip()}'이 '{seen_names[key]}'와 같습니다.")
                else:
                    seen_names[key] = pid if isinstance(pid, str) and pid else f"{idx + 1}번째"

    return errors, warnings


# --------------------------------------------------------------------------- #
# 명령
# --------------------------------------------------------------------------- #

def cmd_validate(args: argparse.Namespace) -> int:
    data = load_json(args.data)
    config = load_json(args.config)
    products, _ = as_product_list(data)
    categories, partners, groups = config_ids(config)

    print(f"검증 대상: {args.data} (상품 {len(products)}개)")
    errors, warnings = validate_all(products, categories, partners, groups=groups)

    for w in warnings:
        print(f"[WARN] {w}")
    for e in errors:
        print(f"[ERROR] {e}")

    if errors:
        print(f"[FAIL] 오류 {len(errors)}건 — 저장하지 말고 먼저 고쳐 주세요.")
        return 1
    print(f"[OK] {len(products)}개 상품 모두 통과했습니다." + (f" (경고 {len(warnings)}건)" if warnings else ""))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    data = load_json(args.data)
    products, _ = as_product_list(data)
    print(f"{args.data} — 상품 {len(products)}개")
    for p in products:
        if not isinstance(p, dict):
            continue
        price = f"{p.get('price'):,}원" if isinstance(p.get("price"), int) else "가격 미정"
        stage = {"draft": "준비중", "active": "판매중"}.get(p.get("status"), str(p.get("status")))
        ps = p.get("price_status") or ("sample" if p.get("status") == "draft" else "미확인")
        ps_label = {"sample": "예시", "verified": "실측"}.get(ps, ps)
        hist = p.get("price_history") if isinstance(p.get("price_history"), list) else []
        track = f"{len(hist)}건/{p.get('price_trend', 'none')}/기준일 {p.get('checked_at') or '미확인'}"
        print(f"- {p.get('id')} | {p.get('category')}/{p.get('group')} | {p.get('partner')} | {stage} | {price} ({ps_label}) | {track} | {p.get('name')}")
    return 0


def next_product_id(products: list, category: str) -> str:
    pattern = re.compile(rf"^{re.escape(category)}-(\d+)$")
    highest = 0
    for p in products:
        if isinstance(p, dict) and isinstance(p.get("id"), str):
            m = pattern.match(p["id"])
            if m:
                highest = max(highest, int(m.group(1)))
    return f"{category}-{highest + 1:03d}"


def parse_tags(raw: str | None) -> list[str]:
    if not raw:
        return []
    tags = []
    for token in raw.replace("#", "").split(","):
        token = token.strip()
        if token and token not in tags:
            tags.append(token)
    return tags


def cmd_add(args: argparse.Namespace) -> int:
    data = load_json(args.data)
    config = load_json(args.config)
    products, _ = as_product_list(data)
    categories, partners, groups = config_ids(config)

    if args.category not in categories:
        raise CliError(f"알 수 없는 category '{args.category}' (가능: {', '.join(categories)})")
    if args.partner not in partners:
        raise CliError(f"알 수 없는 partner '{args.partner}' (가능: {', '.join(partners)})")
    allowed_groups = groups.get(args.category, [])
    if args.group not in allowed_groups:
        raise CliError(f"알 수 없는 group '{args.group}' (category '{args.category}' 가능: {', '.join(allowed_groups)})")

    if args.status == "draft":
        default_price_status = "sample"
    else:
        default_price_status = "verified" if args.checked_at else "sample"
    price_status = args.price_status or default_price_status

    product = {
        "id": args.id or next_product_id(products, args.category),
        "category": args.category,
        "group": args.group,
        "name": args.name.strip(),
        "partner": args.partner,
        "reason": args.reason.strip(),
        "price": args.price,
        "price_status": price_status,
        "checked_at": args.checked_at.strip() if args.checked_at else None,
        "price_history": [],
        "price_trend": "none",
        "tags": parse_tags(args.tags),
        "icon": args.icon or None,
        "url": args.url.strip() if args.url else None,
        "status": args.status,
        "added_at": args.added_at or _dt.date.today().isoformat(),
    }
    if args.price_note and args.price_note.strip():
        product["price_note"] = args.price_note.strip()
    # 값이 없는 선택 필드(price·icon)는 JSON에서 null 대신 생략(깔끔한 파일 유지). url·checked_at은 null로 유지.
    product = {k: v for k, v in product.items() if not (k in ("price", "icon") and v is None)}

    candidate_list = products + [product]
    errors, warnings = validate_all(candidate_list, categories, partners, groups=groups)
    # 기존 상품에서 새로 생긴 경고만 출력
    existing_warnings, _ = validate_all(products, categories, partners, groups=groups)
    new_warnings = [w for w in warnings if w not in existing_warnings]

    if errors:
        for w in new_warnings:
            print(f"[WARN] {w}")
        for e in errors:
            print(f"[ERROR] {e}")
        print("[FAIL] 추가하지 않았습니다. 위 오류를 고친 뒤 다시 실행해 주세요.")
        return 1

    # 키 순서 정리
    ordered = order_product(product)
    products.append(ordered)

    if isinstance(data, dict):
        data["products"] = products
        data["updated_at"] = _dt.date.today().isoformat()
        out = data
    else:
        # 최상위가 배열이던 파일은 배열 형태를 유지한다.
        out = products

    save_products(args.data, out)

    price_text = f"{ordered['price']:,}원" if "price" in ordered else "가격 미정"
    for w in new_warnings:
        print(f"[WARN] {w}")
    print(f"[추가] {ordered['id']} | {ordered['category']}/{ordered['group']} | {ordered['partner']} | {ordered['status']} | {price_text} | {ordered['name']}")
    print(f"저장 완료: {args.data} (총 {len(products)}개)")
    if ordered["status"] == "draft":
        print(f"승인 후 활성화: python3 scripts/add_product.py activate {ordered['id']} --url \"https://...\"")
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    data = load_json(args.data)
    config = load_json(args.config)
    products, _ = as_product_list(data)
    categories, partners, groups = config_ids(config)

    target = None
    for p in products:
        if isinstance(p, dict) and p.get("id") == args.id:
            target = p
            break
    if target is None:
        raise CliError(f"id '{args.id}' 상품을 찾을 수 없습니다.")

    backup = copy.deepcopy(target)
    target["url"] = args.url.strip()
    target["status"] = "active"

    errors, warnings = validate_all(products, categories, partners, groups=groups)
    if errors:
        for e in errors:
            print(f"[ERROR] {e}")
        print("[FAIL] 활성화하지 않았습니다. url과 필드를 확인해 주세요.")
        return 1

    # 목록 순서는 그대로 두고 updated_at만 갱신한다.
    if isinstance(data, dict):
        data["updated_at"] = _dt.date.today().isoformat()
    out = data

    save_products(args.data, out)
    for w in warnings:
        print(f"[WARN] {w}")
    print(f"[활성화] {args.id} · {backup.get('name')} → active")
    print(f"  url: {target['url']}")
    print(f"저장 완료: {args.data}")
    return 0


def cmd_record_price(args: argparse.Namespace) -> int:
    """active 상품에 실측 가격 1건을 추가하고 추세·현재가·기준일을 갱신한다."""
    data = load_json(args.data)
    config = load_json(args.config)
    products, _ = as_product_list(data)
    categories, partners, groups = config_ids(config)

    target = None
    for p in products:
        if isinstance(p, dict) and p.get("id") == args.id:
            target = p
            break
    if target is None:
        raise CliError(f"id '{args.id}' 상품을 찾을 수 없습니다.")

    if target.get("status") != "active":
        print(f"[FAIL] {args.id}는 status='{target.get('status')}'입니다. 실측 가격은 activate로 제휴 링크를 연결한 active 상품에만 기록할 수 있습니다 (draft 샘플에는 실측 이력을 넣지 않습니다).")
        return 1

    date = args.date.strip() if args.date else _dt.date.today().isoformat()
    if not iso_date(date):
        print(f"[FAIL] --date는 YYYY-MM-DD 형식이어야 합니다: {args.date!r}")
        return 1
    if args.price is None or args.price < 0:
        print("[FAIL] --price는 0 이상의 정수(원)여야 합니다.")
        return 1

    by_date: dict[str, int] = {}
    raw_history = target.get("price_history")
    if isinstance(raw_history, list):
        for entry in raw_history:
            if not isinstance(entry, dict):
                continue
            d = iso_date(entry.get("date"))
            p = entry.get("price")
            if d and isinstance(p, int) and not isinstance(p, bool) and p >= 0:
                by_date[d] = p

    existed = date in by_date
    if existed and not args.replace:
        print(f"[FAIL] {date} 기록이 이미 있습니다 ({by_date[date]:,}원). 덮어쓰려면 --replace를 붙여 주세요.")
        return 1
    by_date[date] = args.price
    new_history = [{"date": d, "price": by_date[d]} for d in sorted(by_date)]

    target["price_history"] = new_history
    target["price"] = new_history[-1]["price"]
    target["price_status"] = "verified"
    target["checked_at"] = new_history[-1]["date"]
    target["price_trend"] = compute_trend(new_history)
    if args.note is not None and args.note.strip():
        target["price_note"] = args.note.strip()

    # 키 순서를 FIELD_ORDER로 정리한 목록으로 교체
    for i, p in enumerate(products):
        if p is target:
            products[i] = order_product(target)
            break

    errors, warnings = validate_all(products, categories, partners, groups=groups)
    if errors:
        for e in errors:
            print(f"[ERROR] {e}")
        print("[FAIL] 가격 기록을 저장하지 않았습니다. 위 오류를 고쳐 주세요.")
        return 1

    if isinstance(data, dict):
        data["products"] = products
        data["updated_at"] = _dt.date.today().isoformat()
        out = data
    else:
        out = products
    save_products(args.data, out)

    for w in warnings:
        print(f"[WARN] {w}")

    trend = target["price_trend"]
    trend_txt = {"down": "하락", "up": "상승", "flat": "유지", "none": "추세 없음"}[trend]
    change = ""
    if len(new_history) >= 2:
        prev_price = new_history[-2]["price"]
        last_price = new_history[-1]["price"]
        if prev_price > 0 and last_price != prev_price:
            change = f" ({last_price - prev_price:+,}원, {(last_price - prev_price) / prev_price * 100:+.1f}%)"
    verb = "갱신" if existed else "추가"
    print(f"[가격기록 {verb}] {args.id} | {date} | {args.price:,}원 | {trend_txt}{change} | 이력 {len(new_history)}건 | 현재가 {target['price']:,}원 · 기준일 {target['checked_at']}")
    print(f"저장 완료: {args.data}")
    return 0


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--data", type=Path, default=DEFAULT_DATA, help="products.json 경로 (기본: data/products.json)")
    common.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="config.json 경로 (기본: data/config.json)")

    parser = argparse.ArgumentParser(
        prog="add_product.py",
        description="VialiS Select 상품 관리 CLI (검증·추가·활성화). 공통 옵션 --data/--config는 하위 명령 뒤에 씁니다.",
    )
    sub = parser.add_subparsers(dest="command", metavar="{validate,list,add,activate,record-price}")

    p_validate = sub.add_parser("validate", parents=[common], help="products.json 전체 검증")
    p_validate.set_defaults(func=cmd_validate)

    p_list = sub.add_parser("list", parents=[common], help="상품 목록 요약 출력")
    p_list.set_defaults(func=cmd_list)

    p_add = sub.add_parser("add", parents=[common], help="새 상품 추가")
    p_add.add_argument("--category", required=True, help="카테고리 id (config.json categories 2탭: essentials=생필품, travel=여행 준비물)")
    p_add.add_argument("--group", required=True, help="소분류 id (config.json categories[].subcategories — 예: bath-laundry, kitchen-food, home-goods, packing, power, convenience)")
    p_add.add_argument("--name", required=True, help="상품명")
    p_add.add_argument("--partner", required=True, help="제휴사 id (config.json partners)")
    p_add.add_argument("--reason", required=True, help="카드에 보이는 한 줄 스펙·기준 요약 (공백 포함 16자 이내 권장)")
    p_add.add_argument("--price", type=int, default=None, help="참고 가격(원). 모르면 생략")
    p_add.add_argument("--price-status", choices=VALID_PRICE_STATUS, default=None, help="sample(예시) 또는 verified(실측). 기본: draft는 sample")
    p_add.add_argument("--checked-at", default="", help="가격 확인 기준일 YYYY-MM-DD (draft면 생략·null)")
    p_add.add_argument("--price-note", default="", help="가격 기준 메모 (예: 쿠폰 미적용 기준가)")
    p_add.add_argument("--tags", default="", help="태그, 쉼표로 구분 (예: 대용량,소모품)")
    p_add.add_argument("--icon", default="", help="assets/icons 의 아이콘 이름 (예: roll, bottle)")
    p_add.add_argument("--status", choices=VALID_STATUS, default="draft", help="draft(기본) 또는 active")
    p_add.add_argument("--url", default="", help="제휴 링크 (status=active면 필수)")
    p_add.add_argument("--id", default="", help="직접 지정할 id (생략 시 자동: 카테고리id-번호, 예: essentials-001 / travel-009)")
    p_add.add_argument("--added-at", default="", help="추가일 YYYY-MM-DD (기본: 오늘)")
    p_add.set_defaults(func=cmd_add)

    p_activate = sub.add_parser("activate", parents=[common], help="기존 상품에 제휴 링크 연결·활성화")
    p_activate.add_argument("id", help="활성화할 상품 id")
    p_activate.add_argument("--url", required=True, help="실제 제휴 링크 (http/https)")
    p_activate.set_defaults(func=cmd_activate)

    p_record = sub.add_parser("record-price", parents=[common], help="active 상품의 실측 가격 기록 추가·추세 계산")
    p_record.add_argument("id", help="가격을 기록할 상품 id (status=active)")
    p_record.add_argument("--price", type=int, required=True, help="그 날 확인한 가격(원)")
    p_record.add_argument("--date", default="", help="확인 기준일 YYYY-MM-DD (기본: 오늘)")
    p_record.add_argument("--note", default=None, help="가격 기준 메모 (price_note로 저장)")
    p_record.add_argument("--replace", action="store_true", help="같은 날짜 기록이 있으면 덮어쓰기")
    p_record.set_defaults(func=cmd_record_price)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return args.func(args)
    except CliError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
