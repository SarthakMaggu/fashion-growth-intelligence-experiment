import csv
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

from openpyxl import Workbook

from app import config


def ensure_inputs_exist() -> None:
    config.INPUT_DIR.mkdir(parents=True, exist_ok=True)
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    if not config.YOUTUBE_QUERIES_FILE.exists():
        with config.YOUTUBE_QUERIES_FILE.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=["brand", "query"])
            writer.writeheader()
            for brand in config.COMPETITORS:
                writer.writerow({"brand": brand, "query": f"{brand} campaign India"})


def load_csv_rows(path: Path) -> List[Dict[str, str]]:
    if not path.exists():
        return []
    with path.open("r", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def load_memory() -> Dict:
    if not config.MEMORY_FILE.exists():
        return {
            "project": {
                "name": "Indian Fashion Growth Intelligence MVP1",
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            "runs": [],
            "brand_memory": {},
            "global_patterns": {"format_counts": {}, "hook_counts": {}},
            "next_focus_queue": [],
        }

    with config.MEMORY_FILE.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_memory(memory: Dict) -> None:
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    with config.MEMORY_FILE.open("w", encoding="utf-8") as f:
        json.dump(memory, f, ensure_ascii=True, indent=2)


def write_ideas_csv(ideas: List[Dict[str, str]]) -> None:
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = ["idea", "target_brand", "hook", "format", "why_now", "evidence_urls"]
    with config.IDEAS_FILE.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in ideas:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


def write_daily_report(markdown: str) -> None:
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    config.REPORT_FILE.write_text(markdown, encoding="utf-8")


def write_competitive_excel(
    news_rows: List[Dict[str, str]],
    youtube_rows: List[Dict[str, str]],
    marketplace_rows: List[Dict[str, str]],
    comparison_rows: List[Dict[str, str]],
) -> None:
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()

    news_sheet = workbook.active
    news_sheet.title = "NEWS"
    signal_headers = [
        "Date",
        "Brand",
        "Headline",
        "Summary",
        "Link",
    ]
    news_sheet.append(signal_headers)
    for row in news_rows:
        news_sheet.append([row.get(h, "") for h in signal_headers])

    youtube_sheet = workbook.create_sheet("YOUTUBE")
    youtube_headers = [
        "Date",
        "Brand",
        "Video Title",
        "Summary",
        "Link",
    ]
    youtube_sheet.append(youtube_headers)
    for row in youtube_rows:
        youtube_sheet.append([row.get(h, "") for h in youtube_headers])

    products_sheet = workbook.create_sheet("MARKETPLACE_PRODUCTS")
    product_headers = [
        "marketplace",
        "brand",
        "product_name",
        "category",
        "current_price",
        "original_price",
        "discount_percent",
        "product_url",
        "image_url",
    ]
    products_sheet.append(product_headers)
    for row in marketplace_rows:
        products_sheet.append([row.get(h, "") for h in product_headers])

    comparison_sheet = workbook.create_sheet("PRICE_COMPARISON")
    comparison_headers = [
        "brand",
        "product_fingerprint",
        "marketplaces_found",
        "cheapest_marketplace",
        "cheapest_price",
        "highest_price",
        "price_gap_absolute",
        "price_gap_percent",
        "links_per_marketplace",
        "status",
    ]
    comparison_sheet.append(comparison_headers)
    for row in comparison_rows:
        comparison_sheet.append([row.get(h, "") for h in comparison_headers])

    workbook.save(config.EXCEL_FILE)


def summarize_counts(items: List[Dict]) -> Tuple[Dict[str, int], Dict[str, int]]:
    source_counts: Dict[str, int] = {}
    brand_counts: Dict[str, int] = {}
    for item in items:
        source = item.get("source", "unknown")
        brand = item.get("brand", "unknown")
        source_counts[source] = source_counts.get(source, 0) + 1
        brand_counts[brand] = brand_counts.get(brand, 0) + 1
    return source_counts, brand_counts
