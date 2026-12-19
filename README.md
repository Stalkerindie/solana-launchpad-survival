# Solana Launchpad Survival

**Of the pools born on a Solana launchpad, how many still pass an
activity-based real-liquidity test days later?**

A live dashboard + reproducible data pipeline built for the CoinGecko
Long Tail hackathon (Analytics, Data & Media track), 13–15 Dec 2026.
New project, built from scratch during the hackathon window.

**Headline numbers (fresh snapshot 19 Dec 2026 12:12 UTC, 969 API
calls):** Pump.fun saw 48,073 pools born in the last day; of the
cohort born a day earlier, 839 of 54,940 (1.53%) still passed the
real-liquidity test, and at six days only 39 of 46,255 (0.084%).
Raydium LaunchLab held up best at one day (22 of 685, 3.21%), then
Meteora DBC (12 of 2,243, 0.53%). The original hackathon snapshot
(15 Dec 2026, 922 API calls) told the same story: 46,684 born,
692 of 43,501 (1.59%) at one day, 44 of 42,711 (0.103%) at six.
Machine-readable data: `data/cohorts.json` (19 Dec, current) with
earlier snapshots preserved alongside it.

## What it shows
- Survival curves (ages 0–7, 14, 30 days, log scale) per launchpad:
  Pump.fun, LetsBonk.fun, Raydium LaunchLab, Meteora DBC, Moonshot, Moonit
- "Real liquidity" = pool reserve ≥ $1,000 **and** ≥ $100 traded in
  the last 24h **and** ≥ 5 transactions in the last 24h
  (our definition, not a CoinGecko field — see METHODOLOGY.md).
  Activity filters are essential: bonding curves keep four-figure
  virtual reserves long after trading stops.
- **The retention cliff:** indexed cohort counts fall off a retention-shaped cliff after ~a week (inferred pruning of inactive pools),
  so exact survival rates exist for ages 0–6 days; at 7/14/30 days
  survivor counts are exact and rates are estimated against recent
  birth volume, drawn hollow and labelled. The cliff itself is charted.
- Top surviving pools from the 7-day cohort, with explorer links
- Methodology and known biases stated on the page, not hidden

## Run it
```bash
cp .env.example .env   # add your CoinGecko Analyst API key
export $(cat .env | xargs)
python3 src/fetch_cohorts.py     # writes data/cohorts.json
python3 src/build_dashboard.py   # writes public/index.html
python3 -m http.server -d public 8000
```
No dependencies beyond Python 3.10+ standard library.
The dashboard is a static page with the data snapshot embedded, so it
can be hosted anywhere; re-run the two commands to refresh it.

## How Coingecko API is used
CoinGecko onchain data is the entire dataset — there is no other
data source. Base `https://pro-api.coingecko.com/api/v3`, header
`x-cg-pro-api-key`, key read from the `COINGECKO_API_KEY` env var
(never in client code or this repo).

- `GET /onchain/networks/solana/dexes` — discover launchpad DEX IDs
- `GET /onchain/pools/megafilter` (Analyst+) — the core endpoint.
  Cohorts are defined with `networks=solana`, `dexes=<launchpad>`,
  `pool_created_hour_min/max` (birth window), and survival filters
  `reserve_in_usd_min`, `h24_volume_usd_min`, `tx_count_min`.
  Megafilter returns 20 pools/page with no total, so counts are exact
  via binary search on the last non-empty page.
- `GET /onchain/networks/solana/tokens/{address}` — spot checks of
  token `total_reserve_in_usd` and `launchpad_details` (graduation)
  against pool reserve.
- `GET /onchain/networks/solana/pools/{pool}/ohlcv/day` — survivor
  price history.

Data attribution: market data by CoinGecko, shown in the dashboard footer.

## How Solana is used
The subject is Solana launchpads themselves: every cohort is pools
created on Solana launchpad programs (Pump.fun, LetsBonk.fun, Raydium
LaunchLab, Meteora DBC, Moonshot, Moonit), identified by their
CoinGecko/GeckoTerminal DEX IDs on the `solana` network. Survivor
rows link to the token mint and pool address on Solana explorers so
any number can be verified on-chain.

## Methodology & biases
See [METHODOLOGY.md](METHODOLOGY.md) — definitions were locked
before the first full pull, and known biases (indexed-pool
denominator, graduation migration, wash activity) are disclosed
there and in the UI.

## License
MIT
