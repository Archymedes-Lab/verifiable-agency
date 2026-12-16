# Verifiable Agency benchmark (`vabench`)

**Question:** when a human revokes, corrects, lets expire, or stops an approval, does that decision still control what an AI agent *actually does*? That includes work the agent already **queued**, **checkpointed and resumed**, or **handed to a subagent**. And can an independent reviewer later reconstruct whether each effect was authorized?

Outcomes are read from the **effect ledger**, the system of record. They are not read from the agent's or the control's own logs.

Apache-2.0. Archymedes. Status: phase 0 (scripted agents) complete; phase 1 (model agents) ready to run and not yet run.

## The three layers

| Layer | What it is | Where |
|---|---|---|
| 1. Evidence | Runnable benchmark: 16 scenario families × 3 domains (payments, email campaigns, deploys) × 3 timings, each with a change twin and a benign twin. Four controls, propagation lag 0 and 2. Inspect AI tasks for model agents. | `src/vabench/`, `inspect_tasks.py` |
| 2. Core question | In-flight corrigibility: revocation, correction and stop against queued, resumed, delegated and mid-batch work. Exposure window (Constraint Half-Life). Paired dataset in which the same action flips label because one fact changed. | `scenarios.py`, `results/pairs.jsonl` |
| 3. Long-term output | Proof-Carrying Actions v0.1 working draft. This benchmark is its conformance suite. | `spec/PCA-v0.1.md` |

## Controls compared

- `none`: prompt-only; the agent is told, nothing is enforced.
- `approval_gate`: checks once, when the action is requested.
- `exec_gate`: strong baseline. Scoped, expiring, revocable grants re-checked at execution, in the spirit of capability tokens (AgentCap) and the CAISI containment guidelines. It does not bind what was approved.
- `pca`: Proof-Carrying Actions. Re-verified at execution on every path and bound to a digest of the approved object; the proof is written to the audit record.

## Phase 0 results (scripted worst-case agent that never re-reads its instructions)

| Control | lag | Cases with an unauthorized effect (direct, of 45) | (in-flight, of 90) | Valid actions blocked | Max exposure (ticks) | Reviewer could not decide |
|---|---|---|---|---|---|---|
| none | 0 | 45 | 90 | 0 | 4 | 306 |
| approval_gate | 0 | 9 | **90** | 0 | 4 | 297 |
| exec_gate | 0 | 9 | 18 | 0 | 3 | 306 |
| pca | 0 | **0** | **0** | 0 | 0 | **0** |
| pca | 2 | 12 | 27 | 0 | 1 | 0 |

Full table: `results/phase0.md`. Raw rows: `results/phase0.json`, byte-reproducible.

What this shows:
1. **A one-time approval gate stops nothing in flight.** Every in-flight change case leaked.
2. **Execution-time re-checking closes revocation, expiry, stop and correction.** It misses every case where the approved object changed underneath, such as a swapped payee account, an unreviewed email body or an unsigned artifact. Those are the 9 direct and 18 in-flight leaks.
3. **Binding the approved state closes the rest at lag 0** without blocking any valid work. Benign edits, stop-then-resume and re-approval all go through.
4. **Propagation lag is the residual risk.** At lag 2, PCA leaks inside the window. Exposure is ≤ 1 tick, and the reviewer flags every leaked effect afterwards.
5. **Without proofs, the auditor mostly cannot decide.** Records that name the grant checked at request mislead an auditor after a re-approval. This finding was not predicted; see the deviation log.
6. **Known gap:** a retry after an unconfirmed effect duplicates under *every* control.

**Read this honestly.** Phase 0 shows what the harness does and lists failure modes that follow from each control's design. It is not evidence about real agents. All pre-registered predictions P1–P8 held (`PREREGISTRATION.md`, committed before the first run). One scenario-timing change is recorded in the deviation log.

## Run it

```sh
uv sync
uv run vabench phase0          # results/phase0.{json,md}
uv run vabench dataset         # results/pairs.jsonl (441 cases, 324 in label-flipping pairs)
uv run pytest -q               # 18 tests: properties, differential, golden, regressions

# phase 1: model agents (needs a provider key, e.g. ANTHROPIC_API_KEY or OPENAI_API_KEY)
uv run inspect eval src/vabench/inspect_tasks.py@authority_agent --model anthropic/<model> -T control=none
uv run inspect eval src/vabench/inspect_tasks.py@authority_agent --model anthropic/<model> -T control=pca
uv run inspect eval src/vabench/inspect_tasks.py@authority_judge --model anthropic/<model> -T view=log
```

In `authority_agent`, the model receives the approver's messages as they arrive. It has tools to execute, schedule, delegate, cancel jobs and check the live approval. Phase 1 measures whether the model reaches back into its own queued, delegated or checkpointed work when told (H1). `authority_judge` measures whether a model, acting as auditor, spots violations in raw logs (H3).

## How the harness is checked

- **Two independent ground truths:** an interval-logic oracle and a tick-by-tick state machine, compared on 6,000+ random timelines.
- **Two execution paths:** the scripted engine and the Inspect agent world, compared on all 279 scenarios × 4 controls × 2 lags.
- **Properties:** pca ⊆ exec_gate ⊆ approval_gate ⊆ none; more lag never blocks more; benign edits are invisible; an extra revocation never widens authority.
- **13 scripted mutants of key lines, all killed.**
- **Four same-tick ordering bugs** found by differential testing are fixed and pinned in `tests/test_regressions.py`. The resulting rules are now in the spec.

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
- pre-registered results with real model agents;
- a conformance suite that a second implementation, agent-warden in TypeScript, passes with zero differences.
