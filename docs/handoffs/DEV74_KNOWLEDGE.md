# Dev74 · Conversations and geographic knowledge

## Player guide

Approach someone and use **Enter → Talk**. Introduce yourself to a stranger. Once you have exchanged names you can follow highlighted subjects, choose a conversation category or open **Search conversation topics**. Try `road`, or leave the field blank for all available authored subjects. Multiple words narrow the list. Search respects the same topic conditions as the conversation. Esc returns to your results and then to your previous selection. Searching and following links cost no game time.

**Ask about the area** offers several ways to learn something useful.

| Question | What you can learn |
| --- | --- |
| Who controls this area and what does it produce? | Local claims and goods, if your standing and the speaker's willingness permit. |
| Roads and nearby settlements | Home, places personally known to this speaker and up to six places total. A familiar resident may know a rumor. A merchant or trusted guard can describe a direct trading road, its toll and how safe or busy it seems. Guards can report patrols and shared allegiance. Merchants may mention specialist trades or healing services. |
| Food prices and paid work | Current local staples that are in stock and an estimate of outstanding resident market work. A price or a work estimate can change. Asking does not reserve a job. |
| Buy a trade destination map | An introduced merchant can mark one unvisited direct trading destination for **5 copper**. The nearest eligible trade connection comes first. Coins go to the merchant and the sale enters their household accounts. An existing chart or a visit prevents a second charge for that destination. |

**Discuss nature, resources, towns, and skills** offers animal identifications, local crops, resource specializations, other towns and craft advice. A trusted worker with a relevant assigned production process can suggest an ingredient and station for an undiscovered recipe. Look in Discovery for the clue. You still need to try the process. Keep the conversation going through personal, work and relationship topics to learn about family or recent events. Suspicious residents may need more trust, and local criminal notoriety can close off testimony.

**Tab → Map, places & wildlife → Journal** shows recent replies, the date of the conversation and the name of your source. An **Asked** label marks explicit questions still in your recent conversation history. Replies can announce a map update, a new observation or a workshop clue. Open **Map & known places** to follow up on a lead.

| Atlas symbol | Meaning |
| --- | --- |
| No marker | You have no report or visit for this place. |
| ? | A rumor. Search around the center of a 128-cell square. This is still hearsay. |
| ≈ | Directions. The marker is the center of a 32-cell square. The settlement browser knows the name. |
| × | A purchased chart. The town's position is exact. The country along the way remains unexplored. |
| Village or city | A personal visit. Prepared settlement detail can be inspected where available. |

Select a report to check its source and age. At seven days it carries an outdated-information warning. For example, the toll your informant quoted stays in your notes even if the road later closes. New information of equal or higher precision can replace a report. A rumor cannot move a purchased chart. A visit takes precedence over any report. A marker never reveals surrounding tiles. Seeing two place names does not add an undiscovered road to the ledger.

## Design and acceptance

[inkle's 80 Days](https://www.inklestudios.com/80days/) connects conversation with choosing a journey. Here the next decision can be whether to pay for a position, trust an aging report or find a second witness. [Cataclysm's authoring guide](https://github.com/CleverRaven/Cataclysm-DDA/wiki/New-Contributor-Guide-Dialogue) separates dialogue topics from effects. Its [mission documentation](https://github.com/CleverRaven/Cataclysm-DDA/blob/master/doc/JSON/MISSIONS_JSON.md) distinguishes destination and route revelation. WORLDSEED preserves authored conditional topics and requires an explicit disclosure before adding a place or clue. [ink's discussion of visit counts](https://github.com/inkle/ink/issues/568) prompted a separate record of questions already asked. Reading an answer again should not trigger an acquisition.

- **Ownership.** `systems/place_knowledge.py` snapshots source, minute, bearing, precision, position and route notes. `NPCKnowledgeSystem.answer` calculates replies without writing. `disclose`, `buy_chart` and simulation conversation actions apply discoveries. `DialogueSystem.search_topics` tests ancestor permissions. The conversation stack in `app.py` holds search selection only for this conversation. Journal, atlas, ledger, settlement detail and regional views read those results.
- **Persistence.** `LivingWorldState.place_reports` keeps one best observation per realized settlement. `conversation_notes` keeps 48 recent explicit replies of at most 2,048 characters. The verifier checks shape, limits, settlement references and precision kinds. Both fields default empty on old saves. Earlier known unvisited towns without reports use coarse directions. No save schema, geography or RNG version changed.
- **Cost.** Conversation requests use existing named people, route records and realized settlements. The direct-route lookup filters the realized trade graph on demand and orders matching edges by distance and ID. It never prepares territory or computes new paths. The atlas reads recorded locations and the existing map caches. It cannot request a settlement floor plan for hearsay.
- **Checks.** A bounded 96-test run passed dialogue, scripted widget navigation, atlas, sandbox, ledger and observational screen checks. [Eight focused tests](../../tests/test_dev74_knowledge.py) passed after adding occupation-specific road intelligence. Seven of these also ran in the larger group. Scripted inputs exercise search, selection restoration, a paid chart and the journal through the production menu loop. A manual GPU session and full release suite were outside this check.
- **Limits.** The journal captures direct area and knowledge questions and chart purchases. It does not archive every passing line. Chart purchases are annotations, with no inventory item or dropped map loot. Patrol information comes from guards on direct trade links. There is no independent intelligence network or deliberate lie generator. Terrain discovery, prices, recipe trials and actual arrivals retain their existing authorities. A future extension could attach dated eyewitness accounts to the same report format.
