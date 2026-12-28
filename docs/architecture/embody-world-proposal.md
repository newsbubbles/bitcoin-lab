# Proposal: an economic world in Embody that uses the Lab

Status: the owner approved revision 5, and version 1 is built in [bitcoin-lab-world](https://github.com/newsbubbles/bitcoin-lab-world). The text below is the design as it was approved. Version 1 follows the recommendations at the end. A body-harness seat has not yet taken the blind test.

The world is a paper simulation in its own repository. It has no market connection, no credentials and no real orders. Its results are consequences of stated assumptions. They are not forecasts, and no number in it is an estimate of the real market.

Embody facts below were read from its code and documents at commit `b7cc9a7`.

Revision 5. Revision 2 came after the [research review](https://github.com/newsbubbles/bitcoin-systems-lab/blob/main/feedback/2026-12-28-research-response-world-proposal-ed8bae9.md) and [our reply](../reviews/2026-12-28-response-world.md). The first version said that branches C and D end with the same owners. That was wrong, and it is corrected below. Revision 3 gave the scored researcher a place of its own and a mind that runs on body-harness. Revision 4 starts from what each body can perceive: its own view, the little it can see of others, and locality. Revision 5 follows the [second research review](https://github.com/newsbubbles/bitcoin-systems-lab/blob/main/feedback/2026-12-28-research-response-blind-world-be87c07.md): it corrects what an exact realized cap can prove, and sets the masks and the ranges of the blind test ([our reply](../reviews/2026-12-28-response-blind-world.md)).

## Recommendation in short

1. The Lab joins the world as an **oracle**: an outside program that answers one verb, `clear_day`, on one thing in the world, the clearing house.
2. The oracle keeps **no state**. The world sends the snapshot and the day's inputs; the oracle sends back the next snapshot and the receipt.
3. The Lab owns price, depth, futures totals and the five cohort totals. The world owns named accounts, cash, permissions, orders and settlement.
4. One world day is one Lab day, and the day has a fixed order.
5. Hidden state is not a layer that we add. Every body in the world sees only from where it stands, so each actor has its own partial view, and acts on it. It sees only the outside of others, and nothing reaches it faster than the world can carry it.
6. For a scored test, a researcher who must not see the truth sits in a **second world**, the reading room. The truth is never in that world, so there is nothing in it to hide.
7. The researcher's mind runs on [body-harness](https://github.com/newsbubbles/body-harness), which already does most of what a mind in a seat needs. We build only the experiment runner.

## Why an oracle

| Option | Result |
|---|---|
| Import the Lab in world scripts | Not possible. Embody scripts have no imports, by design. |
| A private adapter beside the engine that writes results into the world | Possible, but it needs its own permission, timeout and record rules. Embody already has these for oracles. |
| **Oracle** | The world's owner approves the verb once. Each call and answer is an event in the world's history. Replay reads the recorded answer and does not call the Lab again. |

The message sizes fit. Over 30 days, the largest next snapshot and receipt together were 3,464 characters as JSON. The default limit for answer data is 4,000. A snapshot is about 900 characters, and a call can carry 2,000. The adapter must check the size, and the oracle's grant can raise the answer limit.

Because the oracle is stateless:

- the same question always gets the same answer, so a retry after a timeout is safe
- a fork or a restored save needs nothing from the oracle except a new grant (Embody does not copy grants to a fork)
- the Lab stays independent of Embody. The adapter lives in the world's repository and imports the Lab as a normal package

The default limit is 30 calls an hour for one caller. Long experiments need a higher limit in the grant (Embody allows up to 3,600). An experiment runner can hold the world and the oracle in one process and pass the calls directly, with the same verb and the same checks.

**Settings are inputs.** The Lab snapshot holds the mechanism settings, the state and the random position. A dated change to a setting is a separate, named part of the `clear_day` request. The adapter puts it in the snapshot before the step, and the Lab's own bounds refuse a bad value. The receipt's `before_sha256` covers the changed snapshot, so on that day it does not equal the `after_sha256` of the day before. The world therefore records three things: the earlier digest, the change and the new digest. A break in the chain without a recorded change is an error.

## Who owns each number

| Number | Owner | The other side |
|---|---|---|
| Price, depth, last return, open interest, long share, realized cap, supply, random position | Lab snapshot | The world stores the snapshot whole and never edits a field in its state |
| Total BTC of each cohort: sticky, active, inst, miner, dealer | Lab snapshot | Read only |
| BTC of each named account | World | Changed only when a day settles or a world-only transfer inside one cohort settles |
| BTC of everyone else in a cohort | Nobody stores it | Always calculated: cohort total minus named accounts |
| Cash, reserved cash, orders, approvals, pledges, custody of named coins | World | The Lab has no cash and no accounts |
| Exchange balance (total) | Lab snapshot | A named deposit is sent as the day's `deposit_btc` |

Every named account belongs to exactly one cohort. The dealer is one actor that stands for the whole dealer cohort, so its coins are read from the Lab and never stored twice.

**Check at the end of each day.** For each cohort, named accounts must not hold more than the cohort. Named changes must match the receipt. Cash must balance against one visible "rest of the market" account. If a check fails, nothing in the day settles: the old snapshot stays, the request is kept, and the failure is an event with its reason.

**From orders to fills.** The Lab adds the flows of one cohort together before it clears them, so its receipt does not show who inside a cohort traded with whom. The world uses one written rule:

1. Accepted orders of one cohort are first matched against each other, at the day's execution price. This is a world transfer inside the cohort, and it is reported as such, not as a market trade.
2. Only the rest goes to the Lab.
3. If the Lab cuts the cohort's order, every named order in that cohort gets the same cut. Rounding goes to the remainder of the cohort.
4. Each order reports four amounts: requested, matched inside the cohort, executed by the Lab, not filled.

A cut can also be caused by flows that no actor sent. The report then gives the cohort total and says that the share of each cause is not known.

**What was given in return.** Every transfer of coins names it: cash, a fund share, a claim, or "none, synthetic gift". The in-kind transfer of version 1 is labelled synthetic. It is not called the creation of fund shares until the world has the shares.

**Cash has a state**: available, reserved, in transit, pledged or credited. A passive bank account holds these states and opens the funding gate. It makes no decisions. No account can go below zero, because version 1 has no lending.

## The order of one day

| Step | What happens | Owner |
|---|---|---|
| 1. Publish | Announcements dated today become visible to the actors allowed to see them | World |
| 2. Observe | Each actor reads what has reached it, with the last close that it knows. An order made today is known only where it was made | World |
| 3. Decide | Actors submit orders. The rule and the evidence used are recorded | World |
| 4. Check | An order is accepted or refused with a reason: permission, cash, coins, settlement date, approval | World |
| 5. Reduce | Accepted orders become one set of day inputs, summed in order of account id | World |
| 6. Clear | `clear_day` runs one Lab step | Lab |
| 7. Verify | The world checks the day number, the request, the digests and the checks above | World |
| 8. Settle | Fills, fees and transfers post. Later settlements are dated | World |
| 9. Close | The price is posted on the board in the square. From there it reaches each other place by that place's own channel and delay | World |

Arrival order inside a day has no effect, so two outside agents cannot win by being faster. If the oracle does not answer, the day stays open and nothing settles.

Four things that must never be mixed have four different verbs:

| Verb | Lab input | Can move the price through |
|---|---|---|
| `buy` or `sell` | `etf_usd_m`, `treasury_usd_m`, `active_usd_m`, `sticky_usd_m` | Net demand against depth |
| `transfer_in_kind` | `otc_usd_m`, with leakage set to 0 | Nothing |
| `move_custody` | `deposit_btc` | Depth only, by way of the exchange balance |
| `pledge` | None. World only | Nothing |

## What the Lab cannot express

We found these by reading the kernel against the brief's experiment. None needs a new equation, but each needs a rule in the world.

1. **A miner has no order input.** The Lab sells a fixed percentage of each day's new coins (`miner_sell_pct`). The world can set that percentage each day from the miner's decision. The percentage applies to all new coins, so the miner actor stands for the whole miner cohort. This is a change of a coefficient, not an order. A miner cannot sell more than that day's new coins, so such an order is refused.
2. **A market maker has no input.** Depth follows `reference_depth_usd_m`. The world can change that setting on a dated decision. The setting is a target: real depth moves toward it over several days. The world reports both, and never calls half the target half the depth.
3. **In-kind transfers exist only between sticky holders and institutions.** Others that cross cohorts are refused, not approximated.
4. **The final cost of a purchase is unknown when it is ordered.** A $100M order fixes the coins at the opening price, and the fill is at the average of open and close. The largest possible fill price is 1.1421 times the open. The world reserves that much cash, then returns the rest.
5. **Some flows have no actor.** Trend feedback, random flow, the hedge proxy and forced exits belong to the active cohort as a whole. The world reports them as "Lab mechanism", never as a decision by someone. Named accounts do not pay for them.
6. **Coins can run out.** The Lab then cuts purchases by one common factor. Named buyers get the same cut, and the receipt shows it.

If items 1 and 2 are not good enough, the alternative is a new Lab profile with those two inputs. That changes the Lab, so it needs the owner's approval.

## Random numbers and paired branches

- The Lab has its own random position inside the snapshot, and it draws exactly three numbers a day whatever the inputs are. Two branches from one snapshot therefore get the same market noise every day.
- Actors must not use Embody's built-in dice in this world. Those depend on the event number, so branches stop matching after the first extra event.
- Each actor's draw is instead a SHA-256 of experiment seed, stream name, actor id, day and purpose. Embody scripts have `sha256`. Changing one actor's rule then leaves every other draw as it was.
- A language model's choice is never assumed to repeat. Its order and its stated evidence are recorded, and a replay reads the record.

## First world

Seven actors, and one passive bank account. All behaviour is a simple written rule, labelled synthetic.

| Actor | Cohort | Rule in version 1 |
|---|---|---|
| Miner | miner | Chooses the share of its new coins to sell from a fixed cost and its cash |
| Long-term holder | sticky | Can agree to an in-kind transfer. Otherwise holds |
| Trader | active | A seeded small order, inside its cash and coins |
| Fund, and its authorized participant | inst | One controller, two role labels with separate permissions. Buys with cash, or takes coins in kind, only after approval |
| Custodian | none | Confirms coins before a transfer can settle. Owns nothing |
| Market maker | dealer | Changes the reference depth on a dated decision |
| Policy office | none | Announces, and opens or closes a gate. Has no market verb |

Futures accounts, lending and maturities are not in version 1. The Lab's futures totals stay in the "everyone else" part.

## Every view is partial

Embody keeps three things apart: what is true, what each body witnessed, and what it was told, which can be wrong. A whisper reaches the one it is for. A deed in a room reaches those in the room. A body's history holds only what reached that body. The world uses this in place of one public feed for all:

- **Actors decide from their own view.** The trader does not know that the fund has asked for a transfer. The miner does not see the market maker's change of depth. The custodian knows of a transfer before the market does. The rule of each actor reads only what its body has perceived.
- **Places decide who knows.** The trading floor, the custodian's office, the fund's office, the mine and the public square are separate places. What is said or posted in the square is public. An order, an approval or a refusal is known where it happens.
- **News travels.** It reaches a body when someone tells it or when it goes and looks. It can arrive late, incomplete or wrong. The world records who learned what, from whom and when.
- **The time of knowing comes from the world.** For a body, the `available_at` of a fact is the moment the fact reached that body. The world records it. We do not have to declare it by hand.

This gives a question that the first version of this proposal did not have: **what could each actor have known?** The same day has a different answer for the custodian, the trader and a visitor in the square. For each view, the scorer can say which branches it separates and which it does not. In C2 and D the prices and totals are equal, but D needs the custodian to confirm a transfer and C2 does not. So the pair is not identifiable from the square, and is identifiable from the custodian's office.

### What one body can see of another

Being in the same room is not enough to know someone. A body sees the outside of another: who it is, what it does here, what it says, and what it shows. It does not see the reasons.

| Of another actor | Visible to others |
|---|---|
| Name, role, presence in the room | Yes, in the same room |
| An order | That an order was handed over. The amount and the limit stay with the two sides |
| Cash, coins, cost basis, pledges, reserved amounts | No. Only what the actor states, and a statement can be wrong |
| Its rule, its goals, the evidence behind a decision | No |
| Whom it deals with, and what it thinks of them | No |
| A cohort's total, the target depth, the realized cap | Not visible to any body. These are values of the model. Someone in the world can publish an estimate, with its error |

Embody already hides a body's memory, goals and private relations from others. **But any other value on a body or a thing is visible unless the world marks it secret, and the details of a deed are heard in the room unless the verb keeps them back.** For this world the safe rule is the opposite. Each kind of thing has a short written list of what it shows, everything else is marked secret, and a test fails when a new value is on neither list.

### Locality

In a physical world, a thing acts only on what is near it, and news needs time to travel. Locality is a filter on top of the first two, and it applies to deeds as well as to knowledge:

- **A deed needs reach.** An order is handed over at the desk. An approval is given where the approver is. In Embody a body can act on what is in its own place, on what it holds, and on the way to the next place.
- **A distant deed needs a channel.** A telephone line, a messenger or a posted notice is a thing in the world. It has two ends, a delay, a list of who can hear it, and it can fail. Without a channel there is no effect at a distance.
- **News has an edge.** An event can change a decision only after it could have reached the one who decides. So for each decision the world can list every event that could have influenced it. All other events are excluded by the structure of the world, not by a promise.

The last point is also a tool for research. If a price moved before any news of an event could reach a trader, then that trader did not cause the move because of the event.

**What the Lab cannot do here.** The Lab has one market, with one price and one depth, and it is the same everywhere. In version 1, locality therefore applies to knowledge, orders, approvals and transfers. It does not apply to the price. Two places with two prices, and a trader who carries coins between them, need new mechanics and the owner's approval. The Lab's one-day step also sets the smallest delay that can change a trade: news that arrives after the orders of a day are closed acts on the next day.

The places are an institutional map in version 1. Embody can also give places true positions in metres, with sight, sound and walls. A physical version could then use real distances, with the same rules.

### Two ways to work as a researcher

A researcher can work in two ways:

| Way | The researcher is | What it can see | Use |
|---|---|---|---|
| Inside | A body in the economic world | What that body perceives. To learn more it must go, look and ask, and people may refuse or be wrong | To explore, and to learn which evidence is worth its cost |
| Scored | A body in the reading room | The recorded perceptions of one named body, or an exact mask | To measure, with the truth in a different world |

## The acceptance experiment

All branches start from one snapshot and one seed. All but the first carry **the same announcement text**.

| Branch | After the announcement |
|---|---|
| A. No intervention | No announcement |
| B. Words only | Nothing |
| C. Funded purchase | The fund buys $500M when the settlement gate opens |
| C2. Purchase with a matching sale | As C, and the long-term holder sells $500M on the market the same day |
| D. In kind | The fund receives $500M of coins from the long-term holder at the same gate |
| E. Purchase, thinner market | As C, and the market maker halves its reference depth |
| E0. Thinner market only | The market maker halves its reference depth. No purchase |
| F. Gate late or refused | The same order as C, but the cash or the approval comes later or never. Nothing may execute before it |

We ran the same shapes on the Lab alone, for 30 days with the default settings, seed 42, 450 new BTC a day and the gate on day 10. `uv run python tools/world_branches.py` prints all of this again. These numbers show the synthetic model only. Each value is the difference from A **on the same day**.

| Day 10 | Price | Sticky BTC | Active BTC | Institution BTC | Miner BTC | Dealer BTC | Depth ($M) |
|---|---|---|---|---|---|---|---|
| A, B | 0 | 0 | 0 | 0 | 0 | 0 | 547.9 |
| C | +0.917% | 0 | 0 | +11,115 | 0 | -11,115 | 547.9 |
| C2 | 0 | -11,115 | 0 | +11,115 | 0 | 0 | 547.9 |
| D | 0 | -11,115 | 0 | +11,115 | 0 | 0 | 547.9 |
| E | +1.317% | 0 | 0 | +11,115 | 0 | -11,115 | 369.2 |
| E0 | -0.046% | 0 | 0 | 0 | 0 | 0 | 369.2 |

| Day 30 | Price | Sticky BTC | Active BTC | Institution BTC | Miner BTC | Dealer BTC | Depth ($M) |
|---|---|---|---|---|---|---|---|
| A, B | 0 | 0 | 0 | 0 | 0 | 0 | 546.3 |
| C | +0.952% | 0 | +442 | +11,115 | 0 | -11,557 | 546.3 |
| C2 | 0 | -11,115 | 0 | +11,115 | 0 | 0 | 546.3 |
| D | 0 | -11,115 | 0 | +11,115 | 0 | 0 | 546.3 |
| E | +0.838% | 0 | -1,277 | +11,115 | 0 | -9,838 | 273.2 |
| E0 | -0.614% | 0 | -1,998 | 0 | 0 | +1,998 | 273.2 |

What the branches separate:

- **C and D**: the fund gains the same coins, but from different owners. In C they come from the dealer, in D from the long-term holder. The same announcement and the same gain of one owner do not imply the same market effect.
- **C2 and D**: price, depth and every cohort total are exactly equal on all 30 days. In this pair only the realized cap and the cost basis differ. On day 10 the realized cap differs by $48.6M, which is 0.005% of it. A researcher who sees prices and holdings cannot tell the two apart, and the correct answer is "not identifiable". **What is visible decides what can be known.**
- **An exact realized cap does not always help.** The reviewer found a start from which C2 and D are equal in every value of the Lab on all 30 days: a flat price that equals every cost basis. We ran it, and the whole snapshots are equal. Two different histories can leave the same state. Then only a witness, such as the custodian, can tell which one happened.
- **E and E0**: a thinner market makes the same purchase move the price more. By itself it also changes the price a little, because it makes the other flows of the day count for more. With every flow set to zero, a thinner market does not move the price.

**Matched nulls matter here.** We used 200 random positions of the generator, spread with SHA-256, because nearby Lab seeds begin with nearly the same draw. The effect of C on day 10 was between +0.914% and +0.920% (5th to 95th percentile) when each run was compared with its own baseline. The day 10 price with no intervention ranged from 1.75% below the start to 1.07% above it. One run without its matched baseline would not show the effect clearly. These ranges describe the model. They are not confidence intervals about a market.

The report must also show:

- refused orders: a purchase without cash, a transfer before the gate, a transfer without the custodian, an order by the policy office
- coins and cash conserved on every day of every branch
- the actor and event, or the Lab mechanism, behind every flow that is not zero
- replay of a saved run with the same digests and no oracle calls

## The blind test

The purpose is to find hidden state from visible evidence, so at least one researcher must not see the answer. There are four levels:

| Level | Sees |
|---|---|
| Public | Dated closes and what actors disclose in the square |
| One body | What that body perceived, at the time it perceived it |
| Researcher | The public view, and the extra observations that the experiment's mask allows |
| Owner and scorer | Everything |

**A role in the world is not enough.** We tested Embody at `b7cc9a7`, with the clearing house and its keeper in a hidden room. A player seat could not read the secret value through any of the calls we tried. But it could tell that hidden events had happened, although it could not see what they were. The observer role reads everything. For exploring from inside this is acceptable. For a score it is not, so the scored researcher gets no seat in the economic world.

**Three parts, and two of them exist.**

| Part | What it does | Built from |
|---|---|---|
| Economic world and experiment runner | Holds the world, the oracle, the snapshots, the receipts, the log and the mask. Makes the commitment and the score | New, in the world's repository |
| Reading room | A small second Embody world with one desk. `request` asks for an observation, `submit` freezes an answer | Embody as it is. The runner answers `request` as an oracle, so each request and answer is in the log |
| Researcher | A mind in one seat of the reading room | body-harness as it is, with settings |

body-harness was read at commit `c9c5792`. It gives us these parts, so we do not write them again:

| Need | In body-harness |
|---|---|
| Join a seat, wait at no cost, survive a restart of the server | The seat, its watch and its door to the world |
| Any model, a spending limit, cost for each call | Providers, `cap`, usage records |
| A full record of what the researcher asked, saw and decided | `ledger.jsonl` and `calls.jsonl` |
| Search over its own earlier requests | `past` |
| The same evidence given to several models | `bh calibrate` |
| A check of a stated range against what really happened | The idea and the formula of its surprise score. The runner keeps its own score, because a researcher must not mark its own work |

Three settings matter for a blind test:

- each test gets a new `BH_HOME`, because the `craft` notes are shared by all seats of one home and could carry an answer from an earlier test
- the seat runs under an account that cannot read the runner's files or the sealed truth
- `imagine` stays off in the first test. It is made for bodies with a few numbers and cannot run the Lab, so it would add effort and no evidence

The actors of the economic world follow written rules in version 1 and need no mind. When a later version gives one of them a mind, it sits in its seat through body-harness too.

**Hiding the records is also not enough.** The Lab is public and repeats exactly. If the other settings are known, two closes rounded to whole dollars identify each of its 999 seeds. The researcher could then run the hidden branch again. So for a blind test:

- the Lab's own noise is set to 0, and the random flow is an input made from a 256-bit secret key. This needs no change to the Lab. The limit of 999 seeds comes from an input control of the original, and its generator has only 2^32 positions, so a wider range alone is not enough
- the opening book and the settings are drawn from declared ranges, and the values stay sealed
- every secret draw is an HMAC-SHA256 of the key, with a separate name for each purpose
- digests of requests, snapshots and receipts are sealed too, because a digest confirms a correct guess
- identifiers, timing and error messages must not depend on the secret. Released numbers are rounded in one fixed way before anything compares them
- the researcher has no access to the runner's files or its process

**Order of a blind test.**

1. The runner publishes a commitment: a SHA-256 of the sealed truth, written in one fixed form, and a random secret value.
2. The researcher asks for observations. Each request is recorded.
3. The researcher sends an answer, which is frozen: a value, a range, or "not identifiable", with the alternatives it considered.
4. The runner opens the truth, and anyone can check it against the commitment.
5. The score covers coverage and width of ranges, signs, wrong claims of certainty and correct claims of "not identifiable". A simple baseline gets the same test.

**The first blind test** asks which of A, C, C2 and D happened. The researcher knows the Lab's equations, the list of branches, the ranges, the mask and the timing. It does not know the branch, the drawn values, the decisions of the actors or the key. A test that also hides which mechanism is active comes later, as a separate experiment.

The masks, from least to most:

1. Price, depth and all cohort totals.
2. The same, with the realized cap rounded to $1B, $100M, $10M and $1M.
3. The same, with the exact realized cap. This is a control. Nobody in a real market sees this number.

After that comes the same question from two bodies: a visitor in the square, and the custodian.

Rounding does not make a clean border. In 200 random opening books, the realized cap of C2 and D differed on day 10 by $0.6M to $391M, and either one could be the higher:

| Rounded to | C2 and D look different | Of these, the real gap is smaller than the rounding |
|---|---|---|
| $1M | 199 of 200 | 1 |
| $10M | 195 | 6 |
| $100M | 147 | 45 |
| $1B | 25 | 25 |

So the correct answer is not known from the size of the rounding. The runner calculates it for each case: **the set of all branches that fit the released data within the declared ranges**. The score compares the researcher's set with that set. The exact-equivalence case is always in the test, and cases that cannot be separated are kept, not removed.

The ranges come in tiers. They are experimental. They are not estimates of the real market.

| Tier | Secret | Values |
|---|---|---|
| 0 | The event and the background flow | A known opening book and known settings. Includes the exact-equivalence case |
| 1 | Also the opening book | Price $35k to $65k, one common cost basis $30k to $70k, depth $350M to $850M, background flow of the active cohort within $20M a day. 450 new BTC a day |
| 2 | Also different holdings and cost bases for each cohort | Only after checks that supply and realized cap agree with the parts |

More settings can vary in a later tier. The ranges are fixed with one set of calibration cases, and the score uses only cases that were not in that set.

## Observation records

Every observation, for an actor or a researcher, has these fields:

| Field | Meaning |
|---|---|
| `event_time` | The day and stage, or the interval, that the value describes |
| `observed_at` | When the source made the observation |
| `available_at` | The first moment this reader could know it |
| `source`, `version`, `lineage` | Where it came from, and which observations it was made from |
| `value`, `unit`, `kind` | The number, its unit, and whether it is a stock, a gross flow, a net flow, a price or a claim |
| `scope` | Asset, owner or cohort, venue and time window |
| `evidence` | Reported, derived, estimated, synthetic truth or assumption. Missing is never zero |
| `transform` | Any conversion, sum, delay or rounding |

A decision stores its own cutoff. An input with `available_at` after the cutoff is refused. Reconstruction after the fact may use later information, but its result says so and cannot be used as a forward test. This follows the rule that the reviewer gave for finding F3.

## Fuzzing from the first day

Fuzzing found the last four problems in this Lab, so the world has it from its first commit, not after a review. Random but repeatable programs of actions run against each layer:

| Target | Random input | What must always hold |
|---|---|---|
| Orders and verbs | Valid, invalid, huge, repeated and conflicting orders from every role | A refusal has a code, a field and a hint. A refused order changes nothing |
| A whole run | Many days of mixed orders, late gates and failed checks | Coins and cash are conserved. No account is below zero. A replay gives the same digests |
| The oracle | Late, repeated, wrong-day, cut and changed answers | The day settles once or not at all |
| Each view | Two worlds that differ only in a deed that a body did not witness | That body's view and history do not show what the deed was |
| Views of others | Two worlds that differ only in one actor's secret values | Every other actor's view is the same until that actor does or says something |
| Locality | One event is added or removed | Every decision that the event could not have reached yet is the same |
| The mask | Two worlds that differ only in hidden values | Every byte the researcher receives is the same, unless the mask allows the difference |

The last four rows are the most useful ones, because they look for leaks that nobody thought of. Each push uses a new seed, the log prints it, and each failure is reduced to a small case and kept as a test.

## Order of work

1. New repository with the opening book, the actor and verb contracts, the list of what each kind of thing shows to others, the map of places and channels, the observation record, and the checks as tests.
2. The oracle adapter, tested with wrong days, repeated answers, late answers and changed digests.
3. One day from start to finish with one buyer: reservation, clearing, fills, cash and settlement. Then the four verbs, then the seven actors.
4. The branches, matched nulls and replay.
5. The runner's mask, commitment and score, tested with a scripted researcher that needs no model.
6. The reading room with one body-harness seat, and the first blind test. Then a short guide for agents that connect.

Step 1 pins a commit of this Lab. The original Lab and its deployment are not touched.

## Decisions for the owner

The reviewer agrees with the first four. The fifth is the reviewer's own request. The last is new: the first version said that places do not change the mechanics, and that was wrong.

| Decision | Our recommendation |
|---|---|
| Is the Lab connected as a stateless oracle? | Yes |
| Miner sales and market maker depth: use the Lab's existing settings each day, or ask for a new Lab profile? | Use the existing settings for version 1, and record each change |
| Is one day the right step for the first world? | Yes, with ordered stages inside the day. The Lab has no shorter step |
| Are the seven actors the right first cast? | Yes, with a passive bank account. Futures and lending come later |
| Is the blind test part of version 1? | Yes. Without it the world only shows its own assumptions |
| Is the world a place with people in it, or a plain institutional setting? | A place, but a small one: five rooms and the seven actors. Who is in which room decides who knows what, and news needs a channel and time, so the places are part of the mechanics. The style and the story are the owner's choice |
