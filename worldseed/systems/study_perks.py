"""Study techniques. Reading and interpreting a work are independent skills."""

GENRES = ("primer", "manual", "recipe", "story", "treatise")
TOPICS = ("Greetings","Hearth","Food","Journeys","Animals","Craft","Markets","People","Nature","Time")


def genre(book,row):
    if row and row.get("language"):
        return "primer"
    if row and row.get("skill"):
        return "manual"
    if book.knowledge.startswith("recipe:"):
        return "recipe"
    return "story" if book.knowledge.startswith("story:") else "treatise"


def _shelf(title,names,prefix,text):
    return title,tuple((name,text.replace("@",kind),prefix+kind)
                       for kind,name in zip(GENRES,names,strict=True))


def _topic(title,names,subjects):
    return title,tuple((name,"Recognize the first 6 "+key+" words per rank in speech and notices.",key)
                       for key,name in zip(subjects,names,strict=True))


STUDY = {
    "reading": (
        _shelf("Decoding",("Primer Pictures","Caption Study","Pattern Key","Picture Tales","First Principles"),
               "open_","Read a @ with 2 less literacy per rank."),
        _shelf("Pacing",("Sight Words","Quick Reference","Scan Ingredients","Silent Narrator","Abstracts"),
               "speed_","Read a @ at 3 more words per minute per rank before language adjustment."),
        _shelf("Penmanship",("Letter Forms","Copy Diagrams","Ingredient List","Longhand","Marginalia"),
               "write_","Finish a new @ for {rank} literacy."),
        ("Reading room",(
            ("Sound It Out","Gain {rank} more literacy after an unsuccessful reading.","try"),
            ("Bedtime Story","Recover 3 stamina per rank on completing a new story.","rest"),
            ("Library Desk","Read 2 more words per minute per rank from a shelf.","shelf"),
            ("Travel Edition","Read 2 more words per minute per rank from your pack.","pack"),
            ("Parallel Text","Read 3 more words per minute per rank in other languages.","foreign"))),
    ),
    "translation": (
        _shelf("Parallel editions",("Bilingual Primer","Guild Shorthand","Measure Words","Local Legends","Technical Terms"),
               "access_","Unlock a foreign @ with 2 less fluency per rank."),
        _topic("Daily speech", ("Salutations","House Words","Table Talk","Wayfinding Words","Beast Names"),TOPICS[:5]),
        _topic("Town speech", ("Craft Terms","Coinage","Kinship","Field Names","Hours"),TOPICS[5:]),
        ("Inscriptions",(
            ("Public Notices","Sign lessons gain 3 percentage points of success per rank.","sign"),
            ("Shared Root","Gain {rank} extra fluency for a successful sign lesson.","notice"),
            ("Small Glossary","Learning 1 to 9 new printed words adds {rank} fluency.","few"),
            ("Word Index","Learning 10 to 49 new printed words adds {rank} fluency.","some"),
            ("Rosetta Text","Learning 50 or more new printed words adds {rank} fluency.","many"))),
    ),
    "linguistics": (
        ("Field lessons",(
            ("Quick Exchange","Impatient teachers offer {rank} more attempts.","impatient"),
            ("Long Discussion","Ordinary teachers offer {rank} more attempts.","regular"),
            ("Private Tuition","Ask for language lessons with {rank} less trust.","teacher"),
            ("Try Again","Teachers forgive {rank} more missed words.","miss"),
            ("Correct Pronunciation","Earn {rank} more trust for a successful opening lesson.","opening"))),
        ("Listening",(
            ("Common Sounds","Gain 2 percentage points per rank on roots of 4 letters or fewer.","short"),
            ("Long Vowels","Gain 2 percentage points per rank on roots longer than 4 letters.","long"),
            ("Mirror Gesture","Gestures gain 2 percentage points of success per rank.","gesture"),
            ("Attentive Ear","Spoken lessons gain 2 percentage points of success per rank.","lesson"),
            ("First Contact","Gain 3 percentage points per rank on a new language at zero fluency.","first"))),
        ("Speech stages",(
            ("Early Speech","Gain {rank} extra fluency for a new word below 15%.","start"),
            ("Road Speech","Gain {rank} extra fluency for a new word from 15 to 29%.","road"),
            ("Fireside Speech","Gain {rank} extra fluency for a new word from 30 to 49%.","fireside"),
            ("City Speech","Gain {rank} extra fluency for a new word from 50 to 74%.","city"),
            ("Court Speech","Gain {rank} extra fluency for a new word from 75 to 99%.","court"))),
        ("Gesture and recall",(
            ("Water Signs","Cup gestures teach {rank} extra words from that set on success.","cup"),
            ("Trail Signs","Road gestures teach {rank} extra words from that set on success.","road_sign"),
            ("Hand Signs","Palm gestures teach {rank} extra words from that set on success.","hands"),
            ("Call and Response","Basic lessons teach {rank} additional words from the exchange on success.","teach"),
            ("Thematic Recall","Topic lessons teach {rank} extra words in the same topic on success.","theme"))),
    ),
    "scholarship": (
        ("Instruction",(
            ("Watch Closely","Save {rank} minutes on skill lessons.","skill"),
            ("Note Taking","Save {rank} minutes on lore lessons.","lore"),
            ("Recipe Copy","Save {rank} minutes on recipe lessons.","recipe"),
            ("Guild Syllabus","Teachers offer up to {rank} additional eligible patterns.","patterns"),
            ("Field Seminar","Save {rank} minutes in lessons with a scholar.","scholar"))),
        ("Apprenticeship",(
            ("Respect","Gain {rank} trust on completing a lesson.","trust"),
            ("Office Hours","Gain {rank} familiarity on completing a lesson.","familiarity"),
            ("Mentor Bond","Gain {rank} affection on completing a lesson.","affection"),
            ("Classroom Peace","Calm {rank} fear when completing a lesson.","fear"),
            ("Study Partner","Save {rank} lesson minutes with a teacher at 20 trust.","partner"))),
        ("Reflection",(
            ("Oral History","Earn {rank} XP from a lore lesson.","xp_lore"),
            ("Practicum","Earn {rank} XP from a skill lesson.","xp_skill"),
            ("Kitchen Notebook","Earn {rank} XP from a recipe lesson.","xp_recipe"),
            ("Field Notes","Earn {rank} literacy from an in-person lesson.","literacy"),
            ("Cross Training","Gain {rank} scholarship effort from lessons in another subject.","effort"))),
        _shelf("Research notes",("Primer Analysis","Source Study","Recipe Analysis","Literary Criticism","Commentary"),
               "research_","Gain {rank} scholarship effort the first time you finish a @."),
    ),
    "arcana": (
        ("Twilight",(
            ("First Light","Extend dawn magic by 10 minutes at both ends per rank.","dawn"),
            ("Last Light","Extend dusk magic by 10 minutes at both ends per rank.","dusk"),
            ("Solar Arc","Extend daylight magic by 10 minutes at both ends per rank.","day"),
            ("Lunar Arc","Extend night magic by 10 minutes at both ends per rank.","night"),
            ("Trial Circle","Save {rank} stamina on magical experiments, minimum cost 1.","trial"))),
        ("Channeling",(
            ("Distant Spark","Projection costs {rank} less stamina, minimum 1.","project"),
            ("Steady Hands","Mending costs {rank} less stamina, minimum 1.","mend"),
            ("Clear Sight","Revelation costs {rank} less stamina, minimum 1.","reveal"),
            ("Firm Anchor","Binding costs {rank} less stamina, minimum 1.","bind"),
            ("Mutable Matter","Shaping costs {rank} less stamina, minimum 1.","shape"))),
        ("Spellcraft",(
            ("Close Wounds","Mending restores 2 more HP per rank.","hp"),
            ("Numbing Charm","Mending soothes 2 more pain per rank.","pain"),
            ("Quiet Shield","Ward restores {rank} more stamina.","shield"),
            ("Unseen Paths","Gain {rank} potency on revelation.","sight"),
            ("Clean Circle","Reduce casting contamination by 2 per rank, minimum 1.","clean"))),
        ("Ceremonies",(
            ("Short Litany","Save 5 minutes per rank on rituals.","duration"),
            ("Sacred Breath","Rituals cost {rank} less stamina.","rite"),
            ("Sealed Ground","Reduce ritual contamination by 2 per rank, minimum 1.","seal"),
            ("Consecration","Gain {rank} ritual potency.","power"),
            ("Solo Rite","Stand in for {rank} missing participants at a rite.","solo"))),
    ),
}
