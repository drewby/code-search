# Work Routing

How to decide who handles what.

## Routing Table

| Work Type | Route To | Examples |
|-----------|----------|----------|
| Architecture & design decisions | Ripley | System design, ADRs, chunking strategy, database choice, hybrid search architecture |
| Code review | Ripley | Review PRs, check quality, enforce standards |
| Roadmap & priorities | Dallas | Sprint planning, dependency tracking, Azure provisioning coordination |
| Cross-team coordination | Dallas | Pipeline ↔ search alignment, evaluation dataset readiness |
| Search & retrieval | Kane | Query processing, hybrid search, RRF fusion, reranking, search quality metrics |
| Evaluation & ranking | Kane | MRR/NDCG measurement, shadow indexing, A/B comparisons |
| **Experiment research** | Kane | "What should we try next?", experiment candidates, hypothesis ranking. **Skill:** `.squad/skills/experiment-research/` |
| **Experiment execution** | Parker | Config creation, implementation, running pipelines, eval. **Skill:** `.squad/skills/experiment-execution/` |
| **Experiment analysis** | Kane | Interpret metrics, write reports, recommend next steps. **Skill:** `.squad/skills/experiment-execution/` (Phase 4) |
| Ingestion pipeline | Parker | Webhook processing, git-diff detection, tree-sitter chunking, embedding integration |
| Index freshness & cost | Parker | Incremental updates, chunk-hash dedup, batch embedding calls |
| API & backend | Lambert | Auth, tenant isolation, permission filtering, rate limiting, query API |
| Onboarding flow | Lambert | Webhook registration, initial indexing trigger, progress tracking |
| Permission system | Lambert | ACL cache, pre-retrieval filtering, Redis permission sync |
| Infrastructure & Azure | Brett | IaC, Container Apps, Service Bus, AI Search, PostgreSQL, Redis, monitoring |
| GPU & embedding infra | Brett | NC-series VMs, TEI containers, autoscaling, cost optimization |
| UX & design | Ash | Search results layout, relevance feedback, admin dashboard, onboarding UI |
| Session logging | Scribe | Automatic — never needs routing |

## Issue Routing

| Label | Action | Who |
|-------|--------|-----|
| `squad` | Triage: analyze issue, assign `squad:{member}` label | Lead |
| `squad:{name}` | Pick up issue and complete the work | Named member |

### How Issue Assignment Works

1. When a GitHub issue gets the `squad` label, the **Lead** triages it — analyzing content, assigning the right `squad:{member}` label, and commenting with triage notes.
2. When a `squad:{member}` label is applied, that member picks up the issue in their next session.
3. Members can reassign by removing their label and adding another member's label.
4. The `squad` label is the "inbox" — untriaged issues waiting for Lead review.

## Rules

1. **Eager by default** — spawn all agents who could usefully start work, including anticipatory downstream work.
2. **Scribe always runs** after substantial work, always as `mode: "background"`. Never blocks.
3. **Quick facts → coordinator answers directly.** Don't spawn an agent for "what port does the server run on?"
4. **When two agents could handle it**, pick the one whose domain is the primary concern.
5. **"Team, ..." → fan-out.** Spawn all relevant agents in parallel as `mode: "background"`.
6. **Anticipate downstream work.** If a feature is being built, spawn the tester to write test cases from requirements simultaneously.
7. **Issue-labeled work** — when a `squad:{member}` label is applied to an issue, route to that member. The Lead handles all `squad` (base label) triage.
