# Dev91 languages

## Play

Trade Tongue is shared by merchants and scholars. A newly created Workshop character also knows their home language. Other speakers use their culture and recorded fluencies. Recognition increases with proficiency. At 75% ordinary conversation becomes fully intelligible. Names can be exchanged before then.

Use Talk indoors or outdoors. Echo the actual greeting, mime a drink, trace a route, open a palm or request a lesson. Patience depends on trust, fear, needs, profession and traits. Misunderstandings can cost trust. Helpful speakers repeat words and offer longer lessons. Each person has a limited number of exchanges per three game hours.

Choose Examine sign on a visible trade plaque, signpost or town noticeboard. Reading needs outdoor sight within two tiles. Learned words appear under Knowledge → Languages in the journal.

The ten primers pair original prose and illustrated scenes with a facing passage in the local language. Click a gold word to roll against the difficulty shown by the lesson. Retry misses. Green words can be reviewed without a second reward. The terminal offers a retained chapter and word list. Opening a title grants reading practice once. Vocabulary practice belongs to successful word checks. Harder primers require 8–45% prior knowledge. Foreign scholarly writing requires 65% or 75%. The player can still open ordinary guild manuals in Trade Tongue.

## Contract

- systems/language.py derives deterministic word forms from the saved cultural lexicon. Culture names and existing roots remain authoritative. Unseen vocabulary uses consistent generated forms with the original sentence order. There is no general grammar or free-text parser.
- systems/language_talk.py uses ConverseCommand subjects under language and the normal speaker checks. systems/language_signs.py resolves ExamineSignCommand from the indexed settlement cells. systems/language_books.py uses the keyword on ReadBookCommand, revalidating the exact copy, shelf, word, grade and prior access.
- The responsive reader registers bounds from each final printed line. It never learns from layout, pointing or preview. The player may keep studying earlier read books.
- Existing save fields retain fluency and title completion. Optional player_vocabulary maps a culture to learned meanings, bounded at 256 per culture. Optional language_attempts advances on an actual roll. NPC relationship rows hold only a lesson period and two counters. No schema, generation or stock changes. Legacy missing fields default to empty and zero.
- Random domains are language.dialect.v1, language.root.v1, language.recognition.v1 and language.check.v1. The root cache is capped at 4,096. No world generation or distant population scans occur on inspection.

## Checks

Targeted checks cover partial recognition, guarded disclosure, gestures, limits, indoor obstructions, signs, grade locks, retry and duplicate checks, save validation, narrow and large click targets, terminal navigation and Workshop fluency. A disposable prior save retained the four read copies and 60% Nyren. Clicking words in A Grammar of Gifts reproduced a miss, then learned knife at 68% Nyren. The saved copy passed verify_save. A separate staged street check used a real citizen and the bakery plaque at (156, −393).

The 130 targeted tests passed both in bounded groups and in the final combined run. One earlier combined run hit a native Pygame fault while running the room mist test. The new click test now restores its input callback before the display closes. The cause of that intermittent fault remains unconfirmed. Another 33 focused checks passed after the shared reward changes. Full release validation remains separate.
