# Changes and Improvement Roadmap

Last reviewed: 2026-12-03

## Change log

- **2026-12-03** — Added this repository assessment and prioritized improvement roadmap. This commit changes documentation only; no application behavior has changed yet.

## Current baseline

The application already includes topic, URL, and company-comparison research; retained source evidence and citations; research gaps; grounded follow-up chat; review retrieval; PDF reports; scheduled competitor runs; and cross-run signals. See the [README](https://github.com/Atif0110/AI-competitor-research/blob/main/README.md).

The largest opportunity is to turn these capabilities into a **private, continuously refreshed, verifiable intelligence workspace** that helps a team act on findings, not just read a report.

## Proposed improvements

Items below are proposals, not completed code changes. Implement in priority order and update this log as work ships.

### P0 — Private workspaces and production-safe execution

- Add user and organization accounts, workspace membership and roles, and ownership checks on every run, chat, evidence record, schedule, and report. Keep confidential workspaces private by default. Keep any anonymous demo isolated from customer data.
- Replace the single shared API-key boundary with user-scoped authentication and authorization. Add audit history plus workspace export and deletion.
- Move research execution to durable workers with persisted checkpoints, retries, idempotency, and shared scheduler/rate-limit coordination. Move reports and checkpoints to durable object storage.

**Why first:** the app intentionally supports a shared public workspace mode whose banner says runs, reports, evidence, and chat history are visible to all visitors. The README also documents that jobs, scheduling, rate limiting, and generated files need external coordination/storage before horizontal scaling. See [API access controls](https://github.com/Atif0110/AI-competitor-research/blob/main/app/api.py) and [production limitations](https://github.com/Atif0110/AI-competitor-research/blob/main/README.md).

**Done when:** two test organizations cannot discover each other's records or artifacts; a worker restart does not lose or duplicate a run; a completed report is available from any API instance.

### P1 — Make every important claim auditable

- Store each report claim as a claim-to-evidence record with an exact supporting passage, source snapshot/hash, source type, publication date when available, and fetch time.
- Add checks for support strength, independent corroboration, stale evidence, and contradictory sources. Surface weak or conflicting claims clearly instead of hiding uncertainty behind one confidence number.
- Let a reviewer open a claim and inspect the cited passage in context, the original source, and the last-checked time.

The current models already retain fetched pages, facts, quotes, confidence, and citation references. This proposal builds on those primitives with stronger claim-level verification and clearer source quality signals. See [research evidence models](https://github.com/Atif0110/AI-competitor-research/blob/main/app/research/models.py).

**Success measures:** citation support precision, percentage of material claims with direct evidence, stale-source rate, contradiction detection recall, and unsupported-claim rate.

### P1 — Turn the evaluation scaffold into a quality gate

- Expand the existing human-labelled benchmark across topics, regions, page types, and difficult cases such as conflicting prices, missing dates, and unsupported claims.
- Score extraction accuracy, citation support, source coverage/diversity, gap detection, and repeat-run consistency. Track latency and cost per useful answer too.
- Run the benchmark when prompts, models, extraction logic, or providers change; review regressions before release.

The repository already has an evaluation scaffold under [eval/](https://github.com/Atif0110/AI-competitor-research/tree/main/eval). Deep-research benchmarks such as [DRACO](https://r2cdn.perplexity.ai/pplx-draco.pdf) also evaluate accuracy, coverage/depth, presentation, and citation quality.

### P2 — Make competitor monitoring continuous and actionable

- Let users create watchlists of companies, products, and specific pages, with a chosen cadence and research focus.
- Compare page snapshots semantically; group material changes into pricing, product, positioning, hiring, and policy signals. Include before/after evidence, source, detected time, and confidence.
- Deduplicate low-value changes and let users acknowledge, dismiss, assign, or tune alerts. Offer a concise weekly digest alongside immediate high-impact alerts.

The app already has scheduled runs, event alerts, and cross-run changes. The step up is verified page-level change history and controls that keep alerts useful. Build on the durable execution work in P0.

**Success measures:** alert precision, time from source change to notification, percentage of alerts opened or acted on, and missed material changes.

### P2 — Convert research into shared team assets

- Generate editable, versioned competitor profiles, battlecards, comparison matrices, and executive briefs from reviewed evidence.
- Add comments, review/approval, ownership, and change history so teams can maintain a trusted version.
- Deliver updates where people work (start with Slack/Teams and shareable links); add CRM or sales-enablement integrations after workspace permissions are in place. Measure views and feedback.

Competitive-intelligence products emphasize making insights easy to find and use through battlecards, team integrations, collaboration, and impact measurement. See [Crayon’s enablement workflow](https://www.crayon.co/product/enable) and [Klue’s intelligence platform](https://klue.com/competitive-intelligence-software).

### P3 — Broaden high-value source coverage

- Add source adapters for official product/pricing pages, release notes, documentation, public filings, earnings calls, reviews, and trusted news.
- Allow teams to add authorized internal sources later, with per-source permissions and the same citation trail as web evidence.
- Show which source types were searched and where coverage is thin so a report does not imply the whole market was covered.

## Recommended product scorecard

Track these across releases: citation support precision, unsupported-claim rate, source freshness, research coverage, alert precision, time to a useful brief, successful job completion, and weekly active users who view or update team assets.
