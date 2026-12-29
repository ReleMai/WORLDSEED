# Dev95 sound, stamina, listening and frontier presentation

## Recovery and levels

On dry land outside combat, recovery is eight stamina per standing minute and five per walking minute. Heavy exertion, water and combat keep their own costs. The simulation compares progression before and after commands, movement and realtime ticks. `progression.announce` summarizes all levels crossed and total points earned, including milestone changes. The original command outcome remains available to callers. The mixer chimes on level increases after its initial observation.

## Ambience

Playdead describes assembling ambience from fragments with varied triggering, pitch and volume in [its LIMBO interview](https://www.audiokinetic.com/download/documents/customer_profiles/Audiokinetic_Customer_Profile_Playdead_July2010.pdf#page=2). United Front Games discusses location, weather and activity layers in [its Sleeping Dogs interview](https://www.audiokinetic.com/download/documents/customer_profiles/AK_CUSTOMERPROFILE_UFG_2013_MR.pdf#page=2). Epic describes [timing footstep events and varying individual takes](https://dev.epicgames.com/documentation/en-us/unreal-engine/artist-11-add-footstep-sounds-to-a-character).

`local_sound` and `weather_sound.WeatherBus` use finite takes of around 19–30 seconds with varied offsets and 2.9–4.4 second overlaps. Each layer has independent timing, gain and pan. Rain strength, shelter and visible nearby water control layers. Footsteps blend across surfaces. Sound generated the new creek and level-up bell assets. The original recordings are finite, so individual details can recur. SDL dummy playback verifies channel scheduling. A physical speaker and headphone mix review remains useful.

## Nearby conversation

`listening.sample` handles one exchange per eight-minute boundary in realtime or one exchange at the end of a wait crossing a boundary. Offline catch-up skips dialogue. The closest 24 eligible voices bound pair selection. Two awake speakers need to be within four units of one another, with an open path. Private conversations have shorter reach. Rain, crowds, distance and language affect what reaches the Chronicle. `town_talk.exchange` derives market, job, civic and captive topics from local records.

The simulation uses `listening.pair.v1` and `listening.topic.v1` for repeatable selection. Only audible words can become Journey entries marked Heard in passing. Existing rumors retain at most 40 entries. Existing skill, XP and talent fields carry Listening in Social with four paths of five abilities ranked twelve times each. No migration is needed. Two expiring speech records live only on the simulation instance. The GPU and software overlays attach them to visible speakers. This models exchanges between nearby actors. Scheduled council meetings and strategic orders remain future work.

## Frontier presentation

The twelve exterior paintings have fitted door leaves. A visible secondary threshold preserves its own identity when the main entrance is out of sight. Frontage backings stay inside the viewport. Occupied cells show a barred door and lock. Open cells show a retracted grille. `cell_gates.visible` reads the authoritative occupancy records without calling the release-capable custody command. Passage, collision and targeting remain under existing systems. Bandit sprites fit the actor frame, disarmed NPCs use their equipped rig, and new civic clothing and weapon profiles carry through to actor art.

## Verification

The geometry follow-up registers all twelve frontier doors in `building_shell_anchors.json` using full, untrimmed canvas coordinates. A regression checks that each anchor maps to the same source pixels as its animated leaf. The software fit uses the matching alpha threshold for frontier art and scales one-pixel strips without interpolation to avoid a native Windows scaler failure. The bounded building geometry audit passed 2,484 cases across 69 facades, plus four door assets and 26 homestead assets. All 53 related exterior, pointer, GPU, architecture and presentation tests passed.

- 65 bounded tests passed for Listening, frontier visuals, character models, GPU buildings, frontier gameplay, weather audio, local sound, stamina and multi-door architecture. Integration checks also covered skills, action cadence, interiors, water and combat. A broader terminal UI run reached its 180-second bound during repeated fixture generation. Relevant HUD and startup checks were run separately.
- On a disposable copy of a generated world, walking closer to two bandits changed distant fragments into an intelligible prison report. Starting one XP below level two produced a Chronicle award of two talent points and one attribute point, a mixer trigger and a Journal entry. The entry and XP survived save and reload. `tools/verify_save.py` passed.
- Actual Windows OpenGL rendering was inspected at the origin picker, camp, speech exchange, prison entrance, warden desk and cell doors. Camera positions for inspection used a throwaway copy. Full release hardening remains separate.
