# Experiments & Hypotheses

> **Purpose:** A living research backlog of things to test, validate, and measure. This is not a roadmap — it's a log of open questions and hypotheses that need data before we commit to a design direction.
>
> **How to use this file:**
> - Add new experiments as questions arise during implementation or review.
> - Update the **Status** field as experiments are designed, run, or abandoned.
> - Link to eval results (e.g., eval run IDs, notebooks, or summary tables) when data is available.
> - Entries here may graduate into roadmap items, ADRs, or get closed as "answered."
>
> **Status values:** `untested hypothesis` → `needs data` → `in progress` → `completed` / `abandoned`

---

## Chunking Experiments

### EXP-001: Nested function chunking behavior

- **Question:** How does tree-sitter handle nested functions (Python closures, JS arrow functions inside methods, Go anonymous functions)? Does the chunker emit the outer function as one chunk including the nested function, or split them? What produces better retrieval quality?
- **Hypothesis:** tree-sitter will emit the outer function as a single node containing the nested function. Whether this is optimal for retrieval depends on the nesting depth and size — shallow nesting is fine, deep nesting degrades chunk focus.
- **Status:** untested hypothesis
- **Owner:** Parker
- **Phase:** Phase 1 (can test as soon as tree-sitter chunker is functional)

### EXP-002: Oversized function split rate

- **Question:** What percentage of functions in real codebases exceed 1000 tokens? If high, the fixed-size fallback degrades chunk quality.
- **Hypothesis:** Most well-maintained codebases stay under 1000 tokens per function (>90%). Legacy codebases and generated code will have higher split rates.
- **Method:** Measure split rate across target repos (at least 3 repos of varying quality). Report: `{repo, language, total_functions, oversized_count, split_rate%, max_tokens}`.
- **Status:** needs data
- **Owner:** Parker
- **Phase:** Phase 1

### EXP-003: Class-level vs function-level chunking

- **Question:** For OOP-heavy codebases (Java, C#), does `tree_sitter_class` outperform `tree_sitter_function`?
- **Hypothesis:** Class-level preserves method cohesion but may produce oversized chunks. Function-level is safer for retrieval precision but loses class context. Optimal strategy may be language-dependent.
- **Method:** Run eval dataset against both strategies for a Java or C# repo. Compare MRR@10 and NDCG@10.
- **Status:** planned Phase 2 experiment
- **Owner:** unassigned
- **Phase:** Phase 2

---

## Retrieval Experiments

### EXP-004: BM25 field weight tuning

- **Question:** Are the current BM25 scoring profile weights optimal?
- **Current weights:** `file_path: 2.0x`, `summary: 1.5x`, `content: 1.0x`
- **Hypothesis:** These are initial guesses. `file_path` weight likely matters more than we think — developers often search by filename patterns.
- **Method:** Test grid: `file_path` weight ∈ {1.0, 1.5, 2.0, 3.0}. Measure MRR@10 delta against baseline.
- **Status:** Phase 2 planned
- **Owner:** Kane
- **Phase:** Phase 2

### EXP-005: Summary quality impact on retrieval

- **Question:** Do LLM summaries help or hurt hybrid retrieval?
- **Hypothesis:** Summaries help conceptual queries ("find the authentication logic") but may hurt exact-match queries by diluting BM25 signal.
- **Method:** Compare `hybrid_rrf` vs `hybrid_rrf_summary` on NDCG@10. If negative delta, investigate which summary types degrade quality.
- **Status:** Phase 2 planned
- **Owner:** Kane
- **Phase:** Phase 2

### EXP-006: Query prediction (HyDE) effectiveness

- **Question:** Does embedding predicted queries improve recall for conceptual queries?
- **Hypothesis:** HyDE-style query expansion helps vague/conceptual queries but adds latency and cost with diminishing returns for exact code queries.
- **Method:** Compare with/without `query_vector` field in multi-vector RRF. Measure recall@10 on conceptual vs. exact query subsets separately.
- **Status:** Phase 2 planned, depends on enrichment pipeline
- **Owner:** unassigned
- **Phase:** Phase 2

### EXP-007: Multilingual query routing

- **Question:** When a user types a query in Japanese, should retrieval search `summary_ja_vector` + `query_ja_vector` exclusively, or include English vectors too?
- **Hypothesis:** Cross-language vector search via multilingual embeddings may already handle this — explicit routing could be unnecessary complexity. But if the embedding model has weak Japanese coverage, dedicated vectors win.
- **Method:** Test both approaches on a Japanese query subset. Measure MRR@10 and qualitative result relevance.
- **Status:** hypothesis, no data yet
- **Owner:** unassigned
- **Phase:** Phase 2+

---

## Embedding Experiments

### EXP-008: Model comparison — OpenAI v3-large vs Voyage Code 3

- **Question:** Which produces better retrieval quality for code search specifically?
- **Hypothesis:** Voyage Code 3 wins on code-specific queries (function signatures, API patterns). OpenAI v3-large wins on conceptual queries (architecture questions, "how does X work"). Optimal may be a dual-model approach.
- **Method:** Run same eval dataset against both. Compare MRR@10, NDCG@10, and per-query-type breakdown.
- **Status:** Phase 2 planned
- **Owner:** unassigned
- **Phase:** Phase 2

### EXP-009: Matryoshka dimension reduction

- **Question:** Does truncating OpenAI v3-large from 3072 to 1536 dimensions significantly hurt quality?
- **Hypothesis:** <2% MRR@10 drop based on OpenAI's published benchmarks. If confirmed, use 1536 for 50% storage savings and faster kNN.
- **Method:** Measure MRR@10 delta between 3072 and 1536 dimensions on our eval dataset. Easy experiment — just truncate vectors and re-index.
- **Status:** easy experiment, run after baseline established
- **Owner:** unassigned
- **Phase:** Phase 1 (after baseline eval)

---

## Infrastructure / Scaling

### EXP-010: SQLite vs Azure AI Search quality parity

- **Question:** Do both backends produce comparable eval scores?
- **Hypothesis:** Target ≤5% MRR difference. SQLite FTS5 tokenization (Porter stemmer) may diverge from Azure AI Search's Lucene analyzer on edge cases (CamelCase splitting, language-specific stemming). Local experiments may not perfectly predict cloud performance.
- **Method:** Run identical eval dataset against both backends with same config. Report per-query MRR difference and identify systematic divergences.
- **Status:** validate in Phase 2
- **Owner:** Kane
- **Phase:** Phase 2

---

*Last updated: 2026-05-15 by Ripley*
