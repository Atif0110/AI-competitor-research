# AI Competitor Research

Scope is an evidence-led research application with two related workflows:

- General research from a URL, several URLs, a topic, or a comparison question. It runs a bounded crawl, extracts claims and supporting passages, reports evidence gaps, and supports follow-up questions grounded in captured sources.
- Company and product research that gathers offers and review evidence, validates extracted fields, compares saved observations across runs, and generates reports.

The React/Vite frontend talks to a FastAPI service. The API owns research, scraping, model calls, storage, reports, and scheduled work.

## How a run works

```text
Request -> source discovery and URL checks -> HTTP/Playwright fetch -> structured extraction and validation -> evidence storage -> cited synthesis, grounded chat, or report
```

The competitor workflow also stores structured offers and reviews for price, change, regional, positioning, and sentiment queries. The general workflow stores source passages for citation and retrieval.

Deep research crawls pages in bounded concurrent batches and processes evidence in a stable order. Its run coverage reports selected and discovered pages, peak parallel fetches, depth reached, and time spent crawling, fetching, extracting, and synthesizing.

## Stack

- Python, FastAPI, Pydantic, SQLAlchemy
- React, Vite, JavaScript
- SQLite by default; PostgreSQL is supported for relational data
- Chroma for local vector search; pgvector is supported with PostgreSQL
- HTTP requests and Playwright for page retrieval; Firecrawl is optional
- Gemini, Groq, OpenAI, and Anthropic integrations when credentials are configured

Provider credentials and internet access are optional for local tests. An actual research run may require search and model providers. Demo mode is explicit and does not provide live web evidence.

## Local development

Requirements: Python 3.11 or newer, Node.js 22 or newer, and npm.

Create a virtual environment and install development dependencies:

```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS/Linux
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
```

For an offline walkthrough, set `DEMO_MODE=true` before starting the API. Otherwise, configure provider credentials as needed. Do not put keys in frontend environment variables.

Start the API:

```bash
python -m uvicorn app.api:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend in another terminal:

```bash
cd frontend
npm ci
npm run dev
```

The API is at `http://127.0.0.1:8000`; interactive API documentation is at `/docs`. The frontend uses `VITE_API_URL`, which defaults to `http://localhost:8000`.

Run backend tests and build the frontend with:

```bash
python -m pytest -q
npm --prefix frontend ci
npm --prefix frontend run build
```

## Configuration

Variables are read from the process environment and, when present, a root `.env` file. Keep `.env` out of version control.

| Variable | Purpose |
| --- | --- |
| `DEMO_MODE` | Enables deterministic demo behavior; default is live mode. |
| `API_KEY` | Server-side deployment owner key for protected management endpoints. |
| `API_KEY_REQUIRED` | Requires an API key for protected endpoints; defaults to `true`. |
| `PUBLIC_WORKSPACE_MODE` | Allows visitors to use selected research endpoints without a shared visitor key. Enable only for a public research deployment. |
| `DATABASE_URL` | Relational storage URL. Defaults to local SQLite under `data/`. |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Credentials for supported Gemini and Groq models. |
| `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Credentials for supported OpenAI and Anthropic models. |
| `FIRECRAWL_API_KEY` | Optional Firecrawl credential. |
| `CORS_ORIGINS` | Comma-separated browser origins allowed by the API. |
| `VITE_API_URL` | API base URL embedded into the frontend at build time. |
| `DEEP_MAX_PAGES`, `DEEP_MAX_DEPTH`, `DEEP_MAX_PAGES_PER_HOST` | Per-run page, crawl-depth, and per-site limits. |
| `DEEP_CONCURRENCY`, `DEEP_MAX_CONCURRENCY_PER_HOST` | Maximum parallel page fetches per run and per host. Concurrency is capped at eight. |
| `DEEP_PER_HOST_DELAY` | Minimum spacing between requests to the same host. |

The provider chain skips providers without credentials. `/health` reports the selected provider and whether public workspace mode is enabled; it does not verify provider credentials or prove that an external run will succeed.

## API overview

Use `/docs` for the full request and response schema. Main endpoint groups:

- `GET /health`
- `POST /research` and `POST /research/jobs` for company/product comparison
- `POST /research/deep` and `GET /research/deep/runs*` for general research
- `POST /research/chat` and `GET /research/chat/{session_id}` for follow-up chat
- `/offers`, `/evidence`, `/insights/*`, `/metrics`, and `/research/runs` for saved comparison data
- `/reports` for generated reports
- `/schedules` for scheduled work

Protected owner and retrieval routes require the configured owner API key. Public workspace mode opens selected research, job-status, and chat routes; management endpoints remain protected. Watchlists are deployment-wide. There are no individual accounts, organization roles, or multi-tenant data boundaries.

When public workspace mode is enabled, the Competitor monitors page gives visitors a one-off company comparison form instead of an owner-key prompt. Runs use the AI provider credential configured in the backend environment; provider keys are never sent to the browser. Persistent watchlist scheduling and review controls remain owner-only. Public runs are rate-limited and share the deployment's research workspace, so visitors should use public information only.

## Deployment

`render.yaml` describes an API container and static frontend. Review the API URL, CORS origin, owner key, provider credentials, and storage paths for the target deployment. `VITE_API_URL` is compiled into the frontend, so changing it requires a frontend rebuild.

The API Docker image enables `PUBLIC_WORKSPACE_MODE` for the visitor-facing deployment. Public mode limits new research to two requests per minute and twelve per hour per client IP, and chat to twelve per minute and forty per hour. The in-memory limiter is bounded and resets on restart; instances do not share state.

The Render blueprint uses SQLite and local directories unless changed. Those files may be ephemeral on the hosting platform. Configure durable storage for the database, vector index, checkpoints, and reports before relying on data across restarts. The scheduler and active-job coordination are single-process features; run one API instance until they use shared coordination.

For local container development:

```bash
docker compose up --build
```

The compose file uses local development credentials. Do not expose it to an untrusted network or reuse its defaults in a deployment.

## Security and limits

- Public-mode fetches validate destination addresses and re-check redirects to reduce server-side request forgery risk. The public fetch path avoids proxy-based DNS resolution. Network egress controls should remain enabled as a second layer.
- Firecrawl URL fetching is disabled in public mode when it would bypass the local URL safety boundary.
- External pages may change, block crawlers, or return incomplete content. Reports use captured evidence and identify gaps; they do not guarantee completeness.
- Rate limits, scheduled work, and active job coordination are process-local. Multi-instance deployment needs shared state and a queue.
- SQLite and local vector/report files are suitable for one instance, not durable multi-instance storage.
- This is a research aid. Verify consequential findings against cited sources.

## Tests and CI

GitHub Actions installs `requirements-dev.txt`, runs `pytest`, and builds the frontend with `npm ci`. `eval/` contains tooling and templates for a hand-labeled extraction benchmark; there is no completed representative benchmark or accuracy claim.

## License

There is no `LICENSE` file in this repository.
