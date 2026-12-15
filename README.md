# Solana Launchpad Survival

**Of the tokens born on a Solana launchpad, how many still have real
liquidity a week — or a month — later?**

A live dashboard + reproducible data pipeline built for the CoinGecko
Long Tail hackathon (Analytics, Data & Media track), 13–15 Dec 2026.
New project, built from scratch during the hackathon window.

**Headline numbers (snapshot 15 Dec 2026, 922 API calls):** Pump.fun
saw 46,684 pools born in the last day; of the cohort born a day
earlier, 692 of 43,501 (1.59%) still had real liquidity, and at six
days only 44 of 42,711 (0.103%). Raydium LaunchLab held up best at
one day (15 of 724, 2.07%), then Meteora DBC (11 of 1,581, 0.70%);
LetsBonk.fun and Moonit had no one-day real-liquidity survivors.

## What it shows
- Survival curves (ages 0–7, 14, 30 days, log scale) per launchpad:
  Pump.fun, LetsBonk.fun, Raydium LaunchLab, Meteora DBC, Moonshot, Moonit
- "Real liquidity" = pool reserve ≥ $1,000 **and** ≥ $100 traded in
  the last 24h **and** ≥ 5 transactions in the last 24h
  (our definition, not a CoinGecko field — see METHODOLOGY.md).
  Activity filters are essential: bonding curves keep four-figure
  virtual reserves long after trading stops.
- **The retention cliff:** the index prunes dead pools after ~a week,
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
