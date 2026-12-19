# Folio

[Try Folio](https://ai-competitor-research-web.onrender.com/) · [Trello vs Asana](https://ai-competitor-research-web.onrender.com/#pricing) · [Request a competitor brief](https://ai-competitor-research-web.onrender.com/#services)

[Download the free competitor analysis template](https://ai-competitor-research-web.onrender.com/competitor-analysis-template.html?utm_source=github) for Excel or Google Sheets. Try the five-person Trello vs Asana example and see which free plan fits.

[HubSpot vs Zoho CRM calculator](https://ai-competitor-research-web.onrender.com/hubspot-vs-zoho-free-crm.html) checks how free plan limits apply to your team, contacts and other records.

**Planning a pricing change or a product launch?** [Mohd Atif](https://atif0110.github.io/Portfolio/#contact) offers custom competitor research. Send your site, two competing products and the decision you’re weighing to discuss scope and pricing. Keep project details out of the public workspace.

Folio reads public sources, ranks passages against a question and links findings to the original pages. Research and follow-up chat default to zero model calls, even when model keys exist on the server. Guests share a public history. Use **Sign in → Create workspace** for private briefs and chats. Keep sensitive information out of searches.

| Choose | How it gathers evidence |
| --- | --- |
| Web | Searches DuckDuckGo, prioritizes different hosts and checks Wikipedia for background. If web search returns no links, Folio also checks Crossref for relevant journal abstracts and labels the result partial. |
| Papers | Searches [Crossref](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) journal abstracts and [arXiv](https://info.arxiv.org/help/api/user-manual.html) preprints concurrently. Records without abstracts are skipped. |
| Links | Reads public pages or text PDFs. Additional discovery is off by default. Scans need OCR and long documents are subject to the character budget. |
| Compare | Groups excerpts by named subject. Missing matches appear as gaps. |

Research runs directly on the home page. The example [team size calculator](https://ai-competitor-research-web.onrender.com/#pricing) and [two-study brief](https://ai-competitor-research-web.onrender.com/#example) work even if the API is down. Both examples are editorial. They can prefill a draft, and research starts only when you submit it.

The production build renders the public landing page to HTML. Saved research and user input stay out of this static build. When hosting a fork, update the canonical URL, social metadata, contact links and preview in the frontend.

Open an inline citation to read the original, or use Sources to search passages saved with the brief. History reopens prior work. Copy link points to a saved brief while it remains on the server. To keep a permanent copy use Save .md or Print / PDF. Printed briefs include source addresses.

The separate competitor monitors use structured product extraction. Without a model key that workflow uses demo offers. Choose Research → Compare for live keyless comparisons.

## Costs and limitations

- No token purchase or model download is required for the default path. Keyless endpoints can throttle, block or return no results. Search queries go to the relevant discovery services. Links mode with expansion off avoids sending a search query.
- The API defaults to `use_llm: false` on `/research/tasks`, `/research/deep` and `/research/chat`. When the configured chain only contains Gemini or Groq, Options can request a single report summary from ranked excerpts. The client can retry or switch providers. Free quotas depend on the account. Keep billing disabled and omit all provider keys for zero model usage across the deployment. Set `DEEP_LLM_ENABLED=false` to disable generation for research and chat.
- The optional summary must cite a known passage on each line. Numeric checks reject values missing from the cited evidence. These checks cannot establish whether the interpretation is correct. Failed checks fall back to excerpts.
- The API and frontend deploy separately. Deploy the backend first when possible. Its `/health` response should include `deep_research.search_scopes` with both web and papers before running the new client.

## Workspaces and background research

- Guests can still use public history and existing links. Create a private workspace before submitting research to isolate the new brief, task status and chat. Older public work remains public. The private desk supports Web, Links, Papers and Compare. Separate company monitors, signals, offers and their reports remain deployment-wide.
- Save the generated access key in a password manager. The browser stores it in session storage and the server stores a SHA-256 digest. Sign out clears this tab. Anyone with the key can read that history. There is no email recovery, rotation or remote sign-out. Use HTTPS. This is access control, not end-to-end encryption. The operator controls the database, and discovery services receive search terms.
- The API accepts `POST /accounts` and verifies `Authorization: Bearer <key>` with `POST /accounts/check`. Send that header on all private research, history and chat calls. The browser also sends `X-Folio-Private: 1` to reject missing credentials. The deployment owner key remains separate.
- `POST /research/tasks` returns a job ID. Poll `GET /research/tasks/{id}` for stage, pages and status, then read `GET /research/deep/runs/{id}`. `GET /research/tasks` lists active jobs. History and job links work after a refresh. Concurrent identical requests share a job within the same workspace. Completed results are reusable for five minutes unless `fresh: true` is set.
- Two workers claim jobs from the research database, with a shared limit of 12 running plus queued jobs. The queue lock covers admission and claiming only. Queued work survives a restart on persistent storage. After 15 minutes without progress, an abandoned run is marked interrupted or reconciled with an already saved brief. The server avoids replaying a potentially billed call. Save reports separately if using an ephemeral host. Keep the account and task ownership tables with the research database during backups and restores.

## Evidence checks

Web discovery runs parallel queries for the main question and independent evidence. Compare gives each subject a search within the page budget. One follow-up can use remaining capacity when a subject is missing, coverage is thin or figures conflict. Links with expansion off and Papers skip this follow-up.

BM25-style ranking and the abstract ranker use a small offline synonym dictionary with cosine similarity over concepts. Its vocabulary is limited. Sources displays four provenance checks. A high count cannot guarantee accuracy. The brief flags matching statements with different prices or percentages, keeps the citations for review and withholds optional synthesis when such a discrepancy is detected. Different wording, dates and units may prevent a match.

Run `python -m scripts.benchmark_research` for synthetic retrieval, abstention, citation checks and median/p95 ranking latency. The test suite checks the expected choices. These fixtures exercise specific behaviors and exclude network time. They cannot measure overall web research accuracy.

## Reproducing the paper ranker

We trained a small pairwise logistic model on 1,992 abstracts from [SciTLDR-A](https://github.com/allenai/scitldr/tree/5ccad9c00a60ad75c9e04abf7f27d0f53f983b20/SciTLDR-Data/SciTLDR-A), from [Cachola et al., EMNLP Findings 2020](https://aclanthology.org/2020.findings-emnlp.428/). The model learns which sentence resembles a summary using title overlap, position, length and language cues. Only the learned weights ship with Folio. At query time the system combines that signal with BM25-style lexical relevance, then suppresses near-duplicates and prefers distinct sources.

Run the command below with the original train.jsonl and test.jsonl files in the same directory.

```bash
python -m scripts.train_salience /path/to/SciTLDR-A
```

| Selection rule | Top sentence matched the supplied source label on the held-out test split |
| --- | --- |
| First sentence | 118 / 618 (19.1%) |
| Trained sentence ranker alone | 251 / 618 (40.6%) |

This measures agreement with the dataset's sentence labels on computer science abstracts. It does not measure end-to-end research accuracy, citation entailment or performance against another product.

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

Provider credentials and internet access are optional for local tests. Live research requires network access. The separate structured monitor uses demo data without provider credentials.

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

For local research without model credentials, set `PUBLIC_WORKSPACE_MODE=true` and bind the server to localhost. Use `DEMO_MODE=true` for a simulated competitor walkthrough. Do not put keys in frontend environment variables.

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

After building, run `python -m playwright install chromium` once and `python scripts/check_frontend.py` to check the home page, mode selection, request defaults, saved briefs, source search and responsive layouts against local fixtures. Set `CHROMIUM_PATH` to use an existing Chromium binary.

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
- `POST /research/tasks` for background research, `POST /research/deep` for synchronous guest requests and `GET /research/deep/runs*` for saved briefs
- `POST /research/chat` and `GET /research/chat/{session_id}` for follow-up chat
- `/offers`, `/evidence`, `/insights/*`, `/metrics`, and `/research/runs` for saved comparison data
- `/reports` for generated reports
- `/schedules` for scheduled work

Protected owner and retrieval routes require the configured owner API key. Public workspace mode opens selected research, job-status, and chat routes; management endpoints remain protected. Watchlists are deployment-wide. Workspace keys scope the research desk and chat only. There are no organization roles.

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
- Deep research tasks coordinate through the database. Use shared PostgreSQL for multiple instances. Rate limits, legacy company jobs and scheduled work still need separate coordination across processes.
- SQLite and local vector/report files are suitable for one instance, not durable multi-instance storage.
- This is a research aid. Verify consequential findings against cited sources.

## Tests and CI

GitHub Actions installs `requirements-dev.txt`, runs `pytest`, and builds the frontend with `npm ci`. `eval/` contains tooling and templates for a hand-labeled extraction benchmark; there is no completed representative benchmark or accuracy claim.

## License

There is no `LICENSE` file in this repository.
