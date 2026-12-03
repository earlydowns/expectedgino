"""Thin client for the NHL's public API with an on-disk cache.
Finished games are cached forever; live data (schedule weeks with unplayed games,
goalie summary) uses a max-age. Every network call is counted and logged."""
import gzip, json, os, time, urllib.request, urllib.error
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache")
WEB = "https://api-web.nhle.com/v1"
STATS = "https://api.nhle.com/stats/rest/en"
CALLS = {"made": 0, "cache_hits": 0, "failed": 0}
UA = {"User-Agent": "Mozilla/5.0 (expectedgino pipeline)"}

def _http_json(url, retries=3):
    if os.environ.get("NHL_SIMULATE_OUTAGE"):  # test hook for the fail-soft path
        CALLS["failed"] += 1; raise RuntimeError("simulated outage")
    for i in range(retries):
        try:
            CALLS["made"] += 1
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise
            time.sleep(2 * (i + 1))
        except Exception:
            time.sleep(2 * (i + 1))
    CALLS["failed"] += 1
    raise RuntimeError(f"failed after {retries} tries: {url}")

def _read(path):
    op = gzip.open if path.endswith(".gz") else open
    with op(path, "rt") as f:
        return json.load(f)

def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    op = gzip.open if path.endswith(".gz") else open
    tmp = path + ".tmp"
    with op(tmp, "wt") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)

def cached(url, path, max_age=None, transform=None, keep_if=None):
    """Return JSON for url, from cache when fresh. max_age=None means cache forever.
    Expiring entries store their fetch time inside the file ({"_fetched": epoch, "data": ...}),
    because a git checkout resets file modification times on every CI run.
    keep_if(obj) decides whether the response may be written to the cache."""
    if os.path.exists(path):
        raw = _read(path)
        if max_age is None:
            CALLS["cache_hits"] += 1
            return raw["data"] if isinstance(raw, dict) and "_fetched" in raw else raw
        if isinstance(raw, dict) and "_fetched" in raw and time.time() - raw["_fetched"] < max_age:
            CALLS["cache_hits"] += 1
            return raw["data"]
    try:
        obj = _http_json(url)
    except Exception:
        if os.path.exists(path):  # fail soft: stale copy beats nothing
            print(f"  WARN using stale cache for {url}")
            raw = _read(path)
            return raw["data"] if isinstance(raw, dict) and "_fetched" in raw else raw
        raise
    if transform:
        obj = transform(obj)
    if keep_if is None or keep_if(obj):
        _write(path, obj if max_age is None else {"_fetched": time.time(), "data": obj})
    return obj

def log_calls(label=""):
    print(f"API calls this run{label}: {CALLS['made']} made, {CALLS['cache_hits']} cache hits, "
          f"{CALLS['failed']} failed (NHL API: no key, no published limit)")
