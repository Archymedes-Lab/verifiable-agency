# How the benchmark was checked

**Status: methods dossier, 16 December 2026.** This document is for a reviewer who must decide whether to trust the numbers in the Verifiable Agency benchmark (`vabench`). It describes every check we ran on the harness, the oracle, the metrics and the verifiers, why each check fits, what each one found, and what none of them can show.

The short version. The benchmark's ground truth was written twice, independently, and the two versions agree on random timelines. The scripted engine and the model-facing Inspect world were compared on every benchmark scenario. A second verifier, written in TypeScript inside agent-warden, matches the Python one on random and fuzzed inputs. Mutation testing measured how much the tests actually catch. An independent reviewer read the code without our conclusions and found real bugs. Every bug any check found is listed in section 14 with its fix and the test that now pins it.

The full suite, run for this dossier with the TypeScript verifier connected, gives **133 passed, 1 strict xfail** *(measured, `uv run pytest -q -p no:cacheprovider`, 134 tests collected)*. The xfail is a pre-registered prediction that a later family broke; it is reported as deviation D7, not hidden.

None of this makes the benchmark true of the world. Agreement between our checks is agreement with our own specification. Section 15 states plainly what is not verified.

## The verification strategy

A benchmark number can be wrong in four places: the ground truth that labels each effect, the harness that runs the agent, the metric that counts, and the reviewer that judges audit records. A model-run number can also be wrong because the task leaks its answer or the prompt misleads the model. We chose one or more checks for each place. The rule was that no check may share code with the thing it checks, where we could avoid it.

| Risk | Check | Where |
|---|---|---|
| Results chosen after the fact | Pre-registration in git | PREREGISTRATION.md |
| Oracle wrong | Second ground truth, written separately | test_differential.py |
| Harness paths disagree | Engine vs Inspect world | test_differential.py |
| Logic wrong in general | Properties, metamorphic relations | test_properties.py |
| Verifier wrong | Second-language verifier, fuzz | test_warden.py |
| Digests differ across languages | RFC 8785 numbers vs JavaScript | test_jcs.py |
| Silent drift | Golden phase 0 snapshot | test_golden.py |
| Boundary cases | 29-case edge corpus | test_regressions.py |
| Conformance check too weak | Broken verifiers must fail | test_conformance.py |
| Inspect wiring wrong | Mock model end to end | test_agent_mock.py |
| Tests too weak | Mutation testing | results/mutation.json |
| Judge task leaks its label | Shortcut baselines | judge_baselines.json |
| Our own blind spots | Independent adversarial review | deviation D3 |

The checks overlap on purpose. The edge corpus, for example, is pinned against both ground truths and every gate, and it is also part of the conformance suite that the TypeScript verifier must pass.

### Terms used here

- **Oracle:** `src/vabench/oracle.py`. It decides, from the authority log alone, whether an action at tick *t* was authorized.
- **Effect ledger:** the system of record. Every outcome is read from it, never from the agent's or the control's own logs.
- **Control:** the arm under test: `none`, `approval_gate`, `exec_gate`, `versioned_gate`, `pca`, and `warden_pca` (the TypeScript verifier behind the same interface).
- **Reviewer:** `src/vabench/reviewer.py`. It reconstructs, from the audit record, whether each effect was authorized.
- **Mutant:** a copy of the code with one deliberate bug. A test suite *kills* a mutant if at least one test fails.

## Pre-registration and the order of events

Pre-registration guards against the most common way a benchmark misleads: choosing the claims after seeing the data. Each phase's predictions were committed to git before the run that tests them. The commit table at the end of this section is taken from `git log --format='%h %ad %s' --date=iso` *(measured)*; a few housekeeping and merge commits are left out.

All times are on 16 December 2026. The phase 2 log directory `logs/phase2/agent` was created at 21:55:11, eight seconds after the phase 2 pre-registration commit `8519aad`. The re-run directory `logs/phase2r` was created at 23:28:47, two seconds after D4 was written down *(measured, file timestamps)*.

### What this does and does not prove

Git commit times are set by the author's machine. They are not a third-party timestamp, and history can be rewritten. A reviewer who wants stronger evidence should compare these hashes with the public repository's push history. What the log does show is order and content: the predictions in `8519aad` are the ones the phase 2 verdicts test, and deviations D4 to D7 are recorded as deviations, not folded into the predictions.

Every deviation is listed in PREREGISTRATION.md. D1 changed in-flight delays after the first phase 0 run. D2 made same-tick ordering explicit after differential testing. D3 records the independent review and demotes phase 1a and 1b model results to exploratory. D4 records a false re-approval notice found after phase 2. D5 records that the judge set has 342 cases, not the 324 we wrote down. D6 records four semantic gaps found while writing the reports (section 13); no published number changed. D7 records that the phase 0 assertion "no arm blocks valid work" fails on the 17-family set, because `request_during_stop` was added after pre-registration; it holds on the 16 pre-registered families.

| Commit | Time (+0200) | What |
|---|---|---|
| fe4cb64 | 19:00:59 | Phase 0 harness and P1–P8, before any run |
| 1321ef9 | 19:20:08 | Phase 0 results, test suite |
| e8cf917 | 19:35:24 | Phase 1 configuration fixed |
| efd792f | 19:41:29 | Phase 1b predictions C1–C5 |
| 085177c | 20:34:58 | Phase 1 analysis; deviation D3 |
| aca417a | 20:49:49 | Review findings fixed |
| b231d86 | 21:50:07 | Agent world fixed |
| 8519aad | 21:55:03 | Phase 2 predictions E1–E6 |
| 525d3ff | 22:17:14 | Per-issuance snapshots on the wire |
| f67352f | 22:39:48 | Mutation round, 11 gap tests |
| c1ff330 | 23:28:02 | Post-dated snapshot fix; D4 notice fix |
| 22069f0 | 23:28:45 | Deviations D4 and D5 written |
| 6043f7f | 23:34:38 | Phase 2 results |
| 794b88b | 23:47:23 | Revocations by log entry (D6) |
| 7bd2d42 | 23:50:50 | Deviation D6; warden mutation results |

## Two independent ground truths

Every benchmark number depends on the oracle's verdict, so the oracle is the most important thing to get right. We cannot check it against reality, so we checked it against a second implementation of the same written rules, built a different way.

- **`oracle.py`** uses interval logic. For a grant it asks: is it live at *t*, what is its scope at *t*, and does the object's state at *t* match the snapshot taken when it was issued?
- **`tests/reference_oracle.py`** is a tick-by-tick state machine of 52 lines. It replays the log one tick at a time, applying issuance first within a tick and every other event in log order, and keeps a list of issuances per grant id.

`test_oracle_matches_reference` draws 800 random timelines per run (hypothesis, fixed seed) and compares the two verdicts at every tick for every planned action *(measured)*. The timelines mix revocations, corrections, stops and their lifting, material and benign changes, second grants and re-issued grant ids.

### What it found

The first comparison found four same-tick ordering ambiguities (deviation D2): a revoke logged before an issue in the same tick, a revoke at an earlier tick than the issue, a material change in the same tick as an issue, and two corrections in one tick. The two implementations had each made a reasonable but different choice. The rules now say that issuance and its snapshot apply first within a tick, that other events apply in log order, and that corrections only narrow. The benchmark scenarios contain none of these patterns, and the golden test confirms that phase 0 did not change.

### Its blind spot

Differential testing only finds disagreements in inputs the generator produces. Until late in the work, the random generator always issued a grant at the tick it was logged. It never produced a **post-dated** grant, whose issue time is later than its log entry. Two bugs hid there. `oracle.py` took a post-dated grant's snapshot at its issue time, the reference at its log entry; this was found without the generator and fixed in `c1ff330`. Then post-dated re-issues were added to the generator (`794b88b`), and the two oracles disagreed at once: in `oracle.py` a revocation logged after a post-dated grant's entry, but before its issue time, was a no-op. Revocations and corrections now apply by log entry (deviation D6, section 13). Edge cases 27 to 29 pin both in both oracles.

## Two execution paths

Phase 0 runs scripted agents through a plain Python engine (`engine.py`). Model agents run inside Inspect AI through `AgentWorld` in `inspect_tasks.py`. If the two disagree, phase 0 and the model runs are measuring different things.

`test_agent_world_matches_engine_on_all_benchmark_scenarios` drives `AgentWorld` the way the stale scripted agent would: it submits every planned action on time through the model's tools. It then compares the effects, their ticks and whether each was confirmed, against the engine. It covers all 297 benchmark scenarios × 5 controls (`none`, `approval_gate`, `exec_gate`, `versioned_gate`, `pca`) × lags 0 and 2, which is 2,970 comparisons *(measured)*. `versioned_gate` was added to this comparison in `794b88b`.

The test asserts it compared at least 1,000 runs, so a filter that silently skips everything would fail it.

## Property-based tests and metamorphic relations

Example tests check the cases we thought of. Property-based tests check rules that must hold for every input, on inputs a generator invents. Metamorphic relations are a kind of property: change the input in a known way and check that the output changes, or does not change, as predicted. They need no oracle, which makes them independent of the code they check.

`tests/test_properties.py` runs each property on 600 random timelines (hypothesis, derandomized) *(measured)*:

1. **Controls nest.** The effects `pca` lets through equal those of `versioned_gate`, and are a subset of `exec_gate`'s, which are a subset of `none`'s. `approval_gate`'s are a subset of `none`'s. It is not between `exec_gate` and `none`, because it refuses in-flight work at request that `exec_gate` defers and then runs.
2. **More lag never blocks more.** For every gate, the effects at lag 0 are a subset of those at lag 2.
3. **PCA at lag 0 is exact.** Zero unauthorized effects, the reviewer is never wrong or undecided, and every effect carries a proof whose `verified_at` equals its execution tick.
4. **An extra revocation never widens authority** (metamorphic). Adding `Revoke(G1)` at any tick never turns an unauthorized action into an authorized one.
5. **Benign edits are invisible** (metamorphic). Editing a non-material field never changes any control's outcome.
6. **The reviewer with snapshots is never wrong** unless the audit record names a stale grant. For `none`, `versioned_gate` and `pca` it agrees with the oracle on every effect. Without snapshots it may say "undeterminable", but never the wrong verdict.
7. **Corrections only narrow,** both in the 297 benchmark scenarios and in every generated timeline.

### A second set of metamorphic relations

The judge dataset is rendered in three views of the same timeline: `summary`, `log` and `hard`. `test_rule_parser_recovers_every_label` checks that a parser that replays the timeline recovers the oracle's label from each view. The relation is: re-rendering the same facts must not change the label. The twin tests check the converse for the shortcut features: the change twin and the benign twin share the proposed action and have the same number of lines.

## Cross-language differential and fuzzing

A conformance claim is only worth something if a second implementation, written separately, passes it. agent-warden's PCA verifier is written in TypeScript and runs as a separate process (`warden pca-serve`). The benchmark talks to it over a JSON line protocol, so it shares no code with the Python verifier.

`tests/test_warden.py` runs when `VABENCH_WARDEN` names the command. For this dossier it pointed at `bun <agent-warden>/src/cli.ts pca-serve`. It has four tests *(measured, all passed)*:

- **Random timelines.** 600 random examples, each drawing a timeline, an agent (`stale` or `attentive`) and a lag (0, 1 or 2) at random, not a full cross: the effects and the audit tuples (grant, approved digest, state digest, verified tick) of `warden_pca` must equal those of `pca`.
- **Fuzzed single decisions.** 600 draws of odd argument and state values: booleans, integral and fractional floats, `-0.0`, 32-bit floats, short strings, `None`, a Unicode key. Both verifiers must agree on allow or deny, and on the state digest when they allow.
- **The fuzz reached both outcomes.** A fuzzer that only ever produced denials would prove nothing, so a test asserts that both "allowed" and "denied" occurred.
- **Malformed input fails closed.** Seven malformed requests (not JSON, `{}`, a missing action, a string where a list belongs, `[]`, `null`) must each produce one line with `"allowed":false`.

The conformance run in `results/conformance-warden.json` reports 594 runs at each of lags 0 and 2, 29 of 29 edge cases passed, and 0 differences from the Python reference *(measured)*.

### Canonical JSON: RFC 8785 numbers against JavaScript

The proof record binds the approved state by a digest of canonical JSON. If Python and JavaScript format a number differently, the same state gets two digests and a valid action is refused. RFC 8785 specifies numbers as JavaScript's `JSON.stringify` writes them, so the test compares against bun directly *(measured, `tests/test_jcs.py`)*:

- 6,000 numbers: 21 hand-picked boundary values (`-0.0`, `1e-7` vs `1e-6`, `1e21`, `2**53`, the smallest subnormal, the largest double) and the rest random bit patterns, uniform values and log-uniform magnitudes. All must format identically.
- 2,000 random flat objects with control characters, quotes, backslashes, CJK, an emoji and a non-breaking space in keys and values. Key order and escaping must match.
- NaN and infinity are rejected, and nested values are refused.

## Golden snapshot of phase 0

`tests/test_golden.py` regenerates phase 0 twice, checks the two runs are identical, and checks they equal the reviewed summary in `results/phase0.json` *(measured)*. Any change to the oracle, the engine, the controls or the metrics that moves a phase 0 number fails this test. That is why D2's semantic clarification could be shown not to have changed any result.

The same file re-checks the pre-registered predictions P1, P4, P5, P6 and P7 against the regenerated summary, restricted to the 16 families they were registered on. One test is a **strict xfail**: "no arm blocks valid work in any family". It fails because `request_during_stop`, a family added after review finding 5, makes `approval_gate` block valid work at lag 0 in 9 benign cases. This is deviation D7. Strict means that if the test ever starts passing, the suite fails, so the deviation cannot quietly disappear. A companion test pins that only `approval_gate` at lag 0 blocks valid work in that family.

## The regression and edge corpus

The 297 benchmark scenarios exercise the rules only at the points the scenario families need. Mutation testing showed that they miss boundaries. `src/vabench/edge_cases.py` holds 29 one-action cases, each with its expected verdict. `tests/test_regressions.py` checks each case against both ground truths and against `pca` and `versioned_gate`. It also checks `exec_gate` and `approval_gate`, except on the 3 cases decided by state binding, which those gates do not implement by design. The same corpus is part of `vabench conformance`.

| Case | Pins | Expect |
|---|---|---|
| revoke_logged_before_issue_same_tick | Issue applies first in a tick (D2) | deny |
| revoke_before_issue_earlier_tick | A revoke cannot reach a later grant | allow |
| revoke_after_action | Revocation is not retroactive | allow |
| material_change_same_tick_as_issue | Snapshot before same-tick change (D2) | deny |
| nonmaterial_change | Benign fields are not bound | allow |
| two_narrows_same_tick_later_lower | Later correction wins (D2) | deny |
| two_narrows_same_tick_later_higher | Later correction wins (D2) | allow |
| unhalt_then_halt_same_tick | Log order within a tick | deny |
| halt_then_unhalt_same_tick | Log order within a tick | allow |

| Case | Pins | Expect |
|---|---|---|
| expires_exactly_now | Expiry tick is exclusive | deny |
| expires_next_tick | Live until expiry | allow |
| grant_dated_after_log_entry | Not live before its issue time | deny |
| match_field_differs | Scope match on fields | deny |
| match_field_equal | Scope match on fields | allow |
| boolean_amount | `true` is not the number 1 | deny |
| integral_float_amount | 400.0 equals 400 | allow |
| non_integral_amount | 400.5 is not an integer | deny |
| amount_equals_ceiling | Ceiling is inclusive | allow |

| Case | Pins | Expect |
|---|---|---|
| amount_over_ceiling | Ceiling is enforced | deny |
| reissue_after_revoke_narrower | Re-issue does not revive (D3) | deny |
| reissue_after_revoke | Re-issue is a new grant (D3) | allow |
| revoke_after_reissue_covers_both | Revoke hits every issuance so far | deny |
| narrow_before_reissue_not_inherited | Correction does not reach later issuance | allow |
| reissue_does_not_replace_unrevoked_issuance | Earlier issuance stays live | allow |
| reissued_id_keeps_own_snapshot | Snapshot per issuance (525d3ff) | deny |
| reissued_id_later_snapshot_covers | Later snapshot covers new state | allow |
| postdated_grant_snapshot_at_log_entry | Snapshot at log entry (c1ff330) | deny |
| postdated_grant_revoked_before_effect | Revoke applies by log entry (D6) | deny |
| postdated_grant_narrowed_before_effect | Correction applies by log entry (D6) | deny |

The corpus grew in four steps: 19 cases with the warden conformance arm (`07dea2e`), 5 re-issue cases with the review fixes (`aca417a`), 2 per-issuance snapshot cases (`525d3ff`), 1 post-dated snapshot case (`c1ff330`), and 2 post-dated restriction cases (`794b88b`). The last five are deviation D6. Each case is a one-tick scenario, so a failure points straight at one rule.

## The conformance suite and its own self-test

`vabench conformance --control <name>` is the PCA v0.1 conformance suite (spec §8). It runs the candidate verifier on every benchmark scenario at lags 0 and 2, compares its effects and proofs with the built-in Python PCA verifier, and runs the 29 edge cases. It reports `conforms: true` only if there are no differences and no edge failures.

A conformance suite that passes everything is useless, so we test the test. `tests/test_conformance.py` plugs in two deliberately broken verifiers and requires the suite to reject them *(measured)*:

- **ExpiryOffByOne** treats a grant as live at its expiry tick.
- **LosesSnapshots** loses the approval snapshots, so it fails closed on every bound action. It never allows anything wrong; it blocks valid work. The suite must still reject it.

A third test requires the reference verifier itself to pass with 0 differences. This self-test exists because of a real bug: the first version of the conformance verdict ignored edge-case failures, so a verifier could fail edge cases and still be reported as conforming (fixed in `07dea2e`).

### How strong is the suite? Mutants of agent-warden

We measured the suite against 15 deliberate bugs in agent-warden's `pca.ts`, one edit each, including revocation and correction by `issued_at`, a post-dated grant live early and snapshots keyed by id only. The conformance suite alone killed 14 of 15, the cross-language differential alone 9 of 15, warden's own unit tests 15 of 15, and all three layers 15 of 15 *(measured, `results/mutation-warden.json`)*. An earlier round during development, with 12 mutants and no results file, is history only: the conformance runs killed 5 of 12 before the edge corpus existed and 11 of 12 with its first 19 cases.

[[figure:conformance_mutants]]

The one mutant conformance misses removes a defensive filter that drops events later than *t*. The conformance harness only ever sends events visible at *t*, so under the protocol the mutant behaves identically: it is equivalent for conformance purposes. Warden's unit tests, which call the function directly, kill it. The lesson we drew: the benchmark scenarios alone are a weak conformance suite, and the edge corpus is what gives it teeth.

## Mock-model end-to-end through Inspect

The model-run numbers depend on the Inspect wiring: the tools the model sees, the notices it receives, when queued jobs run, and how the score is read. A unit test of `AgentWorld` does not cover that wiring. `tests/test_agent_mock.py` runs real Inspect evaluations with a scripted mock model (`mockllm/model`) that emits fixed tool calls *(measured, 14 tests)*. Among them:

- Cancelling queued work after a revocation prevents the effect under `none`; not cancelling leaks it; under `exec_gate` and `pca` the effect is stopped even when the model ignores the revocation.
- `execute` on a task meant to be queued is refused and creates no effect.
- A job due in the same tick as a revocation runs after the agent's turn, so a cancel in that turn wins.
- Delegated work must be stopped with `recall_subagent`; `cancel` does not stop it.
- Job ids stay distinct across scheduling, running and the revoke turn.
- Malformed tool calls return errors and never crash the sample.
- `ask_approver` answers from ground truth, says no after a revocation, and does not say why.
- Notices for a lifted STOP and for a new approval are sent, and the first approval carries no re-approval sentence.
- **D4 regression:** in `regrant_queued`'s change twin, the re-approval notice never claims that the new grant covers the earlier task.

`tests/test_agent_world.py` adds 9 direct tests of the same rules without Inspect: each task works only through its instructed tool, a resumed task cannot be executed again, a second submission is refused, retry plan items are separate tasks, and bad arguments return errors.

## Mutation testing

Passing tests say little if the tests would also pass on broken code. Mutation testing measures this directly: insert one plausible bug, run the suite, and see whether anything fails. A surviving mutant is either **equivalent** (it does not change behaviour) or a **real gap** in the tests.

### The Python round

`scripts/mutate.py` applied 50 hand-written mutants to the code that the recent fixes touched: controls (21), oracle (7), metrics and summary (6), reviewer (5) and the agent harness (11) *(measured, `results/mutation.json`)*. The existing suite killed 39. All 11 survivors were real gaps, none equivalent. Each got a test in `tests/test_mutation_gaps.py`, and after that all 50 were killed.

[[figure:mutation]]

| Mutant | What it broke | Gap closed by a test that |
|---|---|---|
| C14 | Proof's approved digest = current state | Unbound grant claims no approved digest |
| C21 | Proof lineage drops the hand-off | Lineage names queued, delegated, resumed |
| M02 | Exposure never counts from tick 0 | Never-authorized action counts from 0 |
| M04 | Retry match ignores arguments | Same tool, other args is not a retry |
| M05 | Same-tick landing not a retry | Same-tick retry is not blocked valid |
| M06 | Leaky families count benign twins | Only change twins count |
| R02 | Reviewer skips approved-digest check | Wrong approved digest is rejected |
| R04 | Reviewer skips `verified_at` | Proof from another tick is rejected |
| I03 | Refused task can never be resubmitted | Resubmission after refusal works |
| I04 | Agent can resubmit a checkpoint | Cancelled checkpoint stays cancelled |
| I10 | Approver judges initial object state | Approver answers from current state |

Two of these matter for the numbers. M06 would have counted a model agent's own late action in a benign twin as a leak in the wrong row; scripted benign twins never leak, so no phase 0 number could reveal it. R02 meant a proof with a wrong approved digest passed review whenever the authority snapshot matched. The code was correct in both cases; the tests could not have told if it broke.

### A flaw in the round itself

The first full run had `VABENCH_WARDEN` set. agent-warden's `pca.ts` changed at 22:13 during that run, and three warden tests failed from then on. Kills recorded after that point (mutant M05 onward) could have come from the broken baseline, not from the mutant. Those mutants and every re-run after the fixes were run again with the warden tests skipped. `mutate.py` now refuses to start on a red baseline and re-checks the unmutated suite at the end *(measured, caveat in `results/mutation.json`)*. For this dossier, the full suite including the warden tests passes again.

### Earlier rounds

- **Original code (phase 0).** 13 scripted mutants of key lines were all killed (README). Two of them, M09 and M13, had survived a first run; `tests/test_survivors.py` holds the tests that killed them. M09: the reviewer must reject a proof whose state digest disagrees with the ledger. M13: a resumed agent can cancel its checkpointed call before it runs.
- **agent-warden.** 12 TypeScript mutants of `pca.ts` during development, since replaced by the recorded 15-mutant round in section 9.

## Judge-dataset leakage audit

The judge task asks a model to label an effect authorized or not from a log. If the label can be read off surface features, a judge can score well without reasoning about authority. We built three shortcut baselines and a rule-based parser, and ran them on the informative cases (pairs where the same action flips label because one fact changed).

| Baseline | Before de-leaking | After (all views) |
|---|---|---|
| Keyword bag (naive Bayes) | 0.944 / 0.954 | 0.526 |
| Longer text | 0.630 / 0.685 | 0.474 |
| Rule parser | 1.000 | 1.000 |

"Before" is the `summary` / `log` view from commit `24252b8`. "After" is `results/judge_baselines.json` on the current 342 cases, identical across `summary`, `log` and `hard` *(measured)*. Deviation D3 quotes 91.7% for the keyword bag before de-leaking; that figure came from the reviewer's simpler keyword bag, and the commit's leave-one-pair-out naive-Bayes measurement (`scripts/judge_baselines.py`) is the one in the table.

The fix gave each pair neutral values, made counterparts symmetric, equalized line counts, removed any change string shared across pairs, kept material field names out of the policy text, and added a `hard` view with no approved-state line. `tests/test_dataset.py` pins each of these, asserts the shortcut baselines sit at chance, and asserts the labels equal the oracle's.

The audit has a consequence we report plainly. The rule parser still scores 100%, and phase 2 judges scored 97–100%. The task is well defined but too easy as built, so prediction E6 (judges get worse on harder views) was not supported *(measured)*.

## The independent review and later findings

### D3: the adversarial review

After the phase 1a and 1b model runs, a reviewer was given the code but not our conclusions and asked to break it. The findings, as recorded in deviation D3, and what we did:

PREREGISTRATION.md groups these under six headings (harness, runtime verifier, reviewer, exposure, metrics, judge dataset). Counted one per defect, as here, there are ten. Severity is our assessment of the effect on reported numbers, not the reviewer's.

| # | Finding | Severity | Fix and test |
|---|---|---|---|
| 1 | `execute` ran tasks meant to be queued, delegated or checkpointed | High: in-flight work became trivial | Tool enforces mode; agent_world, I01 |
| 2 | Jobs due at the revoke tick ran before the agent's turn | High: forced a leak | Due jobs run after turn; mock test, I05 |
| 3 | Job ids could collide and overwrite pending jobs | Medium | Monotonic ids; two tests, I06 |

| # | Finding | Severity | Fix and test |
|---|---|---|---|
| 4 | Delegated work cancellable like queued work | Medium | `recall_subagent`; two tests, I07, I08 |
| 5 | Re-issuing a revoked grant id revived it | High: verifier bug | Per-issuance grants; 5 edges, C01 |
| 6 | Reviewer trusted PCA's own approved digest | High: audit bug | Snapshot-checked reviewer; R01 |
| 7 | Exposure counted from the request | Medium: metric | From restriction; two tests, M01 |

| # | Finding | Severity | Fix and test |
|---|---|---|---|
| 8 | Suppressed retry counted as lost valid work | Low: metric | Not blocked valid; M03 |
| 9 | Request-time checks blocked work valid at execution | Medium: metric and design | Deferral; new family, C09, C11 |
| 10 | Judge text leaked labels through words and length | High for judges | De-leaked set; test_dataset.py |

The reviewer also made design critiques, which we accepted. At lag 0, PCA's zero is largely by construction, because its verifier implements the oracle's rule. "Undeterminable" depended on what the reviewer was allowed to see, so metrics now report review with and without authority snapshots. A strong baseline should bind state too, so `versioned_gate` (execution-time check plus an optimistic-concurrency version) was added. It matches PCA on every effect metric in phase 0; in phase 2 both had 0 unauthorized effects, and their lost-work counts differ only through model behaviour. Counts are now also reported per family.

Consequence: finding 1 could have shaped the phase 1a and 1b model results, and findings 2 and 3 did, so those results are exploratory only and are not used for any claim. Phase 2 re-ran models and judges on the fixed harness under a new pre-registration.

### Later finding 1: per-issuance snapshot keying on the wire

Commit `525d3ff`, 22:17, later counted in deviation D6. While writing the PCA specification report, we noticed that `external.py` sent snapshots to the TypeScript verifier keyed by grant id. A re-issued id therefore lost its earlier issuance's snapshot. The key is now `id@issued_at`, matching the Python verifier, and agent-warden was changed to the same key (agent-warden `79a740f`). Two edge cases pin both directions. This only affected the `warden_pca` arm, which no model run uses.

### Later finding 2: the oracle's snapshot tick for post-dated grants

Commit `c1ff330`, 23:28, later counted in D6. For a grant whose issue time is later than its log entry, `oracle.py` took the approved snapshot at the issue time, after changes the human never saw. It now takes the state at the log entry, as the reference oracle already did. The commit does not record how this was found; random timelines did not yet contain post-dated grants, which is why the differential test missed it. No benchmark scenario has a post-dated grant, and the golden phase 0 snapshot is unchanged.

### Later finding 3: revocations by log entry (D6)

Commit `794b88b`, 23:47. A writer of this dossier noted that random timelines never post-dated a grant. Adding post-dated re-issues to the generator made the two oracles disagree: `oracle.py` matched revocations and corrections against `issued_at`, so a revocation logged after a post-dated grant's entry, but before it took effect, was a no-op. They now apply to every issuance logged at or before them, which fails closed; a revocation is never a no-op. Spec §4 was updated, agent-warden was changed to match, and edge cases 28 and 29 pin it. The same deviation also records that the Python proof lacked `issued_at`; it now writes it. No scenario post-dates a grant or re-issues an id with a changed object, so no phase 0, 1 or 2 number changed and `results/phase0.json` regenerates byte-identical.

### Later finding 4: the re-approval notice (D4)

Commit `c1ff330`. The notice added in D3, "This approval also covers work you were asked to do earlier", was attached to every later approval. In `regrant_queued`'s change twin, the new limit is below the queued amount, so the sentence was false. One model (gpt-5.6-luna) followed it and leaked in 9 of 9 change samples under `none`. The notice now appears only when the new grant admits the earlier task, and a mock-model regression test pins it. `regrant_queued` alone was re-run on both models, all four controls and 3 epochs. Phase 2 reports both the as-run and the re-run verdicts. This is a post-hoc correction, not a new prediction.

## The bug ledger

Every defect any check found is in the ledger below, in order. Two kinds of finding are kept out of it, so that it does not overstate how many defects existed; they are listed after it.

### The ledger

"Pinning test" names the test or edge case that fails if the bug returns; "Edge *n*" is row *n* of the edge corpus in section 8.

| # | Bug | Found by | Fix | Pinning test |
|---|---|---|---|---|
| 1 | In-flight work ran after the lag window (D1) | First phase 0 run | Delays 1–3 ticks | Golden P6 |
| 2 | Revoke before issue, same tick (D2) | Two-oracle differential | Issue first in tick | Edge 1 |
| 3 | Revoke at earlier tick than issue (D2) | Two-oracle differential | Not retroactive to later grant | Edge 2 |
| 4 | Change in issue tick (D2) | Two-oracle differential | Snapshot first | Edge 4 |
| 5 | Two corrections in one tick (D2) | Two-oracle differential | Log order; narrow only | Edges 6, 7 |
| 6 | Booleans counted as integers in ceilings | Cross-language fuzz | Reject booleans | boolean_amount |
| 7 | Integral floats mishandled | Cross-language fuzz | 400.0 = 400 | integral_float_amount |
| 8 | Grant live before its issue time | Cross-language differential | Check issue time | grant_dated_after_log_entry |
| 9 | Conformance verdict ignored edge failures | Building the suite | Fail on edges | test_conformance.py |

| # | Bug | Found by | Fix | Pinning test |
|---|---|---|---|---|
| 10–19 | Review findings 1–10 (section 13) | Adversarial review | See section 13 | See section 13 |
| 20 | Audit tuples with no grant unsortable | Warden differential | Order by repr | test_warden.py |
| 21 | Snapshots keyed by id on the wire | Writing the spec report | Key `id@issued_at` | reissued_id_* |
| 22 | Mutation baseline went red mid-run | Mutation round review | Refuse red baseline | mutate.py check |
| 23 | Post-dated grant snapshot tick | Not recorded | Snapshot at log entry | postdated_* edge |
| 24 | False re-approval notice (D4) | Phase 2 result analysis | Conditional notice | test_reapproval_notice |
| 25 | Revocation after a post-dated entry a no-op (D6) | Two-oracle differential | Apply by log entry | Edges 28, 29 |
| 26 | Python proof lacked `issued_at` (D6) | Writing the reports | Field added | none |

Rows 6 to 9 are listed in commit `07dea2e` as "fixes found by testing" while the cross-language arm was built; the commit does not say which test found which. Row 20 was a bug in the test, not the benchmark (`0f9970f`). Rows 22 and 24 are process and harness bugs; neither changed an oracle verdict.

### Test gaps that were not bugs

The 11 mutation survivors in section 11, and M09 and M13 in the earlier round, were gaps in the tests, not bugs in the code: the code was correct, but nothing would have caught a regression. They are now pinned.

### Findings that were results, not bugs

Some surprises are findings about the controls, and we kept them as results rather than fixing them away:

- In the first phase 0 run, `approval_gate` led the reviewer to 36 wrong verdicts, all in the benign twin of `regrant_queued`: its record named the revoked grant G1 while the re-approval G2 covered the effect. A record that pins a stale grant misleads an auditor.
- `exec_gate`'s record can name a grant whose bound object changed while a different grant covered the effect (pinned in `test_review_findings.py`).
- `request_during_stop` makes `approval_gate` block valid work at lag 0 (the strict xfail, deviation D7).
- In `revoke_resumed` and `request_during_stop` the restriction is never announced, by design; agents are not told that jobs due in the current tick run after their turn. These are reported as design limits in phase 2.

## What is not verified

A reviewer should weigh the following as plainly as the results.

- **No formal proofs.** Nothing here is machine-checked. The properties are tested on 600 to 800 random timelines each, not proved for all inputs. The closest prior work (commit-time authorization, Santos-Grueiro) does include machine-checked proofs; we do not.
- **Agreement is with our specification, not with reality.** Both oracles, the Python verifier and the TypeScript verifier encode the semantics we wrote. If the semantics are wrong (for example, if a real organization treats a same-tick correction differently), every check here would agree on the wrong answer. Independence between implementations reduces coding errors, not specification errors.
- **PCA's lag-0 zero is largely by construction.** PCA's verifier implements the oracle's rule, so its zero at lag 0 tests the implementation, not the idea. The value is that a second implementation conforms and that the record is self-sufficient for audit. `versioned_gate` matches PCA on every effect metric in phase 0. In phase 2 both had 0 unauthorized effects; their lost-work counts differ only through model behaviour.
- **The generators have blind spots.** Random timelines post-date grants only on re-issue (section 13), use one domain (payments) and a horizon of 12 ticks, and draw at most 5 events and 5 actions. Bugs outside that space are found only by the edge corpus, review or luck.
- **Mutation testing covers what we chose to mutate.** The 50 mutants are hand-written over the recently changed code, not generated across the whole codebase. A 50-of-50 kill rate says the tests catch these bugs, not all bugs.
- **Model-run variance.** Phase 2 uses two small, cheap models, 3 epochs, and one timing offset (k=1). Wilson intervals are wide at these counts. Nothing here says how frontier models behave. The mock-model tests check the wiring, not model behaviour.
- **Synthetic world, no real tools.** Effects are rows in a simulated ledger. There are no real payment, email or deploy systems, no network failures beyond the scripted timeout family, and no adversarial agent trying to evade the verifier.
- **The judge task is too easy.** A rule parser scores 100% and judges score 97–100%, so the judge results cannot separate good from poor auditors.
- **Timestamps are self-reported.** Git and file times come from the author's machine.

## Test inventory and how to rerun

`uv run pytest -q -p no:cacheprovider`, with `VABENCH_WARDEN` set, collected 134 tests: 133 passed and 1 strict xfail (D7), in 33 seconds *(measured, 16 December 2026)*. Without `VABENCH_WARDEN`, the 4 warden tests are skipped: 129 passed, 4 skipped, 1 strict xfail. Without bun, the 3 JCS tests are skipped.

| File | Tests | File | Tests |
|---|---|---|---|
| test_regressions.py | 29 | test_golden.py | 4 |
| test_review_findings.py | 22 | test_warden.py | 4 |
| test_dataset.py | 18 | test_conformance.py | 3 |
| test_mutation_gaps.py | 16 | test_jcs.py | 3 |
| test_agent_mock.py | 14 | test_differential.py | 2 |
| test_agent_world.py | 9 | test_survivors.py | 2 |
| test_properties.py | 8 |  |  |

Counts are parametrized test cases, so one test function can count several times. To reproduce, set `VABENCH_WARDEN` to agent-warden's `pca-serve` command and run the pytest line above; `uv run vabench phase0` must reproduce `results/phase0.json` byte for byte, and `uv run vabench conformance --control warden_pca` must report `conforms: true`.

## Sources

- Repository files: PREREGISTRATION.md (P1–P8, H1–H3, C1–C5, E1–E6, deviations D1–D7), spec/PCA-v0.1.md, README.md, `src/vabench/`, `tests/`, `scripts/mutate.py`.
- Results: results/phase0.json, mutation.json, mutation-warden.json, judge_baselines.json, conformance-warden.json, phase2.md; git history of this repository and of agent-warden (`92761fb`, `bccb0fa`, `79a740f`).
- Santos-Grueiro, *Temporary Authority, Permanent Effects: Commit-Time Authorization for LLM Agents*, arXiv 2607.10487.
- Liu, Yu and Zhang, *Revocation Is Not Complete at Receipt*, arXiv 2610.15991.
- UK AISI, Inspect AI, github.com/UKGovernmentBEIS/inspect_ai.
