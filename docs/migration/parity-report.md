# Parity report

Compared with `bitcoin-systems-lab` at commit `c4fe337e033ad094a84e43df0fec814c4839bcbf`, on Node 24.14.0.

**Result: no difference in any compared case, except the declared differences D-1 to D-5.** "The same" means the same JSON text, character for character.

| Compared | Cases | Different |
|---|---|---|
| Daily trajectories, every row | 36 | 0 |
| Daily trajectories, a hash for every day | 495 | 0 |
| Frozen operation calls | 254 | 0 |
| Published contracts | 3 | 0 |
| HTTP and MCP requests, directly and over a socket | 25 | 0 |
| Command line runs | 9 | 0 |
| Fresh random operation calls, seeds 21 and 22 | 40,000 | 0 |

There is no list of residuals, because no residual was found.

The fresh calls are not fixtures. `tools/legacy/differential.py` takes calls that work, changes them at random and asks both programs. About half were answered and half refused, and every operation except `check_invariants` gave answers. `score_forecast` is the thinnest, with 44, because most changes break its fingerprint. CI repeats this with 10,000 new calls on each push. `check_invariants` takes no input, so its one frozen case covers it.

An independent reviewer compared 64 further random trajectories (3,256 rows) at commit `31f2654` and found no difference.

## What this does not show

- Equality is tested, not proved. `exp` and `log` use the same published algorithm as the original's engine. `pow` does not (D-2).
- Fidelity to the original says nothing about real markets. The coefficients are assumptions.
- The original's defects are copied on purpose. The [audit](../audit/audit.md) lists them.

## Open limitations

- Fixes for B-1 to B-12 and extensions E-2 to E-8 wait for the owner's decision.
- The price has a floor and no ceiling. Years of constant buying end in a refused step.
- There is no cash. A caller must check that a buyer can pay.
- Neighbouring seeds are nearly the same seed (B-4). They are not independent samples.
- Service receipts for HTTP and MCP carry the original's 32-bit fingerprint, to keep the same text. Use the library or `--receipt` for SHA-256.
