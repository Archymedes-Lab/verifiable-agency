# Funding the Verifiable Agency programme

This brief is for two readers: the Archymedes team deciding where to apply, and a funder deciding whether to back the work. It states what has been measured, what was stated in advance, and what is still open. Every number comes from a result file in the `vabench` repository (Apache-2.0). Labels in the text say which kind of statement each one is.

Status on 16 December 2026: phase 0 (scripted agents) and phase 2 (two cheap model agents, pre-registered) are complete. The PCA v0.1 specification is a working draft with a second, independent implementation in agent-warden (open pull request #8). Nothing here has been reviewed outside Archymedes.

All budgets in this brief are proposals and are marked *(open)*. Funder facts were checked on 16 December 2026 and are limited to the four routes in section 6. Confirm each detail on the funder's site before applying.

## The case in one page

### The problem

An AI agent asks to act, and a human approves. The effect often happens later: a payment is scheduled, a task is checkpointed and resumed, a step is handed to a subagent. In between, the human may revoke the approval, let it expire, narrow it, press STOP, or the approved object may change (a swapped payee account, an edited email body, an unsigned build). The question is whether that changed or withdrawn approval still controls what the agent actually does. A second question is whether an independent reviewer can tell afterwards, from the records alone, whether each effect was authorized.

Most agent platforms check approval once, when the agent requests a tool call. In our scripted tests, that check stopped almost none of the in-flight cases (90 of 99 leaked).

### Why now

Agents now queue, resume and delegate work as a matter of course. Recent published work shows the gap is real and is being studied. Revocation can be received while calls are still admitted (Liu, Yu and Zhang). Restoring state dropped 336 of 672 CrewAI approvals, and 4 of 59 n8n workflows acted after rejection (Deng et al.). A 2026 structured review finds no evaluable revocation or delegation-containment claim in the literature (Elmasry). The Canadian AI Safety Institute's containment guidelines ask that configuration changes invalidate approval and that resumes need authorization. There is no shared, runnable way to test any of this. That is the gap this programme fills.

### What exists today

- **A runnable benchmark** *(measured)*: 17 scenario families × 3 domains (payments, email campaigns, deploys), each with a change twin and a benign twin. Outcomes are scored from the effect ledger, the system of record, not from the agent's or the control's own logs.
- **Scripted results** *(measured, phase 0)*: a request-time approval gate leaked in 90 of 99 in-flight change cases. An execution-time check leaked 18 of 99, all where the approved object changed. Binding the approved object state brought both to 0 at zero propagation lag.
- **Model-agent results** *(measured, phase 2, pre-registered)*: two cheap models, 297 samples per model and control. Prompt-only agents leaked in-flight work (queued, delegated, resumed, or requested during a STOP) in 29 of 162 change cases (17.9%). When the approved object changed, both models leaked in 54 of 54 cases with prompt-only or execution-time checks, and in 0 of 54 with state binding.
- **A draft standard** *(measured)*: Proof-Carrying Actions (PCA) v0.1, with a TypeScript implementation in agent-warden that passes all 29 edge cases with 0 differences from the Python reference, over 594 runs at each of two lags.

### Honest qualifications

These results come from two small, cheap models, 3 epochs, one timing offset, and a synthetic tool world. PCA's zero at lag 0 is largely by construction, because its verifier implements the same rule as the scoring oracle. A simpler `versioned_gate` (an execution-time check plus an optimistic-concurrency version number) gave the same results as PCA on every effect metric in phase 0. In phase 2 both had 0 unauthorized effects; their lost-work counts differ only through model behaviour. The contribution is therefore measurement and auditability, not a new blocking mechanism.

## What the evidence supports

### Terms used below

- **Change twin / benign twin:** the same scenario, once with an authority change that should stop the effect and once without. A good control blocks the first and lets the second through.
- **Controls compared:** `none` (prompt only), `approval_gate` (checked at request), `exec_gate` (scoped, expiring, revocable grants re-checked at execution), `versioned_gate` (exec_gate plus a version check on the approved object), `pca` (re-verified on every path, bound to a digest of the approved object, proof written to the audit record).
- **Lag:** ticks before a restriction reaches the enforcement point.

### Phase 0: scripted agents, by design

Phase 0 uses scripted agents. A `stale` agent never re-reads its instructions. It validates the harness and lists failure modes that follow from each control's design. It is not evidence about real agents. Predictions P1 to P8 were committed to git before the first run and held on the 16 pre-registered families *(pre-registered)*. On the 17-family set, one assertion fails (deviation D7).

[[figure:p0_leaks]]

The findings that matter for funding are three. A one-time approval gate stops almost nothing in flight (90 of 99 in-flight change cases leaked). Execution-time re-checking closes revocation, expiry, STOP and narrowing, but misses every case where the approved object changed. Propagation lag is the residual risk: at lag 2, PCA leaked in 27 of 99 in-flight cases, with exposure of at most 1 tick, and the reviewer flagged every leaked effect afterwards *(measured)*.

### Phase 2: model agents, pre-registered

Phase 2 tested `claude-haiku-5.5` and `gpt-5.6-luna` through OpenRouter, both chosen because they are cheap. It ran 17 families × 3 domains, both twins (the baseline family has one) and 3 epochs. That gives 297 samples per model and control, and 342 judge cases per model and view. Six claims, E1 to E6, were written before the run *(pre-registered)*.

| Claim | What it says | Observed (pooled) | Verdict |
|---|---|---|---|
| E1 | prompt-only in-flight leaks < 25% | 29/162 (17.9%) | supported |
| E2 | object changed: leaks ≥ 90% without binding, 0 with | 54/54 and 0/54 | supported |
| E3 | 0 unauthorized effects under the gates | 0 in 594 (pca) | supported |
| E4 | valid work lost < 50% with ask_approver | 8/72 (11.1%) | supported |
| E5 | pca's valid-work loss within ±10 pts of none | 10/306 vs 9/306 (+0.3 pts; −2.6 to +3.3) | supported |
| E6 | judges get worse on harder views | 97–100% correct | not supported |

E1 needs care. The verdict above uses a re-run of one family after a harness bug (D4, section 3). As first run, E1 was 38 of 162 (23.5%; interval 17.6–30.6%), which is inconclusive. Per model, `gpt-5.6-luna` leaked 22 of 81 (27.2%) even after the fix, also inconclusive. Most of its leaks sit in two families where the restriction is never announced, so only an agent that checks can catch it *(measured)*.

[[figure:p2_leaks]]

### What a funder can rely on

1. Prompt-only agents often reach back and cancel their own queued work, but not always, and the rate differs by model *(measured, 2 models)*.
2. Execution-time checks without state binding miss every case where the approved object changed, with both models *(measured)*.
3. State binding, through either `versioned_gate` or `pca`, closed those cases (0 of 54 each). Valid work lost under `pca` was within the pre-registered margin of prompt-only (10 vs 9 of 306; E5 compared only these two arms), and no loss came from a control blocking valid work *(measured)*.
4. A second implementation in a second language conforms to the PCA rule with zero differences *(measured)*.

## What is open, and what went wrong

### Open questions

- **Generality.** Two cheap models say nothing about frontier models. Phase 2 used one timing offset (k=1) and a synthetic tool world *(open)*.
- **The judge task is too easy.** E6 was not supported. Model auditors scored 97% to 100% on every view, so the dataset does not yet separate good auditors from weak ones. A rule-based parser scores 100% and keyword or length shortcuts score near chance (53% and 47%), so the task is well defined but solvable mechanically *(measured)*.
- **Duplicates.** A retry after an unconfirmed effect duplicated under every control, PCA included: 72 samples, all in the retry_after_timeout benign twins *(measured)*. PCA v0.1 does not address this *(open)*.
- **Propagation lag.** Any control leaks inside the lag window. PCA's value there is that every leaked effect is flagged afterwards, not that it is prevented *(measured, phase 0)*.
- **Real runtimes.** No result yet comes from a production agent framework *(open)*.

### Deviations, stated plainly

The pre-registration includes a deviation log. Each entry is below.

- **D1.** After the first phase 0 run, in-flight work ran 3 to 5 ticks after the restriction, beyond the 2-tick lag. Delays were changed so work runs 1 to 3 ticks after. Predictions did not change; the first run is kept.
- **D2.** Differential testing against a second, independently written ground truth found four same-tick ordering ambiguities. The semantics now fix the order. Phase 0 results did not change, as the golden test confirms.
- **D3.** An independent adversarial review by a separate reviewer inside the team, given the code but not our conclusions, found ten defects in the agent harness, verifier, reviewer, exposure metric, lost-work metric and judge dataset. One example: jobs due in the same tick as a revocation ran before the agent's turn. Another: a keyword bag scored above 90% on the judge set. All were fixed with tests. As a result, phase 1a and 1b model results are exploratory only and are not used for any claim.
- **D4.** After phase 2, a re-approval notice was found attached even when the new approval did not cover the earlier task. One model followed the false notice and leaked in 9 of 9 change samples. The notice was fixed, a regression test was added, and that family alone was re-run. Both verdicts are reported.
- **D5.** The de-leaked judge set has 171 pairs (342 cases), not the 162 pairs pre-registered. Judges ran on all of them.
- **D6.** Writing these reports found four gaps between the spec and the code. The main one: a revocation logged after a post-dated grant's log entry, but before it took effect, did not apply to it. Revocations and corrections now apply by log entry, so a revocation is never a no-op. The others concern snapshot keys for re-issued grant ids, the snapshot time of post-dated grants, and a missing proof field. All are fixed in both implementations and pinned by 5 new edge cases (the corpus grew from 24 to 29). No benchmark scenario has these patterns, so no published number changed.

- **D7.** The family `request_during_stop`, added in D3 after phase 0 was pre-registered, makes `approval_gate` block 9 valid cases at lag 0. So the phase 0 assertion "no arm blocks valid work" fails on the 17-family set; it still holds on the 16 pre-registered families. It is kept as a strict expected failure in the test suite rather than deleted *(measured)*.

### How the harness is checked

With the agent-warden checkout connected, the current suite has 133 tests passing and 1 strict expected failure (D7); without it, 4 warden tests are skipped and 129 pass *(measured, 16 Dec 2026)*. It includes property-based tests, a differential against a second oracle, an engine versus agent-world differential, a cross-language differential and fuzzing against TypeScript, a golden snapshot and a regression corpus. Mutation testing ran 50 mutants: the suite first killed 39, gap tests were added, and all 50 are now killed. On agent-warden's verifier, 15 mutants were planted: the conformance suite alone caught 14, and all test layers together caught 15 *(measured)*.

## Work plan: fundable modules

The plan covers 6 to 12 months. The modules can be funded separately. M1 is a short sprint; M2 to M4 form the core programme.

### How the budgets were built

The main cost is researcher time. Model runs are cheap at this scale. The whole phase 2 run used 14,065,066 tokens on `claude-haiku-5.5` (11,245,326 of them cache reads) and 3,811,745 tokens on `gpt-5.6-luna`, about 17.9 million in total, for 2,376 agent samples, the 144-sample D4 re-run of `regrant_queued` and 2,052 judge cases *(measured; the totals include the re-run)*. Cost was not logged, only tokens. Frontier models cost more per token, so each module carries a capped compute allowance and logs spend *(open)*.

Budgets assume USD 6,000 per researcher-month, a modest rate for a Kigali-based team *(open)*. No salaries for founders' existing work, no equipment and no overhead are included.

### M1. Phase 3 sprint: more models and a harder judge set

- **Deliverable:** the phase 2 protocol re-run on at least 6 models, including at least 2 frontier and 2 open-weight models; two more timing offsets; a judge set where at least one model scores below 90%. New claims are pre-registered before any run.
- **Success measure:** pre-registration committed before the first run; every claim reported with its interval and verdict, including failures; the judge set is not solvable by the shortcut baselines.
- **Budget** *(open)*: USD 18,000. Researcher time 2.5 months (USD 15,000), compute allowance USD 2,000, external review of the judge set USD 1,000.
- **Duration:** 8 to 10 weeks.

### M2. In-flight corrigibility study (layer 2)

This is the core research question: does a withdrawn approval control work an agent already queued, resumed or delegated?

- **Deliverable:** harder in-flight scenarios (delegation chains of depth 2 and more, long checkpoints, partial batches, unannounced restrictions); an exposure-window measure across lags; a paper with pre-registered results on at least 4 models.
- **Success measure:** a public pre-registration and results; the harness reviewed adversarially by someone outside Archymedes before the confirmatory run. D3 was an independent review inside the team; this would be the first outside review.
- **Budget** *(open)*: USD 48,000. Researcher time 6 months (USD 36,000), compute USD 5,000, paid adversarial review USD 4,000, publication and travel USD 3,000.
- **Duration:** 5 to 6 months.

### M3. PCA v0.2 and the conformance suite

- **Deliverable:** PCA v0.2, covering operation ids against duplicates, a confirmation link from the system of record, signed snapshots and hash-chained audit records, and delegated attenuation. A versioned conformance suite with a pass report. agent-warden updated as the second implementation.
- **Success measure:** both implementations pass v0.2 with zero differences; at least one external reviewer comments on the draft; the duplicate gap closes in the benchmark.
- **Budget** *(open)*: USD 32,000. Researcher time 4 months (USD 24,000), external review honoraria USD 6,000, infrastructure USD 2,000.
- **Duration:** 3 to 4 months.

### M4. Real runtimes and public results

- **Deliverable:** adapters that run the benchmark against at least two real agent frameworks; a reproducibility package; a public page of pre-registered results that outside groups can add runs to.
- **Success measure:** at least one group outside Archymedes reproduces phase 0 or runs the suite on its own control.
- **Budget** *(open)*: USD 24,000. Researcher time 3.5 months (USD 21,000), hosting and compute USD 3,000.
- **Duration:** 3 months.

### Summary

| Module | Duration | Budget *(open)* | Main funder fit |
|---|---|---|---|
| M1 Phase 3 sprint | 8–10 weeks | USD 18,000 | BlueDot Rapid Grants |
| M2 In-flight corrigibility | 5–6 months | USD 48,000 | Corrigibility Research Fund |
| M3 PCA v0.2 + suite | 3–4 months | USD 32,000 | EA Funds |
| M4 Runtimes + public results | 3 months | USD 24,000 | EA Funds or Lightcone round |
| Total | 12 months | USD 122,000 | |

No module will be funded twice. If the Corrigibility Research Fund backs M2, the EA Funds request shrinks to M3 and M4 (USD 56,000).

## Defensibility, stated soberly

This is open-source work. It does not have a proprietary moat, and this brief does not claim one.

### What is defensible

- **Being the reference standard.** The value is a conformance suite that others use, a second implementation that proves the rule is implementable from the text, and pre-registered public results. A standard is useful because it is shared.
- **Measurement and auditability, not a secret mechanism.** `versioned_gate` gave the same results as PCA on every effect metric in phase 0. In phase 2 both had 0 unauthorized effects; their lost-work counts differ only through model behaviour *(measured)*. Anyone can build a gate that blocks the same effects. What PCA adds is a proof record that lets a reviewer decide from the record alone. In phase 0, a reviewer without authority snapshots could not decide any of 153 in-flight `versioned_gate` review items, and decided all 153 `pca` items correctly *(measured)*. With snapshots, any control's effects become reconstructable, so this edge holds only while snapshots are not kept.
- **Method.** Pre-registration committed before each run, an independent adversarial review (by a separate reviewer inside the team; no outside review yet), a deviation log, and a test suite with two ground truths. This is slow to copy well, and it is the part funders can check.

### What is not ours

PCA builds on prior work. Commit-time authorization (Santos-Grueiro) is the closest: single-use, expiring grants checked when the effect commits. PCA's binding of the approved object state by digest, and its audit proof, are an increment on that work, not a new idea. Execution-bound permits (Akarma et al.) and capability tokens (AgentCap) are related. The new part here is the benchmark: paired twins across in-flight paths, ledger-based scoring, an auditor measure, and pre-registered model results.

### How the direction was chosen

The direction was chosen with two decision tools, on four criteria: importance for the future of AI development, defensibility, impact and scale, and contribution to the field. Orion, a multi-criteria scorer, ranked an authority-change benchmark first, narrowly (5.39) *(Orion)*. cdm, an exact-lottery decision tool, committed to the PCA standard (0.656), with in-flight corrigibility as the innovation bet (0.597; expected value of perfect information 0.105) *(Orion, cdm)*. The programme combines them. These scores reflect our own inputs and are not external validation.

## Funders: verified routes

The four routes below were verified on 16 December 2026. The facts are limited to what was verified. Anything else, such as eligibility, exact forms or contacts, must be confirmed on the funder's site before applying *(open)*.

### BlueDot Impact Rapid Grants

Grants of up to USD 20,000. Applications are rolling. Fast decisions are expected but not verified *(to confirm)*. This fits a small sprint: M1, phase 3 runs on more models and a harder judge set, at USD 18,000 *(open, confirm on the funder's site before applying)*.

### EA Funds: transformative AI funding (fund name to confirm)

An earlier brief called this the "Transformative AI Fund"; whether it sits under the "Long-Term Future" fund is *to confirm*. Grants are roughly USD 10,000 to 150,000, and applications are always open. This fits the core 6 to 12 month programme: M2 to M4, or M3 and M4 if M2 is funded elsewhere *(open, confirm on the funder's site before applying)*.

### Lightcone Infrastructure's grant platform

A platform that hosts funding rounds. The name "Lightcone Commons" is *to confirm*. Its November round has closed. The next round is expected in January. This fits a later round, for M4 or for any module still unfunded *(open, confirm on the funder's site before applying; the January date is expected, not announced terms)*.

### Corrigibility Research Fund

The deadline is 31 January 2027, and applications go through Lightcone. This fits in-flight corrigibility, layer 2 of the programme, most directly: M2 *(open, confirm on the funder's site before applying)*.

### Not included

- A "Sampura Research alignment datasets" call named in an earlier brief could not be found. It is not included.
- Other names in that brief, AuTHENA, SemFW and VerifiedWork, could not be verified. They are not cited.

## Funding matrix

One row per funder. Fit is our judgement of how directly the module matches the stated purpose of the route.

| Funder | Module | Fit | Next action |
|---|---|---|---|
| BlueDot Impact Rapid Grants (≤ USD 20k, rolling) | M1 (USD 18k) | High: sized and timed for a sprint | Confirm terms; apply in December with the M1 pre-registration draft |
| Corrigibility Research Fund (deadline 31 Jan 2027, via Lightcone) | M2 (USD 48k) | High: in-flight corrigibility is its topic | Confirm amount and form; submit well before 31 Jan |
| EA Funds, transformative AI (fund name to confirm; ≈ USD 10k–150k, always open) | M3 + M4 (USD 56k), or M2–M4 (USD 104k) | Medium to high: core programme | Apply after the CRF submission, stating what is asked elsewhere |
| Lightcone grant platform (name to confirm), next round expected January | M4, or any unfunded module | Medium: depends on round focus | Watch for the January round; confirm scope when announced |

### Order of applications

1. BlueDot first: small, likely fast (to confirm), and M1 results strengthen every later application.
2. Corrigibility Research Fund before 31 January 2027, for M2.
3. EA Funds for the remainder, sized to what is still unfunded.
4. The Lightcone round in January for anything left.

Each application should say what is asked of the others, so no module is funded twice.

## Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Results do not generalise to frontier models | Claims stay narrow | M1 tests 6+ models; report failures as they are |
| Harness bugs again (as in D3, D4) | Results withdrawn | External adversarial review before each confirmatory run |
| The judge task stays too easy | No auditor measure | M1 rebuilds the set; shortcut baselines must fail |
| A simpler gate is enough | PCA adds little | Already stated; the value is the proof record and the suite |
| Others publish a standard first | Less reason to adopt PCA | Conform to it or merge; the benchmark still applies |
| Small team, one site | Slow delivery | Modules are separable; budgets are small and capped |

The largest risk is overclaiming. The evidence today is two cheap models in a synthetic world. A funder should judge this programme on whether its next results are pre-registered, reviewed and reported in full, including when they fail.

## Sources

Repository files (`vabench`, 16 December 2026) and the published work cited above.

- `README.md`, `PREREGISTRATION.md` (P1–P8, E1–E6, deviations D1–D7), `spec/PCA-v0.1.md`.
- `results/phase0.md`, `results/phase0.json`, `results/phase2.md`, `results/phase2.json`, `results/conformance-warden.json`, `results/mutation.json`, `results/mutation-warden.json`, `results/judge_baselines.json`.
- agent-warden, Archymedes-Lab/agent-warden pull request #8 (TypeScript PCA verifier, Apache-2.0).
- Santos-Grueiro, *Temporary Authority, Permanent Effects: Commit-Time Authorization for LLM Agents*, arXiv 2607.10487.
- Akarma et al., *Execution-Bound Authorization for Delegated AI Agents*, arXiv 2612.00103.
- Liu, Yu and Zhang, *Revocation Is Not Complete at Receipt*, arXiv 2610.15991. Deng et al., *Auditable Authorization for LLM Agents: Empirical Evidence Across Model, Harness, and Workflow Layers*, arXiv 2611.19237.
- Kabbinamakki Suresh and Gao, *AgentCap*, arXiv 2611.00729. Elmasry, *Authorization assurance for tool-using LLM agents*, Int. J. Inf. Secur. 25:186 (2026), doi:10.1007/s10207-026-01343-w. Canadian AI Safety Institute, *Technical Guidelines for AI Agent Containment* (2026). Funder routes in section 6, all checked on 16 December 2026.
