# Powered mine drainage

[Deep workings](DEEP_WORKINGS.md) · [Mine to harbor](MINE_TO_HARBOR.md) · [Blood preview](BLOOD_TERRAIN.md)

## Put a flooded mine back to work

Stand on a surface cave mouth or an excavated shaft. Open **Enter → Craft, build & farm → Install or tend a coal pump at a shaft mouth**. Choose a cardinal discharge direction. A dug ditch beside the shaft is the best choice when there are dry fields nearby. Open ground also works, though spilled water can flow back into the shaft.

Bring **4 wood, 2 iron blooms, 2 cordage and 1 coal**. Installation takes 45 game minutes, starts the pump and loads the first coal. The command checks the player, current position, accessible shaft, land permissions and the selected outlet before spending materials. Stolen units and protected equipment cannot pay for the rig.

Return to the same controls to see steam, condition, last lift, lifetime volume and outlet. A full ditch suspends pumping until it drains. If someone fills a ditch, the pipe stays idle until the ditch is restored or the outlet is changed.

| Action | Cost | Time |
| --- | --- | --- |
| Stop or start | Free | 1 minute |
| Feed the hopper | 1 coal adds 360 steam, up to 2,880 | 5 minutes |
| Redirect the pipe | Choose a different adjacent target | 10 minutes |
| Restore 100 working cycles | 1 iron bloom and 1 cordage | 20 minutes |
| Dismantle after confirmation | Recover 2 wood and 1 iron bloom. Remaining fuel is lost. | 20 minutes |

## Where the water goes

Each hour the pump looks down an unbroken shaft for up to six levels. It draws from the wettest accessible clean cell on the first wet level, considering the landing and its four cardinal neighbors. A wall, a missing ladder or an incompatible fluid prevents transfer through that cell.

A lift costs one steam per unit of water per level. A pump can move up to 120 units per hour at depth one, 60 at depth two and 20 at depth six. A working cycle consumes one point of condition even on a partial load. An idle pump spends nothing. Several rigs can share one outlet without overfilling it. Each source can supply one rig per pass, resolved by stable shaft key.

A ditch holds 100 units. Ground discharge stops at 180 units, below the 220-unit movement threshold. Once water enters a ditch it takes part in normal evaporation, irrigation and crop growth. Water on the ground uses normal gravity and lateral flow.

In the miner regression, a worker waits at a flooded ladder with 250 water two levels down. The pump lifts 60 into the adjacent ditch, leaving 190. The same worker resumes the reserved descent. After evaporation and irrigation, 52 units remain in the ditch and the adjacent wheat gains seven moisture.

## Implementation and saves

- [MinePumpCommand](../../worldseed/sim/commands.py) and the [Action Hub controls](../../worldseed/ui/pump_controls.py) keep navigation observational. Installation, fuel use, maintenance and dismantling commit through [mine_pumps](../../worldseed/systems/mine_pumps.py).
- [EnvironmentSystem](../../worldseed/systems/environment.py) runs pumps before irrigation and ordinary water flow. The optional Blood worker uses [ws_nature_v1 mode 20](../../tools/blood_terrain/workings.blood) for depth, shared capacity, throughput, fuel and wear. Python selects connected cells, checks authority and commits each transfer to the existing water and channel records.
- [MinePump](../../worldseed/systems/pump_state.py) persists in `LivingWorldState.mine_pumps` keyed by the surface position. It stores the outlet direction and type, enabled flag, fuel, condition and lift counters. The loader and save verifier share validation. Older saves start with an empty table. Schema 3, geography and RNG streams are unchanged.
- A world allows 64 installed rigs. Each checks at most 30 candidate cells per pass. Dry rigs skip terrain reads. An offline environmental block folds older hours into one lift constrained by the same intake, room, fuel and wear. When ditches exist, the last 24 hours retain hourly service. This bounds work at 25 passes per block. Offline approximation can move less water than continuous play.

## Verification

[Drainage tests](../../tests/test_powered_drainage.py) cover player commands, repair and salvage, title checks, menu navigation, changed outlets, shared sources, finite fuel, blocked intakes, dry distant rigs, crop irrigation, a miner resuming work, corrupt saves and SQLite round trips.

The Windows DLL matched Python for 4,096 generated lift rows, twelve hourly state snapshots and a coarse advance to day 30. All 189 native batches verified with zero errors or fallback, comprising 100 lift, 16 fluid, 36 channel and 37 crop batches. A temporary SQLite world saved after a 60-unit lift passed `tools/verify_save.py`. These checks cover the tested states. They do not measure frame rate or validate a long live settlement.

```powershell
python -u tools/run_ci_check.py --name drainage --timeout 160 -- python -u -m unittest -v tests.test_powered_drainage tests.test_deep_workings tests.test_irrigation_channels tests.test_phase4_miners tests.test_ui_rc2.MiningActionTests
```

The pump runs unattended between service visits. Players install the pump and can opt into manual care. [Local mine crews](SPECIALIST_CREWS.md) can now collect fuel and spare parts for automatic maintenance. The current model uses finite local water and does not simulate aquifer recharge or a pipe network.
