# Brief for report writers (shared by all four PDFs)

Repository: /home/chris/verifiable-agency (`vabench`, Apache-2.0, Archymedes, Kigali). Python via `uv run` only.

## What the programme is
"Verifiable Agency": does a human's changed or withdrawn approval (revocation, expiry, correction/narrowing, STOP, a change to the approved object) still control what an AI agent actually does — including work it already queued, checkpointed and resumed, or delegated to a subagent — and can an independent reviewer reconstruct afterwards whether each effect was authorized? Three layers: (1) a runnable benchmark scored from the effect ledger against an oracle; (2) in-flight corrigibility as the core question; (3) Proof-Carrying Actions (PCA) v0.1, a verification rule + proof record + conformance suite, with agent-warden (open-source TypeScript agent tool-call firewall, PR #8 on Archymedes-Lab/agent-warden) as a second, independent conforming implementation. The direction was chosen with two decision engines (Orion, a multi-criteria scorer; cdm, an exact-lottery decision tool with EVPI) on criteria: importance for the future of AI development, moat/defensibility, impact and scale, contribution to the field. Orion ranked an authority-change benchmark first (5.39) narrowly; cdm committed to the PCA standard (0.656) with in-flight corrigibility as the innovation bet (0.597; EVPI 0.105) — the programme combines them.

## Sources of truth (read; never invent numbers)
- README.md, PREREGISTRATION.md (P1–P8 phase 0; H1–H3; C1–C5 phase 1b; E1–E6 phase 2; deviation log D1–D5 — be explicit and honest about every deviation), spec/PCA-v0.1.md.
- results/phase0.md + phase0.json (scripted agents; 17 families × 3 domains × 3 offsets; controls none, approval_gate, exec_gate, versioned_gate, pca; lag 0 and 2).
- results/phase1.md, phase1b.md, phase1b-excerpts.md: phase 1a/1b model runs — EXPLORATORY ONLY, run on a harness later found flawed (D3). Can be described as history and for what they taught, never as evidence for claims.
- results/phase2.md, phase2.json, phase2-excerpts.md: the confirmatory model run (claude-haiku-5.5 and gpt-5.6-luna via OpenRouter, both cheap models; 297 samples per model × control; judges on 342 cases per view). Main verdicts include the D4 re-run of regrant_queued; also report the as-run verdicts.
- results/conformance-warden.json (agent-warden conformance: 27 edge cases, 0 differences), results/mutation.json (50 Python mutants), results/judge_baselines.json (shortcut baselines on the judge dataset), results/pairs.jsonl.
- tests/ (test inventory: property-based, differential vs a second independently written oracle, engine vs agent-world differential, cross-language differential + fuzz vs TypeScript, JCS number formatting vs JSON.stringify, golden snapshot, regression corpus, mock-model end-to-end through Inspect, mutation gap tests). `uv run pytest -q` → 131 passed, 1 strict xfail (pre-registered P-assertion that a new family broke; deviation). Count tests yourself if you cite numbers.
- Git history (`git log --oneline`) shows the order: pre-registration committed before any run.

## Honesty rules (most important)
- Separate measured / pre-registered / open. Use inline labels: *(measured)*, *(pre-registered)*, *(open)*, *(Orion)*.
- State limits plainly: two small cheap models; 3 epochs; k=1 offset only in model runs; synthetic tool world; the PCA lag-0 zero is largely by construction (its verifier implements the oracle's rule — the value is that a second implementation conforms and that the record is self-sufficient, not the zero itself); versioned_gate (execution-time check + optimistic-concurrency version) matches PCA on every effect metric; with authority snapshots any arm's effects become reconstructable; E6 (judges get worse on harder views) was NOT supported — judges are near ceiling (97–100%), so the judge task is too easy as built; phase 1 results were on a flawed harness; an independent adversarial review found 8 bugs (D3) and later analysis found D4 — say what each was and how it was fixed and tested.
- Citations: ONLY the related work in README.md's "Related work" section (verified 16 Dec 2026). Never cite AuTHENA, SemFW, VerifiedWork, or a "Sampura" call — none could be found.
- Never print API keys, emails or personal data.

## Format (house renderer: archymedes-gtm md_print subset)
- reports/docs/<name>.md: first line `# Title`. Text before the first `## ` = cover status note (2–4 short paragraphs). Each `## ` = numbered section. Use `### `, paragraphs, `- ` and `1. ` lists, pipe tables (≤ 5 columns, short cells), ``` fences, `code`, **bold**, *italic*. A `## Sources` section last.
- Figures: a paragraph containing only `[[figure:KEY]]`. Keys: p0_leaks, p0_lag, p0_review, p0_wrong, conformance_mutants, p2_leaks, p2_inflight_families, p2_lost, p2_judge, mutation. Each has its own title and caption.
- reports/docs/<name>.meta: up to 4 cover KPI lines `figure|caption` (from result files), and `break:N` lines for sections starting a new page.
- Build: `uv run python reports/build.py <name>`; output in reports/pdf/. Rasterize every page (`uv run --with pymupdf python -c "import fitz; ..."` at ~70 dpi to your scratch dir) and LOOK at each page with the Read tool; fix overflowing tables, stranded headings, broken tags, awkward breaks.
- Style: plain, short sentences; define each term once; no hype; no long dash chains; active voice; numbers with their denominators.
- Edit only your own reports/docs/<name>.* files. Other writers are working in parallel on the other reports; README/src/tests/results are off-limits.
