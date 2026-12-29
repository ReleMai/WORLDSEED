# WORLDSEED Dev96 · Life on the road

## Getting started

Choose a new Bandit start for the relocated company, sentries and prison board. Settlement plan 17 controls these changes. Older saves keep their own layout. Speak to the fence for goods and jobs. Hail a caravan leader to hold the train during a conversation.

Right-click a visible board from within two tiles, review the portrait and accept a warrant. Map → Places shows the last reported area. Bind an unconscious target or return after the kill. Keep the prisoner within twelve cells and bring them within four cells of you at the board. A full jail or empty treasury delays payment.

Personal → Notoriety lists current warrants. Personal → Conversations groups exchanges by speaker. World → People shows portraits and standing. World → Knowledge → Languages opens a vocabulary for each language. Map → Influence shows surveyed control. In Attributes, use + and − to draft changes, Apply to spend or Reset to discard. Esc leaves unspent points untouched. The player selected B, Parchment, from [the interface studies](../development/justice-studies.html).

## Systems and contracts

- `justice` and `watch_patrol` connect witnesses to assault, custody, stealth and security. Owners can demand worn property back. The player can return it quietly, run or fight. An eyewitness to a killing can identify the player immediately. Finding a corpse sends a report without naming the killer. Indoor witnesses check walls and leave through the exit. Reports seek a nearby available watch officer.
- Guards recognize road-company members, heat and outstanding debts. They search the last sighting after losing contact. The player can bluff, surrender if a cell is available, pay a fine, resist or escape. Murder warrants extend to towns in the same region. A board reader remembers a likeness for twelve game hours.
- `livery` assigns a named, dyed artifact to an existing coat. New company and watch uniforms use the issuing faction's colors. A matching coat reduces recognition range. Close scrutiny and pursuit still matter. Heraldry uses a stable livery hash. Bluff attempts use the watch-bluff namespace.
- `FrontierCommand` accepts watch and board targets keyed by settlement. `bounty_board` issues one warrant for each of up to four company roles. An accepted notice records a coarse sighting with a sixteen-cell search radius. Captures use physical escort and custody. The captain shares the earlier bounty job to avoid duplicate rewards.
- `encounter` permits changing to another reachable target. Previously an old opponent within twelve cells could veto a new attack after losing sight. Indoor confrontation checks interior coordinates, walls and available weapon moves. Refusals reach the Chronicle. Uncontrolled head cuts and thrusts inflicting at least 30 damage after protection are fatal. Controlled moves can still subdue. Combat results show a fallen body, a finishing sequence and multi-stack looting. The command checks the selection together before charging one exchange.
- `SpendAttributeCommand` validates an entire batch of allocations. Navigation and editing a draft leave the character unchanged.

## Persistence and limits

Optional watch records default to empty. Each town retains at most 48 readers, 48 body reports and 48 runners. Warrants are stored by company member in the existing district. Debt remains in player_bounties. The save validator checks shapes and bounds. There is no schema change. Witnesses and ambushes use local simulation ticks. There is no continuous chase across unloaded regions.

See [camps and journal](DEV96_CAMPS.md), [art and map](DEV96_PRESENTATION.md) and [theft, release and checkpoints](DEV96_PROVENANCE.md) for implementation details. Older saves lack retroactive theft history. Outdoor cages are yard props. The stockade holds real prisoners. Faction coats are individual versions of existing equipment. The journal retains 48 exchanges.

## Checks

Compilation, 13 new justice tests, 82 interior regressions, the UI routing suite, focused combat, progression and saving tests, and a bounded one-year simulation passed. Save verification passed on a new road-company start and a Dev95 copy. A disposable game accepted a board warrant through the interface and exposed its ring on the atlas. Fatal bleeding restored the last living checkpoint. Parchment views were checked at desktop and small sizes. Two mixed Windows test processes exited abnormally during native fixtures. The affected groups passed in isolation. Recheck mixed native runs and perform the manual release suite before release certification.

### Fast Gate follow-up

The first run caught a duplicate witness query after a property transfer and an incomplete viewport test fixture. Market and storage commands now pass their original witness IDs to the confrontation. A successful unnoticed lift passes an empty sequence. Body looting still checks sight when no witness list was supplied. The property test checks both the chance to return goods and the charge after fleeing. The viewport fixture now initializes all indexes with the production constructor. At oblique camera angles the two renderers now carry the paving to the primary facade without exposing side doors.

Local rechecks passed in four overlapping groups of 140 settlement and economy tests, 45 runtime and cache tests, 77 theft and company tests, and 49 presentation tests. The GPU comparison confirmed all four camp frontages, including remembered paving.

Design references included the [Red Dead Online bounty board](https://support.rockstargames.com/articles/6dT8UroC7aKslsqA38oaxj/red-dead-redemption-2-title-update-1-11-notes-ps4-xbox-one) and [ESO witness and theft rules](https://forums.elderscrollsonline.com/en/discussion/154426).
