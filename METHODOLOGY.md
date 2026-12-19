# Methodology — Solana Launchpad Survival

Definitions locked 13 Dec 2026 before the first full pull; the
retention-cliff correction below was discovered in that first pull
the same night and is disclosed rather than smoothed over.

## Question
Of the tokens born on a Solana launchpad, how many still have real
liquidity days later — per launchpad?

## Cohort definition
A cohort is every pool created on one launchpad DEX during a 24-hour
window ending N days ago, queried live from the CoinGecko API
`/onchain/pools/megafilter` with `networks=solana`,
`dexes=<launchpad>`, `pool_created_hour_min=24*N`,
`pool_created_hour_max=24*N+24`. Launchpads are DEX IDs in the
CoinGecko onchain API (`/onchain/networks/solana/dexes`): `pump-fun`,
`letsbonk-fun`, `raydium-launchlab`, `meteora-dbc`, `moonshot`,
`moonit`. (Boop.fun, Wavebreak, Token Mill: no pools newer than
Sep–Nov 2025 — excluded as inactive.)

## "Real liquidity" (headline survival definition)
At query time: `reserve_in_usd >= 1000` AND `h24_volume_usd >= 100`
AND 24h transaction count `>= 5`. Our definition, not a CoinGecko
field. The activity filters are essential: bonding-curve pools keep
a four-figure *virtual* reserve long after trading stops (on
13 Dec 2026, 27,764 of 45,851 Pump.fun pools in the 1-day cohort had
reserve ≥ $1,000, but only 807 also traded in the last 24h), so a
reserve-only threshold would overstate survival ~34× (27,764 ÷ 807).

## The retention cliff (key correction)
The index does **not** retain dead pools indefinitely. Pump.fun
cohort sizes by age on 13 Dec 2026: ~39k–46k pools/day for ages
0–6 days, then 5,176 (7d), 2,473 (8d), 913 (10d), 502 (14d),
311 (30d). Launch volume did not fall 100× in a month; the index
prunes inactive pools after about a week. Consequences, handled
explicitly in the dashboard:

1. **Ages 0–6 days: exact rates.** Denominator = all births that
   day (full retention), numerator = real-liquidity survivors.
2. **Ages 7/14/30 days: survivor counts are exact, rates are
   estimated.** Active survivors remain indexed, so "44 pools born
   7 days ago still trade with real liquidity" is a count. The
   birth denominator for that day is no longer observable, so the
   rate is estimated against the launchpad's recent daily birth
   volume (ages 0–6, shown as a range), assuming launch volume is
   roughly stable. Estimated points are drawn hollow and labelled.
3. The naive rate (survivors ÷ retained pools) is never shown as
   survival — it rises with age precisely because the dead are
   forgotten. The retention curve itself is charted as a finding.

## Counting method
Megafilter returns 20 pools/page and no total, so totals are counted
exactly by binary-searching the last non-empty page for each filter
combination. No sampling, no extrapolation of counts.

## Other known biases
- **Graduation:** a graduated token migrates to a new pool; its
  birth pool can look dead while the token lives elsewhere,
  understating survival for that minority. Spot checks 13 Dec 2026:
  pool reserve ≈ token `total_reserve_in_usd` for top cohort pools.
- **One pool ≠ one token:** we count birth pools on the launchpad
  DEX, which is the launch event.
- **Snapshot:** reserve/volume as of query time; timestamp shown.
- **Wash activity:** thresholds are a low bar for "not abandoned",
  not proof of organic demand.
- **Small launchpads:** LetsBonk/Moonshot/Moonit birth counts are
  tens/day; their rates carry wide uncertainty and are flagged.

## Endpoints used
- `GET /onchain/networks/solana/dexes` — launchpad DEX IDs
- `GET /onchain/pools/megafilter` (Analyst+) — cohort counts:
  `pool_created_hour_min/max`, `reserve_in_usd_min`,
  `h24_volume_usd_min`, `tx_count_min`, `sort`, `page`
- `GET /onchain/networks/solana/tokens/{address}` — token reserve /
  `launchpad_details` graduation spot checks
- `GET /onchain/networks/solana/pools/{pool}/ohlcv/day` — survivor history
Base: `https://pro-api.coingecko.com/api/v3`, header `x-cg-pro-api-key`.
