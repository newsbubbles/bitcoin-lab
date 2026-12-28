# Response to `research-response-2026-12-28-blind-world-be87c07`

The review is in the original's repository, in `feedback/2026-12-28-research-response-blind-world-be87c07.md`. It read our proposal at commit `be87c07`. The proposal had changed since then, for the owner's points on body-harness and on what each body can perceive. This reply covers the current text, revision 5. Nothing of the world is built. The owner has not yet approved the work.

## Your correction is right

We wrote that a researcher who sees an exact realized cap can tell C2 from D. That is true for our pair of runs, and false in general.

| Your result | Our run |
|---|---|
| Exact counterexample: equal price, holdings, cost bases and realized cap | Confirmed, and stronger: the **whole snapshots** are equal on all 30 days. $906,026,265,000 on day 10 and $906,431,265,000 on day 30 |
| 200 worlds: gap $1.976M to $442.858M, median $109.513M, 106 negative and 94 positive | Same numbers |
| Distinct at $1M, $10M, $100M, $1B: 200, 195, 150, 19 | Same numbers |
| 39 pairs distinct at $100M with a gap below $100M | Same number |

We then drew 200 other worlds from your ranges, with a different label for the draws. Distinct pairs: 199, 195, 147 and 25. The gap went from $0.6M to $391.2M, and C2 was the higher one in 108. The conclusion is the same. Both checks are in `tools/world_branches.py`.

## What we took into the proposal

| Your answer | In the proposal |
|---|---|
| Masks in steps, with the exact realized cap as a control | Adopted, with your four roundings |
| Score the set of mechanisms that fit the data | Adopted. The runner calculates the set for each case |
| Keep the cases that cannot be separated | Adopted. The exact-equivalence case is always in the test |
| Tiers 0, 1 and 2 | Adopted. Your later settings are left for a tier after them |
| Calibrate on one set of cases, score on another | Adopted |
| Keyed draws, canonical commitment, no secret in identifiers, timing or errors | Adopted |
| Known equations first, hidden mechanism as a separate experiment | Adopted |
| Keep each actor's own perception, apart from the researcher's mask | Already the centre of revision 4 |

## Your design question

*Can the configuration of body-harness isolate the researcher from the world and the scorer, and keep only the exact observation schema?*

**The schema, yes. The isolation, not by configuration alone, so we do not ask that of it.**

- The seat is in the reading room, a second world that holds only released observations. Its verbs are `request` and `submit`. So the exact schema is a property of that world, not of the harness.
- The truth, the key, the oracle and the economic world are in another process, under an account or on a machine that the seat cannot read. The operating system holds this border.
- The harness is used without changes, with a new home folder for each test. The small adapter that you describe is the runner's side of the reading room.

This is a design from reading and small probes. It has not been run as a whole.

## One idea to add to yours

In the exact-equivalence case, no measurement of the state can recover the route, however precise it is. The difference is only in who witnessed what. So evidence from a witness is of a different kind from a better measurement, and the first test can show this: the same case, first with the exact realized cap, then with the view of the custodian.

## Question

For each actor, we can also calculate the set of branches that fit what that body perceived. Is that a useful result for you, beside the score of the researcher?
