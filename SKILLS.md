# Tool Design Requirements (SKILLS.md)

This document defines the design contract every tool in this repo must satisfy. It exists so that any tool can be dropped into a new environment by a new engineer — or an AI agent — without surprises.

---

## 1. Structure

Every tool folder must contain:

```
my-tool/
├── README.md          # What it does, how to run it, env vars, outputs
├── requirements.txt   # (Python) or package.json (Node) — pinned versions
├── config.example.yaml# All config keys with commented explanations
└── <entry point>      # scraper.py, index.ts, main.go, etc.
```

Optional but encouraged:
- `tests/` — at minimum a smoke test
- `Dockerfile` — if the tool has non-trivial system deps
- `.env.example` — if secrets are needed

---

## 2. Configuration

- All tunable parameters go in a YAML config file (not hardcoded, not scattered across env vars).
- Secrets (API keys, credentials) go in environment variables or `.env`, never in config.yaml.
- The config must have a `.example` version committed to the repo with placeholder values.
- Config keys must be documented inline with comments.

---

## 3. Inputs & Outputs

- Tools must accept input from **at least one** of: CLI arg, config file, stdin, or a well-typed function call.
- Tools must emit output to **at least one** of: stdout (JSON lines), a file, or a return value.
- Output format must be documented in the tool's README.
- If a tool writes files, the output directory must be configurable.

---

## 4. Observability

- Use structured logging (JSON preferred) with a configurable log level (`DEBUG`, `INFO`, `WARNING`, `ERROR`).
- Long-running operations must emit progress (e.g., `tqdm`, periodic log lines, or a `--dry-run` mode).
- Errors must be caught and logged with context — no bare `except: pass`.

---

## 5. Idempotency & Safety

- Re-running a tool on the same input should not corrupt state or duplicate output.
- Tools that write to external systems (databases, APIs) must support a `--dry-run` flag.
- Rate limiting and retry logic are required for any tool that makes external HTTP calls.

---

## 6. Portability

- No hardcoded absolute paths.
- No assumption about the host OS beyond what's documented in the README.
- Python tools target **3.10+**; Node tools target **18+**.
- If a tool requires system-level dependencies (e.g., Playwright, Chromium), document them and provide a Dockerfile.

---

## 7. Security

- Never log secrets, tokens, or PII.
- Validate and sanitize all external input before use (especially URLs, file paths, and user-supplied strings).
- Do not eval or exec dynamically constructed strings from external sources.
- If the tool stores data, document what is stored and for how long.

---

## 8. README Checklist

Every tool README must answer:

- [ ] What does this tool do in one sentence?
- [ ] What are the prerequisites (Python version, system deps)?
- [ ] How do I install dependencies?
- [ ] What environment variables are required?
- [ ] How do I run it? (include a copy-pasteable example)
- [ ] What does the output look like?
- [ ] What are the known limitations?
