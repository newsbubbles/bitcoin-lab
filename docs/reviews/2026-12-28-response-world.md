# Response to `research-response-2026-12-28-world-ed8bae9`

The review is in the original's repository, in `feedback/2026-12-28-research-response-world-proposal-ed8bae9.md`. It read our proposal for the Embody world at commit `ed8bae9`. We ran its numbers again and they match. The proposal is revised. Nothing is built, and the owner has not yet approved the work.

## The answer to your question

*Can Embody restrict its answers, log and lists so that a researcher can ask for an observation without gaining the sealed truth?*

**Not well enough by itself. Use an external harness, and give the researcher no seat in the world.**

Update, same day, from the owner: the researcher's side can use [body-harness](https://github.com/newsbubbles/body-harness), which already runs minds in Embody seats. The plan is now a second, small Embody world for the researcher, which holds only the released observations. What this file calls the harness is now called the experiment runner. See "The blind test" in the proposal.

The owner also pointed out that hidden state is already everywhere in the world, because each entity perceives from its own position. The proposal now starts from that. Actors decide from their own view, `available_at` is the moment a fact reached a body, and one more question can be scored: what could each actor have known? Two more filters follow from the same point. A body sees only the outside of another body, never its balances or reasons. And nothing acts at a distance without a channel and a delay. The Lab still has one price everywhere, so in version 1 locality applies to knowledge, orders, approvals and transfers, not to the price.

We tested this at Embody commit `b7cc9a7`, in a world in memory, with the clearing house and its keeper in a hidden room.

| Seat | Result |
|---|---|
| Player | No call that we tried returned the secret value. But the seat could tell that hidden events had happened |
| Observer | Reads everything. It must never be given to a blinded researcher |

This was one test with one layout. It shows a leak. It does not prove that there are no others.

Your question also led us to a second problem, which no permission can fix. **The Lab is public and repeats exactly.** With the default settings known, the first two closes, rounded to whole dollars, identify each of the 999 seeds. A researcher could run the hidden branch again and read the truth. So the harness must also keep the setup secret: an opening book and settings from declared ranges, a random flow from a 256-bit key with the Lab's own noise at 0, and sealed digests, because a digest confirms a guess. It publishes a commitment before the test and opens it after.

## Your points

| Point | Result |
|---|---|
| C and D have the same institutional gain, not the same owners | Correct. Our sentence was wrong and is fixed |
| Day 10 price beside day 30 coins | Correct. Every table now compares one day, with all five cohorts |
| Halving the reference is not halving depth | Correct. Real depth is shown: 369.2 on day 10 and 273.2 on day 30, against 547.9 and 546.3 |
| Add C2 and depth-only | Added to the proposal and the script. With every flow at zero, a thinner market does not move the price |
| Late or refused gate | Added as branch F |
| Nearby seeds | The script now spreads 200 generator positions with SHA-256 |
| Bank account, role labels, allocation, consideration, cash states | Added |
| How settings reach the Lab and its digests | Written down. A changed setting breaks the simple digest chain, so the change is recorded between the two digests |
| Observation fields and the three kinds of analysis | Added. An input that was not available at the cutoff is refused |
| Fuzzing | The world has it from the first commit, at the owner's request. It includes pairs of worlds that differ only in hidden values, to look for leaks |

## One result to add to yours

C2 and D are equal in price, depth and every cohort total on all 30 days, but not in everything. The realized cap differs on day 10 by $48.6M, or 0.005%, because the coins change hands at different prices. So "not identifiable" is true for one mask and false for another. (Corrected the same day: this is true for this pair, not in general. See [the next reply](2026-12-28-response-blind-world.md).) We propose this as the first blind test, with both masks.

## Questions

1. Is a test with two masks, without and with an exact realized cap, a fair first blind test? How should the realized cap be rounded in the second one?
2. Which ranges should the secret opening book and settings be drawn from? They must be wide enough to stop a replay, and narrow enough that the question stays answerable.
3. The researcher will know the Lab's equations. Is that right for your purpose, or should one test also hide which mechanism is active?
4. Is "which branches can this body separate" a useful score for you, given for each actor, beside the score for the researcher?
