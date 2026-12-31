# Local conversations

## Player changes

Introduce yourself and ask about local land, goods, directions and prices. Local claims no longer require a lucky roll. Basic local information needs 40% shared language. Distant travel advice and private family conversations still need 75%. Fear, hostility, crime, expertise and what a speaker actually knows still matter.

Under Get to know each other, choose Improve relationship. Listen, respect someone's work, give them space, joke, boast, pry or apologize when appropriate. Replies reflect work, traits, needs and existing feelings. Positive gains share the existing three-hour in-game cooldown. Insults can still do damage. In everyday chat, follow-ups now favor practical questions over generic essays. The full authored topic catalogue remains available in its browser.

Under Trade, a farmer can offer a harvest job when available. Field rules explain ownership, personal planting, employment on the farm and the single marked crop.

## Integration

- `app.py`, `systems/place_knowledge.py`, `npc_knowledge.py`, `language.py` and `kin_talk.py` handle information access. `ui/lore_entries.py` describes the language levels.
- `ui/chat.py` and `ui/chat_threads.py` reuse the existing navigation stack. `systems/conversation.py` dispatches commands to `rapport.py` and `harvest_rights.py`. `situated_talk.py` explains harvesting.
- Relationship effects use existing dialogue state, capped NPC memories and testimony. This dialogue change adds no save fields, migration, world generation changes or RNG streams. Evaluating reactions reads the individual speaker, without a population scan.

## Verification

Seven focused checks in `tests/test_local_conversation.py` cover public knowledge, language, contextual gains and losses, the cooldown, menu navigation and the farmer handoff. The bounded local run passed 141 tests across 15 dialogue, language and UI modules. The handoff test mocks the harvest assignment. Actual picking and permission enforcement belong to the field subsystem. No live playthrough or user save was used for these checks.
