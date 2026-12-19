#!/usr/bin/env python3
"""Independent validation of the cohort counting method used by
launchpad-survival/src/fetch_cohorts.py.

For each selected (launchpad, cohort-day, filter) combination, count pools
two ways back-to-back against the live CoinGecko megafilter index:

  (a) binary search for the last non-empty page -- count_pools() copied
      verbatim in logic from fetch_cohorts.py, including the pipeline's
      bound (a filtered count is bounded above by the same cohort's
      binary-searched total, exactly as cohort_job() does);
  (b) full pagination, page by page until an empty page, counting every
      row, checking for duplicate pool addresses across pages, checking
      that every page except the last holds exactly 20 rows, and checking
      that pool_created_at is non-increasing across the concatenated rows
      (sort=pool_created_at_desc).

If (a) and (b) disagree, the pair is repeated once immediately, so a
one-off difference caused by the live index moving between the two counts
(sliding cohort window, reserve/volume/tx thresholds being crossed) can be
told apart from a method error, which would reproduce.

Auth: COINGECKO_API_KEY from the environment, else ~/.coingecko/api_key --
the same pattern as fetch_cohorts.py. The key is never printed or written
to any output file.

Usage: python3 validate_pagination.py
Writes validation_results.json next to this script and prints a table.
Calls are sequential with a small polite delay; total is a few hundred.
"""
import base64
import http.client
import json
import os
import sys
import threading
import time
import urllib.parse
from collections import Counter
from datetime import datetime, timezone

PAGE_SIZE = 20
MAX_PAGES = 250          # safety cap: never paginate a runaway cohort
POLITE_DELAY_S = 0.1     # sequential calls; well under Analyst rate limits

# Filter definitions locked in METHODOLOGY.md / fetch_cohorts.py
FILTERS = {
    "total": {},
    "reserve_10000": {"reserve_in_usd_min": 10000},
    "real_liquidity": {"reserve_in_usd_min": 1000,
                       "h24_volume_usd_min": 100, "tx_count_min": 5},
}

# (dex, cohort_days, filter_name)
CASES = (
    [("raydium-launchlab", d, "real_liquidity") for d in range(1, 7)]
    + [("meteora-dbc", d, "real_liquidity") for d in range(1, 7)]
    + [
        ("letsbonk-fun", 6, "total"),          # small-launchpad total
        ("moonshot", 3, "total"),              # small-launchpad total
        ("raydium-launchlab", 1, "total"),     # medium total, hundreds
        ("pump-fun", 3, "real_liquidity"),     # filtered, multi-page
        ("pump-fun", 1, "reserve_10000"),      # filtered, multi-page
    ]
)


def api_key() -> str:
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if not key:
        fallback = os.path.expanduser("~/.coingecko/api_key")
        if os.path.exists(fallback):
            key = open(fallback).read().strip()
    if not key:
        sys.exit("Set COINGECKO_API_KEY or ~/.coingecko/api_key")
    return key


KEY = api_key()
CALLS = 0
_local = threading.local()


def _conn():
    """Persistent HTTPS connection (proxy-aware keep-alive), as pipeline."""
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
                "User-Agent": "launchpad-survival-validation/0.1"})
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
            time.sleep(POLITE_DELAY_S)
            return json.loads(body)
        except Exception:
            _local.c = None  # drop possibly-dead connection, retry fresh
            if attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def page_rows(params, page):
    d = get("/onchain/pools/megafilter", {**params, "page": page})
    return d.get("data", [])


def count_pools(params, max_count=None, probe_log=None) -> int:
    """Exact count via binary search on the last non-empty page.

    Logic copied verbatim from fetch_cohorts.py; probe_log only records
    (page, rows) for each page actually fetched.
    """
    cache = {}

    def plen(page):
        if page not in cache:
            cache[page] = len(page_rows(params, page))
            if probe_log is not None:
                probe_log.append({"page": page, "rows": cache[page]})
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


def full_pagination(params):
    """Fetch every page until an empty one; count rows, audit duplicates,
    page lengths, and created_at ordering."""
    addresses = []
    created = []
    page_lengths = []
    truncated = False
    page = 1
    while True:
        if page > MAX_PAGES:
            truncated = True
            break
        rows = page_rows(params, page)
        page_lengths.append(len(rows))
        if not rows:
            break
        for x in rows:
            a = x.get("attributes", {})
            addresses.append(a.get("address"))
            created.append(a.get("pool_created_at"))
        page += 1

    counts = Counter(addresses)
    duplicates = sorted(addr for addr, n in counts.items() if n > 1)
    non_empty_lengths = page_lengths[:-1] if page_lengths and page_lengths[-1] == 0 \
        else page_lengths
    short_pages = [i + 1 for i, n in enumerate(non_empty_lengths[:-1])
                   if n != PAGE_SIZE]
    order_violations = 0
    missing_created = sum(1 for t in created if not t)
    for prev, cur in zip(created, created[1:]):
        if prev and cur and cur > prev:  # ISO strings sort chronologically
            order_violations += 1
    return {
        "count": len(addresses),
        "unique_addresses": len(counts),
        "duplicate_addresses": duplicates,
        "duplicate_rows": len(addresses) - len(counts),
        "page_lengths": page_lengths,
        "pages_fetched_including_empty": len(page_lengths),
        "short_nonfinal_pages": short_pages,
        "created_at_order_violations": order_violations,
        "missing_created_at": missing_created,
        "truncated_at_max_pages": truncated,
        "addresses": addresses,
    }


def run_pair(base_params, filter_name):
    """One binary-search count + one full pagination, back to back.
    For filtered counts the bound is the cohort total binary-searched
    first, exactly as cohort_job() in the pipeline does."""
    params = {**base_params, **FILTERS[filter_name]}
    out = {"params": params}

    bound = None
    if filter_name != "total":
        start_calls, start = CALLS, now_iso()
        bound_probes = []
        bound = count_pools(base_params, probe_log=bound_probes)
        out["bound_total_binary"] = {
            "count": bound, "started_at_utc": start, "ended_at_utc": now_iso(),
            "http_calls": CALLS - start_calls, "probes": bound_probes,
            "params": base_params,
        }

    start_calls, start = CALLS, now_iso()
    probes = []
    binary_count = count_pools(params, max_count=bound, probe_log=probes)
    out["binary_search"] = {
        "count": binary_count, "bound_max_count": bound,
        "started_at_utc": start, "ended_at_utc": now_iso(),
        "http_calls": CALLS - start_calls, "probes": probes,
    }

    start_calls, start = CALLS, now_iso()
    pag = full_pagination(params)
    pag["started_at_utc"] = start
    pag["ended_at_utc"] = now_iso()
    pag["http_calls"] = CALLS - start_calls
    out["full_pagination"] = pag

    out["difference_pagination_minus_binary"] = pag["count"] - binary_count
    out["match"] = pag["count"] == binary_count
    return out


def main():
    run_started = now_iso()
    cases = []
    for dex, days, filter_name in CASES:
        base = {"networks": "solana", "dexes": dex,
                "pool_created_hour_min": 24 * days,
                "pool_created_hour_max": 24 * days + 24,
                "sort": "pool_created_at_desc"}
        case = {"dex": dex, "cohort_days": days, "filter": filter_name,
                "started_at_utc": now_iso()}
        pair = run_pair(base, filter_name)
        case["attempts"] = [pair]
        if not pair["match"]:
            print(f"  MISMATCH {dex} {days}d {filter_name}: "
                  f"binary={pair['binary_search']['count']} "
                  f"pagination={pair['full_pagination']['count']} "
                  f"-- repeating pair once", flush=True)
            case["attempts"].append(run_pair(base, filter_name))
        case["ended_at_utc"] = now_iso()
        last = case["attempts"][-1]
        case["final_match"] = last["match"]
        case["any_match"] = any(a["match"] for a in case["attempts"])
        cases.append(case)
        print(f"{dex:18s} {days}d {filter_name:15s} "
              f"binary={pair['binary_search']['count']:5d} "
              f"pagination={pair['full_pagination']['count']:5d} "
              f"dup={pair['full_pagination']['duplicate_rows']} "
              f"match={pair['match']} calls_so_far={CALLS}", flush=True)

    payload = {
        "validation": "binary-search last-page count vs full pagination, "
                      "CoinGecko /onchain/pools/megafilter",
        "run_started_at_utc": run_started,
        "run_ended_at_utc": now_iso(),
        "endpoint": "https://pro-api.coingecko.com/api/v3/onchain/pools/megafilter",
        "page_size": PAGE_SIZE,
        "method_binary_search": "count_pools() logic copied from "
            "fetch_cohorts.py; filtered counts bounded by the same "
            "cohort's binary-searched total, as in cohort_job()",
        "method_full_pagination": "pages 1..N until empty page; every row "
            "counted; duplicate pool addresses, page lengths and "
            "pool_created_at ordering audited",
        "repeat_policy": "a mismatched pair is repeated once immediately "
            "to separate live-index movement from method error",
        "total_http_calls": CALLS,
        "cases": cases,
        "summary": {
            "cases": len(cases),
            "cases_matching_first_attempt":
                sum(1 for c in cases if c["attempts"][0]["match"]),
            "cases_matching_any_attempt":
                sum(1 for c in cases if c["any_match"]),
            "total_duplicate_rows_first_attempts": sum(
                c["attempts"][0]["full_pagination"]["duplicate_rows"]
                for c in cases),
            "total_order_violations_first_attempts": sum(
                c["attempts"][0]["full_pagination"]
                 ["created_at_order_violations"] for c in cases),
        },
    }
    out_path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "validation_results.json")
    with open(out_path, "w") as f:
        json.dump(payload, f, indent=2)
    print(f"\nWrote {out_path}")
    print(json.dumps(payload["summary"], indent=2))
    print(f"total_http_calls={CALLS}")


if __name__ == "__main__":
    main()
