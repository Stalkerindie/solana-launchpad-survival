#!/usr/bin/env python3
"""Fetch Solana launchpad survival cohorts from the CoinGecko API.

Counts are exact: megafilter returns 20 pools/page with no total, so
each count binary-searches the last non-empty page. See METHODOLOGY.md.

Usage: COINGECKO_API_KEY=... python3 src/fetch_cohorts.py
Writes data/cohorts.json (and prints a summary table).
"""
import base64
import concurrent.futures
import http.client
import json
import os
import sys
import threading
import time
import urllib.parse
from datetime import datetime, timezone

BASE = "https://pro-api.coingecko.com/api/v3"
LAUNCHPADS = [
    ("pump-fun", "Pump.fun"),
    ("letsbonk-fun", "LetsBonk.fun"),
    ("raydium-launchlab", "Raydium LaunchLab"),
    ("meteora-dbc", "Meteora DBC"),
    ("moonshot", "Moonshot"),
    ("moonit", "Moonit"),
]
COHORT_DAYS = [0, 1, 2, 3, 4, 5, 6, 7, 14, 30]
# (key, extra megafilter params) — definitions locked in METHODOLOGY.md
FILTERS = [
    ("total", {}),
    ("reserve_10000", {"reserve_in_usd_min": 10000}),
    ("real_liquidity", {"reserve_in_usd_min": 1000,
                        "h24_volume_usd_min": 100, "tx_count_min": 5}),
]
# each filter's count is <= total (search bound)
BOUND = {"reserve_10000": "total", "real_liquidity": "total"}
PAGE_SIZE = 20


def api_key() -> str:
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if not key:
        fallback = os.path.expanduser("~/.coingecko/api_key")
        if os.path.exists(fallback):
            key = open(fallback).read().strip()
    if not key:
        sys.exit("Set COINGECKO_API_KEY (see .env.example)")
    return key


KEY = api_key()
CALLS = 0


_local = threading.local()


def _conn():
    """Persistent HTTPS connection per thread (proxy-aware keep-alive).

    Fresh TLS+proxy handshakes cost ~1.5s/call here; keep-alive is ~0.4s.
    """
    c = getattr(_local, "c", None)
    if c is not None:
        return c
    proxy = urllib.parse.urlparse(
        os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or "")
    if proxy.hostname:
        c = http.client.HTTPSConnection(proxy.hostname, proxy.port, timeout=30)
        headers = {}
        if proxy.username:
            cred = base64.b64encode(
                f"{urllib.parse.unquote(proxy.username)}:"
                f"{urllib.parse.unquote(proxy.password or '')}".encode()
            ).decode()
            headers["Proxy-Authorization"] = "Basic " + cred
        c.set_tunnel("pro-api.coingecko.com", 443, headers=headers)
    else:
        c = http.client.HTTPSConnection("pro-api.coingecko.com", 443, timeout=30)
    _local.c = c
    return c


def get(path, params):
    global CALLS
    url = "/api/v3" + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            c = _conn()
            c.request("GET", url, headers={
                "x-cg-pro-api-key": KEY, "accept": "application/json",
                "User-Agent": "launchpad-survival/0.1"})
            r = c.getresponse()
            body = r.read()
            CALLS += 1
            if r.status in (408, 429) or r.status >= 500:
                if attempt == 3:
                    raise RuntimeError(f"HTTP {r.status}: {body[:200]!r}")
                time.sleep(3 * (attempt + 1))
                continue
            if r.status != 200:
                raise RuntimeError(f"HTTP {r.status}: {body[:200]!r}")
            return json.loads(body)
        except Exception:
            _local.c = None  # drop possibly-dead connection, retry fresh
            if attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))


def page_len(params, page):
    d = get("/onchain/pools/megafilter", {**params, "page": page})
    return len(d.get("data", []))


def count_pools(params, max_count=None) -> int:
    """Exact count via binary search on the last non-empty page.

    max_count (a superset filter's count) bounds the search above.
    """
    cache = {}

    def plen(page):
        if page not in cache:
            cache[page] = page_len(params, page)
        return cache[page]

    if plen(1) == 0:
        return 0
    if max_count is not None:
        lo, hi = 1, max_count // PAGE_SIZE + 2  # hi page is empty
    else:
        lo, hi = 1, 2
        while plen(hi) > 0:
            lo, hi = hi, hi * 2
            if hi > 8192:
                break
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if plen(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo - 1) * PAGE_SIZE + plen(lo)


def cohort_job(dex, days):
    base = {"networks": "solana", "dexes": dex,
            "pool_created_hour_min": 24 * days,
            "pool_created_hour_max": 24 * days + 24,
            "sort": "pool_created_at_desc"}
    out = {}
    for name, extra in FILTERS:
        bound = out.get(BOUND[name]) if name in BOUND else None
        out[name] = count_pools({**base, **extra}, max_count=bound)
    return dex, days, out


def top_survivors(dex, days=7, limit=8):
    d = get("/onchain/pools/megafilter", {
        "networks": "solana", "dexes": dex,
        "pool_created_hour_min": 24 * days,
        "pool_created_hour_max": 24 * days + 24,
        "reserve_in_usd_min": 1000, "h24_volume_usd_min": 100,
        "tx_count_min": 5, "sort": "reserve_in_usd_desc",
        "include": "base_token", "page": 1})
    rows = []
    for x in d.get("data", [])[:limit]:
        a = x["attributes"]
        rows.append({
            "name": a.get("name"), "pool": a.get("address"),
            "reserve_usd": float(a.get("reserve_in_usd") or 0),
            "volume_h24_usd": float((a.get("volume_usd") or {}).get("h24") or 0),
            "created_at": a.get("pool_created_at"),
            "token": (x.get("relationships", {}).get("base_token", {})
                      .get("data", {}).get("id", "").split("_", 1)[-1]),
        })
    return rows


def main():
    started = datetime.now(timezone.utc)
    jobs = [(dex, d) for dex, _ in LAUNCHPADS for d in COHORT_DAYS]
    results = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        for dex, days, out in ex.map(lambda j: cohort_job(*j), jobs):
            results.setdefault(dex, {})[str(days)] = out
            print(dex, f"{days}d", out, flush=True)
    survivors = {dex: top_survivors(dex) for dex, _ in LAUNCHPADS}
    payload = {
        "generated_at": started.isoformat(),
        "source": "CoinGecko API /onchain/pools/megafilter (Analyst)",
        "definition_real_liquidity":
            "reserve_in_usd>=1000 AND h24_volume_usd>=100 AND tx_count_24h>=5",
        "launchpads": [{"id": dex, "name": name,
                        "cohorts": results.get(dex, {}),
                        "top_survivors_7d": survivors.get(dex, [])}
                       for dex, name in LAUNCHPADS],
        "api_calls": CALLS,
    }
    os.makedirs("data", exist_ok=True)
    with open("data/cohorts.json", "w") as f:
        json.dump(payload, f, indent=2)
    print(f"\nWrote data/cohorts.json  api_calls={CALLS}")


if __name__ == "__main__":
    main()
