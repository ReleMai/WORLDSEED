# Dev80 · The city gates

## Starting and visiting

Choose Capital or Village during world creation. The generator scores actual occupied sites and checks them again after hydrology preparation. The final address uses a passable road at a staffed gate where available, then the market or prepared fallback. Gates and market frontages count as a visit. A visited place's Affairs page shows resident count, local production, housing, watch, known trade links and the composition of its council. Reading it never generates a settlement or discovers another place.

## Founding

Plan version 13 uses each existing two-by-two faction area. A faction with at least two occupied sites selects one seat by settlement potential, access, carrying capacity, defense, crossings and stable coordinates. Uninhabited regions do not compete. Local residents retain their own culture. The seat anchors the faction identity even when another settlement is seen first. A solitary outpost cannot support a capital.

The settlement ledger keeps founding population, founding prosperity, capital status and council shares. Formative conditions persist across growth and decline. Daughters draw their endowment from existing funds and cargo. Legacy rows load with zero founding population, no council and no capital designation. The save schema, terrain and water versions are unchanged. Existing settlement versions retain their previous planning rules.

Only the three possible peer markets in the same province enter the strategic ledger on first activation. Exact plans and named residents wait for a visit. Representative purses draw on existing wealth. The capital promotes up to 72 existing residents at initial activation, including up to 22 planned watch appointments. The rest use the aggregate economy and population model. Guard shifts follow the existing schedule, with staggered patrols changing posts every 90 game minutes. Lanterns affect outdoor light and spotting from 18:00 to 06:00.

## Local politics and production

The Gate Wardens, Fellowship of the Hammer, Carters' Exchange and Granary Circle divide 100 seats each month. Occupations, personal wealth, war, border pressure, road traffic, available metal and food stress influence their share. The guilds direct part of the workforce into guard, smith, merchant and farmer jobs before reservations. Spare hiring capacity is retained for the labor market. These groups are local economic interests. They do not declare wars or maintain separate stocks.

Mining and logging can benefit from purchased tools. Public implements and watch equipment wear out on staggered cycles. Personal gear that left the public stock is excluded. Commerce, recipe inputs, stocks and consumption continue through the normal economy. The deterministic domains are market-maturity, ward-patrol and tool-wear.

## Verification

Focused checks cover province ordering across culture boundaries, unoccupied sites, pre-charter towns, promotion and coin conservation, watch shifts, council labor, lighting, journal discovery, ore processing, tool use, layout replay and two-way freight. The one-seed 120-day smoke passed. Generated examples included 20 residents in Frostrest and 523 in Greenrest. A Windows terrain preparation process exited with an access violation in a concurrent diagnostic run. The same village seed then completed and passed save verification. No consistent trigger was established. Full campaign balance remains unverified.

See [physical plans](DEV80_PLANS.md), [freight accounting](DEV80_TRADE.md) and [interaction](DEV80_WAGONS.md) for contracts and limits.

## Compatibility check

Detached workshop inventories can quote mixed materials without a settlement charter. They receive no public tool bonus or wear. The tagged-material checks cover both a completed batch and a shortage with unchanged stocks. A 30-day offline exercise on a copied Greenrest world recorded 15 completed return trips, seven losses, two journeys in progress and a valid saved state.

## Windows build 81

The corrected package has a distinct release number. Keep the original Dev80 signed digest in the archive. The launcher rejects conflicting payloads under the same release number. The Dev31 startup tests now reuse immutable terrain samples for their common seed and rebuild the road graph, database and actors independently, keeping the original deadline, production world builder and gameplay assertions.
