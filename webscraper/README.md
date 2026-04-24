# webscraper

An async web scraping pipeline with built-in enrichment hooks, rate limiting, retry logic, and structured JSON output. Designed for data enrichment workflows: feed it a list of URLs, get back structured data you can pipe into a vector store, database, or LLM.

---

## What it does

1. Reads a list of URLs from a file or stdin
2. Fetches each page asynchronously (configurable concurrency)
3. Extracts structured data: title, meta description, headings, body text, links, and custom CSS selectors
4. Optionally enriches each result by calling an external API (e.g., OpenAI, a custom endpoint)
5. Writes JSON Lines output (`scraped.jsonl`) — one record per URL

---

## Prerequisites

- Python 3.10+
- No system-level deps (pure Python — no Playwright/Chromium required)
- For JS-heavy sites, see the [Playwright mode](#playwright-mode) section

---

## Install

```bash
cd webscraper
pip install -r requirements.txt
```

---

## Configure

```bash
cp config.example.yaml config.yaml
# Edit config.yaml — see inline comments for each key
```

Required environment variables (put in `.env` or export):

| Variable | Description |
|----------|-------------|
| `ENRICHMENT_API_KEY` | API key for the enrichment endpoint (leave unset to skip enrichment) |

---

## Run

```bash
# Scrape a list of URLs from a file
python scraper.py --config config.yaml --input urls.txt

# Scrape URLs from stdin
echo "https://example.com" | python scraper.py --config config.yaml

# Dry run (validates config + connectivity, no writes)
python scraper.py --config config.yaml --input urls.txt --dry-run

# Verbose logging
python scraper.py --config config.yaml --input urls.txt --log-level DEBUG
```

---

## Output

Each line of `scraped.jsonl` is a JSON object:

```json
{
  "url": "https://example.com",
  "scraped_at": "2026-04-24T12:00:00Z",
  "status_code": 200,
  "title": "Example Domain",
  "meta_description": "...",
  "headings": ["Example Domain"],
  "body_text": "This domain is for use in illustrative examples...",
  "links": ["https://www.iana.org/domains/example"],
  "custom_fields": {},
  "enrichment": null,
  "error": null
}
```

Failed URLs set `"error"` and leave content fields null. The pipeline never aborts on a single failure.

---

## Playwright mode

For single-page apps or JS-rendered content, install the optional Playwright dep:

```bash
pip install playwright
playwright install chromium
```

Then set `renderer: playwright` in `config.yaml`. This spawns a headless browser per batch.

---

## Known limitations

- Does not handle login-gated pages (no session/cookie management)
- JavaScript-rendered content requires Playwright mode (see above)
- Very large pages (>10 MB) are truncated at the `max_body_bytes` config limit
- No built-in proxy rotation (add your proxy URL to `http_proxy` in config)
