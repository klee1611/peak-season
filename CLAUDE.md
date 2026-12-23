# Peak Season

Crowdsourced, AI-verified tracker for seasonal nature moments anywhere in the world (autumn
leaves, cherry blossoms). A scheduled job collects recent public photos and posts, an open-weight
model (Gemma) judges how far along each moment is, and a static site tells people where it is at
its peak near them right now, so they go outside. Live at https://peak-season-dvl.pages.dev.

Built Oct 9–11, 2026 for the DEV Hacktoberfest "Touch Grass" challenge; now maintained as a
long-term project that runs at $0/month. Design rationale and the decision log are in
`docs/design.md`; run numbers and problems hit are in `NOTES.md`.

## Hard rules

- **$0 running cost.** No paid services, always-on servers, managed databases or production
  backend. Compute is GitHub Actions (public repo); hosting is Cloudflare Pages static files.
  Visitors never trigger an API or model call.
- **Nothing in production depends on the developer's laptop.**
- **Open-source AI is the core.** Photo and text judgments run on Gemma via Ollama on the Actions
  runner's CPU. The model is swappable with `MODEL_BASE_URL`/`MODEL_NAME` (any OpenAI-compatible
  endpoint) without code changes.
- **Global by design.** Never assume a country, hemisphere, language or calendar season. "In
  season" is decided by recent reports, not by months. No region is hardcoded.
- **Target-agnostic code.** Nothing may be maple- or sakura-specific. A new seasonal moment is a
  new `targets/<id>.yaml` plus a prompt file, with no code changes.
- **Never invent a status.** Fewer than 2 stage-bearing reports in a cell means "Not enough
  reports". Annotation-only reports mark a target in season but never set a stage.
- **Data sources:** official, documented APIs only (iNaturalist, SerpApi). No scraping of closed
  platforms (Instagram, Facebook, X, TikTok, LINE, Weibo, ...).
- **Never rehost third-party images.** Thumbnails are loaded from the original host, only for
  licenses that allow display, always with license and attribution, and link to the original.
- **No secrets in the repo.** Keys come from environment variables / Actions secrets and are never
  logged or echoed.
- **Privacy.** Location stays in the browser. Google Analytics 4 is the only third-party script.
  It is intentional and must not be removed, and it must stay opt-in: every page sets consent to
  "denied", and only `site/consent.js` loads gtag.js, after the visitor clicks Allow.

## How it fits together

```
.github/workflows/ingest.yml (every 12 h, 17 4,16 * * *, plus workflow_dispatch)
  iNaturalist (global) ─┐
  SerpApi (famous spots)┴─> normalize ─> classify (Gemma, cached in SQLite) ─> aggregate per
  (geohash-5 cell, target) ─> export site/data/*.json ─> pages.py writes static HTML ─> commit
                                                                                      │
  Cloudflare Pages deploys site/ from main (no build command) <───────────────────────┘
```

**Hand-written vs. generated.** Most of `site/` is generated and committed by the ingest job.
Never edit generated files by hand: the next run overwrites them. Change the generator instead.

| Path | Source |
|---|---|
| `site/index.html` (English home, also the template), `site/404.html`, `site/about/index.html`, `site/app.js`, `site/consent.js`, `site/styles.css`, `site/_headers`, `site/robots.txt` | hand-written |
| `site/{ja,ko,zh-tw}/index.html` (head rewritten from the template), `site/**/spots/**`, `site/sitemap.xml`, `site/data/spots.json` | `peakseason/pages.py` (`uv run python -m peakseason.pages`) |
| `site/data/{targets,index,run_stats}.json`, `site/data/shards/<geohash2>.json` | `peakseason/export.py` |
| `data/history/<year>.json` (one status per spot, plant and day) | `pages.record_history` |
| `site/data/fixtures/` | hand-made, for offline site testing (`?fixtures=1`) |

**JSON contract** (ingest → site): `targets.json`, `index.json` (which shards exist and which have
`go_now` cells), one shard per precision-2 geohash. Versioned with `schema_version`;
deterministic output so no-change runs make no commit. Shard fields and an example are in
`docs/design.md` §3. Keep files small: no raw API responses, no images.

**Shared `<head>` block.** The GA bootstrap (`GTAG` in `pages.py`) is identical in every HTML
file, including the three hand-written ones. Its inline script is allowed in the CSP by sha256
in `site/_headers`: if you change `GTAG`, update the hash and the hand-written pages (tests
check all of it).

## Ingest rules

- **iNaturalist:** no key; ≤1 request/s with `INAT_USER_AGENT`; query by taxon + date range +
  `photos=true`, paginate with `id_above`. Taxon names and annotation term IDs are resolved at
  runtime (`/v1/taxa`, `/v1/controlled_terms`), never hardcoded. Skip obscured or missing
  coordinates.
- **Classification budget** (a free CPU cannot classify the world): annotation signals first (no
  model call), at most `MAX_PHOTOS_PER_CELL` per (cell, target) per run, famous-spot cells first,
  then the busiest cells. Stop at `MAX_PHOTOS_PER_RUN` or `CLASSIFY_DEADLINE_MIN` so export and
  commit always finish inside the job's 120-minute timeout. The SQLite cache means the next run
  continues where this one stopped.
- **SerpApi is optional and budgeted.** No key → skip it with a log line. Only for famous spots
  that are in season but have fewer than 3 reports. Responses cached for `SERPAPI_CACHE_HOURS`.
  The budget's source of truth is SerpApi's Account API, read at the start of each run: stop
  above `SERPAPI_RESERVE`, respect `SERPAPI_MAX_CALLS_PER_RUN`, and make **zero** calls if the
  Account API is unreachable. The `serpapi_usage` table is for debugging only.
- **SQLite cache** (`actions/cache`) may be evicted at any time. Losing it must only cost
  re-classification, so it is never the source of truth for anything else.
- **Model output** is strict JSON validated with Pydantic against the target's stage IDs; on
  invalid output retry once, then cache as `unclassified`. Prompts live in `prompts/` with a
  `# version: N` line; the version is part of the cache key, so bump it when a prompt changes.
- **A target is shown only when `validated: true`** in its YAML, set by hand after
  `python -m peakseason.validate --target <id>` reaches ≥70% coarse-stage agreement on ≥20 photos
  (record results in NOTES.md). Until then, full ingest runs skip it (no model calls or SerpApi
  searches) and drop any cells it had; `--target <id>` still runs it, to preview a new plant locally.

## Site rules

- Static files only: vanilla JS, no framework, no map library, no build step on the host (static
  pages are generated by the ingest job, see above). Mobile-first; no feeds, accounts or infinite
  scroll. The screen should be short: decide, tap Directions, go.
- Directions open the user's own map app via free URLs (Google Maps, Apple Maps, OpenStreetMap).
  Famous spots use a name query (`directions_query` in the shard); other cells use the median
  photo coordinates.
- Use `textContent`, never `innerHTML` with data. The CSP in `site/_headers` has no
  `'unsafe-inline'` for scripts.
- **UI languages:** en, ja, ko, zh-TW. Strings live in exactly three dictionaries, one per
  context: `I18N` in `site/app.js` (home-page app), `TEXT` in `peakseason/pages.py` (generated
  pages), `STRINGS` in `site/consent.js` (consent banner, loaded on every page; `app.js` runs the
  app on load and cannot be included elsewhere). Stage labels come from `local_labels` in each
  target YAML.

## Common changes

- **New seasonal moment:** `targets/<id>.yaml` (copy `maple.yaml`; list taxa by name, never by
  ID; avoid over-broad taxa such as genus *Prunus* for sakura) + photo prompt in `prompts/` →
  validate → set `validated: true`. Keep the total small: each target costs ingest time and
  SerpApi budget.
- **New famous spot:** `data/spots.yaml`. Look coordinates up (e.g. OpenStreetMap Nominatim),
  never from memory; mark doubtful ones `# TODO verify`. Its pages are generated automatically.
- **New UI language:** add it to `LANGS`/`LANG_NAMES`/`TEXT` in `pages.py`, `I18N`/`LANG_NAMES`
  in `app.js`, `STRINGS` in `consent.js`, and `local_labels`/`local_names` in each target; then
  regenerate pages.
- **New env setting:** add it to `peakseason/config.py` and `.env.example` together.

## Commands

```
uv sync                                                    # install deps
ollama pull gemma4:e2b-it-qat                              # or your MODEL_NAME
uv run python -m peakseason.ingest --target maple --bbox "-80,43,-79,44" --max-photos 10   # dev run
uv run python -m peakseason.pages                          # regenerate static pages from site/data
uv run python -m peakseason.validate --target <id>         # prompt vs. iNaturalist annotations
uv run python -m http.server -d site 8000                  # preview; ?fixtures=1 works offline
uv run pytest && uv run ruff check . && uv run ruff format --check .
gh workflow run ingest.yml                                 # production run on Actions
```

Local runs are for development only; keep them small with `--bbox`. Settings and defaults are in
`peakseason/config.py` and `.env.example`.

## Coding conventions

- Python 3.12, httpx (async), Pydantic v2, stdlib `sqlite3`; uv, ruff, pytest.
- Small, typed functions; async for network I/O. Every external call has a timeout, retries with
  backoff, and one log line (never with secrets).
- Fetchers return normalized `Report` objects; nothing downstream depends on the source.
- Aggregation stays pure, target-agnostic and unit-tested with both maple and sakura stage lists
  and cells in both hemispheres.
- Unicode-safe text handling everywhere; never assume English or ASCII.
- Tests use recorded fixtures in `tests/fixtures/` (several countries and languages) and a fake
  model client, never live APIs.
- Prefer boring, readable code; explain non-obvious decisions in a short comment.

## Out of scope (unless the developer decides otherwise)

Accounts, uploads or comments; any production backend; map tiles; push notifications; mobile
app; fine-tuning. Future ideas (more plants, nearby outdoor events, a stale-data notice) are in
README "What's next".

## Operations

GitHub disables scheduled workflows in public repos after 60 days without repository activity
(it emails a warning first); re-enable it from the Actions tab.
