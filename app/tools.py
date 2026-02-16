from datetime import datetime, timezone
from difflib import SequenceMatcher
from html import unescape
import json
import os
import re
from typing import Any, Dict, List, Tuple
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

try:
    import feedparser
except ImportError:  # pragma: no cover
    feedparser = None

from app import config


USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X) Python-MVP-Agent/1.0"

SCRIPT_RE = re.compile(r"<script[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)
URL_RE = re.compile(r"https?://[^\"'\s<>]*(?:api|search|products|catalog)[^\"'\s<>]*", re.IGNORECASE)
PATH_RE = re.compile(r"/(?:api|search|products|catalog)[^\"'\s<>]*", re.IGNORECASE)
PRICE_RE = re.compile(r"(?:₹|Rs\.?\s*)\s*([0-9][0-9,]{1,10})")

NAME_KEYS = ["product_name", "productName", "name", "title", "displayName", "product"]
CATEGORY_KEYS = ["category", "categoryName", "subCategory", "sub_category", "productType", "type"]
CURRENT_PRICE_KEYS = ["discountedPrice", "sellingPrice", "salePrice", "offerPrice", "currentPrice", "price", "finalPrice"]
ORIGINAL_PRICE_KEYS = ["mrp", "listPrice", "originalPrice", "strikePrice", "wasPrice", "maxRetailPrice"]
DISCOUNT_KEYS = ["discount", "discountPercent", "discountPercentage", "discount_pct", "discountLabel"]
URL_KEYS = ["product_url", "productUrl", "pdpUrl", "url", "link", "landingPageUrl", "seoToken"]
IMAGE_KEYS = ["image_url", "imageUrl", "image", "imageUrlPrimary", "defaultImage", "img", "searchImage"]
BRAND_KEYS = ["brand", "brandName", "manufacturer"]

MARKETPLACE_BASE = {
    "Myntra": "https://www.myntra.com",
}
MARKETPLACE_DOMAIN = {
    "Myntra": "myntra.com",
}

STOPWORDS = {"men", "women", "new", "original", "casual", "regular", "fit", "slim", "cotton"}
PRODUCT_TYPE_KEYWORDS = {
    "polo",
    "shirt",
    "tshirt",
    "t-shirt",
    "sneaker",
    "shoe",
    "jacket",
    "jeans",
    "watch",
    "belt",
}
COLOR_KEYWORDS = {"black", "white", "navy", "blue", "red", "green", "brown", "grey"}

YOUTUBE_BLOCK_TERMS = ["interview", "podcast", "speech", "talk", "duration", "people also watched"]
YOUTUBE_PREFER_TERMS = ["campaign", "collection", "launch", "ad", "official", "spring", "summer", "fall", "winter"]


def _short(text: str, limit: int = 160) -> str:
    return " ".join((text or "").split())[:limit]


def _debug_fetch(url: str, status: str, detail: str) -> None:
    print(f"[collector-debug] url={url} status={status} error={_short(detail)}")


def _api_headers() -> Dict[str, str]:
    headers = {"User-Agent": USER_AGENT}
    rapid = os.getenv("RAPIDAPI_KEY", "")
    if rapid:
        headers["X-RapidAPI-Key"] = rapid
    return headers


def _fetch_with_provider(url: str, headers: Dict[str, str]) -> requests.Response:
    zenrows = os.getenv("ZENROWS_API_KEY", "")
    scraperapi = os.getenv("SCRAPERAPI_KEY", "")

    if config.USE_API_MODE and zenrows:
        return requests.get(
            "https://api.zenrows.com/v1/",
            params={"apikey": zenrows, "url": url, "js_render": "true"},
            headers=headers,
            timeout=20,
        )

    if config.USE_API_MODE and scraperapi:
        return requests.get(
            "http://api.scraperapi.com",
            params={"api_key": scraperapi, "url": url, "render": "true"},
            headers=headers,
            timeout=20,
        )

    return requests.get(url, headers=headers, timeout=20)


def _fetch_url(
    url: str,
    expected: str = "any",
    extra_headers: Dict[str, str] | None = None,
    silent_fail: bool = False,
) -> Tuple[str, str] | None:
    last_error = "unknown error"
    for attempt in range(2):
        try:
            headers = _api_headers()
            if extra_headers:
                headers.update(extra_headers)
            response = _fetch_with_provider(url, headers)
            status = str(response.status_code)
            response.raise_for_status()
            text = response.text
            content_type = response.headers.get("Content-Type", "")
            head = text[:240].lower()

            if expected == "xml" and "xml" not in content_type.lower() and not head.lstrip().startswith("<"):
                raise ValueError(f"non-xml response content_type={content_type}")
            if expected == "html" and "html" not in content_type.lower() and "<html" not in head and "<!doctype" not in head:
                raise ValueError(f"non-html response content_type={content_type}")

            return text, status
        except Exception as exc:
            last_error = str(exc)
            if not silent_fail:
                _debug_fetch(url, "fetch_error", last_error)
            if attempt == 0 and not silent_fail:
                print(f"[collector-debug] retrying once: {url}")

    if not silent_fail:
        _debug_fetch(url, "failed", last_error)
    return None


def collect_google_news(brand: str, query: str) -> List[Dict]:
    encoded_query = quote_plus(query)
    url = config.NEWS_RSS_TEMPLATE.format(query=encoded_query)
    if feedparser is None:
        _debug_fetch(url, "missing_dependency", "feedparser not installed")
        return []

    payload = _fetch_url(url, expected="xml")
    if payload is None:
        return []

    xml_text, _ = payload
    parsed = feedparser.parse(xml_text)
    items: List[Dict] = []
    for entry in getattr(parsed, "entries", [])[: config.MAX_ITEMS_PER_SOURCE_BRAND]:
        items.append(
            {
                "source": "google_news",
                "brand": brand,
                "title": (entry.get("title") or "").strip(),
                "summary": (entry.get("summary") or entry.get("description") or "").strip(),
                "url": (entry.get("link") or "").strip(),
                "published_at": (entry.get("published") or entry.get("updated") or "").strip(),
                "collected_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    return items


def collect_youtube_search(brand: str, query: str) -> List[Dict]:
    url = config.YOUTUBE_SEARCH_TEMPLATE.format(query=quote_plus(query))
    payload = _fetch_url(url, expected="html")
    if payload is None:
        print(f"[collector-debug] YouTube parse failed for brand={brand} reason=fetch_failed")
        return []

    text, status = payload
    video_ids = re.findall(r'"videoId":"([a-zA-Z0-9_-]{11})"', text)
    titles = [unescape(t) for t in re.findall(r'"title":\{"runs":\[\{"text":"([^"]+)"\}\]', text)]
    titles += [unescape(t) for t in re.findall(r'"title":\{"simpleText":"([^"]+)"\}', text)]

    if not video_ids:
        _debug_fetch(url, status, "youtube html had no videoId matches")
        print(f"[collector-debug] YouTube parse failed for brand={brand} reason=no_video_matches")
        return []

    ranked: List[Tuple[int, str, str]] = []
    seen = set()
    for i, vid in enumerate(video_ids):
        if vid in seen:
            continue
        seen.add(vid)
        title = titles[i] if i < len(titles) else f"YouTube result for {brand}"
        t = title.lower()
        if any(b in t for b in YOUTUBE_BLOCK_TERMS):
            continue
        score = 1 if any(p in t for p in YOUTUBE_PREFER_TERMS) else 0
        ranked.append((score, title, vid))

    ranked.sort(key=lambda x: x[0], reverse=True)
    items: List[Dict] = []
    for _, title, vid in ranked[: config.MAX_ITEMS_PER_SOURCE_BRAND]:
        items.append(
            {
                "source": "youtube",
                "brand": brand,
                "title": title,
                "summary": f"YouTube search result for '{query}'",
                "url": f"https://www.youtube.com/watch?v={vid}",
                "published_at": "",
                "collected_at": datetime.now(timezone.utc).isoformat(),
            }
        )
    return items


def collect_google_top_prices(brand: str) -> List[Dict]:
    query = quote_plus(f"{brand} fashion india")
    url = f"https://www.google.com/search?q={query}"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-IN,en;q=0.9",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        if resp.status_code >= 400:
            return []
        html = resp.text
    except Exception:
        return []

    soup = BeautifulSoup(html, "lxml")
    out: List[Dict] = []
    seen = set()
    now = datetime.now(timezone.utc).isoformat()

    for node in soup.find_all(string=re.compile(r"₹\s*[0-9][0-9,]*")):
        text = " ".join(str(node).split())
        m = re.search(r"₹\s*[0-9][0-9,]*", text)
        if not m:
            continue
        price = m.group(0).replace(" ", "")
        anchor = node.find_parent("a")
        if anchor is None:
            continue
        href = (anchor.get("href") or "").strip()
        if not href:
            continue
        link = href
        if href.startswith("/url?q="):
            link = href.split("/url?q=", 1)[1].split("&", 1)[0]
        elif href.startswith("/"):
            link = urljoin("https://www.google.com", href)
        title = " ".join(anchor.stripped_strings)
        if not title or len(title) < 8:
            continue
        key = (title.lower(), price, link)
        if key in seen:
            continue
        seen.add(key)
        out.append(
            {
                "source": "google_price",
                "brand": brand,
                "title": title[:180],
                "summary": f"Google price signal: {price}",
                "url": link,
                "published_at": "",
                "collected_at": now,
            }
        )
        if len(out) >= 10:
            break

    return out


def _marketplace_brand_name(brand: str) -> str:
    cleaned = re.sub(r"\s+india\s*$", "", brand, flags=re.IGNORECASE).strip()
    return cleaned or brand.strip()


def _brand_slug(brand: str) -> str:
    return re.sub(r"[^a-z0-9-]+", "-", brand.lower().replace(" ", "-")).strip("-")


def _build_marketplace_url(marketplace: str, brand: str) -> str:
    b = _marketplace_brand_name(brand)
    slug = _brand_slug(b)
    return config.MARKETPLACE_SEARCH_URLS[marketplace].format(brand=slug)


def _extract_balanced_json(text: str, start_pos: int) -> str | None:
    start = -1
    for i in range(start_pos, len(text)):
        if text[i] in "[{":
            start = i
            break
    if start == -1:
        return None
    stack: List[str] = []
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            continue
        if ch in "[{":
            stack.append(ch)
        elif ch in "]}":
            if not stack:
                return None
            op = stack.pop()
            if (op == "{" and ch != "}") or (op == "[" and ch != "]"):
                return None
            if not stack:
                return text[start : i + 1]
    return None


def _walk_nodes(node: Any):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk_nodes(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk_nodes(v)


def _pick_value(data: Dict[str, Any], keys: List[str]) -> Any:
    for k in keys:
        if k in data and data[k] not in (None, ""):
            return data[k]
    return None


def _to_float(v: Any) -> float | None:
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        cleaned = re.sub(r"[^0-9.]", "", v)
        if cleaned:
            try:
                return float(cleaned)
            except Exception:
                return None
    return None


def _normalize_url(raw: Any, marketplace: str) -> str:
    if not isinstance(raw, str):
        return ""
    s = raw.strip()
    if not s:
        return ""
    if s.startswith("http://") or s.startswith("https://"):
        return s
    if s.startswith("//"):
        return f"https:{s}"
    return urljoin(MARKETPLACE_BASE[marketplace] + "/", s)


def _discount_value(original: float | None, current: float | None, raw: Any) -> float | None:
    if original and current and original > 0 and current <= original:
        return round(((original - current) / original) * 100, 2)
    return _to_float(raw)


def _valid_product(p: Dict[str, Any], marketplace: str) -> bool:
    if not isinstance(p.get("current_price"), (int, float)) or float(p.get("current_price")) <= 0:
        return False
    name = str(p.get("product_name", "")).strip()
    if len(name) <= 8:
        return False
    url = str(p.get("product_url", "")).lower()
    if MARKETPLACE_DOMAIN[marketplace] not in url:
        return False
    return True


def _extract_products_from_array(arr: List[Any], marketplace: str, fallback_brand: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in arr:
        if not isinstance(row, dict):
            continue
        name = _pick_value(row, NAME_KEYS)
        current = _to_float(_pick_value(row, CURRENT_PRICE_KEYS))
        original = _to_float(_pick_value(row, ORIGINAL_PRICE_KEYS))
        discount = _discount_value(original, current, _pick_value(row, DISCOUNT_KEYS))
        product = {
            "marketplace": marketplace,
            "brand": str(_pick_value(row, BRAND_KEYS) or fallback_brand).strip(),
            "product_name": str(name or "").strip(),
            "category": str(_pick_value(row, CATEGORY_KEYS) or "").strip(),
            "current_price": current,
            "original_price": original,
            "discount_percent": discount,
            "product_url": _normalize_url(_pick_value(row, URL_KEYS), marketplace),
            "image_url": _normalize_url(_pick_value(row, IMAGE_KEYS), marketplace),
        }
        if _valid_product(product, marketplace):
            out.append(product)
    return out


def _find_product_arrays(obj: Any) -> List[List[Any]]:
    arrays: List[List[Any]] = []
    for node in _walk_nodes(obj):
        if not isinstance(node, dict):
            continue
        for k, v in node.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                kl = str(k).lower()
                if any(tag in kl for tag in ["product", "results", "items", "catalog"]):
                    arrays.append(v)
    return arrays


def _extract_json_from_scripts(html_text: str, markers: List[str]) -> List[Any]:
    objs: List[Any] = []
    for script in SCRIPT_RE.findall(html_text):
        s = script.strip()
        if not s:
            continue
        if markers and not any(m.lower() in s.lower() for m in markers):
            continue
        blob = _extract_balanced_json(s, 0)
        if not blob:
            continue
        try:
            objs.append(json.loads(blob.rstrip(";")))
        except Exception:
            continue
    return objs


def _discover_api_endpoints(html_text: str, base_url: str) -> List[str]:
    endpoints = set(URL_RE.findall(html_text))
    for path in PATH_RE.findall(html_text):
        endpoints.add(urljoin(base_url, path))
    return list(endpoints)[:40]


def _layer1_api_products(marketplace: str, html_text: str, base_url: str, brand: str) -> List[Dict[str, Any]]:
    endpoints = _discover_api_endpoints(html_text, base_url)
    products: List[Dict[str, Any]] = []
    for ep in endpoints:
        payload = _fetch_url(ep, expected="any", silent_fail=True)
        if payload is None:
            continue
        body, _ = payload
        try:
            obj = json.loads(body)
        except Exception:
            continue
        for arr in _find_product_arrays(obj):
            products.extend(_extract_products_from_array(arr, marketplace, _marketplace_brand_name(brand)))
            if len(products) >= config.MARKETPLACE_LIMITS[marketplace]:
                return products[: config.MARKETPLACE_LIMITS[marketplace]]
    return products


def _layer2_static_json_products(marketplace: str, html_text: str, brand: str) -> List[Dict[str, Any]]:
    markers: List[str]
    if marketplace == "Myntra":
        markers = ["searchData", "window.__INITIAL_STATE__"]
    else:
        markers = ["productList", "window.__INITIAL_STATE__", "products"]

    products: List[Dict[str, Any]] = []

    if not products:
        for obj in _extract_json_from_scripts(html_text, markers):
            for arr in _find_product_arrays(obj):
                products.extend(_extract_products_from_array(arr, marketplace, _marketplace_brand_name(brand)))
                if len(products) >= config.MARKETPLACE_LIMITS[marketplace]:
                    return products[: config.MARKETPLACE_LIMITS[marketplace]]

    return products[: config.MARKETPLACE_LIMITS[marketplace]]


def _layer3_playwright_products(marketplace: str, url: str, brand: str) -> List[Dict[str, Any]]:
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return []

    html_text = ""
    captured_json: List[Any] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = None
            try:
                context = browser.new_context(
                    user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/124 Safari/537.36",
                    locale="en-IN",
                    timezone_id="Asia/Kolkata",
                    viewport={"width": 1400, "height": 900},
                )
                page = context.new_page()

                def _capture_response(resp) -> None:
                    try:
                        ctype = (resp.headers or {}).get("content-type", "").lower()
                        rurl = (resp.url or "").lower()
                        if "json" not in ctype:
                            return
                        if not any(k in rurl for k in ["search", "product", "catalog", "listing"]):
                            return
                        data = resp.json()
                        if data is not None:
                            captured_json.append(data)
                    except Exception:
                        return

                page.on("response", _capture_response)
                warmup_url = "https://www.myntra.com/"
                page.goto(warmup_url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)
                page.mouse.move(220, 260)
                page.mouse.move(760, 420)
                page.mouse.move(420, 610)
                page.mouse.wheel(0, 900)
                page.wait_for_timeout(500)

                page.goto(url, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_timeout(3000)

                prev_height = 0
                for _ in range(12):
                    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                    page.wait_for_timeout(1500)
                    try:
                        new_height = int(page.evaluate("document.body.scrollHeight"))
                    except Exception:
                        new_height = prev_height
                    if new_height <= prev_height:
                        break
                    prev_height = new_height

                captured_products: List[Dict[str, Any]] = []
                for obj in captured_json:
                    for arr in _find_product_arrays(obj):
                        products = _extract_products_from_array(arr, marketplace, _marketplace_brand_name(brand))
                        if products:
                            captured_products.extend(products)
                if len(captured_products) >= 10:
                    return captured_products[: config.MARKETPLACE_LIMITS[marketplace]]

                html_text = page.content()
            finally:
                if context is not None:
                    context.close()
                browser.close()
    except Exception:
        return []

    # Prefer JSON from rendered page
    products = _layer2_static_json_products(marketplace, html_text, brand)
    if products:
        return products[: config.MARKETPLACE_LIMITS[marketplace]]

    # Parse visible cards from rendered HTML
    soup = BeautifulSoup(html_text, "lxml")
    out: List[Dict[str, Any]] = []
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        full_url = _normalize_url(href, marketplace)
        if MARKETPLACE_DOMAIN[marketplace] not in full_url.lower():
            continue
        text = " ".join(a.stripped_strings)
        if len(text) < 9:
            continue
        p_match = PRICE_RE.search(text)
        if not p_match:
            continue
        price = _to_float(p_match.group(1))
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        img = a.find("img")
        image_url = _normalize_url(img.get("src", ""), marketplace) if img else ""
        prod = {
            "marketplace": marketplace,
            "brand": _marketplace_brand_name(brand),
            "product_name": _short(text, 120),
            "category": "",
            "current_price": float(price),
            "original_price": None,
            "discount_percent": None,
            "product_url": full_url,
            "image_url": image_url,
        }
        if _valid_product(prod, marketplace):
            out.append(prod)
        if len(out) >= config.MARKETPLACE_LIMITS[marketplace]:
            break

    return out[: config.MARKETPLACE_LIMITS[marketplace]]


def _fetch_marketplace_products(marketplace: str, brand: str, entry_url: str, extra_headers: Dict[str, str] | None = None) -> List[Dict[str, Any]]:
    payload = _fetch_url(entry_url, expected="html", extra_headers=extra_headers, silent_fail=False)
    if payload is None:
        return []
    html_text, _ = payload

    # Layer 1
    products = _layer1_api_products(marketplace, html_text, entry_url, brand)
    if products:
        return products[: config.MARKETPLACE_LIMITS[marketplace]]

    # Layer 2
    products = _layer2_static_json_products(marketplace, html_text, brand)
    if products:
        return products[: config.MARKETPLACE_LIMITS[marketplace]]

    # Layer 3
    products = _layer3_playwright_products(marketplace, entry_url, brand)
    if products:
        return products[: config.MARKETPLACE_LIMITS[marketplace]]

    print(f"[marketplace-json-missing] {_marketplace_brand_name(brand)} {marketplace}")
    return []


def _meaningful_tokens(name: str) -> List[str]:
    text = re.sub(r"[^a-z0-9\s]", " ", (name or "").lower())
    tokens = [t for t in text.split() if t and t not in STOPWORDS]
    return tokens[:5]


def _fingerprint(name: str) -> List[str]:
    toks = _meaningful_tokens(name)
    return sorted(toks)


def _common_words(a: List[str], b: List[str]) -> int:
    return len(set(a).intersection(set(b)))


def _title_similarity(a: str, b: str) -> float:
    return SequenceMatcher(None, (a or "").lower(), (b or "").lower()).ratio()


def _normalize_title_for_match(title: str, brand: str) -> str:
    text = (title or "").lower()
    brand_part = (brand or "").lower().strip()
    if brand_part:
        text = text.replace(brand_part, " ")
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _keyword_set(title: str, keywords: set[str]) -> set[str]:
    text = re.sub(r"[^a-z0-9\s-]", " ", (title or "").lower()).replace("t shirt", "t-shirt")
    tokens = set(text.split())
    out = set()
    for kw in keywords:
        if kw in text or kw in tokens:
            out.add(kw)
    return out


def _display_fingerprint(brand: str, title: str) -> str:
    words = _meaningful_tokens(title)[:4]
    prefix = _marketplace_brand_name(brand).strip()
    if not words:
        return prefix or "Product"
    return f"{prefix} {' '.join(w.capitalize() for w in words)}".strip()


def _match_groups(products: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: List[Dict[str, Any]] = []
    for p in products:
        title = str(p.get("product_name", "")).strip()
        if len(title) < 6:
            continue
        brand_raw = str(p.get("brand", "")).strip()
        brand = brand_raw.lower()
        item_types = _keyword_set(title, PRODUCT_TYPE_KEYWORDS)
        item_colors = _keyword_set(title, COLOR_KEYWORDS)
        best_group = None
        best_score = 0.0

        for g in groups:
            if g["brand"] != brand:
                continue
            base_title = str(g["products"][0].get("product_name", ""))
            score = _title_similarity(
                _normalize_title_for_match(title, brand_raw),
                _normalize_title_for_match(base_title, brand_raw),
            )
            if score >= 0.55 and score > best_score:
                best_group = g
                best_score = score

        if best_group is not None:
            best_group["products"].append(p)
            best_group["type_keywords"].update(item_types)
            best_group["color_keywords"].update(item_colors)
            if len(title) > len(best_group["best_title"]):
                best_group["best_title"] = title
            best_group["fingerprint_tokens"] = _meaningful_tokens(best_group["best_title"])[:5]
            best_group["display_name"] = _display_fingerprint(brand_raw, best_group["best_title"])
            continue

        groups.append(
            {
                "brand": brand,
                "products": [p],
                "best_title": title,
                "fingerprint_tokens": _meaningful_tokens(title)[:5],
                "type_keywords": set(item_types),
                "color_keywords": set(item_colors),
                "display_name": _display_fingerprint(brand_raw, title),
            }
        )
    return groups


def _auto_search_links(brand: str, keyword: str) -> Dict[str, str]:
    return {
        "Myntra": f"https://www.myntra.com/{_brand_slug(brand)}",
    }


def _collect_myntra_paginated_products(brand: str) -> List[Dict[str, Any]]:
    base_url = _build_marketplace_url("Myntra", brand)
    limit = config.MARKETPLACE_LIMITS["Myntra"]
    seen_urls = set()
    all_rows: List[Dict[str, Any]] = []
    page = 1

    while len(all_rows) < limit:
        page_url = base_url if page == 1 else f"{base_url}?page={page}"
        rows = _fetch_marketplace_products("Myntra", brand, page_url)
        if not rows:
            break

        new_count = 0
        for row in rows:
            u = str(row.get("product_url", "")).strip()
            if not u or u in seen_urls:
                continue
            seen_urls.add(u)
            all_rows.append(row)
            new_count += 1
            if len(all_rows) >= limit:
                break

        if new_count == 0:
            break
        page += 1

    return all_rows[:limit]


def collect_marketplace_signals(
    brand: str,
) -> Tuple[List[Dict], List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    myntra_products = _collect_myntra_paginated_products(brand)
    all_rows = myntra_products
    comparison_records: List[Dict[str, Any]] = []
    print(f"[SCRAPER] Myntra={len(myntra_products)}")

    signal_items: List[Dict] = []
    for p in all_rows:
        cp = p.get("current_price")
        op = p.get("original_price")
        dp = p.get("discount_percent")
        summary = f"Category: {p.get('category') or 'category not clear'}. Current price: {cp}."
        if isinstance(op, (int, float)):
            summary += f" Original price: {op}."
        if isinstance(dp, (int, float)):
            summary += f" Discount: {dp}%."
        signal_items.append(
            {
                "source": "marketplace",
                "brand": brand,
                "title": f"{p.get('marketplace')} lists {p.get('product_name')}",
                "summary": summary,
                "url": p.get("product_url", ""),
                "published_at": "",
                "collected_at": datetime.now(timezone.utc).isoformat(),
            }
        )

    stats = {
        "seeds_processed": min(len(myntra_products), 40),
        "cross_market_matches": 0,
        "marketplace_rows": len(all_rows),
        "myntra_products": len(myntra_products),
    }
    return signal_items, all_rows, comparison_records, stats


def dedupe_items(items: List[Dict]) -> List[Dict]:
    seen = set()
    out: List[Dict] = []
    for it in items:
        key = (
            it.get("source", ""),
            it.get("brand", ""),
            it.get("title", ""),
            it.get("url", ""),
            it.get("summary", ""),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(it)
    return out
