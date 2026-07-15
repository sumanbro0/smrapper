# Maps Business Scraper

Desktop app that searches Google Maps with **Playwright**, opens each place’s detail panel, and exports contact/address fields to **CSV and JSON**. UI is **tkinter**; dependency management is **uv**.

## Setup

```bash
uv sync
uv run playwright install chromium
```

## Run

```bash
uv run python main.py
```

1. Enter a search (e.g. `dentists in Kathmandu`)
2. Set max results and output CSV path (a matching `.json` is written beside it)
3. Click **Start** — Chromium opens and scrapes
4. Keep the browser window open; use **Stop** to cancel and still save progress

## Output

Always writes both files, e.g. `maps-businesses.csv` and `maps-businesses.json`.

Columns / JSON keys:

`name`, `rating`, `review_count`, `category`, `address`, `phone`, `website`, `hours`, `maps_url`

## Notes

- Checkbox **Headless mode** to run Chromium without a visible window (default off so you can watch progress).
- Runs Chromium via Playwright; requires a display for tkinter (and for headed mode).
- Google Maps markup changes often; detail selectors live in `scraper/maps_scraper.py`.
