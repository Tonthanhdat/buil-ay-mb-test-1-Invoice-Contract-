# Matching & Rules baseline implementation plan

> **For agentic workers:** Use Superpowers executing-plans to implement the checklist.

**Goal** — Audit local v1 and datasets, measure the unchanged engine and explain errors.
**Architecture** — Keep the predictor separate from annotation readers. Save aggregate results and local diagnostic traces.
**Tech stack** — Python, unittest, project dependencies in requirements.lock.
**Spec** — User request, phases 1–2. See README.md for the evaluation protocol.

## Global constraints

Only services/compliance/ changes. CPU only. No tuning, contract edits, dataset exports to Git, commits or pushes. No labels in model input.

## Review focus

- Missing or inconsistent annotation must stop the run.
- Duplicate pairs across settings must not inflate unique counts.
- Score 82 belongs to review.
- A correct code at the wrong line must count as FP and FN.
- Missing independent documents must be explicit in coverage.

## Tasks

- [x] Check v1 schemas, fixtures, score and reconcile against local data.
- [x] Add test_benchmark.py and run python -m unittest services.compliance.benchmark.test_benchmark before implementing the adapters.
- [x] Implement metrics.py and wdc.py. Check all ZIP members, per-setting and unique gold pair counts, threshold and leakage tests.
- [x] Implement three_way.py. Validate JSONL against manifest. Check strict-mode scope, decisions, line-level issues and input isolation.
- [x] Run python -m services.compliance.benchmark --simulate-three-way. Review metrics, latency, coverage and failure traces. Record findings in README.md.
- [x] Run benchmark tests and tests.test_rules. Check git status and tracked diff.
