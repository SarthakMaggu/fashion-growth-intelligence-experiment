from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
INPUT_DIR = DATA_DIR / "inputs"
OUTPUT_DIR = BASE_DIR / "outputs"

YOUTUBE_QUERIES_FILE = INPUT_DIR / "youtube_queries.csv"
MEMORY_FILE = OUTPUT_DIR / "memory.json"
REPORT_FILE = OUTPUT_DIR / "daily_report.md"
IDEAS_FILE = OUTPUT_DIR / "ideas.csv"
EXCEL_FILE = OUTPUT_DIR / "competitive_intelligence.xlsx"

COMPETITORS = [
    "Lacoste India",
    "Tommy Hilfiger India",
    "Armani Exchange India",
    "GANT India",
    "Ralph Lauren India",
]

NEWS_RSS_TEMPLATE = (
    "https://news.google.com/rss/search?q={query}&hl=en-IN&gl=IN&ceid=IN:en"
)
YOUTUBE_SEARCH_TEMPLATE = "https://www.youtube.com/results?search_query={query}"
MARKETPLACE_SEARCH_URLS = {
    "Myntra": "https://www.myntra.com/{brand}",
    "Ajio": "https://www.ajio.com/brand/{brand}",
    "Tata Cliq Luxury": "https://luxury.tatacliq.com/search/?text={query}",
}
AJIO_SEARCH_TEMPLATE = "https://www.ajio.com/search/?text={query}"
TATACLIQ_SEARCH_TEMPLATE = "https://luxury.tatacliq.com/search/?text={query}"
USE_API_MODE = False
PLAYWRIGHT_TIMEOUT_SECONDS = 20
PLAYWRIGHT_SCROLL_ROUNDS = 3
MARKETPLACE_LIMITS = {
    "Myntra": 120,
    "Ajio": 80,
    "Tata Cliq Luxury": 60,
}

MAX_ITEMS_PER_SOURCE_BRAND = 8
