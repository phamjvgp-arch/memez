"""Tiny HTTP helper (standard library only) with pacing and retries."""
import json
import time
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (compatible; memecoin-radar/1.0; personal read-only screener)"


class FetchError(Exception):
    pass


class Http:
    def __init__(self, min_interval=0.0, fetcher=None):
        self.min_interval = min_interval
        self._last = 0.0
        self._fetcher = fetcher          # tests inject a fake here
        self.errors = []                 # human-readable failures for the status line
        self.calls = 0

    def get_json(self, url, retries=2, timeout=20):
        self.calls += 1
        if self._fetcher is not None:
            return self._fetcher(url)
        last_err = None
        for attempt in range(retries + 1):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.time()
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                last_err = f"HTTP {e.code}"
                if e.code == 429:
                    time.sleep(8 * (attempt + 1))
                elif e.code >= 500:
                    time.sleep(2 * (attempt + 1))
                else:
                    break
            except Exception as e:  # timeouts, DNS, bad JSON
                last_err = type(e).__name__
                time.sleep(2 * (attempt + 1))
        raise FetchError(f"{url.split('?')[0]} -> {last_err}")

    def try_json(self, url, default=None, **kw):
        """Like get_json but never raises; failures are recorded in self.errors."""
        try:
            return self.get_json(url, **kw)
        except FetchError as e:
            self.errors.append(str(e))
            return default
