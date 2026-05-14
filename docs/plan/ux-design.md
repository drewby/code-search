# UX Design — Query Interface, Pipeline Visualization & Admin Dashboard

**Author:** Ash (Designer)
**Date:** 2026-05-12 (Updated 2026-05-13)
**Status:** Draft — pending team review
**PRD Reference:** [docs/prd-code-search-mvp.md](../prd-code-search-mvp.md)
**Architecture Reference:** [docs/plan/architecture.md](architecture.md)
**API Reference:** [docs/plan/api-backend.md](api-backend.md)
**Search/Retrieval Reference:** [docs/plan/search-retrieval.md](search-retrieval.md)

---

## 1. Design Principles

This is an internal experimentation tool. The design follows from that:

1. **Function over polish.** No design system, no animations, no pixel-perfection. Clean layout, readable code, usable controls.
2. **Results are the product.** The search results layout is the most critical surface — it's how the team evaluates retrieval quality. Everything else is plumbing.
3. **Show the machine.** Unlike consumer search, we want to expose internals: scores, retriever sources, latency breakdowns, stage timings. The team needs to see what the system is doing, not just what it found.
4. **Minimize clicks to judgment.** The feedback loop (search → inspect → judge) must be fast. One click for thumbs up/down. No modals, no confirmation dialogs.
5. **Comparison is a first-class workflow.** A/B comparison between pipeline configurations is the core experiment pattern. The UI must support side-by-side viewing natively.

---

## 2. Tech Recommendation

**Recommendation: React SPA with Vite, served by FastAPI.**

The PRD says "simple React app or server-rendered HTML." I'm recommending React for one reason: **syntax highlighting.** Server-rendered HTML can do syntax highlighting (Pygments, etc.), but client-side highlighting with a library like Prism.js or Shiki gives us better language coverage, theme control, and line-number rendering without baking language grammars into the backend.

The rest of the rationale:

| Option | Pros | Cons | Verdict |
|--------|------|------|---------|
| Server-rendered HTML (Jinja2) | Zero JS build step, fastest to start | Syntax highlighting is painful server-side, interactive features (expand-in-context, side-by-side) require JS anyway | Viable but we'd end up adding JS regardless |
| React SPA (Vite) | Syntax highlighting libraries, component reuse for result cards, side-by-side layout trivial | Build step, slightly more setup | **Pick this** |
| Full Next.js / Remix | SSR, routing, data loading built in | Massive overkill for an internal tool with 5 pages | No |

**Stack:**
- **Vite** — fast dev server, simple build
- **React 18** — no framework beyond this (no Redux, no React Router for MVP — we have ~3 views)
- **Shiki** — syntax highlighting (same engine as VS Code, best language coverage)
- **Tailwind CSS** — utility classes, no custom CSS files, fast to prototype
- **fetch()** — plain browser fetch for API calls, no axios/react-query for MVP

**Build/deploy:** Vite builds to static files. FastAPI serves them from a `/static` mount. One `codesearch serve` command starts everything. No separate frontend server.

**Total frontend dependencies:** React, ReactDOM, Vite, Shiki, Tailwind. That's it. No state management library, no routing library, no form library. This is 5 views and a fetch call.

---

## 3. Query Interface Design

### 3.1 Search Input Layout

The search page has a single-column layout with the query bar at the top, controls below it, and results filling the rest of the viewport.

```
┌─────────────────────────────────────────────────────────────────────┐
│  CODE SEARCH                                            [History]  │
│  Search │ Pipeline │ Experiments │ Admin    [● Azure AI Search ▾]   │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────────────────────────────────────────── [Search] ──┐  │
│  │  Search code...                                               │  │
│  └───────────────────────────────────────────────────────────────┘  │
│                                                                     │
│  Filters:  [Repo ▾]  [Language ▾]  [Path prefix: ___________]      │
│                                                                     │
│  Strategy: [Retriever: hybrid_rrf ▾]  [Ranker: cross_encoder ▾]    │
│            [Top K: 10 ▾]                                            │
│  Backend:  [● Azure AI Search]  (read from mode switcher)           │
│                                                                     │
│  [Compare mode ☐]                                                   │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  Results (10)                    Total: 350ms │ Embed: 45ms │       │
│                                  Retrieve: 120ms │ Rerank: 180ms   │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  [Result cards here — see Section 4]                                │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

**Controls detail:**

- **Query text field:** Full-width text input, auto-focus on page load. Enter to search. Large enough to fit ~100 characters visible. No type-ahead for MVP — this is an internal tool, queries are deliberate.
- **Repo filter:** Dropdown populated from `GET /api/stats` → repos list. Allows "All repos" (default) or single repo selection.
- **Language filter:** Dropdown populated from index stats (languages object). "All languages" default.
- **Path prefix:** Free text input. Filters results to file paths starting with this prefix (e.g., `src/utils/`).
- **Retriever strategy dropdown:** Populated from a hardcoded list matching the PRD strategies: `bm25_only`, `vector_only`, `vector_summary`, `hybrid_rrf`, `hybrid_rrf_summary`, `multi_vector_rrf`.
- **Ranker strategy dropdown:** `passthrough`, `cross_encoder`, `llm_rerank`, `azure_semantic`.
- **Top K:** Dropdown or small number input: 5, 10, 25, 50, 100.
- **Compare mode toggle:** Checkbox. When checked, reveals a second strategy selector row (see Section 6).

### 3.2 Latency Display

Below the controls row, above the results, show the timing breakdown as inline text:

```
Results (10)   Total: 350ms │ Embed: 45ms │ Retrieve: 120ms │ Rerank: 180ms
```

This comes directly from `metadata.latency` in the query response. No charts — just numbers. Color-code if any stage exceeds a threshold (e.g., >500ms = orange, >1000ms = red). These thresholds are cosmetic only, not configurable.

### 3.3 Query History Panel

A slide-out panel (or a `/history` view — keeping it simple) showing recent queries:

```
┌──────────────────────────────────────┐
│  Query History                       │
├──────────────────────────────────────┤
│  "validate email"                    │
│  hybrid_rrf + cross_encoder │ 350ms  │
│  10 results │ 2 min ago             │
│  [Re-run]                            │
├──────────────────────────────────────┤
│  "database connection pool"          │
│  vector_only + passthrough │ 210ms   │
│  10 results │ 15 min ago            │
│  [Re-run]                            │
├──────────────────────────────────────┤
│  ...                                 │
└──────────────────────────────────────┘
```

Each entry shows: query text, strategy used, total latency, result count, relative time. "Re-run" re-populates the search bar with the same query and settings.

Data source: `GET /api/query-history` (Lambert's endpoint).

---

## 4. Result Card Design

Each search result is a card. This is the most important UI component — it's how the team reads and judges retrieval quality.

### 4.1 Card Layout

```
┌─────────────────────────────────────────────────────────────────────┐
│  flask / src/utils/validation.py                      Python  #1   │
│  Lines 42–58 │ function_definition                                  │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  42 │ def validate_email(email: str) -> bool:                       │
│  43 │     """Validate an email address using regex."""               │
│  44 │     pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\..+'       │
│  45 │     return bool(re.match(pattern, email))                     │
│     │ ...                                                           │
│  58 │                                                               │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  Score: 0.91 (rerank) │ Source: bm25+vector │ Retrieval: 0.82       │
├─────────────────────────────────────────────────────────────────────┤
│  [👍]  [👎]  [⭐ Highly Relevant]          [▼ Expand Context]       │
└─────────────────────────────────────────────────────────────────────┘
```

### 4.2 Card Elements

**Header row:**
- **File path with repo prefix:** `flask / src/utils/validation.py` — repo name in muted color, file path in regular weight. This disambiguates when multiple repos are indexed.
- **Language badge:** Small colored pill/tag showing the language (`Python`, `TypeScript`, `Rust`). Right-aligned. Use a simple color mapping — no need for per-language brand colors, just enough to distinguish.
- **Rank number:** `#1`, `#2`, etc. Small, muted, right-aligned next to the language badge.

**Subheader:**
- **Line range:** `Lines 42–58` — clickable in the future (link to GitHub), plain text for MVP.
- **Node type:** `function_definition`, `class_declaration`, etc. from chunk metadata. Muted text. Helps the team understand what the chunker produced.

**Code block:**
- **Syntax-highlighted code** with line numbers in a gutter.
- **Shiki** for highlighting, using a dark theme (VS Code Dark+ or similar — the team stares at code all day, dark theme is correct).
- **Monospace font:** System monospace stack (`'Cascadia Code', 'Fira Code', 'JetBrains Mono', 'Consolas', monospace`).
- **Max visible lines:** Show up to 15 lines initially. If the chunk is longer, truncate with `...` and let "Expand Context" show the rest.
- **No horizontal scroll for short lines.** Allow horizontal scroll for long lines (common in code). The card should be full-width.

**Scores row:**
- **Final score:** The rerank score (or retrieval score if no reranker). Labeled clearly: `Score: 0.91 (rerank)`.
- **Retrieval source:** Which retriever(s) contributed this result: `bm25`, `vector`, `bm25+vector`. Comes from `retrieval_source` in the API response.
- **Retrieval score:** The raw retrieval score before reranking. Helps the team see reranker impact.

**Action row:**
- **Thumbs up (👍):** One click. Sends `POST /api/feedback` with `relevance_score: 2` (relevant).
- **Thumbs down (👎):** One click. Sends `relevance_score: 0` (irrelevant).
- **Highly Relevant (⭐):** Toggle button. Sends `relevance_score: 3`. This feeds directly into the evaluation dataset as a strong positive signal.
- **Expand Context (▼):** Shows surrounding lines from the original file. See Section 4.3.

**Visual states for feedback buttons:** After clicking, the button gets a filled/active state (e.g., filled thumb, highlighted star). Clicking again un-sets it. Only one of thumbs-up/thumbs-down can be active at a time. "Highly Relevant" can coexist with thumbs-up (it's a stronger signal).

### 4.3 Expand-in-Context

When the user clicks "Expand Context," the card extends to show surrounding lines from the original file. This helps the team judge whether the chunk boundary is right and whether the surrounding code affects relevance.

**Behavior:**
- Show N lines before and N lines after the chunk (default: 10 lines each direction).
- The original chunk lines are highlighted with a subtle background color.
- Surrounding context lines are displayed in a dimmer style.
- Line numbers are continuous with the file.

**Data source:** This requires an API endpoint to fetch surrounding context. Lambert's API needs a `GET /api/chunk/{chunk_id}/context?lines_before=10&lines_after=10` endpoint, or we bundle context in the original response. I recommend a lazy-load endpoint to keep initial response size small.

```
┌─────────────────────────────────────────────────────────────────────┐
│  32 │ import re                                          (context)  │
│  33 │                                                    (context)  │
│  ...                                                                │
│  41 │                                                    (context)  │
│ ┌───────────────────────────────────────────────────────────────┐   │
│ │ 42 │ def validate_email(email: str) -> bool:            chunk │   │
│ │ 43 │     """Validate an email address using regex."""          │   │
│ │ ...                                                           │   │
│ │ 58 │                                                          │   │
│ └───────────────────────────────────────────────────────────────┘   │
│  59 │                                                    (context)  │
│  60 │ def validate_url(url: str) -> bool:                (context)  │
│  ...                                                                │
│  68 │                                                    (context)  │
│                                                [▲ Collapse Context] │
└─────────────────────────────────────────────────────────────────────┘
```

### 4.4 Summary Display (Optional)

If the chunk has a summary (from the summarizer stage), show it as a single line of muted text below the subheader:

```
│  Summary: Validates an email address using regex pattern matching.  │
```

This is useful for understanding what the summarizer produced, which helps evaluate summarization quality. Show it only when summary is non-null.

---

## 5. Relevance Feedback Design

Feedback is the bridge between the query UI and the evaluation dataset. It must be frictionless.

### 5.1 Feedback Flow

1. User searches, results appear.
2. User clicks 👍, 👎, or ⭐ on any result.
3. Frontend immediately sends `POST /api/feedback`:
   ```json
   {
     "query_id": "q_abc123",
     "chunk_id": "a1b2c3",
     "query_text": "validate email",
     "relevance_score": 2,
     "judged_by": "ash"
   }
   ```
4. Button shows active state. No toast, no confirmation.
5. User continues judging other results or runs a new query.

### 5.2 Relevance Scores

| UI Control | Score | Label in Eval Dataset |
|------------|-------|-----------------------|
| 👎 Thumbs down | 0 | irrelevant |
| (no click) | — | unjudged (not stored) |
| 👍 Thumbs up | 2 | relevant |
| ⭐ Highly Relevant | 3 | highly relevant |

Note: Score 1 (marginal) is not exposed in the UI. The eval dataset schema supports it, but for quick judgments from the UI, a 3-level scale (irrelevant / relevant / highly relevant) is enough. If the team wants finer granularity, we add a "marginal" button later.

### 5.3 Judged-By

For MVP, `judged_by` is a simple text field stored in the browser's localStorage. First time the user opens the app, prompt them to enter their name. No login flow — just a name for attribution in the eval dataset. A small name indicator in the header: `Judging as: Ash [change]`.

---

## 6. Side-by-Side Comparison View

This is the experiment workflow: run the same query with two different configurations and compare results.

### 6.1 Activation

Toggle "Compare mode" checkbox on the search page. This reveals a second row of strategy selectors:

```
  Strategy A: [Retriever: hybrid_rrf ▾]  [Ranker: cross_encoder ▾]
  Strategy B: [Retriever: vector_only ▾]  [Ranker: passthrough ▾]
```

### 6.2 Layout

When in compare mode, results display in two columns:

```
┌───────────────────────────────┬───────────────────────────────┐
│  Config A: hybrid_rrf +       │  Config B: vector_only +      │
│  cross_encoder                │  passthrough                  │
│  Total: 350ms                 │  Total: 210ms                 │
├───────────────────────────────┼───────────────────────────────┤
│                               │                               │
│  #1 flask/validation.py       │  #1 flask/validation.py       │
│  Score: 0.91                  │  Score: 0.78                  │
│  [compact result card]        │  [compact result card]        │
│                               │                               │
│  #2 django/validators.py      │  #2 express/middleware.js     │
│  Score: 0.85                  │  Score: 0.71                  │
│  [compact result card]        │  [compact result card]        │
│                               │                               │
│  ...                          │  ...                          │
│                               │                               │
└───────────────────────────────┴───────────────────────────────┘
```

### 6.3 Compact Result Cards

In comparison mode, result cards are compressed:
- Show file path, language badge, rank, and first 5 lines of code.
- Show final score and retrieval source.
- Feedback buttons (👍 👎 ⭐) still present on each card.
- "Expand" opens the full card in a modal or inline expansion.

### 6.4 Highlighting Differences

- If the same chunk appears in both columns, highlight it with a subtle connecting indicator (e.g., matching background tint).
- If a chunk appears in one column but not the other, mark it with a "unique" badge.
- Show rank delta: if chunk X is #2 in Config A and #5 in Config B, show `(+3)` or `(-3)` next to the rank.

### 6.5 Implementation

Two parallel `POST /api/query` calls with different strategy overrides. The frontend fires both, shows results as they arrive. No backend-side comparison logic needed — this is purely a UI concern.

---

## 7. Admin Dashboard (MVP)

The admin dashboard is a secondary view. For MVP, it's a single page showing system health. Not a priority for Phase 1–2 — becomes relevant in Phase 3.

### 7.1 Layout

```
┌─────────────────────────────────────────────────────────────────────┐
│  ADMIN DASHBOARD                                                    │
├──────────────────────────┬──────────────────────────────────────────┤
│  Repos Indexed            │  Index Stats                            │
│                           │                                          │
│  flask      ✅ indexed    │  Total chunks:   15,230                  │
│    sha: abc123            │  Total files:    842                     │
│    last: 2h ago           │  Embedding model: voyage_3_5             │
│                           │  Cache hit rate:  84.4%                  │
│  vscode     ✅ indexed    │                                          │
│    sha: def456            │  Languages:                              │
│    last: 4h ago           │    Python:       12,000                  │
│                           │    JavaScript:   3,230                   │
│  ripgrep    ⏳ pending    │                                          │
│                           │                                          │
├──────────────────────────┼──────────────────────────────────────────┤
│  Eval Stats               │  Recent Indexing Runs                   │
│                           │                                          │
│  Total eval runs: 5       │  Run 12 │ flask │ 2h ago │ 3,200 chunks │
│  Last MRR: 0.72           │    embed: 1,200 new / 2,000 cached      │
│  Last NDCG@10: 0.68       │    time: 4m 32s │ cost: $0.42           │
│  Eval queries: 112        │                                          │
│  Judgments: 340            │  Run 11 │ vscode │ 4h ago │ 12k chunks  │
│                           │    embed: 8,000 new / 4,000 cached      │
│                           │    time: 22m 15s │ cost: $3.80          │
│                           │                                          │
└──────────────────────────┴──────────────────────────────────────────┘
```

### 7.2 Data Source

Everything comes from Lambert's `GET /api/stats` endpoint. No additional API endpoints needed for the MVP admin view.

### 7.3 What's NOT in MVP Admin

- Repo onboarding flow (CLI-driven for MVP)
- Eval dataset management UI (JSON file for MVP)
- ~~Pipeline configuration editor (YAML file for MVP)~~ **(Moved to Pipeline view — Added 2026-05-13)**
- ~~Real-time indexing progress (CLI output for MVP)~~ **(Moved to Pipeline view — Added 2026-05-13)**

These are post-MVP unless noted. The admin page is read-only: it shows status, it doesn't control anything. Pipeline control now lives in the dedicated Pipeline view (Section 14–16).

---

## 8. Wireframe Descriptions

### 8.1 Main Search Page (Default View)

**URL:** `/` (root)

**Layout:** Single column, max-width 1200px, centered.

**Top section:**
- App title "CODE SEARCH" top-left, plain text, no logo.
- **Unified navigation bar (Added 2026-05-13):** `Search` | `Pipeline` | `Experiments` | `Admin` — horizontal tabs below the title. Active tab is underlined/highlighted.
- **Mode indicator (Added 2026-05-13):** Right side of header shows `[Local (SQLite)]` or `[Azure AI Search]` badge with connection status dot (green = connected, gray = disconnected). Clickable to open mode switcher (see Section 13).
- "History" button top-right, opens query history panel.
- Judged-by indicator: "Judging as: Ash [change]" — small, top-right corner.

**Search section:**
- Full-width text input with placeholder "Search code..." and a "Search" button. Height ~48px. Monospace font for the input (users type code identifiers).
- Below the input: filter dropdowns (Repo, Language) and path prefix text field, all in a single row.
- Below filters: strategy selector row (Retriever dropdown, Ranker dropdown, Top K).
- Below strategy: Compare mode checkbox.

**Results section (empty state):**
- Light gray text: "Enter a query to search across indexed repositories."
- Below: brief stats line: "5 repos indexed │ 15,230 chunks │ hybrid_rrf + cross_encoder"

### 8.2 Results View (After Search)

**URL:** Still `/` — results appear inline below the search controls.

**Latency bar:** Horizontal bar between controls and results showing timing: `Results (10) — Total: 350ms │ Embed: 45ms │ Retrieve: 120ms │ Rerank: 180ms`. Light background, small text.

**Results list:** Vertically stacked result cards (see Section 4). Each card has ~2px border, subtle shadow, 16px gap between cards. Full width of the content column.

**Scroll behavior:** Native browser scroll. No virtual scrolling for MVP (max 100 results — the browser can handle it).

### 8.3 Side-by-Side Comparison View

**URL:** Still `/` — activates when Compare mode is checked.

**Layout change:** Results section switches from single-column to two-column grid (50/50 split). Each column has its own header showing config name and total latency.

**Responsive concern:** Below ~1000px viewport width, stack columns vertically with clear "Config A" / "Config B" headers. This is an internal tool used on developer monitors (likely 1440px+), so responsive isn't critical.

**Result cards:** Use compact variant (5 lines of code, condensed scores). "Expand" opens full card inline.

### 8.4 Admin Dashboard

**URL:** `/admin`

**Layout:** 2x2 grid of panels on a single page. Each panel has a header and content area.

- **Top-left:** Repos Indexed — list of repos with status icon, SHA, last indexed time.
- **Top-right:** Index Stats — chunk count, file count, language breakdown, model info, cache hit rate.
- **Bottom-left:** Eval Stats — run count, latest metrics (MRR, NDCG), query/judgment counts.
- **Bottom-right:** Recent Indexing Runs — list of recent runs with repo, time, chunk count, cost.

**Refresh:** Manual refresh button. No auto-refresh for MVP.

---

## 9. Interaction Patterns

### 9.1 Search Flow

1. User types query → presses Enter or clicks Search.
2. Loading state: search button shows spinner, results area shows skeleton cards (3 gray placeholder cards).
3. API response arrives → render result cards, show latency bar.
4. If error: show error message inline (red banner above results). No toast.

### 9.2 Feedback Flow

1. User clicks 👍 → button fills, `POST /api/feedback` fires in background.
2. If the API call fails: button shows a brief red flash, then reverts to unfilled. The user can retry.
3. No optimistic UI beyond the button state — the feedback payload is small and fast.

### 9.3 Expand Context Flow

1. User clicks "▼ Expand Context" → fetch context from API.
2. Show loading spinner in the expand area.
3. Context loads → card expands smoothly, surrounding lines appear with the chunk highlighted.
4. Click "▲ Collapse Context" to return to compact view.

### 9.4 Compare Flow

1. User checks "Compare mode" → second strategy row appears.
2. User configures both strategies, runs query.
3. Two API calls fire in parallel.
4. Results appear in two columns as each response arrives (no waiting for both).
5. After both load: difference highlighting appears (matching chunks linked, rank deltas shown).

---

## 10. Dependencies

### 10.1 From Lambert (API Backend)

I need the following endpoints available by Phase 3 (Week 6):

| Endpoint | What I Need | Notes |
|----------|-------------|-------|
| `POST /api/query` | Search execution with strategy overrides | Already designed in Lambert's API doc |
| `GET /api/stats` | Repo list, index stats, eval stats | Already designed |
| `POST /api/feedback` | Relevance judgment submission | Already designed |
| `GET /api/query-history` | Recent queries with configs | Already designed |
| **`GET /api/chunk/{chunk_id}/context`** | Surrounding file lines for expand-in-context | **NEW — not in Lambert's current API doc** |
| **`POST /api/pipeline/run`** | Start a pipeline run with given config | **(Added 2026-05-13) NEW — needed for Pipeline view** |
| **`GET /api/pipeline/status`** | Current run status, per-stage metrics, progress | **(Added 2026-05-13) NEW — needed for Pipeline progress** |
| **`GET /api/pipeline/logs`** | Log lines from the running pipeline (polled) | **(Added 2026-05-13) NEW — needed for Pipeline log panel** |
| **`POST /api/pipeline/cancel`** | Cancel a running pipeline | **(Added 2026-05-13) NEW — needed for Pipeline cancel button** |
| **`GET /api/pipeline/strategies`** | Available strategies per stage with config schemas | **(Added 2026-05-13) NEW — populates config dropdowns** |

The context endpoint is the only new dependency. It should return:

```json
{
  "chunk_id": "a1b2c3",
  "file_path": "src/utils/validation.py",
  "repo_id": "flask",
  "context_before": "import re\n\n...",
  "context_after": "def validate_url(url: str)...",
  "chunk_start_line": 42,
  "chunk_end_line": 58,
  "context_start_line": 32,
  "context_end_line": 68
}
```

### 10.2 From Kane (Search/Retrieval)

I need the following data in the query response (already in Lambert's response schema, which wraps Kane's retrieval output):

| Field | Why I Need It |
|-------|---------------|
| `content` | Display syntax-highlighted code in result cards |
| `file_path` | Show in result card header |
| `language` | Syntax highlighting language + language badge |
| `start_line`, `end_line` | Line number gutter |
| `parent_scope` | Display in card subheader |
| `node_type` | Display in card subheader |
| `summary` | Optional display below subheader |
| `scores.retrieval_score` | Show raw retrieval score |
| `scores.rerank_score` | Show reranked score |
| `retrieval_source` | Show which retriever(s) contributed |
| `metadata.latency` | Per-stage timing breakdown |

All of this is already in Lambert's `QueryResponse` schema — no changes needed from Kane.

### 10.3 From Brett (Infrastructure)

- FastAPI serving static files from Vite build output. Brett's deploy should handle `codesearch serve` starting both the API and serving the built frontend.

---

## 11. Phasing

| Phase | UX Deliverable | Depends On |
|-------|---------------|------------|
| Phase 1 (Weeks 1–2) | No UI work. Design only (this doc). | — |
| Phase 2 (Weeks 3–5) | Basic search page: query input, results list with syntax highlighting, no feedback. Unified nav shell with Search active, other tabs placeholder. | Lambert: `POST /api/query` |
| Phase 3 (Weeks 6–8) | Full search page: feedback buttons, compare mode, query history, expand-in-context. Admin dashboard. Mode switcher (Local/Azure). | Lambert: all endpoints, including context endpoint |
| Phase 3.5 (Weeks 7–9) | **(Added 2026-05-13)** Pipeline visualization: config panel, strategy dropdowns, run pipeline trigger. Pipeline progress view with real-time metrics and logs. | Lambert: `POST /api/pipeline/run`, `GET /api/pipeline/status`, `GET /api/pipeline/logs` |
| Phase 4 (Weeks 9–10) | Polish: fix usability issues found during experiments, improve compare view UX. Experiments view for run history and metric comparison. | Team usage and feedback |

---

## 12. Unified Navigation (Added 2026-05-13)

The app header gains a persistent navigation bar with four top-level views. This replaces the previous ad-hoc "Admin" link and integrates the new pipeline views.

### 12.1 Navigation Structure

```
┌─────────────────────────────────────────────────────────────────────┐
│  CODE SEARCH                                                        │
│  ┌────────┐ ┌──────────┐ ┌─────────────┐ ┌───────┐                │
│  │ Search │ │ Pipeline │ │ Experiments │ │ Admin │  [● Azure ▾]   │
│  └────────┘ └──────────┘ └─────────────┘ └───────┘  Ash [change]  │
└─────────────────────────────────────────────────────────────────────┘
```

| Tab | Route | Description |
|-----|-------|-------------|
| **Search** | `/` | Existing query interface with results, feedback, compare mode. Now shows active backend (SQLite or Azure) below strategy selectors. |
| **Pipeline** | `/pipeline` | New. Pipeline visualization, configuration, and run progress. See Sections 14–16. |
| **Experiments** | `/experiments` | Eval runs list, comparison of metrics across runs. Wraps the existing eval data from `GET /api/stats` into a dedicated view. |
| **Admin** | `/admin` | Existing admin dashboard (repos, index stats, eval stats, recent runs). |

**Active tab styling:** Underline + bold text. Inactive tabs are regular weight, muted color.

**Right side of header:** Mode indicator badge + judged-by name. Both persistent across all views.

---

## 13. Local/Azure Mode Switcher (Added 2026-05-13)

The system supports two index backends: local SQLite (for offline/dev work) and Azure AI Search (for full hybrid retrieval). The user needs to know which backend is active and be able to switch.

### 13.1 Mode Indicator

Always visible in the top-right of the app header. Shows current mode as a pill/badge:

```
  ┌─────────────────────┐        ┌──────────────────────────────┐
  │ ● Local (SQLite)    │   or   │ ● Azure AI Search  Connected │
  └─────────────────────┘        └──────────────────────────────┘
```

- **Green dot:** Connected / ready.
- **Yellow dot:** Connecting or degraded.
- **Red dot:** Connection failed (Azure mode only — local is always available).
- **Gray dot:** Not configured.

### 13.2 Mode Switcher Dropdown

Clicking the mode indicator opens a dropdown:

```
┌──────────────────────────────────────────┐
│  Index Target                            │
├──────────────────────────────────────────┤
│  ○ Local (SQLite)                        │
│    No Azure connection required.         │
│    BM25 search only, no vector search.   │
│    Data stored in local .db file.        │
│                                          │
│  ● Azure AI Search                       │
│    Status: Connected ✓                   │
│    Service: codesearch-dev               │
│    Index: code-chunks-v1                 │
│    Hybrid search (BM25 + vector + RRF)   │
│                                          │
├──────────────────────────────────────────┤
│  [Apply]                                 │
└──────────────────────────────────────────┘
```

### 13.3 Behavior

- Switching modes updates the search interface immediately. In local mode, vector-only retrieval strategies are disabled (grayed out with tooltip: "Requires Azure AI Search").
- The Pipeline configuration panel (Section 15) also reflects the active mode: the Index Writer stage shows "SQLite" or "Azure AI Search" as the target.
- Mode selection is stored in `localStorage` and persists across sessions.
- On first load, if no Azure connection is configured, default to Local mode with a banner: "Running in local mode. Configure Azure AI Search in settings for hybrid search."

### 13.4 Impact on Search Interface

| Feature | Local (SQLite) | Azure AI Search |
|---------|---------------|-----------------|
| BM25 text search | ✅ | ✅ |
| Vector search | ❌ (grayed out) | ✅ |
| Hybrid RRF | ❌ (grayed out) | ✅ |
| Summary vector search | ❌ (grayed out) | ✅ |
| Semantic ranker | ❌ | ✅ |
| Cross-encoder rerank | ✅ (local model) | ✅ |
| Filtering (repo, language) | ✅ | ✅ |

---

## 14. Pipeline Visualization View (Added 2026-05-13)

A new top-level view (`/pipeline`) that makes the ingestion pipeline visible and interactive. This replaces the previous "CLI-only" pipeline interaction with a visual interface.

### 14.1 Pipeline Flow Diagram

The top of the Pipeline view shows the five pipeline stages as a horizontal flow:

```
┌─────────────────────────────────────────────────────────────────────┐
│  PIPELINE                                                           │
│  Search │ [Pipeline] │ Experiments │ Admin          [● Azure ▾]    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌───────────┐    ┌───────────┐    ┌────────────┐    ┌──────────┐  │
│  │ Repo Sync │───▶│  Chunker  │───▶│ Summarizer │───▶│ Embedder │  │
│  │           │    │           │    │            │    │          │  │
│  │  github   │    │tree_sitter│    │llm_summary │    │voyage_3_5│  │
│  │           │    │_function  │    │            │    │          │  │
│  └───────────┘    └───────────┘    └────────────┘    └──────────┘  │
│       │                                                    │        │
│       │                                                    ▼        │
│       │                                            ┌─────────────┐ │
│       │                                            │Index Writer │ │
│       │                                            │             │ │
│       └───────────────────────────────────────────▶│ Azure AI    │ │
│                                                    │ Search      │ │
│                                                    └─────────────┘ │
│                                                                     │
│  ─── Pipeline Configuration ─────────────────────────────────────  │
│  [Stage cards below — see Section 15]                               │
│                                                                     │
│  [▶ Run Pipeline]                               [Index: Azure ▾]  │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

**Visual design:**
- Each stage is a rounded rectangle (card) with the stage name and current strategy displayed inside.
- Arrows (→) connect stages left-to-right, with a bend down to Index Writer.
- The active/selected stage gets a highlighted border (blue or accent color).
- Clicking a stage card scrolls to its configuration section below.

### 14.2 Stage Detail

Each stage in the flow diagram shows:
- **Stage name** (bold): Repo Sync, Chunker, Summarizer, Embedder, Index Writer
- **Current strategy** (muted text below name): e.g., `tree_sitter_function`, `llm_summary`, `voyage_3_5`
- **Status icon** when pipeline is running: ⏳ pending, ▶ running, ✅ complete, ❌ error

---

## 15. Pipeline Configuration Panel (Added 2026-05-13)

Below the pipeline flow diagram, each stage is rendered as an expandable configuration card. The user configures the pipeline here before running it.

### 15.1 Configuration Card Layout

Each stage is a card/section:

```
┌─────────────────────────────────────────────────────────────────────┐
│  ▼ CHUNKER                                            [docs ↗]     │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Strategy:  [tree_sitter_function ▾]                                │
│             Options: fixed_size │ tree_sitter_function │            │
│             tree_sitter_class │ file_level │ hybrid                 │
│                                                                     │
│  ── Strategy-Specific Configuration ──                              │
│                                                                     │
│  Min chunk tokens:     [50      ]                                   │
│  Max chunk tokens:     [1000    ]                                   │
│  Overlap tokens:       [0       ]                                   │
│  Tree-sitter grammars: [/path/to/grammars      ]                    │
│                                                                     │
│  ── Preview ──                                                      │
│  Last run: tree_sitter_function produced 15,230 chunks from 842     │
│  files (avg 18 chunks/file, avg 312 tokens/chunk)                   │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### 15.2 All Stage Cards

**Repo Sync:**
- Repos list (read from config, displayed as tags/chips)
- Sync mode: `full` | `incremental`
- Max file size (bytes)
- Exclude patterns (comma-separated globs)

**Chunker:**
- Strategy dropdown: `fixed_size`, `tree_sitter_function`, `tree_sitter_class`, `file_level`, `hybrid`
- Per-strategy fields: min/max chunk tokens, overlap, grammars path

**Summarizer:**
- Strategy dropdown: `none`, `llm_summary`, `llm_summary_with_context`, `docstring_extract`
- Per-strategy fields: LLM model, prompt template (textarea), max summary tokens, batch size, cache toggle

**Embedder:**
- Strategy dropdown: `openai_v3_large`, `openai_v3_small`, `voyage_3_5`, `voyage_code_3`, `jina_code`, `bge_m3`, `custom`
- Per-strategy fields: API endpoint, dimensions, batch size, rate limit, embed target (`code_only` / `summary_only` / `both`)

**Index Writer:**
- Target dropdown: `Local (SQLite)` | `Azure AI Search` — reflects the mode switcher selection
- For Azure: service name, index name (read-only, from config)
- For SQLite: database file path
- HNSW parameters: m, efConstruction, efSearch (Azure mode only)

### 15.3 Strategy Dropdown Behavior

- Selecting a new strategy replaces the configuration fields below with that strategy's options.
- Previous field values are preserved in memory (switching from `tree_sitter_function` to `fixed_size` and back should restore the tree-sitter config).
- Each strategy shows a one-line description tooltip on hover: e.g., "`tree_sitter_function` — Parse with tree-sitter, emit one chunk per function/method."

### 15.4 Run Pipeline Button

At the bottom of the configuration panel:

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                     │
│  Index target: [Azure AI Search ▾]                                  │
│                                                                     │
│  [▶ Run Pipeline]    [Save Config]    [Load Config ▾]              │
│                                                                     │
│  Note: This will process all repos. Incremental mode will skip     │
│  unchanged files. Estimated cost: ~$2.40 (based on last run).      │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

- **Run Pipeline:** Starts the pipeline with the current configuration. Transitions to the Progress View (Section 16).
- **Save Config:** Exports current configuration to a YAML file (download).
- **Load Config:** Upload a YAML file or select from recent configs.
- **Index target:** Mirrors the mode switcher — changing it here updates the global mode.
- **Cost estimate:** Based on the last run's stats (chunks × embedding cost). Displayed only if a previous run exists.

---

## 16. Pipeline Run Progress View (Added 2026-05-13)

When a pipeline run is active, the Pipeline view transitions to show real-time progress.

### 16.1 Progress Layout

```
┌─────────────────────────────────────────────────────────────────────┐
│  PIPELINE — Run #13 in progress                    [Cancel Run]    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌───────────┐    ┌───────────┐    ┌────────────┐    ┌──────────┐  │
│  │ Repo Sync │───▶│  Chunker  │───▶│ Summarizer │───▶│ Embedder │  │
│  │  ✅ done  │    │  ▶ active │    │  ⏳ pending │    │ ⏳ pending│  │
│  │  842 files│    │ 12,100/   │    │            │    │          │  │
│  │           │    │  15,230   │    │            │    │          │  │
│  └───────────┘    └───────────┘    └────────────┘    └──────────┘  │
│       │                                                    │        │
│       │                                            ┌─────────────┐ │
│       └───────────────────────────────────────────▶│Index Writer │ │
│                                                    │  ⏳ pending  │ │
│                                                    └─────────────┘ │
│                                                                     │
├─────────────────────────────────────────────────────────────────────┤
│  STAGE METRICS                                                      │
├──────────────┬──────────────┬──────────────┬───────────────────────┤
│  Repo Sync   │  Chunker     │  Summarizer  │  Embedder             │
│  ✅ Complete  │  ▶ Running   │  ⏳ Pending   │  ⏳ Pending           │
│              │              │              │                       │
│  Files: 842  │  Files:      │  Chunks: —   │  Embeddings: —        │
│  Repos: 5    │   620 / 842  │  Summaries:  │  Cached: —            │
│  Time: 1m12s │  Chunks:     │   — / —      │  API calls: —         │
│              │   12,100     │              │  Cost: —               │
│              │  Avg tokens:  │              │                       │
│              │   312        │              │                       │
│              │  Time: 2m30s │              │                       │
├──────────────┴──────────────┴──────────────┴───────────────────────┤
│  Progress: ████████████░░░░░░░░░░░░░░░░░░░░  38%                  │
│  Elapsed: 3m42s    Estimated remaining: ~6m                        │
├─────────────────────────────────────────────────────────────────────┤
│  LOGS                                               [Auto-scroll] │
│ ┌─────────────────────────────────────────────────────────────────┐ │
│ │ 10:32:01 [sync]    Cloning flask (branch: main)...             │ │
│ │ 10:32:15 [sync]    flask: 342 files (12 changed since abc123)  │ │
│ │ 10:32:16 [sync]    Cloning vscode (branch: main)...            │ │
│ │ 10:33:01 [sync]    vscode: 500 files (full re-index)           │ │
│ │ 10:33:02 [chunker] Processing flask/src/utils/validation.py... │ │
│ │ 10:33:02 [chunker] → 3 chunks (tree_sitter_function)          │ │
│ │ 10:33:03 [chunker] Processing flask/src/app.py...              │ │
│ │ 10:33:03 [chunker] → 12 chunks (tree_sitter_function)         │ │
│ │ ...                                                             │ │
│ └─────────────────────────────────────────────────────────────────┘ │
│  [Show errors only]  [Download full log]                           │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### 16.2 Progress Elements

**Pipeline flow (top):**
- Same flow diagram as the configuration view, but each stage now shows a status icon:
  - ⏳ Pending (gray)
  - ▶ Running (blue, pulsing border)
  - ✅ Complete (green)
  - ❌ Error (red)
- The active stage shows a brief count inside: e.g., `12,100 / 15,230` chunks processed.

**Stage metrics panel (middle):**
- One column per stage, showing stage-specific counters:
  - **Repo Sync:** files found, repos processed, elapsed time
  - **Chunker:** files processed / total, chunks created, average tokens/chunk, elapsed time
  - **Summarizer:** chunks summarized / total, summaries cached (reused), LLM calls made, elapsed time
  - **Embedder:** embeddings computed / total, embeddings cached (reused), API calls made, estimated cost, elapsed time
  - **Index Writer:** documents upserted, documents deleted, batch errors, elapsed time
- Counters update in real-time (polled every 2–3 seconds or via WebSocket).

**Progress bar:**
- Overall progress as a percentage. Calculated as weighted average of stage completion (weights proportional to expected stage duration based on last run).
- Elapsed time and estimated remaining time.
- If no prior run exists, show "Estimated time: unknown" until the first stage completes.

**Log output panel (bottom):**
- Scrollable, monospace log output.
- Each line prefixed with timestamp and stage tag: `10:33:02 [chunker] Processing file...`
- Auto-scroll toggle (on by default — scrolls to bottom as new lines arrive).
- "Show errors only" filter button — filters to lines containing `[ERROR]` or `[WARN]`.
- "Download full log" — exports the complete log as a text file.

### 16.3 Data Source

Pipeline progress requires new API endpoints from Lambert:

| Endpoint | Purpose |
|----------|---------|
| `GET /api/pipeline/status` | Current run status, per-stage metrics, overall progress |
| `GET /api/pipeline/logs?since={timestamp}` | Log lines since last poll, for incremental log display |
| `POST /api/pipeline/run` | Start a pipeline run with the given configuration |
| `POST /api/pipeline/cancel` | Cancel the currently running pipeline |

Alternative: WebSocket at `ws://host/api/pipeline/stream` that pushes log lines and metric updates. Polling is simpler for MVP; WebSocket is a Phase 4 enhancement.

### 16.4 Run Completion

When the run finishes:
- All stage icons show ✅ (or ❌ if any failed).
- Progress bar shows 100%.
- A summary banner appears:

```
┌─────────────────────────────────────────────────────────────────────┐
│  ✅ Pipeline run #13 complete                                       │
│  842 files → 15,230 chunks → 15,230 summaries → 12,000 embeddings │
│  (3,230 cached)                                                     │
│  Total time: 9m54s │ Estimated cost: $2.38                         │
│  [View in Experiments]  [Run Again]  [Edit Config]                 │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 17. Experiments View (Added 2026-05-13)

The Experiments tab (`/experiments`) surfaces eval runs and pipeline run history in a single list view. This wraps data already available from `GET /api/stats` and the pipeline run history.

### 17.1 Layout

```
┌─────────────────────────────────────────────────────────────────────┐
│  EXPERIMENTS                                                        │
│  Search │ Pipeline │ [Experiments] │ Admin          [● Azure ▾]    │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  Run #  │ Config                │ Metrics          │ Date           │
│  ──────┼──────────────────────┼─────────────────┼───────────────  │
│  #13   │ tree_sitter_function  │ MRR: 0.74       │ 2h ago          │
│        │ + voyage_3_5          │ NDCG@10: 0.71   │                 │
│        │ + hybrid_rrf          │ Recall@100: 0.89│                 │
│  ──────┼──────────────────────┼─────────────────┼───────────────  │
│  #12   │ fixed_size            │ MRR: 0.68       │ 1d ago          │
│        │ + openai_v3_large     │ NDCG@10: 0.63   │                 │
│        │ + bm25_only           │ Recall@100: 0.81│                 │
│                                                                     │
│  [Compare Selected]                                                 │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

Selecting two runs and clicking "Compare Selected" opens a side-by-side metric comparison. This is a natural extension of the existing compare mode — applied to pipeline experiments rather than individual queries.

---

## 18. Open Questions

*(Renumbered from original Section 12)*

1. **Syntax highlighting theme:** Dark or light default? I'm leaning dark (matches IDE context), but should be trivial to toggle with Shiki.
2. **Feedback attribution:** Is `localStorage` name sufficient, or does the team want something more structured? I'm keeping it simple for MVP.
3. **Context endpoint:** Does Lambert agree to add `GET /api/chunk/{chunk_id}/context`? Alternative: embed full file content in the original response (wasteful for large files) or fetch from GitHub directly (adds latency, requires repo access).
4. **Result card code length:** Default 15-line truncation before "show more" — is this right for the team's workflow? Might need adjustment after real usage.
5. **(Added 2026-05-13) Pipeline progress polling vs WebSocket:** Polling every 2-3 seconds is simpler for MVP. WebSocket gives true real-time but adds complexity. Which does the team prefer?
6. **(Added 2026-05-13) Pipeline run from UI vs CLI:** Should the UI be able to start pipeline runs directly, or should it only visualize runs started from the CLI? Starting from UI requires the API server to spawn/manage a pipeline process.
7. **(Added 2026-05-13) Local SQLite search capabilities:** In local mode, do we support only BM25, or do we also want local vector search (e.g., via sqlite-vss or in-memory FAISS)? This affects which retrieval strategies are available locally.
8. **(Added 2026-05-13) Experiments view scope:** Should the Experiments tab show only eval runs, or also include pipeline indexing runs? Current design includes both — need team alignment.
