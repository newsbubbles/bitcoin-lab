# Verification matrix

"Exact" means the same JSON text, character for character, as the original.

| Behaviour | Frozen evidence | Standard | Test |
|---|---|---|---|
| Daily trajectories, all presets × 4 seeds × 60 days, full rows | 36 | Exact | `parity/test_trajectory_parity.py` |
| Daily trajectories: presets × 9 seeds × 180 days, every parameter at both bounds, 300 random configurations, 6 stress cases | 495, a hash per day | Exact | same |
| Operations: normal, boundary and refused inputs | 254 | Exact, except cases named in declared differences | `parity/test_operation_parity.py` |
| Operation list, model description, relationship list | 3 | Exact | `parity/test_operation_parity.py` |
| HTTP and MCP requests | 25 | Exact except receipt time | `parity/test_transport_parity.py` |
| Command line runs | 9 | Exact, except D-5 | same |
| Fresh random operation calls, new ones on every push | 10,000 in CI | Exact | `tools/legacy/differential.py` |
| Conservation, custody, OTC, rotation, depth, replay, forks | Generated | The property holds | `property/test_engine_properties.py` |
| Any input gives plain JSON or a structured error | Generated | The property holds | `property/test_operation_properties.py` |
| Impossible snapshots, absurd requests, bad parameters | Every field | Refused | `unit/test_world_boundary.py`, `unit/test_refusals.py` |
| Receipts repeat and form a chain | none | The property holds | `unit/test_receipts.py` |
| Layers import downwards only | none | The property holds | `unit/test_layers.py` |
| Known defects of the original | none | Kept on purpose | `regression/test_known_behaviour.py` |
| A whole MCP session with the installed command | none | Works | `integration/test_mcp_stdio.py`, `tools/smoke.py` |
| `exp`, `log`, squares | about 7,000 | Same bits | `parity/test_compat_parity.py` |
| `pow` | 4,210 | Same bits; D-2 elsewhere | same |
| Number text, fingerprints, random draws | about 1,000 | Exact | same |
| Dates | all frozen strings | Exact for ISO; D-1 for the rest | same |
| Browser page | none | Not ported, D-4 | none |
| Unknown | `Date.parse` for ISO text outside the frozen strings; `exp` and `log` outside the sampled inputs | Expected equal, not proved | none |

The fixtures come from commit `c4fe337e033ad094a84e43df0fec814c4839bcbf`. `tests/parity/fixtures/manifest.json` records the commit, the Node version and a SHA-256 for each file. To rebuild them, run `tools/legacy/export_fixtures.mjs` against a clean checkout.
