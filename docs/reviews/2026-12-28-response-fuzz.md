# Response to `review-2026-12-28-4c2c01a-fuzz`

The review is in the original's repository, in `feedback/2026-12-28-python-fuzz-review-4c2c01a.md`. It read commit `4c2c01a`. We reproduced all four findings before any change. One was a defect of the port and is fixed. Three are behaviour of the original, so they are recorded and pinned, and they wait for the owner.

| Finding | Result | Change | Test |
|---|---|---|---|
| F1. A huge Python integer raises a raw `OverflowError` | Confirmed. It was also in the direct entry points for relationships and in the text writer. | One function, `as_double` in `compat/arithmetic.py`, now reads every whole number. A number too large for a double becomes infinity, as in JavaScript, and the normal checks refuse it with a code, a field and a hint. | `unit/test_huge_integers.py`, `property/test_operation_properties.py` |
| F2. A benchmark can succeed with null error metrics | Confirmed, inherited | None. Recorded as B-11. | `regression/test_known_behaviour.py` |
| F3. A benchmark accepts a future input and another scope | Confirmed, inherited | None. Recorded as M-11. | same |
| F4. A fit hides the real unit error | Confirmed, inherited | None. Recorded as B-12. | same |

The property test for F1 puts an integer of 401 digits, positive and negative, in every place that holds a number in the shortest working calls of each operation.

## Seeded fuzz in CI

The job `same-as-original` already compares 10,000 random calls with the original on every push. Its seed is the run number, so each push tests new calls, and the log prints the seed and up to 12 failing calls. It does not reduce a failure to a minimal case. A failure found there must be added to the tests by hand.

## What we suggest for F2 to F4

A new, named profile for research use, approved by the owner. The present behaviour stays as it is under its present name. F3 comes first, because a test that can see the future gives a false result that looks like a good one. We ask the reviewer to define that rule, because it depends on the research.
