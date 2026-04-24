# Claude Toolspace

A portable, modular collection of production-ready tools for rapid deployment into new companies or AI products. Each tool lives in its own self-contained folder and can be dropped into any stack with minimal configuration.

## Philosophy

- **Hot-loadable**: Each folder is a standalone module. Clone the repo, copy the folder you need, done.
- **Flat structure**: No nested monorepo complexity. One folder = one tool.
- **Self-contained**: Every tool ships with its own `requirements.txt` (or `package.json`), README, and example config.
- **Composable**: Tools are designed to pipe into each other (e.g. webscraper → data enrichment → vector store).

## Tools

| Folder | Description | Stack |
|--------|-------------|-------|
| [`webscraper/`](./webscraper/) | Async web scraping pipeline with enrichment hooks | Python, aiohttp, BeautifulSoup |

## Adding a New Tool

1. Create a folder: `mkdir my-tool`
2. Add `README.md`, `requirements.txt` (or `package.json`), and your code
3. Follow the design contract in [`SKILLS.md`](./SKILLS.md)
4. Add a row to the table above

## Design Contract

All tools must satisfy the requirements in [`SKILLS.md`](./SKILLS.md). This ensures every tool is interoperable, auditable, and safe to deploy in production.

## Quick Start

```bash
# Clone the repo
git clone git@github.com:Sivolc2/claude-toolspace.git
cd claude-toolspace

# Use a specific tool
cd webscraper
pip install -r requirements.txt
cp config.example.yaml config.yaml
python scraper.py --config config.yaml
```
