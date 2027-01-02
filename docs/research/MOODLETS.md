# How a day feels in WORLDSEED

2027-01-01   ·   Design report and implementation notes   ·   [Browse all 540 moodlets](MOODLET_ATLAS.md)

**The first test is whether a player can tell a story about the last ten minutes.** A cold, tired miner reaches the inn. A hot supper restores some energy. The keeper declines a chat because the miner is still caked in ore dust. A wash and a decent rest would make a better introduction. The supper, grime and social check are playable. A successful wash at a basin uses soap and clean water and clears the grime.

## What to borrow

[Prima’s guide to The Sims 4](https://primagames.com/eguides/the-sims-4-eguide/feelings-lots-of-feelings/moodlets) shows how a portrait can carry the causes behind an emotion. A player can inspect the source, size and remaining time of a moodlet. Personality changes how an environment lands. Several unmet needs can overwhelm a pleasant experience. [Carl’s guide to emotions](https://www.carls-sims-4-guide.com/emotions/) illustrates how the same emotional state can influence work quality, learning and social options. The useful question for WORLDSEED is which action the person might reasonably attempt next.

[Project Zomboid’s Moodle API](https://projectzomboid.com/modding/zombie/characters/Moodles/Moodles.html) exposes per-character levels, level-specific names and descriptions, polarity and a UI refresh signal. Its [community guide](https://projectzom.com/moodles.html) gives examples of fatigue and exertion becoming progressively more dangerous in combat. Severity should be legible before a fight starts. Put a visible cause next to a consequence and explain how to recover. These sources inform the design. The names, triggers and numbers in the atlas are WORLDSEED proposals.

## Implemented on January 1

Twenty named conditions appear across player and NPC logic. Read the bold Live marks in the [atlas](MOODLET_ATLAS.md) for values. Seventeen can apply to the player. NPCs share those physiological checks supported by their own records, have a rest check and two social states. They do not inherit the player's meal, victory or purchase. A wounded innkeeper can be weary of conversation while the visitor is delighted.

| Source | Trigger and cancellation | Consequence |
|---|---|---|
| Food and drink | A completed consume action reduces the corresponding need to 40 or less. The benefit hides above 40 and ends at its original expiry. | A meal contributes +6 vigor for 90 minutes. A drink contributes +4 for 45. |
| Injury | Hit points drive mutually exclusive light and serious states. Pain can coexist. | A serious wound contributes −12 vigor and −5 charm. The wound model still owns damage. |
| Exposure | Read wetness and body temperature directly. Heat and cold exclude one another. | Shivering and wet clothes can compound. Shelter helps only when the underlying readings recover. |
| Social | A successful friendly exchange gives both parties a memory. A positive exchange with an adult who has enough affection can give Butterflies. | At combined charm of +6 or more, an eligible positive exchange gains one trust. At −5 or below it can be declined. Repetition and negative answers retain their original checks. |
| Milestones | Winning a fight, buying property, getting caught or gathering dirty materials refresh a matching timer. | Victory lasts two hours. First keys last a day. The mood itself grants no property, money, warrants or injury. |
| NPC decisions | The existing utility scorer consumes the NPC's own vigor and charm. | Work and social preferences can shift. Movement, availability, reservations and payment remain with their existing systems. |

### How modifiers interact

On each axis take the four strongest contributions by absolute size. Clamp the sum to [−20, +15]. Vigor changes eligible passive stamina recovery by one point at a ten-minute boundary when the sum reaches +5 or −5. It cannot treat a wound. Charm affects only eligible rapport exchanges. It cannot override a refusal, create an adult relationship with a child, unlock a private door or pass a language check.

Example with the current weights. Full belly (+6), quenched (+4), soaked (−5) and light wounds (−4) leave **+1 vigor**. Recovery stays at its ordinary rate. Drying off would bring the sum to **+6**. The player has a practical reason to stop by a hearth. If a fifth contribution of −12 replaces the −4, the result becomes **−7**. With real wounds the stronger tier replaces the lighter one before selection.

The HUD displays the most influential conditions under the portrait. Hover for cause and time, then open the portrait for the longer list. The sheet lets players check whether an apparent bad day is one severe problem or several small ones. A future accessibility pass should add icon shapes for direction of change, text scale checks and a screen-reader summary. A warning deserves priority over a celebration.

## Proposed expansion

The other **520** entries in the atlas are design candidates. Each row pairs two distinct triggers. Pairing helps writers spot missing recoveries. It does not require both states to fire together. The values below are tuning hypotheses. Start with one family, instrument the results and retire effects whose consequences are indistinguishable.

| Proposed axis | First consumer | Upper bound and safeguard |
|---|---|---|
| Precision | Salvage or a difficult craft check | ±5 percentage points. Never replace input validation or unlock recipes. |
| Attention | Lesson progress or identifying a track | ±8% progress on a successful action. Avoid multiplying XP twice. |
| Composure | Handling a fragile item or keeping quiet | ±5 points of noise risk. Hearing still depends on physical distance. |
| Resolve | Willingness to face a threat or resume a difficult job | ±8 utility points. Survival and incapacity win. |
| Bargaining | Willingness to hear an offer | ±4 acceptance points. Never change already reserved prices, purse or stock. |
| Cohesion | Waiting for a companion or volunteering help | ±8 utility points. Never transfer items until both participants are in reach. |

### Causes and recovery

* **Read continuous conditions from their owners.** Health comes from wounds and vitals. Do not also apply the same pain penalty through a second damage calculation. Before adding intermediate tiers, test a 3-point release margin and two successive samples for soft thresholds. Dangerous conditions turn on immediately.
* **Record discrete events once.** Key a recent reaction by actor, cause and source. Refresh a new meal only after a real serving was consumed. Opening the pantry, inspecting food, cancelling a craft or resting on the pause screen should never renew a benefit. Give repeated minor events a 30-minute refractory period per source.
* **Treat location as exposure.** Start a timer on entering a smoky room. Accumulate only while exposed. On exit, clear the source and decay the residue. Require a clear physical path for fire warmth, chatter and music. An upstairs sleeper should not get a front-row concert through two closed doors.
* **Let personality adjust salience.** A sociable visitor may gain energy from a busy inn while a light sleeper dislikes it upstairs. Test a 25% scaling limit on preference-driven contributions. Hunger, consent, protected information and serious wounds are invariant. Romantic choices require mutually willing adults. A positive mood grants no entitlement.
* **Support competing feelings.** Grief and relief can follow the same rescue. Stack across causes. Resolve mutually exclusive strengths within a family first. Use stable IDs to break equal magnitudes. A future dominant feeling could label the combination after 10 minutes without changing the underlying totals.
* **Offer a way out.** A player hovering over soot should see where to wash, where the grime came from and when it will fade. If the nearest basin is unknown, name the type of fixture. Never reveal its undiscovered coordinates.

### Three playable stories to test next

1. **The last loaf.** A household pays more for bread after a failed harvest. The cook misses supper, the miner shares a ration and the worker chooses a shorter shift. Measure bread, coins and hours before and after. Social relief should come from a real transfer. Do not infer friendship merely from low stocks.
2. **The noisy cupboard.** A thief yanks a jar in a private room. A sleeping resident wakes and follows the sound. The witness sees the theft or arrives too late. Record alarm, identification, return and report separately. Each actor can react only to the portion they perceived.
3. **The winter convoy.** A blocked ford delays a delivery. A fit guard waits while a porter catches breath. A cold driver borrows a coat. Only the coat's current wearer gets its warmth. On arrival, let a fulfilled commission improve morale only after its actual ledger settlement.

## Blood integration and a 60 FPS budget

The current implementation uses Python to choose causes, retain at most eight named player expiries and build four signed integers per axis. The Blood export `ws_mood_v1` reduces those rows. The Python reference in `worldseed/core/daylight.py` remains available for portability and parity. Small calls have boundary overhead. Profile the whole decision before moving additional logic into Blood. The atlas is documentation and costs no per-frame scan.

For expansion, compile subscriptions by event kind once. On movement, sample only changed environmental sources in the active room or local bucket. Evaluate dirty exact actors in batches of at most 128. Use simulation minutes for expiry. Advance through the next due boundary during long waits. Store only timed experiences with a cap and deterministic eviction. Rebuild derived needs after reload. A distant cohort may retain aggregate food pressure and lost labor. It needs no individual collection of hundreds of feelings.

A 60 Hz frame has **16.67 ms** including presentation. Reserve 0.25 ms at p95 for a dirty mood batch on this machine and 0.15 ms for unchanged HUD work. These are budgets, not measurements. Report p50, p95, p99 and frames exceeding 16.67 ms separately for input, simulation, command preparation, GPU work and swap. Include busy markets, wet nights, sleeping homes and taverns with visible passers. An average above 60 does not establish a stable 60.

## Acceptance before widening the catalog

| Test | Failure to catch |
|---|---|
| Start from a legacy save, eat, save mid-effect, reload and wait past expiry | Missing defaults, renewed buffs or expiry on wall time |
| Compare each native batch with Python, including mixed signs, ties, saturation and empty input | Platform-dependent outcomes |
| Open a journal repeatedly, hover moodlets and inspect strangers | Simulation mutation or information leaks |
| Feed, wound and treat two NPCs independently | Cross-actor state leaks, duplicate production or permanent loops |
| Offer a repeat compliment to an exhausted or unwilling person | Farming trust or overriding refusal |
| Simulate a week of household bills, wages and purchases with and without effects | Poverty spirals or unexplained goods |
| Compare busy and empty rooms at the same resolution | Extra cost of visibility, character admission or repeated surfaces |

Promote a condition only after its trigger, cancellation, consequence, disclosure, persistence and cost can each be demonstrated. Keep the social check reversible. A single grimy afternoon should cost a conversation, not an entire livelihood.
