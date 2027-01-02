"""FinMind 取數（含簡單快取）。需要環境變數 FINMIND_TOKEN，且帳號為 Sponsor 等級。"""
from __future__ import annotations

import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

FINMIND_URL = "https://api.finmindtrade.com/api/v4/data"
_CACHE: dict[tuple, tuple[float, list]] = {}
_LOCK = threading.Lock()
_MAX_CACHE = 400
_QUOTA_UNTIL = [0.0]  # 402 之後到下個整點前不再打 FinMind（額度每小時重置）


def _next_hour(now: float) -> float:
    return (int(now) // 3600 + 1) * 3600


class SponsorError(Exception):
    """kind: 'tier' = 金鑰沒設或等級不夠；'quota' = 額度用完；'net' = 其他。"""

    def __init__(self, msg: str, kind: str = "net"):
        super().__init__(msg)
        self.kind = kind


def taipei_today() -> dt.date:
    return (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)).date()


def fetch(dataset: str, data_id: str = "", start: str = "", end: str = "", ttl: int = 3600,
          timeout: int = 25) -> list[dict]:
    key = (dataset, data_id, start, end)
    now = time.time()
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
        if now < _QUOTA_UNTIL[0]:
            raise SponsorError("FinMind 這個小時的額度用完了，下個整點後再試", "quota")
    q = {"dataset": dataset}
    if data_id:
        q["data_id"] = data_id
    if start:
        q["start_date"] = start
    if end:
        q["end_date"] = end
    req = urllib.request.Request(FINMIND_URL + "?" + urllib.parse.urlencode(q),
                                 headers={"User-Agent": "taiwanstock-sponsor/1.0"})
    token = os.getenv("FINMIND_TOKEN", "")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            payload = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        msg = ""
        try:
            msg = json.loads(e.read().decode("utf-8")).get("msg", "")
        except Exception:
            pass
        if e.code == 402 or "upper limit" in msg.lower():
            with _LOCK:
                _QUOTA_UNTIL[0] = _next_hour(time.time())
            raise SponsorError("FinMind 這個小時的額度用完了，下個整點後再試", "quota") from e
        if e.code in (400, 403) and "level" in msg.lower():
            raise SponsorError("後端的 FinMind 金鑰不是 Sponsor 等級（%s）" % msg[:60], "tier") from e
        raise SponsorError("FinMind %s：HTTP %s %s" % (dataset, e.code, msg[:80])) from e
    except Exception as e:
        raise SponsorError("FinMind %s 連線失敗：%s" % (dataset, e)) from e
    rows = payload.get("data") or []
    with _LOCK:
        if len(_CACHE) >= _MAX_CACHE:
            for k in sorted(_CACHE, key=lambda k: _CACHE[k][0])[:_MAX_CACHE // 4]:
                _CACHE.pop(k, None)
        _CACHE[key] = (now, rows)
    return rows


def recent_trading_dates(stock_id: str, n: int = 25) -> tuple[list[str], list[dict]]:
    """這檔股票最近 n 個有成交的日期（舊到新）與日線。日線是免費資料。"""
    today = taipei_today()
    rows = fetch("TaiwanStockPrice", stock_id, (today - dt.timedelta(days=n * 2 + 10)).isoformat(),
                 today.isoformat(), ttl=900)
    rows = [r for r in rows if float(r.get("Trading_Volume") or 0) > 0]
    rows.sort(key=lambda r: str(r["date"]))
    return [str(r["date"]) for r in rows][-n:], rows
