"""每週體檢第 8 輪（效能）：時光機讀快取不等待、FinMind 額度用完後不再重打、下單前檢查共用快照。
全部 mock，不連網。Run: python -m pytest -q tests/test_perf8.py"""
import datetime as dt
import io
import json
import time
import urllib.error

import pytest

from daytrade import data as D
from daytrade import precheck as pc
from sponsor import data as SD


def fake_day_rows(ds):
    rows, p = [], 100.0
    t = dt.datetime.fromisoformat(ds + "T09:00:00")
    for m in range(270):
        rows.append({"date": ds, "minute": (t + dt.timedelta(minutes=m)).strftime("%H:%M:%S"),
                     "open": p, "high": p + 0.5, "low": p - 0.5, "close": p, "volume": 10})
    return rows


def test_timemachine_cached_days_do_not_sleep(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "CACHE_DIR", tmp_path)
    calls = []
    monkeypatch.setattr(D, "fetch_finmind_day", lambda sid, ds, token=None: calls.append(ds) or fake_day_rows(ds))
    sleeps = []
    monkeypatch.setattr(D.time, "sleep", lambda s: sleeps.append(s))
    cold = D.load_sessions_finmind("2330", "2026-12-31", 250, token="x")
    assert len(cold) == 250 and len(calls) >= 250 and sleeps      # 冷的：有打網路，照樣每批停一下
    calls.clear(); sleeps.clear()
    warm = D.load_sessions_finmind("2330", "2026-12-31", 250, token="x")
    assert warm == cold
    assert calls == [] and sleeps == []                            # 熱的：全讀磁碟，不打網路也不等待


def test_timemachine_warm_250_days_is_fast(tmp_path, monkeypatch):
    monkeypatch.setattr(D, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(D, "fetch_finmind_day", lambda sid, ds, token=None: fake_day_rows(ds))
    D.load_sessions_finmind("2330", "2026-12-31", 250, token="x", pause=0)
    t = time.time()
    D.load_sessions_finmind("2330", "2026-12-31", 250, token="x")   # 預設 pause=0.3
    assert time.time() - t < 3.0                                     # 修之前約 13 秒（約 44 批 × 0.3 秒）


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


@pytest.fixture
def fresh_sponsor(monkeypatch):
    SD._CACHE.clear()
    monkeypatch.setattr(SD, "_QUOTA_UNTIL", [0.0])
    yield
    SD._CACHE.clear()


def test_sponsor_quota_402_stops_further_calls_until_next_hour(fresh_sponsor, monkeypatch):
    hits = []

    def urlopen(req, timeout=0):
        hits.append(req.full_url)
        raise urllib.error.HTTPError(req.full_url, 402, "Payment Required", {},
                                     io.BytesIO(json.dumps({"msg": "Requests reach the upper limit"}).encode()))
    monkeypatch.setattr(SD.urllib.request, "urlopen", urlopen)
    for ds in ("TaiwanStockDayTrading", "TaiwanStockTradingDailyReport", "TaiwanStockPriceTick"):
        with pytest.raises(SD.SponsorError) as e:
            SD.fetch(ds, "2330", "2026-12-31", "2026-12-31")
        assert e.value.kind == "quota"
    assert len(hits) == 1                                  # 第一次 402 之後，其他都不再打 FinMind
    assert SD._QUOTA_UNTIL[0] == SD._next_hour(time.time())


def test_sponsor_quota_cooldown_expires_and_cache_still_served(fresh_sponsor, monkeypatch):
    SD._CACHE[("TaiwanStockPrice", "2330", "a", "b")] = (time.time(), [{"x": 1}])
    SD._QUOTA_UNTIL[0] = time.time() + 600
    assert SD.fetch("TaiwanStockPrice", "2330", "a", "b") == [{"x": 1}]   # 快取內的照給
    SD._QUOTA_UNTIL[0] = time.time() - 1
    monkeypatch.setattr(SD.urllib.request, "urlopen",
                        lambda req, timeout=0: _Resp(json.dumps({"data": [{"y": 2}]}).encode()))
    assert SD.fetch("TaiwanStockDayTrading", "2330", "a", "b") == [{"y": 2}]  # 過了整點恢復


def test_next_hour():
    assert SD._next_hour(7200.0) == 10800
    assert SD._next_hour(7199.5) == 7200


@pytest.fixture
def fresh_snap():
    pc._SNAP_CACHE.clear()
    yield
    pc._SNAP_CACHE.clear()


def test_precheck_snapshot_is_shared_for_quick_rechecks(fresh_snap, monkeypatch):
    today = pc.taipei_today().isoformat()
    calls = []
    monkeypatch.setattr(pc, "finmind_snapshot", lambda sid: calls.append(sid) or
                        {"date": today, "time": "10:00:00", "close": 80.0, "prev_close": 79.0, "vwap": 79.5})
    a = pc.today_vwap("2303")
    b = pc.today_vwap("2303")
    assert a == b and a["vwap"] == 79.5 and calls == ["2303"]
    pc.today_vwap("2330")
    assert calls == ["2303", "2330"]                         # 不同股票各自抓


def test_precheck_snapshot_expires(fresh_snap, monkeypatch):
    today = pc.taipei_today().isoformat()
    n = [0]

    def snap(sid):
        n[0] += 1
        return {"date": today, "time": "10:00:00", "close": 80.0, "prev_close": 79.0, "vwap": 79.0 + n[0]}
    monkeypatch.setattr(pc, "finmind_snapshot", snap)
    assert pc.today_vwap("2303")["vwap"] == 80.0
    t0, ttl, v = pc._SNAP_CACHE["2303"]
    assert ttl == pc.SNAP_TTL_LIVE
    pc._SNAP_CACHE["2303"] = (t0 - ttl - 1, ttl, v)          # 假裝過了 15 秒
    assert pc.today_vwap("2303")["vwap"] == 81.0


def test_precheck_closed_day_snapshot_uses_idle_ttl(fresh_snap, monkeypatch):
    monkeypatch.setattr(pc, "finmind_snapshot", lambda sid: {"date": "2000-01-03", "time": "13:30:00",
                                                             "close": 82.3, "prev_close": 81.0, "vwap": None})
    out = pc.today_vwap("2303")
    assert out["prev_close"] == 82.3 and pc._SNAP_CACHE["2303"][1] == pc.SNAP_TTL_IDLE
