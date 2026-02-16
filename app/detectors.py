from collections import Counter
from typing import Dict, List, Tuple
import re


FORMAT_RULES = {
    "influencer_collab": ["influencer", "creator", "ft.", "featuring", "collab"],
    "collection_launch": ["collection", "drop", "launch", "new arrival", "edit"],
    "discount_offer": ["sale", "offer", "off", "flat", "save", "limited time"],
    "seasonal_festival": ["festive", "wedding", "summer", "winter", "spring"],
    "brand_film_story": ["film", "story", "campaign", "episode"],
}

HOOK_RULES = {
    "premium_luxury": ["premium", "luxury", "crafted", "heritage", "signature"],
    "comfort_performance": ["comfort", "breathable", "stretch", "performance", "lightweight"],
    "value_urgency": ["limited", "today", "hurry", "discount", "offer", "sale"],
    "occasion_festive": ["festive", "celebration", "wedding", "occasion"],
    "newness_trend": ["new", "latest", "drop", "launch", "trend"],
}

CAMPAIGN_KEYWORDS = [
    "launch",
    "unveil",
    "announces",
    "campaign",
    "introduces",
    "now in india",
    "collaboration",
    "collection",
]


def _normalize_text(item: Dict) -> str:
    text = f"{item.get('title', '')} {item.get('summary', '')}".lower()
    return re.sub(r"\s+", " ", text).strip()


def classify_format(item: Dict) -> str:
    text = _normalize_text(item)
    for label, keywords in FORMAT_RULES.items():
        if any(word in text for word in keywords):
            return label
    return "product_showcase"


def detect_hooks(item: Dict) -> List[str]:
    text = _normalize_text(item)
    hits = [label for label, words in HOOK_RULES.items() if any(w in text for w in words)]
    return hits or ["style_identity"]


def detect_campaign_signal(item: Dict) -> bool:
    text = _normalize_text(item)
    return any(k in text for k in CAMPAIGN_KEYWORDS)


def analyze_items(items: List[Dict]) -> Dict:
    format_counts: Counter = Counter()
    hook_counts: Counter = Counter()
    campaign_signals: List[Dict] = []

    enriched: List[Dict] = []
    for item in items:
        creative_format = classify_format(item)
        hooks = detect_hooks(item)
        is_campaign = detect_campaign_signal(item)

        format_counts[creative_format] += 1
        for hook in hooks:
            hook_counts[hook] += 1

        row = {**item, "creative_format": creative_format, "hooks": hooks, "campaign_signal": is_campaign}
        enriched.append(row)
        if is_campaign:
            campaign_signals.append(row)

    recurring_formats = {k: v for k, v in format_counts.items() if v >= 2}

    return {
        "enriched_items": enriched,
        "format_counts": dict(format_counts),
        "hook_counts": dict(hook_counts),
        "recurring_formats": recurring_formats,
        "campaign_signals": campaign_signals[:10],
    }


def build_ideas(analysis: Dict, brand_counts: Dict[str, int]) -> List[Dict[str, str]]:
    formats_sorted = sorted(analysis["format_counts"].items(), key=lambda kv: kv[1], reverse=True)
    hooks_sorted = sorted(analysis["hook_counts"].items(), key=lambda kv: kv[1], reverse=True)

    top_formats = [f for f, _ in formats_sorted[:3]] or ["product_showcase"]
    top_hooks = [h for h, _ in hooks_sorted[:3]] or ["style_identity"]

    low_coverage_brands = [b for b, c in sorted(brand_counts.items(), key=lambda kv: kv[1])[:2]]
    target_brands = low_coverage_brands or list(brand_counts.keys())[:2]

    evidence_urls = [i.get("url", "") for i in analysis["campaign_signals"][:3] if i.get("url")]
    evidence_str = " | ".join(evidence_urls)

    ideas: List[Dict[str, str]] = []
    for idx, brand in enumerate(target_brands):
        hook = top_hooks[idx % len(top_hooks)]
        creative_format = top_formats[idx % len(top_formats)]
        ideas.append(
            {
                "idea": f"{brand}: Run a {creative_format} concept anchored on {hook}",
                "target_brand": brand,
                "hook": hook,
                "format": creative_format,
                "why_now": "Pattern is recurring among tracked competitors this run.",
                "evidence_urls": evidence_str,
            }
        )

    if not ideas:
        ideas.append(
            {
                "idea": "Pilot a short-form product showcase with clear seasonal hook",
                "target_brand": "Cross-brand",
                "hook": "occasion_festive",
                "format": "product_showcase",
                "why_now": "Starter hypothesis due to low incoming data.",
                "evidence_urls": "",
            }
        )

    return ideas


def choose_next_focus(items: List[Dict], format_counts: Dict[str, int], competitors: List[str]) -> List[str]:
    brand_counter = Counter(i.get("brand", "unknown") for i in items)
    weakest_brands = [brand for brand in competitors if brand_counter.get(brand, 0) == 0][:3]

    focus: List[str] = []
    for brand in weakest_brands:
        focus.append(f"Increase YouTube + News coverage for {brand}")

    if format_counts.get("influencer_collab", 0) == 0:
        focus.append("Look for influencer collaboration signals next run")

    if not focus:
        focus.append("Deep-dive top campaign signal URLs and extract consistent CTA language")

    return focus[:5]


def render_report(run_context: Dict) -> str:
    source_counts = run_context["source_counts"]
    brand_counts = run_context["brand_counts"]
    analysis = run_context["analysis"]
    next_focus = run_context["next_focus"]

    lines = [
        f"# Daily Growth Intelligence Report - {run_context['run_date']}",
        "",
        "## Snapshot",
        f"- Items collected: {run_context['items_collected']}",
        f"- Items analyzed: {run_context['items_analyzed']}",
        f"- Source mix: {source_counts}",
        f"- Brand mix: {brand_counts}",
        "",
        "## Recurring Creative Formats",
    ]

    recurring = analysis["recurring_formats"]
    if recurring:
        for label, count in sorted(recurring.items(), key=lambda kv: kv[1], reverse=True):
            lines.append(f"- {label}: {count}")
    else:
        lines.append("- No recurring format yet (need more observations).")

    lines.extend(["", "## Top Hooks/Themes"])
    hooks_sorted = sorted(analysis["hook_counts"].items(), key=lambda kv: kv[1], reverse=True)
    if hooks_sorted:
        for label, count in hooks_sorted[:5]:
            lines.append(f"- {label}: {count}")
    else:
        lines.append("- No hook detected from current inputs.")

    lines.extend(["", "## Campaign Signals"])
    signals = analysis["campaign_signals"]
    if signals:
        for signal in signals[:8]:
            title = signal.get("title", "untitled")
            url = signal.get("url", "")
            brand = signal.get("brand", "unknown")
            lines.append(f"- [{brand}] {title} ({url})")
    else:
        lines.append("- No launch/campaign signal keyword hit this run.")

    lines.extend(["", "## Agent Next Focus"])
    for item in next_focus:
        lines.append(f"- {item}")

    lines.append("")
    return "\n".join(lines)
