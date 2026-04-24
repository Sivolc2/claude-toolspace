"""
webscraper — async web scraping pipeline with enrichment hooks.

Usage:
    python scraper.py --config config.yaml --input urls.txt
    echo "https://example.com" | python scraper.py --config config.yaml
    python scraper.py --config config.yaml --input urls.txt --dry-run
"""

import argparse
import asyncio
import json
import logging
import os
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

import aiohttp
import yaml
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from tqdm import tqdm

try:
    from readability import Document as ReadabilityDocument
    HAS_READABILITY = True
except ImportError:
    HAS_READABILITY = False


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def setup_logging(level: str, fmt: str) -> logging.Logger:
    log_level = getattr(logging, level.upper(), logging.INFO)
    logger = logging.getLogger("webscraper")
    logger.setLevel(log_level)
    handler = logging.StreamHandler(sys.stderr)

    if fmt == "json":
        class JsonFormatter(logging.Formatter):
            def format(self, record: logging.LogRecord) -> str:
                return json.dumps({
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "level": record.levelname,
                    "msg": record.getMessage(),
                    **(record.__dict__.get("extra", {})),
                })
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))

    logger.addHandler(handler)
    return logger


# ---------------------------------------------------------------------------
# Config loading
# ---------------------------------------------------------------------------

def load_config(path: str) -> dict:
    with open(path) as f:
        cfg = yaml.safe_load(f)
    return cfg


# ---------------------------------------------------------------------------
# Rate limiter: per-domain delay
# ---------------------------------------------------------------------------

class DomainRateLimiter:
    def __init__(self, delay: float):
        self._delay = delay
        self._last: dict[str, float] = defaultdict(float)
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def acquire(self, url: str) -> None:
        domain = urlparse(url).netloc
        async with self._locks[domain]:
            elapsed = time.monotonic() - self._last[domain]
            wait = self._delay - elapsed
            if wait > 0:
                await asyncio.sleep(wait)
            self._last[domain] = time.monotonic()


# ---------------------------------------------------------------------------
# Extraction helpers
# ---------------------------------------------------------------------------

def extract_page(html: str, url: str, cfg: dict) -> dict:
    extract_cfg = cfg.get("extract", {})

    # Optionally use readability to strip boilerplate
    if extract_cfg.get("readability_mode", True) and HAS_READABILITY:
        try:
            doc = ReadabilityDocument(html)
            clean_html = doc.summary()
            soup = BeautifulSoup(clean_html, "lxml")
        except Exception:
            soup = BeautifulSoup(html, "lxml")
    else:
        soup = BeautifulSoup(html, "lxml")

    title = soup.title.string.strip() if soup.title and soup.title.string else None

    meta_desc = None
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag:
        meta_desc = meta_tag.get("content", "").strip() or None

    headings = [h.get_text(strip=True) for h in soup.find_all(["h1", "h2", "h3"])]

    body_text = soup.get_text(separator=" ", strip=True)
    max_chars = extract_cfg.get("max_body_text_chars", 50000)
    if max_chars and len(body_text) > max_chars:
        body_text = body_text[:max_chars]

    base_domain = urlparse(url).scheme + "://" + urlparse(url).netloc
    links = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.startswith("http"):
            links.append(href)
        elif href.startswith("/"):
            links.append(base_domain + href)

    # Custom CSS selectors
    custom_fields: dict[str, Any] = {}
    for field, selector in extract_cfg.get("custom_selectors", {}).items():
        el = soup.select_one(selector)
        custom_fields[field] = el.get_text(strip=True) if el else None

    return {
        "title": title,
        "meta_description": meta_desc,
        "headings": headings,
        "body_text": body_text,
        "links": list(dict.fromkeys(links)),  # deduplicate, preserve order
        "custom_fields": custom_fields,
    }


# ---------------------------------------------------------------------------
# Enrichment
# ---------------------------------------------------------------------------

async def enrich(
    session: aiohttp.ClientSession,
    record: dict,
    cfg: dict,
    logger: logging.Logger,
) -> Optional[dict]:
    enrich_cfg = cfg.get("enrichment", {})
    endpoint = enrich_cfg.get("endpoint")
    timeout = enrich_cfg.get("timeout", 60)
    fail_silently = enrich_cfg.get("fail_silently", True)

    if not endpoint:
        return None

    api_key = os.environ.get("ENRICHMENT_API_KEY", "")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    payload = {"url": record["url"], "content": record.get("body_text", "")}

    try:
        async with session.post(
            endpoint,
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=timeout),
        ) as resp:
            resp.raise_for_status()
            return await resp.json()
    except Exception as e:
        logger.warning("Enrichment failed for %s: %s", record["url"], e)
        if not fail_silently:
            raise
        return None


# ---------------------------------------------------------------------------
# Core fetch + process
# ---------------------------------------------------------------------------

async def fetch_url(
    session: aiohttp.ClientSession,
    url: str,
    cfg: dict,
    rate_limiter: DomainRateLimiter,
    logger: logging.Logger,
    dry_run: bool,
) -> dict:
    fetch_cfg = cfg.get("fetch", {})
    retries = fetch_cfg.get("retries", 3)
    backoff = fetch_cfg.get("retry_backoff", 1.0)
    timeout = fetch_cfg.get("timeout", 30)
    max_body = fetch_cfg.get("max_body_bytes", 10 * 1024 * 1024)

    record: dict[str, Any] = {
        "url": url,
        "scraped_at": datetime.now(timezone.utc).isoformat(),
        "status_code": None,
        "title": None,
        "meta_description": None,
        "headings": [],
        "body_text": None,
        "links": [],
        "custom_fields": {},
        "enrichment": None,
        "error": None,
    }

    if dry_run:
        record["error"] = "dry-run"
        return record

    await rate_limiter.acquire(url)

    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=timeout),
                allow_redirects=True,
            ) as resp:
                record["status_code"] = resp.status
                if resp.status >= 400:
                    record["error"] = f"HTTP {resp.status}"
                    return record

                # Read body with size cap
                chunks = []
                total = 0
                async for chunk in resp.content.iter_chunked(65536):
                    total += len(chunk)
                    if total > max_body:
                        chunks.append(chunk[: max_body - (total - len(chunk))])
                        logger.debug("Body truncated at %d bytes for %s", max_body, url)
                        break
                    chunks.append(chunk)
                html = b"".join(chunks).decode(resp.charset or "utf-8", errors="replace")

                extracted = extract_page(html, url, cfg)
                record.update(extracted)

                # Enrichment
                if cfg.get("enrichment", {}).get("enabled"):
                    record["enrichment"] = await enrich(session, record, cfg, logger)

                return record

        except (aiohttp.ClientError, asyncio.TimeoutError) as e:
            last_exc = e
            if attempt < retries:
                wait = backoff * (2 ** attempt)
                logger.debug("Retry %d/%d for %s after %.1fs (%s)", attempt + 1, retries, url, wait, e)
                await asyncio.sleep(wait)

    record["error"] = str(last_exc)
    logger.warning("Failed after %d retries: %s — %s", retries, url, last_exc)
    return record


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------

async def run_pipeline(urls: list[str], cfg: dict, logger: logging.Logger, dry_run: bool) -> None:
    fetch_cfg = cfg.get("fetch", {})
    output_cfg = cfg.get("output", {})

    concurrency = fetch_cfg.get("concurrency", 10)
    rate_delay = fetch_cfg.get("rate_limit_per_domain", 1.0)
    user_agent = fetch_cfg.get("user_agent", "webscraper/1.0")
    proxy = fetch_cfg.get("http_proxy") or None

    output_file = output_cfg.get("file", "scraped.jsonl")
    overwrite = output_cfg.get("overwrite", True)

    rate_limiter = DomainRateLimiter(rate_delay)
    semaphore = asyncio.Semaphore(concurrency)

    headers = {"User-Agent": user_agent}
    connector = aiohttp.TCPConnector(limit=concurrency, ssl=False)

    write_mode = "w" if overwrite else "a"

    async def bounded_fetch(session: aiohttp.ClientSession, url: str) -> dict:
        async with semaphore:
            return await fetch_url(session, url, cfg, rate_limiter, logger, dry_run)

    async with aiohttp.ClientSession(headers=headers, connector=connector) as session:
        tasks = [bounded_fetch(session, url) for url in urls]

        if dry_run:
            logger.info("Dry run — %d URLs validated, no requests will be made.", len(urls))

        with open(output_file, write_mode) as out_f:
            with tqdm(total=len(tasks), desc="Scraping", unit="url", file=sys.stderr) as pbar:
                for coro in asyncio.as_completed(tasks):
                    record = await coro
                    out_f.write(json.dumps(record) + "\n")
                    out_f.flush()
                    pbar.update(1)
                    if record["error"] and record["error"] != "dry-run":
                        logger.warning("Error on %s: %s", record["url"], record["error"])

    logger.info("Done. Output written to %s", output_file)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Async web scraping pipeline")
    parser.add_argument("--config", required=True, help="Path to config.yaml")
    parser.add_argument("--input", help="File of URLs (one per line). Reads stdin if omitted.")
    parser.add_argument("--dry-run", action="store_true", help="Validate config + input without fetching")
    parser.add_argument(
        "--log-level",
        default=None,
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Override log level from config",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv()
    args = parse_args()
    cfg = load_config(args.config)

    log_cfg = cfg.get("logging", {})
    level = args.log_level or log_cfg.get("level", "INFO")
    fmt = log_cfg.get("format", "json")
    logger = setup_logging(level, fmt)

    # Read URLs
    if args.input:
        with open(args.input) as f:
            raw = f.read()
    else:
        if sys.stdin.isatty():
            logger.error("No --input file and stdin is a terminal. Pipe URLs or use --input.")
            sys.exit(1)
        raw = sys.stdin.read()

    urls = [line.strip() for line in raw.splitlines() if line.strip() and not line.startswith("#")]
    if not urls:
        logger.error("No URLs found in input.")
        sys.exit(1)

    logger.info("Loaded %d URLs", len(urls))
    asyncio.run(run_pipeline(urls, cfg, logger, dry_run=args.dry_run))


if __name__ == "__main__":
    main()
