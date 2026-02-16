from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Tuple

from openpyxl import load_workbook

from app import config
from app.detectors import analyze_items, build_ideas, choose_next_focus, render_report
from app.io_utils import (
    ensure_inputs_exist,
    load_csv_rows,
    load_memory,
    summarize_counts,
    write_competitive_excel,
    write_daily_report,
    write_ideas_csv,
    write_memory,
)
from app.tools import collect_google_news, collect_marketplace_signals, collect_youtube_search, dedupe_items


def _build_tasks(youtube_rows: List[Dict[str, str]]) -> List[Dict[str, str]]:
    tasks: List[Dict[str, str]] = []
    for row in youtube_rows:
        brand = (row.get("brand") or "").strip()
        query = (row.get("query") or "").strip()
        if not brand:
            continue
        q = query if query else f"{brand} campaign India"
        tasks.append({"brand": brand, "query": q})

    if not tasks:
        for brand in config.COMPETITORS:
            tasks.append({"brand": brand, "query": f"{brand} campaign India"})

    return tasks


def _build_news_rows(items: List[Dict]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for item in items:
        if item.get("source") != "google_news":
            continue
        date_value = (item.get("published_at") or item.get("collected_at", "")).split("T")[0]
        rows.append(
            {
                "Date": date_value,
                "Brand": item.get("brand", ""),
                "Headline": item.get("title", ""),
                "Summary": item.get("summary", ""),
                "Link": item.get("url", ""),
            }
        )
    return rows


def _build_youtube_rows(items: List[Dict]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for item in items:
        if item.get("source") != "youtube":
            continue
        date_value = (item.get("published_at") or item.get("collected_at", "")).split("T")[0]
        rows.append(
            {
                "Date": date_value,
                "Brand": item.get("brand", ""),
                "Video Title": item.get("title", ""),
                "Summary": item.get("summary", ""),
                "Link": item.get("url", ""),
            }
        )
    return rows


def _format_number(value: Any) -> str:
    if isinstance(value, (int, float)):
        return f"{value:.2f}".rstrip("0").rstrip(".")
    return ""


def _build_marketplace_product_rows(products: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for p in products:
        rows.append(
            {
                "marketplace": str(p.get("marketplace", "")),
                "brand": str(p.get("brand", "")),
                "product_name": str(p.get("product_name", "")),
                "category": str(p.get("category", "")),
                "current_price": _format_number(p.get("current_price")),
                "original_price": _format_number(p.get("original_price")),
                "discount_percent": _format_number(p.get("discount_percent")),
                "product_url": str(p.get("product_url", "")),
                "image_url": str(p.get("image_url", "")),
            }
        )
    return rows


def _build_comparison_rows(records: List[Dict[str, Any]]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    for r in records:
        rows.append(
            {
                "brand": str(r.get("brand", "")),
                "product_fingerprint": str(r.get("product_fingerprint", "")),
                "marketplaces_found": str(r.get("marketplaces_found", "")),
                "cheapest_marketplace": str(r.get("cheapest_marketplace", "")),
                "cheapest_price": _format_number(r.get("cheapest_price")),
                "highest_price": _format_number(r.get("highest_price")),
                "price_gap_absolute": _format_number(r.get("price_gap_absolute")),
                "price_gap_percent": _format_number(r.get("price_gap_percent")),
                "links_per_marketplace": str(r.get("links_per_marketplace", "")),
                "status": str(r.get("status", "")),
            }
        )
    return rows


def _write_excel_from_run(
    deduped_items: List[Dict],
    marketplace_products: List[Dict[str, Any]],
    comparison_records: List[Dict[str, Any]],
) -> Tuple[int, int]:
    marketplace_rows = _build_marketplace_product_rows(marketplace_products)
    comparison_rows = _build_comparison_rows(comparison_records)
    write_competitive_excel(
        news_rows=_build_news_rows(deduped_items),
        youtube_rows=_build_youtube_rows(deduped_items),
        marketplace_rows=marketplace_rows,
        comparison_rows=comparison_rows,
    )
    return len(marketplace_rows), len(comparison_rows)


def _marketplace_volume_warnings(products: List[Dict[str, Any]]) -> List[str]:
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for p in products:
        brand = str(p.get("brand", "")).strip()
        marketplace = str(p.get("marketplace", "")).strip()
        counts[(brand, marketplace)] += 1

    warnings: List[str] = []
    target_by_marketplace = {
        "Myntra": 20,
        "Ajio": 20,
        "Tata Cliq Luxury": 10,
    }

    for brand in config.COMPETITORS:
        brand_clean = brand.replace(" India", "").strip()
        for marketplace, target in target_by_marketplace.items():
            actual = counts.get((brand_clean, marketplace), 0)
            if actual < target:
                warnings.append(f"[marketplace-volume-warning] {brand_clean} {marketplace} {actual}/{target}")

    if len(products) < 150:
        warnings.append(f"[marketplace-volume-warning] total_rows={len(products)} target=150")

    return warnings


def _verify_product_row_fields(products: List[Dict[str, Any]]) -> bool:
    if not products:
        return False
    for p in products:
        if not str(p.get("product_name", "")).strip():
            return False
        if not isinstance(p.get("current_price"), (int, float)):
            return False
        if not str(p.get("product_url", "")).strip():
            return False
    return True


def run_agent() -> Dict:
    ensure_inputs_exist()

    memory = load_memory()
    youtube_rows = load_csv_rows(config.YOUTUBE_QUERIES_FILE)
    tasks = _build_tasks(youtube_rows)

    collected: List[Dict] = []
    youtube_items: List[Dict] = []
    google_news_items: List[Dict] = []
    marketplace_items: List[Dict] = []
    marketplace_products: List[Dict[str, Any]] = []
    comparison_records: List[Dict[str, Any]] = []

    seeds_processed = 0
    cross_market_matches = 0
    myntra_products_count = 0
    ajio_products_count = 0
    tatacliq_products_count = 0

    for task in tasks:
        brand = task["brand"]
        query = task["query"]
        youtube_items.extend(collect_youtube_search(brand, query))
        google_news_items.extend(collect_google_news(brand, query))
        m_items, m_rows, m_comparisons, stats = collect_marketplace_signals(brand)
        marketplace_items.extend(m_items)
        marketplace_products.extend(m_rows)
        comparison_records.extend(m_comparisons)
        seeds_processed += stats.get("seeds_processed", 0)
        cross_market_matches += stats.get("cross_market_matches", 0)
        myntra_products_count += stats.get("myntra_products", 0)
        ajio_products_count += stats.get("ajio_products", 0)
        tatacliq_products_count += stats.get("tatacliq_products", 0)

    print(f"Google News: {len(google_news_items)} items")
    print(f"YouTube: {len(youtube_items)} items")
    print(f"Marketplace: {len(marketplace_items)} items")

    collected.extend(youtube_items)
    collected.extend(google_news_items)
    collected.extend(marketplace_items)

    deduped = dedupe_items(collected)
    source_counts, brand_counts = summarize_counts(deduped)
    analysis = analyze_items(deduped)
    next_focus = choose_next_focus(deduped, analysis["format_counts"], config.COMPETITORS)
    ideas = build_ideas(analysis, brand_counts)

    run_time = datetime.now().isoformat(timespec="seconds")
    run_date = run_time.split("T")[0]

    report_md = render_report(
        {
            "run_date": run_date,
            "items_collected": len(collected),
            "items_analyzed": len(deduped),
            "source_counts": source_counts,
            "brand_counts": brand_counts,
            "analysis": analysis,
            "next_focus": next_focus,
        }
    )

    write_daily_report(report_md)
    write_ideas_csv(ideas)
    marketplace_rows_count, price_rows_count = _write_excel_from_run(
        deduped, marketplace_products, comparison_records
    )

    print(f"Myntra products: {myntra_products_count}")
    print(f"Ajio products: {ajio_products_count}")
    print(f"Tata Cliq products: {tatacliq_products_count}")
    print(f"Total marketplace rows: {marketplace_rows_count}")
    print(f"Comparison rows: {price_rows_count}")
    print(f"Seeds processed: {seeds_processed}")
    print(f"Cross-market matches: {cross_market_matches}")
    print(f"Marketplace rows: {marketplace_rows_count}")
    print(f"MARKETPLACE_PRODUCTS rows: {marketplace_rows_count}")
    print(f"PRICE_COMPARISON rows: {price_rows_count}")

    if myntra_products_count < 10:
        print("[WARNING] Myntra products below threshold (<10)")
    if ajio_products_count < 10:
        print("[WARNING] Ajio products below threshold (<10)")
    if tatacliq_products_count < 10:
        print("[WARNING] Tata Cliq Luxury products below threshold (<10)")

    if marketplace_rows_count < 300:
        print(f"[marketplace-volume-warning] marketplace_rows={marketplace_rows_count} target=300")

    for warning in _marketplace_volume_warnings(marketplace_products):
        print(warning)

    run_record = {
        "run_id": f"run_{run_time}",
        "run_time": run_time,
        "items_collected": len(collected),
        "items_analyzed": len(deduped),
        "top_formats": sorted(analysis["format_counts"].items(), key=lambda kv: kv[1], reverse=True)[:5],
        "top_hooks": sorted(analysis["hook_counts"].items(), key=lambda kv: kv[1], reverse=True)[:5],
        "campaign_signals": [
            {"brand": x.get("brand", ""), "title": x.get("title", ""), "url": x.get("url", "")}
            for x in analysis["campaign_signals"][:10]
        ],
        "ideas_generated": len(ideas),
        "next_focus": next_focus,
        "marketplace_products": len(marketplace_products),
        "cross_market_matches": cross_market_matches,
        "seeds_processed": seeds_processed,
    }

    memory.setdefault("runs", []).append(run_record)
    memory["runs"] = memory["runs"][-30:]
    memory["next_focus_queue"] = next_focus

    brand_memory = memory.setdefault("brand_memory", {})
    for brand, count in brand_counts.items():
        brand_entry = brand_memory.setdefault(brand, {})
        brand_entry["last_seen"] = run_time
        brand_entry["items_seen_last_run"] = count

    gp = memory.setdefault("global_patterns", {"format_counts": {}, "hook_counts": {}})
    gp.setdefault("format_counts", {})
    gp.setdefault("hook_counts", {})

    for label, count in analysis["format_counts"].items():
        gp["format_counts"][label] = gp["format_counts"].get(label, 0) + count
    for label, count in analysis["hook_counts"].items():
        gp["hook_counts"][label] = gp["hook_counts"].get(label, 0) + count

    write_memory(memory)

    return {
        "items_collected": len(collected),
        "items_analyzed": len(deduped),
        "ideas": len(ideas),
        "marketplace_products": len(marketplace_products),
        "marketplace_rows": marketplace_rows_count,
        "price_rows": price_rows_count,
        "seeds_processed": seeds_processed,
        "cross_market_matches": cross_market_matches,
        "myntra_products": myntra_products_count,
        "ajio_products": ajio_products_count,
        "tatacliq_products": tatacliq_products_count,
        "outputs": {
            "report": str(config.REPORT_FILE),
            "ideas": str(config.IDEAS_FILE),
            "memory": str(config.MEMORY_FILE),
            "excel": str(config.EXCEL_FILE),
        },
    }


def run_collectors_test() -> Dict:
    ensure_inputs_exist()

    _, lacoste_rows, lacoste_comparisons, lacoste_stats = collect_marketplace_signals("Lacoste")
    test1_myntra = lacoste_stats.get("myntra_products", 0)
    test1_pass = test1_myntra >= 40

    all_marketplace_rows: List[Dict[str, Any]] = []
    all_comparisons: List[Dict[str, Any]] = []
    for brand in config.COMPETITORS:
        _, rows, comparisons, stats = collect_marketplace_signals(brand)
        all_marketplace_rows.extend(rows)
        all_comparisons.extend(comparisons)

    total_rows = len(all_marketplace_rows)
    test2_pass = total_rows >= 200
    test3_pass = len(all_comparisons) > 0

    test4_pass = _verify_product_row_fields(all_marketplace_rows)

    write_competitive_excel(
        news_rows=[],
        youtube_rows=[],
        marketplace_rows=_build_marketplace_product_rows(all_marketplace_rows),
        comparison_rows=_build_comparison_rows(all_comparisons),
    )

    sheet_names: List[str] = []
    try:
        wb = load_workbook(config.EXCEL_FILE)
        sheet_names = list(wb.sheetnames)
        wb.close()
    except Exception:
        sheet_names = []

    expected_sheets = ["NEWS", "YOUTUBE", "MARKETPLACE_PRODUCTS", "PRICE_COMPARISON"]
    sheet_check_pass = all(name in sheet_names for name in expected_sheets)

    return {
        "test_1": {
            "name": "Lacoste Myntra coverage",
            "expected": ">=40 Myntra products",
            "actual": test1_myntra,
            "passed": test1_pass,
            "sample": lacoste_rows[:3],
        },
        "test_2": {
            "name": "Total marketplace rows",
            "expected": ">=200 marketplace rows",
            "actual": total_rows,
            "passed": test2_pass,
        },
        "test_3": {
            "name": "Comparison rows",
            "expected": "Comparison rows > 0",
            "actual": len(all_comparisons),
            "passed": test3_pass,
        },
        "test_4": {
            "name": "Required product fields",
            "expected": "Every row has product_name, current_price, product_url",
            "actual": "pass" if test4_pass else "fail",
            "passed": test4_pass,
        },
        "test_5": {
            "name": "Excel sheets",
            "expected": str(expected_sheets),
            "actual": str(sheet_names),
            "passed": sheet_check_pass,
        },
        "excel": {
            "file": str(config.EXCEL_FILE),
            "sheet_names": sheet_names,
            "expected_sheets": expected_sheets,
            "passed": sheet_check_pass,
            "marketplace_rows": len(all_marketplace_rows),
            "price_rows": len(all_comparisons),
        },
    }
