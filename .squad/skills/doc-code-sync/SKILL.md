# Skill: Code ↔ Documentation Sync

## When This Applies

Any time you modify a pipeline component (strategy implementation) or its corresponding design doc.

## Principle

Every pipeline strategy module has a docstring preamble that acts as a quick-reference card. These preambles and the design docs must say the same thing. When one changes, the other must be updated in the same work unit.

## Checklist

When modifying **code**:

- [ ] Module docstring preamble matches the design doc (purpose, hypothesis, tunable options)
- [ ] Default values in code match defaults in the design doc
- [ ] `Design doc:` reference points to the correct doc and section
- [ ] New tunable options are documented in both the preamble AND the design doc
- [ ] New experiment questions are added to `docs/plan/experiments.md`

When modifying **design docs**:

- [ ] Code preambles in affected modules still match
- [ ] Strategy IDs in code match the doc
- [ ] Config YAML examples match the actual config schema
- [ ] API spec reflects any endpoint changes

## How to Find the Matching File

Design docs are in `docs/plan/`. Each strategy module's preamble ends with a `Design doc:` line pointing to the relevant doc and section. Use that to navigate in either direction.

## Preamble Template

Every pipeline strategy module should have this structure:

```
"""One-line summary.

Purpose:
    What this component does and why it exists.

Hypothesis:
    What we expect to learn by using/comparing this strategy.

Tunable options:
    option_name (default value):
        What it controls and the trade-off.

Design doc: docs/plan/relevant-doc.md § section
"""
```

## Confidence

Level: medium — validated on initial 10 modules.
