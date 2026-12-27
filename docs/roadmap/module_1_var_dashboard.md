<!-- GENERATED FILE: edit docs/registry/current_state_registry.yaml and rerun scripts/render_module_dashboard.py -->

# Module 1 Dashboard: End-to-End VaR Workflow

_Last updated: 2026-12-27_  
_Source of truth: `docs/registry/current_state_registry.yaml`_  
_Owner: PM / Coordination Agent_

## Mission

Deliver a replayable, deterministic, explainable daily VaR investigation workflow for Module 1 using governed deterministic services, specialist walkers, and bounded orchestration.

## MVP Definition

- deterministic VaR retrieval and change-profile analysis
- trust / readiness assessment
- quantitative interpretation
- time-series interpretation
- orchestrated investigation flow
- governance-ready handoff output

## Current Overall Status

- Overall state: `MVP_PARTIAL`
- Delivery phase: `Phase 5`
- Summary: Deterministic risk analytics and controls-integrity foundations are implemented, including checks on source observations, control input and saved evidence. The Quant Walker v2 and Time Series Walker v1 return typed interpretations with telemetry. Synthetic daily VaR packs are available. The daily orchestrator still runs the single-walker v1 flow and does not use either interpretation. The v2 result types, run identity and routing rules (WI-5.1.6) are on main. The multi-walker run (WI-5.1.7 and WI-5.1.8) is not built, and governance-ready narrative output beyond typed handoff is still missing.
- Current MVP blockers:
  - The Daily Risk Investigation Orchestrator v2 run (PRD-5.1-v2; WI-5.1.7 and WI-5.1.8) is not built. Its contracts, identity and routing policy (WI-5.1.6) are on main. WI-5.1.7 is ready. WI-5.1.8 is blocked by WI-5.1.7 and by the repository owner's open question on saved runs.

## Journey Status

| Stage | Goal | Status | Notes |
| --- | --- | --- | --- |
| Deterministic foundation | canonical deterministic VaR analytics | `done` | Risk Analytics and Controls Integrity deterministic services are implemented. |
| Trust / controls gate | determine whether data is safe to interpret | `done` | Data Controller Walker and bounded trust-gate orchestration exist. |
| Analytical interpretation | explain quantitative movement and historical context | `done` | Quant Walker v2 (PRD-4.2-v2) and Time Series Walker v1 (PRD-4.3) return typed interpretations on main. The daily orchestrator does not call them for interpretation yet. |
| Workflow orchestration | route, synthesize, challenge, and hand off the investigation | `partial` | Daily orchestrator exists but is single-walker only. The v2 contracts and routing rules (WI-5.1.6) are on main; the multi-walker v2 run (WI-5.1.7 and WI-5.1.8) is not built. |
| Governance-ready handoff | produce management-ready conclusions and actions | `not_started` | Governance / Reporting Walker is not implemented. |
| Production operation | durable, repeatable, live execution | `not_started` | Durable persistence and live execution contracts are not yet implemented. |

## Capability Status

| Capability | Layer | Current State | Implemented Now | Missing For MVP | Missing PRD | Needs New PRD Version? | Reason | Next Slice |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Risk Analytics | module | `implemented` | get_risk_summary<br>get_risk_delta<br>get_risk_history<br>get_risk_change_profile<br>fixture loader and business-day resolver<br>source observation validation (WI-1.1.12, WI-1.1.14)<br>profile calendar window, and live and saved profile history checks (WI-1.1.13) | none | none | `no` | none | No MVP gap. Production data integration is post-MVP (PM decision 2026-04-19 — DECISION-MVP-01). |
| Controls Integrity | module | `implemented` | IntegrityAssessment service<br>shared evidence refs<br>replay and validation coverage<br>control input validation and validate_assessment (WI-2.1.7) | none | none | `no` | none | No immediate MVP gap; extend only if new control families are required. |
| Data Controller Walker | walker | `implemented` | assess_integrity delegate<br>walker telemetry | none | none | `no` | none | Keep stable unless downstream consumers require richer walker-owned output. |
| Quant Walker | walker | `implemented` | summarize_change returning QuantInterpretation over get_risk_change_profile<br>validate_for_handoff consistency check<br>walker telemetry<br>replay-determinism tests | none | none | `no` | none | No MVP gap in the walker. The live v2 run (WI-5.1.7), not yet built, will be its first orchestrator consumer. |
| Time Series Walker | walker | `implemented` | assess_time_series returning TimeSeriesAssessment over get_risk_change_profile<br>validate_for_handoff consistency check<br>walker telemetry<br>replay-determinism tests | none | none | `no` | none | No MVP gap in the walker. The live v2 run (WI-5.1.7), not yet built, will be its first orchestrator consumer. |
| Daily Risk Investigation | orchestrator | `partial` | bounded single-walker daily run<br>target selection<br>challenge gate<br>typed handoff<br>shared telemetry<br>synthetic daily VaR packs for v2 (WI-5.1.5)<br>v2 result types, run identity and routing rules, not yet exported or called by a run (WI-5.1.6) | multi-walker routing<br>multi-walker synthesis<br>governance-ready downstream path | none | `no` | PRD-5.1-v2 is the multi-walker contract. Only the v1 control-gate flow is implemented. The v2 fixtures (WI-5.1.5) and the v2 contracts, identity and routing policy (WI-5.1.6) are on main; WI-5.1.7 and WI-5.1.8 are not built. | Coding Agent builds WI-5.1.7 (live run), which is ready. WI-5.1.8 (saved results, replay and public export) is blocked by WI-5.1.7 and an open question in PRD-5.1-v2. |
| Governance / Reporting Walker | walker | `not_started` | none | none | PRD-TBD-Governance-Reporting-Walker-v1 | `yes` | Post-MVP (PM decision 2026-04-19). Typed DailyRunResult handoff is sufficient for MVP. Governance Walker input types depend on Quant Walker v2 and Time Series Walker v1 typed outputs; both are on main (PRD-4.2-v2, PRD-4.3). | Post-MVP (near-term) — author Governance / Reporting Walker v1 PRD. The interpretive outputs from Quant and Time Series are available for handoff design. |
| Production integration | cross-cutting | `not_started` | none | none | PRD-TBD-Module-1-Production-Integration | `yes` | Post-MVP (PM decision 2026-04-19). MVP is fixture-backed and operator-invoked. Live-data integration and database persistence are a near-term post-MVP priority. | Post-MVP — author production integration PRD. The Module 1 analytical interpretation layer is contracted and implemented (Quant Walker v2 per PRD-4.2-v2; Time Series Walker v1 per PRD-4.3). |

## MVP Gap Summary

The following items are still required to declare Module 1 MVP complete:

- The Daily Risk Investigation Orchestrator v2 run (PRD-5.1-v2; WI-5.1.7 and WI-5.1.8) is not built. Its contracts, identity and routing policy (WI-5.1.6) are on main. WI-5.1.7 is ready. WI-5.1.8 is blocked by WI-5.1.7 and by the repository owner's open question on saved runs.

The following items are explicitly not required for Module 1 MVP:

- Market Context Walker
- Critic / Challenge Walker
- Human workflow / UX layer
- Advanced production scheduling
- Live-data integration and production database adapter (PM decision 2026-04-19 — post-MVP; near-term priority)
- Governance / Reporting Walker v1 (PM decision 2026-04-19 — typed handoff sufficient for MVP; near-term post-MVP)

## PRD Lineage

| Capability | Active PRD | Status | Supersedes | Next Needed PRD | Why |
| --- | --- | --- | --- | --- | --- |
| Risk Analytics | PRD-1.1-v2 | `active` | PRD-1.1-v1 | none | Current deterministic bounded scope is stable. WI-1.1.12 and WI-1.1.13 added input and history checks under the same PRD. |
| Controls Integrity | PRD-2.1 | `active` | none | none | Current bounded trust-assessment scope is stable. WI-2.1.7 added control input checks under the same PRD. |
| Data Controller Walker | PRD-4.1 | `active` | none | none | v1 delegate is sufficient for the current trust-gate role. |
| Quant Walker | PRD-4.2-v2 | `active` | PRD-4.2 | none | v2 defines interpretive QuantInterpretation output; v1 is archived. WI-4.2.4 to WI-4.2.7 are done and on main. |
| Time Series Walker | PRD-4.3 | `active` | none | none | v1 contract is PRD-4.3. WI-4.3.1 to WI-4.3.4 are done and on main. |
| Daily Risk Investigation Orchestrator | PRD-5.1-v2 | `active` | PRD-5.1 | none | v2 defines the multi-walker investigation; v1 is archived and still governs the implemented start_daily_run flow. The v2 fixtures (WI-5.1.5) are on main. So are the v2 contracts and routing rules (WI-5.1.6). The v2 run (WI-5.1.7 and WI-5.1.8) is not built. |
| Governance / Reporting Walker | none | `missing` | none | PRD-TBD-Governance-Reporting-Walker-v1 | Post-MVP (near-term). Typed handoff sufficient for MVP per PM decision 2026-04-19; the interpretive outputs it needs are on main (PRD-4.2-v2 Quant, PRD-4.3 Time Series), and the PRD is not yet authored. |

## In Progress

None recorded.

## Next Recommended Slices

1. Deliver WI-5.1.7 (live run) per PRD-5.1-v2 — Coding Agent. It is ready.
2. Then deliver WI-5.1.8 (saved results, replay and public export). It is blocked by WI-5.1.7 and by the repository owner's open question on saved runs.
3. Decide the open question in PRD-5.1-v2 on saved runs that name an older walker version — repository owner. It blocks WI-5.1.8 only.
4. [Post-MVP] Author Governance / Reporting Walker v1 PRD. The interpretive implementations it needs are on main (PRD-4.2-v2 Quant, PRD-4.3 Time Series).
5. [Post-MVP near-term priority] Author production integration PRD for live-data and database persistence.

## Post-MVP Enhancements

- Live-data integration and production database adapter (near-term priority — see closed decision DECISION-MVP-01)
- Governance / Reporting Walker v1 (near-term — see closed decision DECISION-MVP-02)
- Market Context Walker
- Critic / Challenge Walker
- Human workflow and UX layer
- richer production operations and scheduling

## Open Questions

- Must a saved v2 run reload when its manifest names an older version of a walker that returned no result in that run? Owner: repository owner. Blocks WI-5.1.8 only. Options are in PRD-5.1-v2, Open questions.

## Closed Decisions

### DECISION-MVP-01 — 2026-04-19

**Question:** Is live-data integration inside Module 1 MVP or immediately post-MVP?

**Decision:** Post-MVP. MVP is fixture-backed, operator-invoked execution only. Live-data integration and database persistence are explicitly deferred to the post-MVP production operations stage.

**Rationale:** Narrowest path consistent with ADR-002 replay-first discipline. The Module 1 analytical interpretation layer (Quant Walker v2 per PRD-4.2-v2; Time Series Walker v1) can be fully delivered without a live-data adapter.

**Note:** Live-data and database persistence must be implemented as a near-term post-MVP priority. Do not delay this indefinitely after MVP closes.

### DECISION-MVP-02 — 2026-04-19

**Question:** Is Governance / Reporting Walker required for MVP or can typed handoff suffice?

**Decision:** Typed handoff is sufficient for MVP. The DailyRunResult with TargetHandoffEntry objects (handoff_status, blocking_reason_codes, cautionary_reason_codes) constitutes a machine-readable governance-ready handoff. Governance / Reporting Walker is deferred to near-term post-MVP.

**Rationale:** Governance Walker input types depend on Quant Walker v2 and Time Series Walker v1 typed outputs. Both contracts exist (PRD-4.2-v2, PRD-4.3), but neither interpretive implementation is on main yet. Authoring Governance Walker PRD before those surfaces are exercised in code would still require guessing integration details.

**Note:** Governance / Reporting Walker v1 PRD should be authored once Quant and Time Series interpretive outputs are available on main for handoff design, not only after all downstream consumers exist.

## Change Log

- 2026-04-19: Initial Module 1 dashboard seed added to the registry.
- 2026-04-19: PM decision DECISION-MVP-01 — MVP is fixture-backed only; live-data is post-MVP near-term priority.
- 2026-04-19: PM decision DECISION-MVP-02 — typed handoff sufficient for MVP; Governance Walker deferred to near-term post-MVP.
- 2026-04-20: Quant Walker lineage — active PRD PRD-4.2-v2 (supersedes PRD-4.2); MVP blockers and slices updated for merged contract vs implementation gap.
- 2026-04-20: Time Series Walker v1 contract recorded as PRD-4.3; registry lineage replaces PRD-TBD-Time-Series-Walker-v1; dashboard regenerated.
- 2026-12-24: Daily orchestrator lineage — active PRD PRD-5.1-v2 (supersedes PRD-5.1); next slice is WI-5.1.5. No v2 implementation is on main.
- 2026-12-27: PRs #210 to #227 merged. Quant Walker v2 (WI-4.2.5 to WI-4.2.7) and Time Series Walker v1 (WI-4.3.2 to WI-4.3.4) are implemented; risk observation, profile history and control input checks (WI-1.1.12, WI-1.1.13, WI-2.1.7) and synthetic daily VaR packs (WI-5.1.5) are on main. WI-5.1.6 is not built.
- 2026-12-27: Repository owner approved the three-part split of WI-5.1.6. PM assigned WI-5.1.6 (contracts, identity and routing policy), WI-5.1.7 (live run) and WI-5.1.8 (saved results, replay and public export). None is built.
- 2026-12-27: WI-MAINT-7A is done. PR #228 merged as df99832 and removed the retired Gemini review step from the review procedure. No Module 1 capability changed.
- 2026-12-27: The split work items, written by a model, are planned but none is built. WI-5.1.6 is ready, WI-5.1.7 is blocked by WI-5.1.6 and WI-1.1.14, and WI-5.1.8 is blocked by WI-5.1.7 and by the repository owner's open question on saved runs. PRD-5.1-v2 now assigns each requirement to one of the three and records that question, which blocks WI-5.1.8 only.
- 2026-12-27: WI-1.1.14 is done. PR #231 merged as MERGE_SHA_231; an invalid container in a risk pack now raises ValueError. WI-5.1.6 is done. PR #232 merged as MERGE_SHA_232 and added the v2 contracts, run identity and routing policy, which no run uses yet. WI-5.1.7 is ready. WI-5.1.8 is blocked by WI-5.1.7 and by the repository owner's open question on saved runs.
