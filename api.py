"""Small bounded BSD v2 client. Token is only read from the process environment."""
import json, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone

BASE = "https://sports.bzzoiro.com/api/v2/"
class StopBudget(Exception): pass
class APIError(Exception): pass

class API:
    def __init__(self, token, state, run_budget=110, daily_budget=6000):
        self.token, self.state = token, state
        self.run_budget, self.daily_budget, self.used = run_budget, daily_budget, 0
        self.last = 0
        today = datetime.now(timezone.utc).date().isoformat()
        if state.get("quota", {}).get("day") != today:
            state["quota"] = {"day": today, "used": 0}
    def get(self, path, **params):
        url = urllib.parse.urljoin(BASE, path)
        if urllib.parse.urlparse(url).hostname != "sports.bzzoiro.com" or not url.startswith(BASE):
            raise APIError("Güvenli olmayan API adresi")
        if params:
            url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
        for tries in range(3):
            if self.used >= self.run_budget or self.state["quota"]["used"] >= self.daily_budget:
                raise StopBudget("İstek bütçesi doldu; ilerleme sonraki çalıştırmada sürer.")
            time.sleep(max(0, .12-(time.monotonic()-self.last)))
            self.used += 1
            self.state["quota"]["used"] += 1
            self.last = time.monotonic()
            req = urllib.request.Request(url, headers={"Authorization": "Token "+self.token, "Accept": "application/json", "User-Agent": "FutbolMerkezi/1.0"})
            try:
                with urllib.request.urlopen(req,timeout=25) as resp:
                    return json.load(resp)
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    raise APIError("401: BZZOIRO_TOKEN geçersiz veya eksik.")
                if e.code == 429:
                    raise StopBudget("BSD 429: kota/hız sınırı; sonraki çalıştırmayı bekleyin.")
                if e.code in (403, 402, 404):
                    return None
                if e.code >= 500 and tries < 2:
                    time.sleep(2**tries); continue
                raise APIError(f"HTTP {e.code}: {urllib.parse.urlparse(url).path}")
            except (TimeoutError, urllib.error.URLError, json.JSONDecodeError):
                if tries < 2:
                    time.sleep(2**tries); continue
                raise APIError(f"Bağlantı hatası: {urllib.parse.urlparse(url).path}")
    def pages(self, path, **params):
        params.setdefault("limit", 200)
        odds = path == "odds/"
        filtered = params.get("is_live") == "false"

        def page_rows(items):
            for row in items:
                # Overwrite any provider field with our actual request context.
                yield dict(row, _filtered_nonlive=filtered) if odds else row

        result = self.get(path, **params)
        while result is not None:
            if isinstance(result, list):
                yield from page_rows(result); return
            if "results" not in result:
                raise APIError(f"Beklenmeyen liste şeması: {path}")
            yield from page_rows(result["results"])
            nxt = result.get("next")
            if not nxt: return
            if odds:
                query = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query, keep_blank_values=True)
                filtered = query.get("is_live") == ["false"] and query.get("event_id") == [str(params.get("event_id"))]
            result = self.get(nxt)
