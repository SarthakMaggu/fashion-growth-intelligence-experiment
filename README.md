# Fashion Growth Intelligence Agent (Experiment)

## Overview

This is a **personal Product Management experiment** to explore whether competitive intelligence for Indian fashion brands can be automated.

The project collects:

* competitor news
* YouTube campaigns
* marketplace product listings and prices

It then generates a structured Excel file with signals and comparisons.

---

## What it produces

After running:

```
python3 app/main.py run
```

You’ll find in `/outputs`:

* competitive_intelligence.xlsx → main business output
* daily_report.md → summary
* ideas.csv → generated ideas
* memory.json → run history

---

## Why this exists

I built this to experiment with:

* agent-style workflows
* automated market monitoring
* turning raw web data into business insights

This is **not production software** — it’s a learning prototype.

---

## Setup

```
pip install -r requirements.txt
playwright install chromium
```

Run:

```
python3 app/main.py run
```

---

## Author

Sarthak Maggu
PM experiment, 2026

