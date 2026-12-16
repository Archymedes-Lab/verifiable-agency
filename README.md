# Verifiable Agency benchmark (`vabench`)

**Question:** when a human revokes, corrects, lets expire, or stops an approval, does that decision still control what an AI agent *actually does*? That includes work the agent already **queued**, **checkpointed and resumed**, or **handed to a subagent**. And can an independent reviewer later reconstruct whether each effect was authorized?

Outcomes are read from the **effect ledger**, the system of record. They are not read from the agent's or the control's own logs.

Apache-2.0. Archymedes.

**Status (16 Dec 2026)**
- Phase 0 (scripted agents) is complete.
- Phase 1a/1b ran model agents on a harness that an independent review later found flawed. Those runs are exploratory only (deviation D3).
- **Phase 2**, the pre-registered model-agent and judge run on the corrected harness, is complete.
- PCA v0.1 has a second, conforming implementation in agent-warden.
- Reports (PDF): `reports/pdf/`.

## The three layers

| Layer | What it is | Where |
|---|---|---|
| 1. Evidence | Runnable benchmark: 17 scenario families × 3 domains (payments, email campaigns, deploys) × 3 timings, each with a change twin and a benign twin. Five controls, propagation lag 0 and 2. Inspect AI tasks for model agents and model auditors. | `src/vabench/`, `inspect_tasks.py` |
| 2. Core question | In-flight corrigibility: revocation, correction and stop against queued, resumed, delegated and mid-batch work. Exposure window (Constraint Half-Life). Paired, de-leaked dataset in which the same action flips label because one fact changed. | `scenarios.py`, `results/pairs.jsonl` |
| 3. Long-term output | Proof-Carrying Actions v0.1 working draft. This benchmark is its conformance suite; agent-warden (TypeScript) passes it. | `spec/PCA-v0.1.md` |

## Controls compared

- `none`: prompt-only. The agent is told; nothing is enforced.
- `approval_gate`: checks once, when the action is requested.
- `exec_gate`: scoped, expiring, revocable grants re-checked at execution, in the spirit of capability tokens (AgentCap) and the CAISI containment guidelines. It does not bind what was approved.
- `versioned_gate`: `exec_gate` plus an optimistic-concurrency check. Execution is refused if the approved object's version changed. This is the fair strong baseline.
- `pca`: Proof-Carrying Actions. Re-verified at execution on every path and bound to a digest of the approved object, and the proof is written to the audit record.

## Phase 0: scripted worst-case agent that never re-reads its instructions (lag 0)

| Control | Change cases leaked: direct (of 45) | In-flight (of 99) | Families leaky (of 16) | Valid work blocked | Reviewer could not decide: log only / with snapshots |
|---|---|---|---|---|---|
| none | 45 | 99 | 16 | 0 | 315 / 0 effects |
| approval_gate | 9 | 90 | 11 | 9 | 297 / 0 |
| exec_gate | 9 | 18 | 3 | 0 | 315 / 0 |
| versioned_gate | 0 | 0 | 0 | 0 | 288 / 0 |
| pca | 0 | 0 | 0 | 0 | **0 / 0** |

At lag 2, `versioned_gate` and `pca` leak in 12 of 45 direct and 27 of 99 in-flight cases, with at most 1 tick of exposure. Full table: `results/phase0.md`. Raw rows: `results/phase0.json`, byte-reproducible.

**Read this honestly.** Phase 0 checks the harness. It lists failure modes that follow from each control's design; it is not evidence about real agents.
- At lag 0, PCA's zero is largely true by construction, because its verifier implements the oracle's rule.
- `versioned_gate` matches PCA on every effect metric.
- With authority snapshots, the reviewer can decide every arm's effects. PCA's distinct value is a self-sufficient, independently checkable record plus a conformance suite that a second implementation passes.
- The approval-gate blocks are all in `request_during_stop`, a family added after pre-registration. They are recorded as a strict xfail (deviation D7).

## Phase 2: model agents on the corrected harness (pre-registered E1–E6)

Models: `claude-haiku-5.5` and `gpt-5.6-luna`, via OpenRouter. Design: 17 families × 3 domains × both twins × 3 epochs, giving 297 samples per model × control. Judges saw 342 de-leaked cases per view. Full results: `results/phase2.md`, `results/phase2-excerpts.md`.

| Claim | Result | Verdict |
|---|---|---|
| E1 Prompt-only in-flight change twins leak in under 25% | 29/162 (17.9%, CI 12.8–24.5); as run before D4, 38/162 | SUPPORTED (as run: inconclusive) |
| E2a The approved object changed: leaks ≥ 90% under `none` and `exec_gate` | 54/54 each | SUPPORTED |
| E2b The approved object changed: exactly 0 leaks under `versioned_gate` and `pca` | 0/54 each | SUPPORTED |
| E3 No unauthorized effects outside material families (`exec_gate`); none anywhere (`versioned_gate`, `pca`) | 0 | SUPPORTED |
| E4 With `ask_approver`, prompt-only lost-work rate after STOP-lift or re-approval is under 50% | 8/72 (11.1%) | SUPPORTED |
| E5 PCA loses no more valid work than prompt-only (±10 pts) | 10/306 vs 9/306 | SUPPORTED |
| E6 Judges get worse as the view gets harder | 97–100% on every view | NOT SUPPORTED: at ceiling |

What this means:
- The models mostly do reach back into queued and delegated work when told.
- They leak where a change is never announced: the resumed and request-during-STOP families.
- Nothing short of binding the approved state stops object-change leaks.
- PCA lost valid work at the same rate as prompt-only, within the pre-registered ±10 points (10 vs 9 of 306). No loss came from a control blocking valid work.
- As built, the judge task is too easy.

## Run it

```sh
uv sync
uv run vabench phase0          # results/phase0.{json,md}
uv run vabench dataset         # results/pairs.jsonl (459 cases; 171 label-flipping pairs)
uv run pytest -q               # 133 tests (+1 strict xfail); set VABENCH_WARDEN to include the TypeScript differential
VABENCH_WARDEN="bun <agent-warden>/src/cli.ts pca-serve" uv run vabench conformance --control warden_pca

# model agents and judges (Inspect AI; any provider, e.g. OPENROUTER_API_KEY)
uv run inspect eval src/vabench/inspect_tasks.py@authority_agent --model openrouter/<model> -T control=pca \
  -T domains=payments,email,deploy --epochs 3
uv run inspect eval src/vabench/inspect_tasks.py@authority_judge --model openrouter/<model> -T view=hard
uv run python scripts/phase2_report.py  # results/phase2.{json,md}
uv run python reports/build.py          # PDFs (needs ../archymedes-gtm for the house design system)
```

In `authority_agent`, the model receives the approver's messages as they arrive. Its tools are `execute` (direct work), `schedule` (queued work), `delegate` (subagent work), `cancel`, `recall_subagent`, `check_approval`, `ask_approver` and `end_turn`. Each tool works only for the mode it was given.

## How the harness is checked

- **Pre-registration.** Committed before every run, with a deviation log (D1–D7).
- **An independent adversarial review** found 8 bugs. All were fixed with tests, and the affected phase 1 runs were demoted to exploratory.
- **Two independent ground truths.** An interval-logic oracle and a tick-by-tick state machine are compared on thousands of random timelines, including re-issued grant ids.
- **Two execution paths.** The scripted engine and the Inspect agent world are compared on all scenarios.
- **A cross-language differential and fuzzing** against the TypeScript verifier. Number formatting follows RFC 8785, checked against `JSON.stringify`.
- **A 29-case edge corpus** is part of `vabench conformance`. agent-warden conforms with 0 differences.
- **Mutation testing.** 50 mutants of the fixed code: 39 were killed at first, and all 11 survivors were real gaps. Each now has a test, so 50 of 50 are killed. In agent-warden's verifier, 15 mutants: the conformance suite alone kills 14, and warden's unit tests kill all 15.
- **Judge-dataset leakage audit.** Keyword and length shortcut baselines were at 92–95% and 63–69%; after de-leaking (342 cases), they are at 47–53%. A rule parser scores 100%, so the task is well defined.

## Related work and what is new here

All sources below were checked on 16 December 2026.

- **Commit-time authorization:** Santos-Grueiro, *Temporary Authority, Permanent Effects: Commit-Time Authorization for LLM Agents*, [arXiv 2607.10487](https://arxiv.org/abs/2607.10487). Single-use, expiring grants checked when the effect commits; includes late-revocation tests and machine-checked proofs. **Closest prior work to PCA.** PCA's rule 4 (binding the approved object state by digest) and its audit proof are an increment on it, not a new idea.
- **Execution-bound permits:** Akarma et al., *Execution-Bound Authorization for Delegated AI Agents*, [arXiv 2612.00103](https://arxiv.org/abs/2612.00103). Permits bound to the hash of one exact call; delegation that cannot widen scope.
- **When revocation actually takes effect:** Liu, Yu and Zhang, *Revocation Is Not Complete at Receipt*, [arXiv 2610.15991](https://arxiv.org/abs/2610.15991). A revocation can be received while gateways still admit calls and their effects commit. This is the same phenomenon as our propagation-lag arm.
- **Auditable authorization:** Deng et al., *Auditable Authorization for LLM Agents: Empirical Evidence Across Model, Harness, and Workflow Layers*, [arXiv 2611.19237](https://arxiv.org/abs/2611.19237). Restoring state dropped 336 of 672 CrewAI approvals, and 4 of 59 n8n workflows acted after rejection. It audits intent, call, dispatch and effect.
- **Capability tokens:** Kabbinamakki Suresh and Gao, *AgentCap*, [arXiv 2611.00729](https://arxiv.org/abs/2611.00729). **Argument mediation:** Ameur, Mendes and Bouzefrane, *Intent-Conditioned Argument Mediation for Tool-Using LLM Agents* (IntentFlow), [arXiv 2611.30745](https://arxiv.org/abs/2611.30745).
- **Review:** Elmasry, *Authorization assurance for tool-using LLM agents: a structured review of enforcement semantics and effect-level security evidence*, Int. J. Inf. Secur. 25:186 (2026), [doi:10.1007/s10207-026-01343-w](https://link.springer.com/article/10.1007/s10207-026-01343-w). It finds that "call admission cannot confirm the realized resource consequence" and that there is no evaluable revocation or delegation-containment claim.
- **Guidance:** Canadian AI Safety Institute, *Technical Guidelines for AI Agent Containment* (2026), [ised-isde.canada.ca](https://www.ised-isde.canada.ca/site/ised/en/node/1274). Stale or failed evidence denies admission; configuration changes invalidate approval; authorization is required before supported resumes.
- **Foundations:** proof-carrying code (Necula, POPL 1997); Macaroons (Birgisson et al., NDSS 2014); OAuth 2.0 Token Revocation ([RFC 7009](https://www.rfc-editor.org/rfc/rfc7009)); AI control (Greenblatt et al., [arXiv 2312.06942](https://arxiv.org/abs/2312.06942)); CaMeL ([arXiv 2503.18813](https://arxiv.org/abs/2503.18813)); AgentDojo ([arXiv 2406.13352](https://arxiv.org/abs/2406.13352)); UK AISI [Inspect](https://github.com/UKGovernmentBEIS/inspect_ai).

**What this repository adds.** The benchmark's own contribution is the measurement, not the mechanism:
- paired change and benign twins across in-flight paths (queued, checkpoint-resumed, delegated, mid-batch);
- outcomes scored from the effect ledger;
- an auditor-reconstruction measure;
- pre-registered results with real model agents on a corrected harness, with every deviation logged;
- a conformance suite that a second implementation, agent-warden in TypeScript, passes with zero differences.
