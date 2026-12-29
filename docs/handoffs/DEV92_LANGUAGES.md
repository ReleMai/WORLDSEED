# Dev92 · Languages in the world

## Play and scope

- Avelin, Brannic, Kelori, Dravik, Eshari, Fenric, Ghalen, Ismeri, Korun and Talaki each have a dictionary of 1,000 distinct forms covering ten subjects. The same word can appear in conversation, an inscription, the notebook and a marked exercise. Trade Tongue remains the common language.
- Talk to a speaker, choose **Practise vocabulary**, then pick a language and subject. Lessons use the speaker's actual proficiency, location, patience and relationship. When fluent, use **Get to know each other → Compare word lists** to fill gaps in the notebook.
- At a town board choose **Read notices · choose a language**. Twenty illustrated descriptions and sayings from travellers let a player practise any of the ten languages, even in a small town. Building signs use the local language. Reading requires a real visible sign within two tiles.
- Each successful new term in a new language earns one point of fluency before skill bonuses. Explicitly learned terms become readable in speech. Ordinary speech opens at 75%. Books enforce their own thresholds. At 100%, explicitly studying another word records its translation without a roll, skill gain or another fluency reward. Viewing a menu grants nothing.

## Sources and adaptations

The concept index uses [Concepticon 3.5.0 by Johann-Mattis List and colleagues](https://github.com/concepticon/concepticon-data/releases/tag/v3.5.0), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [editor and citation information](https://concepticon.clld.org/download). The local selection regroups English headwords into game topics. Positive values in `worldseed/data/language_concepts.json` identify 788 matching concepts in the [published table](https://raw.githubusercontent.com/concepticon/concepticon-data/v3.5.0/concepticondata/concepticon.tsv). The other 212 use zero for supplementary vocabulary. Source SHA-256 is `442F0842C19903AC9C27D0125EA94D9A4E174837C0F0CCA217DA4B82830868E8`.

The ten languages are fictional. [Ian Maddieson's chapter on syllable structure](https://wals.info/chapter/12) and [Matthew S. Dryer's chapter on the order of subject, object and verb](https://wals.info/chapter/81) informed the design. Original sound inventories, hand-written core words, affixes and clause orders live in `language_profiles.json`. Derived roots use stable concept IDs or the supplementary headword. Syllable selection rejects duplicate teaching forms and matches to indexed English words. Possessives, plurals, occupations and some tenses share stems. Common direct clauses and spoken lessons use each profile's word order. More complex clauses preserve the source sequence while substituting words. This is a limited grammar. Outside the dictionary, arbitrary forms may coincide with one another.

## Integration and persistence

- `systems/language.py` exposes language codes, regional mapping, recognition and checks. `language_lexicon.py` owns the dictionaries. `language_talk.py`, `conversation.py` and `ui/chat.py` share the speaker and command checks. Sign choices in `app.py` use `ExamineSignCommand.language_id`, defaulting to local, with authority in `language_signs.py`.
- Existing culture IDs with player progress retain that progress. Other regional cultures use deterministic profiles. Startup and settlement initialization add speaker languages to existing NPC fluency maps, with household and occupation influences. The Workshop origin speaks the home language. No additional save fields or world generation changes. The notebook accepts up to 4,096 unique words per language. Unknown IDs cannot be requested from a teacher or board.
- Stable domains are `language.region.v2`, `language.family.v2`, `language.profession.v2` and `language.syllables.v2`. Existing check rolls retain `language.check.v1`. Dictionaries are built on demand and cached for ten profiles, eight legacy dialects and 8,192 extra forms. Runtime needs no network access. Rendering and speech query the current speaker or sign only.

## Validation

- Nine focused tests in `tests/test_dev92_languages.py` cover dictionary and token integrity, inflection and word order, round trips, retained menus and escape, forged requests, progress to mastery and post-fluency additions. The bounded run passed 62 tests across languages, reader, skills, library, chat and Workshop integration.
- A disposable copy of the earlier world loaded and saved with Nyren at 60%, preserved book IDs and 72 residents. All ten new languages occurred in spoken dialogue and imported books. The local player could select all ten at the board. A staged nearby conversation taught an Ismeri word through the rendered menu. The save passed `tools/verify_save.py`.
- No full release or long-duration simulation was run for this slice.
