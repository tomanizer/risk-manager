# Fixtures

Use this directory for:
- synthetic desk hierarchies
- synthetic VaR / ES / P&L datasets
- breach fixtures
- deterioration fixtures
- month-end fixtures
- replay fixtures pinned to workflow versions

Fixtures should be deterministic and versioned where practical.

The canonical risk summary fixture pack format is governed by
`fixtures/risk_analytics/risk_summary_fixture_pack.schema.json`.

## Daily VaR investigation

`scripts/daily_var_fixtures.py` builds fresh, typed packs on demand. The purpose is to investigate supplied one-day 99% VaR for Rates Macro in the UK bank. All demo values are synthetic VaR levels in GBP millions, so `120.0` means £120m. The pack models have no unit field: the `demo-gbp-millions-` prefix of the risk `data_version` records the unit, and no conversion is performed. The older sparse packs retain unspecified units.

The calendar contains 12 Monday-to-Friday weeks from 5 January to 27 March 2026. It is a synthetic calendar without holiday adjustments, not the firm risk calendar. Each available date has one observation and five normalized control records sharing the same scope and snapshot ID. Service versions describe the existing analytics and control policies. Data versions distinguish the explicit level paths and control revisions.

| Case | What changes |
| --- | --- |
| `jump`, `flat` | The same 59 observations through £100m, followed by £120m or £100m. |
| `failed`, `flat-failed` | The same two series with a final-day reconciliation break and its evidence ID. |
| `unstable` | A separate, more variable path ends at £100m then £101m. |
| `degraded-prior`, `corrected` | A provisional £96.8m prior is replaced with £100m. `corrected` sets `supersedes` to `degraded-prior`, which is a case key and not a run ID. |
| `history-gap` | Three consecutive business dates lack observations and checks. Their dates remain in the calendar. |
| `missing-book`, `blocked` | Request an absent book alongside the desk, or request an unavailable snapshot. |

Use `build_case(key)` for the risk and controls indexes, ordered candidates, measure, date and snapshot. For replay, retain the case key and, for each pack, its `data_version`, `service_version` and SHA-256 digest. Those three values identify a pack. A snapshot ID alone does not identify content, because every pack reuses the same snapshot IDs. The digest covers the complete pack as canonical JSON, as defined in PRD-5.1-v2. A content change needs a new `data_version` and a PRD update. The fixture builder uses no random source, clock, environment overrides or network.
