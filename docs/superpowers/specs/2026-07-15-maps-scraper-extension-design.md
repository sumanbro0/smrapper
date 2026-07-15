# Google Maps Business List Scraper — Design

**Date:** 2026-07-15  
**Status:** Approved for implementation  
**Product:** Chrome extension (Manifest V3)

## Goal

When a user has searched on Google Maps and a list of businesses is visible in the left-hand results panel, they can click the extension and download a CSV of everything readable from those list cards.

## Non-goals (v1)

- Auto-scraping on search
- Auto-scrolling to load more results
- Popup preview of rows (download only)
- JSON export
- Scraping place-detail panels by opening each business
- Background schedules or cloud sync

## User flow

1. User opens Google Maps and runs a search that shows a business list.
2. User clicks the extension icon.
3. Popup shows an **Export CSV** button.
4. On click, the content script scrapes currently visible list cards and returns rows.
5. Popup builds a CSV and triggers a browser download (`maps-businesses.csv`).
6. If not on Maps, or no list is found, the popup shows a short error message.

## Architecture

| Piece | Responsibility |
|--------|----------------|
| `manifest.json` | MV3 config; host permissions for Google Maps; registers content script and popup |
| `content.js` | Runs on Maps pages; finds the results feed; parses each place card into a flat object |
| `popup.html` / `popup.js` | UI with Export CSV; messaging; CSV build + download; status/error text |
| (inline) CSV helper | Escape fields; stable column headers; blank cells for missing values |

**Data flow:** Popup click → `chrome.tabs.sendMessage` → content script DOM scrape → array of objects → popup → CSV download.

## Scraped fields

Export whatever is present on each list card. Stable CSV columns (empty if missing):

- `name`
- `rating`
- `review_count`
- `category`
- `address`
- `hours`
- `phone`
- `website`
- `maps_url`
- `raw_extra` — any additional visible card text that does not map cleanly to the above (optional catch-all to avoid losing data)

Selectors will target the Maps results feed and per-card elements. DOM structure changes frequently; keep selectors in one place and prefer resilient queries (roles, stable-ish attributes, text patterns) over deep class chains where possible.

## Scope of scrape

- Only businesses currently rendered in the left-hand results list.
- No scrolling, no pagination, no opening individual place pages.
- Duplicate names are kept as separate rows if both appear in the list.

## Error handling

| Condition | Popup behavior |
|-----------|----------------|
| Active tab is not Google Maps | “Open a Google Maps search with a business list first.” |
| Content script not available / message fails | Same guidance (reload Maps tab if needed). |
| Maps open but no list / zero cards | “No business list found on this page.” |
| Partial cards | Export rows that have at least a name; leave other columns blank. |

## Permissions

- `activeTab` (or host permission for `https://www.google.com/maps*`) so the content script can run on Maps
- No remote code; no analytics

## File layout

```
manifest.json
popup.html
popup.js
content.js
README.md
```

Minimal icons optional for v1 (Chrome default is acceptable for local load).

## Success criteria

- Load unpacked in Chrome, open Maps search with a business list, click Export CSV, get a file that opens in Sheets/Excel with one row per visible card and columns as above.
- Clear failure message when used off Maps or with no list.

## Risks

- Google Maps DOM/CSS class changes can break scraping; expect occasional selector updates.
- Content gated behind login or locale differences may change which fields appear on cards.
