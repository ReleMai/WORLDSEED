# Shadows & Steel · Languages and nearby speech

## What players can do

Open any sheet on the market board to inspect its writing. Read studies the heading, body, signature and figures for one game minute per ten printed words or digits, rounded up. A successful check can turn a word into familiar text immediately. A miss can be retried. Work requests require comprehension of the item and quantity, including the digits, before the player can claim them. The issuer still verifies the live quote, and an accepted contract uses the ordinary pack check.

Conversation starts with introductions and language lessons. Small talk and gifts open at 25%, trade and personal jobs at 40%, and information, teaching and questioning fallen opponents at 75%. Speakers can switch to a stronger shared language. A threat needs no shared words. The response describes the actual outcome of the demand. Talking to a teacher or reading notices teaches numerals. Known symbols appear alongside the other glosses in the skill book and journal.

Nearby exchanges use whole sentences within five tiles of a speaker. Distance can obscure words beyond that. Language still matters at close range. Calls, whispers and cries have their own ranges, colours and small drawn symbols. Reduced motion suppresses shaking.

## Implementation

- `systems/board_text.py` assembles local, visiting and work papers. A command supplies the board position, language and paper ID. The engine resolves that ID against the visible physical board and live offers, then advances the normal clock. A completed, uninterrupted action commits the sampled page. Opening, scrolling or backing out is observational. An empty paper ID retains the old single-word inscription command.
- `systems/language.py` owns numeral translation and the `barrier` function shared by commands and UI. Numerals are ten alphabetic vocabulary keys per language. Existing vocabulary limits, validation and save encoding apply. No new persistent fields or schema changes. Mastery reads all digits.
- `systems/listening.speak(sim, npc, text, *, tone, emoji)` checks distance and line of sight or interior walls. It records only audible text. Four transient voices at most feed the existing log and speech renderers. The renderer must have an admitted, visible sprite to draw a bubble. `listening.call.v1` determines dropped fragments. Study reuses `language.check.v1`. The speech animation clock is purely visual.
- `reading_manuals.json` adds field notes for string, rope, crude hand ties and both new grades of lockpick. Crafting quantities still come from recipe data.

## Verification and limits

The talk fallback now sends a newly unconscious target through the same retained loot screen as a direct body click. Surrender remains a single decision. The alternate graphical theft path opens the ordinary styled storage transfer screen and shares its lock and reach rules. Dev50 storage, Dev86 response and Dev91 combat checks passed, including successive stack transfers and a wrong-floor refusal.

Targeted cases cover title masking, interrupted reading, zero and full chance, live quote rejection, quantity gates, numeral persistence, ESC and explicit Read, foreign threats, coercion, company membership, fences and speech range. Dummy-display renders exercised the four tones and the before/after notice. Full release, packaging and manual hardware inspection remain separate. Translation uses the existing generated lexicons and clause templates. It does not attempt general natural-language parsing.
