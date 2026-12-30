# Dynasties, conversation and farmland deeds

## What to play

Meet a local through Talk, introduce yourself and ask about work. Choose **Ask a follow-up question** directly below the question you just asked. A farmer can explain the timing of field work. A smith can discuss workshop practice and materials. Their current work assignment supplies an actual order when one exists. Try the same exchange after changing towns, or after the speaker has taken a different job.

Build trust and ask **Get to know each other → Do you have family?** Follow up about a parent, marriage, children, siblings, childhood, the household trade, dynastic connections, inheritance or recent support. Each family answer can name one more person. Return to the prior question and ask again to learn about another branch. A name learned this way appears in the family tree. You still need an introduction in person to recognise a face and begin a personal conversation.

Ask a local farmer or merchant **Where are we?** and then **Trade → Buy or sell a field**. Check the area, location, standing crops and price before confirming. After a purchase, check **Inspect plot** in the farming menu or your field deeds in the visited town's record. A private owner can sell their own plot directly. Local market agents buy unplanted player fields back for three quarters of their base value if the town can afford it.

## Conversation audit

The live chat window previously offered short questions while the authored dialogue tree was available through a separate presentation. [Chat threads](../../worldseed/ui/chat_threads.py) connect the short answers to all 108 existing topics. The authored catalog has 64 conditional variants. Opportunities vary by speaker, circumstances, language and relationship. The links use the same predicates as the original search and dialogue system.

| Starting point | Follow-up or decision |
|---|---|
| Location, surroundings and market | Ask about public landmarks, a shared or private field, the current room, nearby trade or a local guild. |
| Roads and safety | Follow risks into crossings, high water, water marks, shelter or footing. Rain, time of day, and the speaker's own location affect practical warnings. |
| Animals, plants and resources | Move from local testimony to identification, field work, land rights, material needs and practical lore. |
| Wellbeing and friendship | Discuss current needs, health, familiarity and earned trust. A guarded family answer leads to boundaries and trust. |
| Family and home | Name a relative, ask about their current trade or family connection, and compare memory with the known tree. |
| Profession, orders and jobs | Discuss individual shift times, inputs, craft, pay and guilds. |
| Prices and maps | Ask about shortages, the local market, roads, risks and commercial organisation. |
| Bluff or flattery | Follow up on standing, trust, conduct and personal limits. The existing social check controls rewards. |
| Introductions, gifts, purchases, lessons, requests, recruitment, confrontation and frontier terms | Explicit action menus retain their own checks and confirmation paths. Following a spoken link cannot repeat a transaction, start combat, teach a word or accept a contract. |

The ordinary language thresholds still apply. New information requires fluency. Authored prose reads the current dialogue facts. Family names, market prices and directions use their own disclosure rules. A stranger cannot bypass the trust check by submitting a relative ID. Unknown birthplace and backstory strings are never printed. Before the player learns a town's name, food prices and crop testimony use a generic description of the speaker's home.

Each new screen uses the existing navigation stack. Escape restores the prior question, answer, selection and scroll. A link already on the current path cannot open again, and depth stops at 12 links. Spoken answers use the existing 48-note history. The stack stays out of saves.

## Households and inheritance

New marriages establish in-law and stepfamily ties in the existing kinship and relationship maps. These count for social support and protection without changing biological edges, existing home assignments, or delivery balances. Children of registered dynasty members join their parents' existing houses. A hereditary vacancy first considers eligible descendants by generation and age, then adult members of the old house, then the normal fallback. Foreign residents do not inherit an office simply through ancestry. Families outside hereditary government continue to use the ordinary lineage and household records.

Once per season, kin facing serious hardship can receive copper from another established household in the same town. Migrants cannot send money while travelling. A donor must retain at least 12 copper or four per household member, whichever is greater. Food shortages, stress, trust, obligation, available surplus and fear affect offers. Every quote uses opening balances. Highest need and largest pledge settle first with stable ties. A household can take part once at the boundary. The transfer updates real purses, the two budgets, memories and the recipient's trust and obligation. No new goods appear.

[Blood kinship stage 4](../../tools/blood_terrain/kinship.blood) evaluates all eligible support quotes together. Each row has six integers. The result is an offer of zero to twelve copper. [The Python reference](../../worldseed/systems/family_rules.py) uses the same integer arithmetic. Python builds the candidate set and applies the winning transfers. Invalid quotes fall back before any payment. The adapter checks the donor's reserve and the maximum offer.

## Land and money

Field ownership uses the same stable parcel IDs as generation and the same town property claims used for estate transfers. Ownership excludes the lane, barn and adjacent buildings. Public fields remain shared. Local workers leave player fields to their owner. The player cannot use farming commands to work a privately owned NPC field. NPC-owned land remains available to the local workforce under a communal lease.

A deed's base price is 20 copper plus one per eight tiles plus one per four points of fertility, rounded down separately. Three copper per standing crop is added to purchase offers. A conflicting work reservation prevents transfer. Confirmation checks the speaker, location, permission, seller, quote and funds again. The seller receives the actual payment. A multi-field settlement keeps at least one field outside player ownership.

At a seasonal civic boundary, prepared settlements can sell one unreserved fallow common field to a local farmer with enough savings. A farmer must keep 20 copper and cannot bid while moving or when their household lacks food. Skill, wealth and stable identity settle competing bids. One common field remains after a municipal sale to a farmer. NPC owners receive up to four copper from the treasury for planted fields, capped by standing crops and available funds. The civic budget records field sales and rent separately. No field harvest or tenant inventory is duplicated.

Unprepared settlements keep their titles and cannot trade inactive geometry. Existing save structures and RNG domains are sufficient. There is no deed item to duplicate or lose. A player deed covers farmland only. Player buildings, player marriage, independent real-estate lending and remote land management remain outside this change.

## Checks

The focused [dynasty and conversation tests](../../tests/test_dynasty_talk.py) visit the full authored topic catalog across farmer, smith, guard and healer contexts, test each standard question, and check real menu backtracking. They also cover unknown relatives, language and trust gates, stale quotes, a blocked sale, cancellation, a completed purchase and resale, inheritance, an older dynastic branch, budget conservation and exact Blood parity for 225 boundary inputs plus an actual in-law transfer. The authored walk checks unchanged simulation state. It does not force every conditional prose variant.

The integrated Windows run covered 265 tests across dialogue, family, governance, language, property, physical growth, household accounts, social behavior and native execution. Further focused runs after the final deed summary and topic walk overlapped those suites. Release packaging and long campaign balance are separate checks.

```powershell
python -u tools/run_ci_check.py --name dynasties --timeout 180 -- python -u -m unittest -v tests.test_dynasty_talk tests.test_family_kinship tests.test_dev90_chat tests.test_dialogue_trees tests.test_dev74_growth
```
