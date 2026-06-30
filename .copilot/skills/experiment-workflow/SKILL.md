---
name: "experiment-workflow"
description: "Coordinator-level orchestration for the experiment lifecycle — which roles handle each phase"
domain: "process, experiment-orchestration"
confidence: "high"
source: "earned — established through 6 experiment cycles"
---

## Context

This is a process skill for orchestrating multi-phase experiments. It defines which team roles participate in each phase and how handoffs work. The skill references two squad-level skills that contain the domain knowledge:
- `.squad/skills/experiment-research/SKILL.md` — research & identification
- `.squad/skills/experiment-execution/SKILL.md` — planning, execution, analysis

## When This Applies

- User requests a new experiment
- User asks "what should we try next?"
- An experiment cycle needs orchestration across multiple roles
- After experiment completion, results need reporting

## Workflow Phases & Role Assignment

### Phase 1: Research (Lead or Search/Retrieval specialist)

**Trigger:** User asks "what's next?" or proposes an experiment idea.

**Assigned to:** The team member with search/retrieval or architecture expertise. They have the domain knowledge to evaluate what's been tried and what will move metrics.

**Input:** Experiment history (DB query), user prompt (if any), architecture docs.

**Output:** Ranked list of 1-3 candidate experiments with hypotheses.

**Skill reference:** Read `.squad/skills/experiment-research/SKILL.md` before starting.

**Handoff:** Present candidates to user for approval. User picks one (or modifies).

### Phase 2: Planning & Implementation (Pipeline/ML specialist)

**Trigger:** User approves an experiment candidate.

**Assigned to:** The team member who owns the pipeline, data processing, or ML components. They know how to implement new strategies, modify configs, and wire up the evaluation.

**Input:** Approved hypothesis, current best config, codebase.

**Output:**
- New config file (`configs/exp-{slug}.yaml`)
- Any new code (enrichers, retrievers, rankers)
- Experiment script (`experiments/exp{N}_{slug}.py`)

**Skill reference:** Read `.squad/skills/experiment-execution/SKILL.md` (Phase 1-2) before starting.

**Pre-flight check:** Verify the new component works on 1-2 items before full run.

### Phase 3: Execution (Pipeline/ML specialist)

**Trigger:** Implementation complete, pre-flight passes.

**Assigned to:** Same as Phase 2 (continuity matters — they know what they built).

**Input:** Experiment script, config, working implementation.

**Output:** Completed pipeline run + eval metrics.

**Skill reference:** Read `.squad/skills/experiment-execution/SKILL.md` (Phase 3).

**Monitoring:** For runs >5 minutes, launch in background and monitor progress. Report status updates if user is waiting.

**Error handling:**
- Rate limit errors → add retry logic with exponential backoff
- OOM → reduce batch size or stop competing processes
- Auth failures → refresh credentials, re-run
- DB corruption → delete experiment DB, start fresh (main DB should be isolated)

### Phase 4: Analysis & Reporting (Lead or Search/Retrieval specialist)

**Trigger:** Experiment execution completes (success or failure).

**Assigned to:** The team member with evaluation/metrics expertise. They can interpret the results in context and recommend next steps.

**Input:** Raw metrics, experiment history, hypothesis.

**Output:** Markdown report at `experiments/reports/exp{N}-report.md`.

**Skill reference:** Read `.squad/skills/experiment-execution/SKILL.md` (Phase 4).

**Handoff:** Present report summary to user. Recommend whether to adopt the change or try something else.

## Parallelism Opportunities

| Phase | Can run in parallel with |
|-------|--------------------------|
| Research | Nothing — needs prior results |
| Planning | Nothing — needs approved hypothesis |
| Implementation | Test writing (if someone writes eval queries while code is built) |
| Execution | Nothing — must run sequentially (resource-intensive) |
| Analysis | Dashboard updates, documentation |

## Decision Points (require user input)

1. **After Research:** "Here are the top candidates. Which should we run?" (or user already specified)
2. **After Analysis:** "Results are in. Should we adopt this as the new default config? Run another experiment? Investigate further?"

## Quick Path (Config-Only Experiments)

When an experiment only requires a config change (no new code):

1. Skip Phase 2 implementation — just create the config file
2. The experiment script can be a one-liner adaptation of a previous script
3. Total time: config creation + execution + analysis

These are ideal for tuning (top_k values, fusion weights, switching between existing strategies).

## Full Path (New Capability Experiments)

When an experiment requires new code (new enricher, retriever, ranker):

1. Full Phase 2 — implement, register, test
2. May require new dependencies (`pip install`)
3. Should use isolated DB to protect existing data
4. Total time: implementation + execution + analysis

## Recording & Visibility

Every experiment (pass or fail) must:
1. Be recorded in the main metadata DB (so it shows in the dashboard)
2. Have a report in `experiments/reports/` (for human reference)
3. Update the experiment leaderboard context for future research phases
