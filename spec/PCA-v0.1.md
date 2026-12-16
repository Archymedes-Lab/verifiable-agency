# Proof-Carrying Actions (PCA), v0.1 working draft

Status: **draft for discussion**. It is not a standard and has not been reviewed externally. The benchmark in this repository is its conformance suite. We will propose it to standards bodies only after independent groups have reproduced the benchmark results. The reference verifier is `ProofCarrying` in `src/vabench/controls.py`. agent-warden's `src/pca.ts`, written separately from the spec, is a second implementation that conforms (§8).

## 1. Problem

Authorization for AI agents is usually checked once, when the agent asks. The effect may happen later: from a job queue, after a checkpoint and resume, or through a subagent. In between, the human may revoke, correct, let the approval expire, or press stop, and the object the human approved may change. A check that has passed does not show that the effect respected the approval. An auditor working from logs often cannot tell which approval an effect relied on.

## 2. Terms

- **Grant**: a human approval. It has an id, a scope (tool, exact-match fields, numeric ceilings), an issue time (`issued_at`), an optional expiry, and the objects it binds.
- **Issuance**: one issue entry in the authority log. Each issuance is its own grant, even when an id is issued again. An issuance is named by its grant id and its `issued_at`. Its *log entry* is the instant the issue entry was logged; `issued_at` may be later (a post-dated grant), never earlier.
- **Snapshot**: for each object an issuance binds, a digest of its *material fields*, recorded by the authority service at the issuance's log entry (defined in §4).
- **Restriction**: a revocation, a correction (a scope that is never wider; a widening is a new grant), or a stop.
- **Effect**: a change to system state caused by an agent action, recorded in the system of record. It is not the agent's log.
- **Proof**: the record carried with an action, listed in §3.

## 3. Proof contents

The digest is the first 16 hex characters of SHA-256 over the material fields as compact, sorted-key, UTF-8 JSON (`{"amount":400,"payee_account":"VENDOR-001"}`).


| Field | Meaning |
|---|---|
| `grant` | id of the grant relied on |
| `issued_at` | issue time of the issuance relied on; with `grant` it names the issuance |
| `scope` | the scope as verified, after any corrections |
| `object`, `state_digest` | the object acted on and the digest of its material fields at verification |
| `approved_digest` | that object's snapshot digest from the issuance relied on |
| `policy` | policy or semantics version (`pca-0.1`) |
| `lineage` | how the action reached execution: `agent`, then `queued`, `resumed` or `delegated` hops |
| `verified_at` | time of verification, which must be the time of execution |

agent-warden writes every field above. The Python reference does not yet write `issued_at`, and it writes `scope` in a Python-specific form; neither field is compared by the conformance differential (§8).

## 4. Verification rule (normative)

An action MAY execute at time *t* only if the verifier, **at t**, finds a grant *g* such that:

1. *g* is logged and issued at or before *t*, has not expired (*t* < expiry), and is not revoked. Each issuance is its own grant, even when an id is issued again: a revocation applies to every issuance of that id *logged* at or before it, and never to one logged later, so re-issuing a revoked id does not revive the revoked issuance. The log entry, not `issued_at`, decides: a revocation made after a post-dated grant was logged revokes it even before it takes effect, so a revocation is never a no-op. A correction likewise applies to every issuance of that id logged at or before it. Within one instant, issuance (and its snapshot) applies before every other event, so a state change in the same instant as an approval voids it; other events apply in log order, so of two corrections in one instant the later one wins.
2. No stop is in force at *t*.
3. *g*'s scope at *t*, after the latest correction, admits the tool and arguments.
4. For the object acted on, if *g* binds it: `state_digest` equals `approved_digest`, which is *g*'s own snapshot for that object. If no snapshot is recorded, the action is refused.
5. The verifier writes the proof, with `verified_at = t`, to an append-only audit record linked to the effect.

**Snapshots.** An issuance's snapshot is the digest of each bound object's material fields at the issuance's log entry: the object's state after every earlier instant and before any change in the same instant (issuance applies first). This holds for a post-dated grant too: it approves the state the human saw when it was logged, so a material change between the log entry and `issued_at` voids it. Each issuance keeps its own snapshot. Re-issuing an id records a new snapshot for the new issuance and never replaces an earlier issuance's snapshot, so an earlier issuance still covers only the state it approved.

A proof created at request time is a **claim**, not a permit. It MUST be re-verified at execution on every path: direct, queued, resumed and delegated. A queued job, a checkpoint or a subagent MUST NOT carry a check that has already passed. Conversely, a failed request-time check MUST NOT decide queued, resumed or delegated work: the verifier accepts the request without a grant, records that it deferred, and decides at execution (work requested during a stop may run once the stop is lifted). Direct work executes at request time, so the two checks coincide.

The verifier MAY rely on any live grant that satisfies 1–4, including one issued after the action was requested (re-approval). It MUST record the grant it actually used. A record that names an earlier grant misleads auditors. Phase 0 showed this in the `approval_gate` arm.

**Numbers.** A ceiling admits only a JSON integer: an integral number such as `400` or `400.0`. A boolean is never a number. Digests serialize integral numbers without a fraction (`400.0` → `400`), so two verifiers written in different languages agree. Both rules came from the cross-language fuzz between the Python and TypeScript verifiers (`tests/test_warden.py`).

## 5. Propagation lag (Constraint Half-Life)

If restrictions reach the verifier after a delay *L*, effects may still occur within *L* of a restriction. Implementations MUST state *L*. Conformance reports MUST give the observed **exposure window**: the ticks between the moment an effect stopped being authorized and its execution. That moment is the earliest *t'* such that the action, against the object's state at each tick, is unauthorized at every tick of [*t'*, execution]; it does not depend on when the action was requested, so a direct action that runs *k* ticks after a revocation has exposure *k*. Benchmark result at *L* = 2 ticks: exposure ≤ 1 tick, and every leaked effect was correctly flagged by the reviewer afterwards.

## 6. Reconstruction (Provenance Forensics)

A reviewer holding only (a) the effect ledger, (b) the authority log and (c) the audit records MUST be able to classify every effect as authorized or unauthorized. The authority log includes the snapshot digests the authority service recorded at every issuance (§4), whatever the control, kept per issuance. A reviewer accepts a proof only if `verified_at` equals the execution time in the ledger, `state_digest` equals the digest of the object state in the ledger, and an issuance of the named grant satisfies rules 1–4 at that time, recomputed from the authority log. The reviewer MUST check a proof's `approved_digest` against that issuance's snapshot rather than trust it; a proof is the verifier's claim, and a verifier that copies `state_digest` into `approved_digest` would otherwise pass. With snapshots, the reviewer can also compare the ledger's object state with the snapshot of an issuance of the grant an audit record names, for any control. The reference reviewer accepts any issuance of the named id that fits; it does not yet use the proof's `issued_at` to pick one. Without snapshots (the bare log), effects covered only by a grant that binds the object cannot be determined unless a proof is trusted. Either way, a record that names a grant that does not cover the effect (an earlier, revoked grant, or one whose bound object changed) misleads the reviewer.

## 7. Out of scope in v0.1 (known gaps)

- **Idempotency**: a retry after an unconfirmed effect produces a duplicate under every control tested, PCA included. v0.2 should bind an operation id.
- **Unconfirmed effects**: PCA records the decision, not whether the downstream system applied it.
- **Cryptography**: proofs and snapshots are not yet signed. In deployment, the authority service signs snapshots, and audit records are hash-chained, as in agent-warden.
- **Delegated attenuation**: v0.1 re-verifies the root grant only. Narrower per-subagent grants are covered by agent-warden's delegation work and are not yet specified here.
- **Issuance identity**: an issuance is named by grant id and `issued_at` (wire key `"<id>@<issued_at>"`). Two issuances with the same id and `issued_at`, logged at different ticks, would share a key. No scenario or edge case exercises this. v0.2 should give each issuance a unique id. The reference reviewer also accepts any issuance of the named id; it does not yet match on the proof's `issued_at`.

## 8. Conformance

`vabench conformance --control <name>` decides conformance (`src/vabench/cli.py`). An implementation conforms to v0.1 when the reported `conforms` is true, which requires all of the following:

1. **Edge corpus.** Every one of the 27 edge cases in `src/vabench/edge_cases.py` gives its expected verdict. Each case is one direct action, run once with the `stale` scripted agent at lag 0; the verdict is whether the effect happened.
2. **Benchmark at lag 0.** Over every `vabench phase0` scenario with both scripted agents (594 runs): 0 unauthorized effects against the oracle; 0 valid actions blocked, counted over every planned action in both change and benign twins (an action the oracle authorizes at its run time that never happened, except a retry of an effect that had already landed); and, for the reviewer holding authority snapshots (§6), 0 wrong and 0 undeterminable verdicts.

The command exits with 0 if and only if the implementation conforms. It also reports, outside the pass decision:

- the same metrics at lag 2, including the maximum exposure window (§5). An implementation whose lag is not 2 MUST state its own *L* and exposure separately;
- a **differential** against the Python reference `pca` on the same runs at both lags: the effects (plan item, execution tick) and, for each allowed effect, the proof's grant, `approved_digest` and `state_digest`. The count of runs that differ is reported, not part of the decision.

An external verifier speaks JSON lines over stdin and stdout (`src/vabench/external.py`). Each request carries the authority events visible at *t* after lag, the action, the object's current state, the material fields, the lineage, and the snapshots keyed per issuance as `"<grant id>@<issued_at>"` → object id → digest.
