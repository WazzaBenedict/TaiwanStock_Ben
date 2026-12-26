"""每週體檢第 7 輪（效能）：平行抓資料，但輸出要和一檔一檔抓完全一樣。全部 mock，不連網。
Run: python -m pytest -q tests/test_perf7.py"""
import datetime as dt
import random
import threading
import time

from daytrade import screener
from daytrade import timemachine as tm
from daytrade.data import SESSION_BARS, DataError
from pipeline import research as R


def synth_sessions(n=45, seed=1, vol=0.01):
    rng = random.Random(seed)
    out, d, price = {}, dt.date(2026, 6, 1), 100.0
    while len(out) < n:
        if d.weekday() < 5:
            bars = []
            for _ in range(SESSION_BARS):
                o = price
                c = max(1.0, o * (1 + rng.gauss(0, vol)))
                bars.append([o, max(o, c) * 1.001, min(o, c) * 0.999, c, 1000.0])
                price = c
            out[d.isoformat()] = bars
        d += dt.timedelta(days=1)
    return out


class Gauge:
    """記錄同時有幾個 mock 請求在跑。"""
    def __init__(self):
        self.lock, self.now, self.peak, self.calls = threading.Lock(), 0, 0, []

    def __enter__(self):
        with self.lock:
            self.now += 1
            self.peak = max(self.peak, self.now)

    def __exit__(self, *a):
        with self.lock:
            self.now -= 1


def _mock_screen(monkeypatch, tmp_path, g):
    uni = [{"stock_id": f"{1100 + i}", "name": f"S{i}", "trade_value": 1e9 - i, "date": "2026-12-24"} for i in range(12)]
    monkeypatch.setattr(screener, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(screener, "universe", lambda top: uni)
    monkeypatch.setattr(screener, "daytrade_list", lambda d: {u["stock_id"] for u in uni} - {"1101"})
    monkeypatch.setattr(screener, "flagged_lists", lambda: ({"1102"}, {"1103"}))
    monkeypatch.setattr(screener, "taipei_today", lambda: dt.date(2026, 12, 26))

    def fake_load(sid, end):
        with g:
            g.calls.append(sid)
            time.sleep(0.02)
            if sid == "1104":
                raise DataError("Yahoo 1104: boom")
            if sid == "1105":
                return synth_sessions(5)            # 天數不足
            if sid == "1106":
                return synth_sessions(45, vol=0.0001)  # 振幅太小
            return synth_sessions(45, seed=int(sid))
    monkeypatch.setattr(screener, "load_sessions", fake_load)


def test_screen_parallel_same_output_and_order(monkeypatch, tmp_path):
    g1, g4 = Gauge(), Gauge()
    _mock_screen(monkeypatch, tmp_path, g1)
    one = screener.screen(top=12, pause=0, use_cache=False, workers=1)
    _mock_screen(monkeypatch, tmp_path, g4)
    four = screener.screen(top=12, pause=0, use_cache=False, workers=4)
    assert one == four
    assert g1.peak == 1 and g4.peak > 1
    # 不可當沖、處置股不去抓；各種略過原因都還在、順序照成交值排名
    assert "1101" not in g4.calls and "1102" not in g4.calls and len(g4.calls) == 10
    kinds = [(s["stock_id"], s["kind"]) for s in four["skipped"]]
    assert kinds == [("1101", "不可當沖"), ("1102", "處置股"), ("1104", "資料失敗"), ("1105", "資料不足"), ("1106", "振幅太小")]
    assert "boom" in four["skipped"][2]["reason"]
    assert {r["stock_id"] for r in four["candidates"]} == {"1100", "1103", "1107", "1108", "1109", "1110", "1111"}
    assert next(r for r in four["candidates"] if r["stock_id"] == "1103")["attention"] is True


def test_screen_unexpected_error_still_propagates(monkeypatch, tmp_path):
    _mock_screen(monkeypatch, tmp_path, Gauge())
    monkeypatch.setattr(screener, "load_sessions", lambda sid, end: (_ for _ in ()).throw(ValueError("bad json")))
    try:
        screener.screen(top=12, pause=0, use_cache=False)
        assert False
    except ValueError as e:
        assert "bad json" in str(e)


def test_prefetch_keeps_order_and_pauses_per_stock(monkeypatch):
    slept = []
    monkeypatch.setattr(screener.time, "sleep", lambda s: slept.append(s))
    monkeypatch.setattr(screener, "load_sessions", lambda sid, end: {"d": sid})
    out = screener.prefetch_sessions(["3", "1", "2"], "2026-12-26", pause=0.3, workers=3)
    assert list(out) == ["3", "1", "2"] and out["1"] == {"d": "1"}
    assert slept == [0.3, 0.3, 0.3]
    assert screener.prefetch_sessions([], "2026-12-26") == {}


def _bars(code, n=1600):
    rng = random.Random(code)
    out, d, p = [], dt.date(2020, 1, 2), 50.0
    for i in range(n):
        o = p
        c = max(1.0, o * (1 + rng.gauss(0.0002, 0.015)))
        out.append({"d": d.isoformat(), "o": o, "h": max(o, c), "l": min(o, c), "c": c, "rc": c, "a": c, "div": False})
        p = c
        d += dt.timedelta(days=1)
    return out


def _mock_research(monkeypatch, g, workers):
    codes = [str(2300 + i) for i in range(30)]
    t86 = {b["d"]: {c: (i * 37 + j * 11) % 500 - 200 for j, c in enumerate(codes)} for i, b in enumerate(_bars("x")[-300:])}

    def fake_yahoo(cl, code, rng="10y"):
        with g:
            g.calls.append(code)
            time.sleep(0.005)
            return [] if code == "2305" else _bars(code)
    monkeypatch.setattr(R, "yahoo", fake_yahoo)
    monkeypatch.setattr(R, "load_pool", lambda: {"codes": codes, "as_of": "2026-12-01", "t86": t86, "rev": {}, "add": {}})
    monkeypatch.setattr(R, "update_pool", lambda cl, pool, last: [])
    monkeypatch.setattr(R, "track_changes", lambda cards, today: {"changes": [], "runs": 1, "first_run": today, "persisted": False})
    monkeypatch.setattr(R, "POOL_WORKERS", workers)


def test_research_pool_parallel_same_output(monkeypatch):
    g1, g6 = Gauge(), Gauge()
    _mock_research(monkeypatch, g1, 1)
    a = R.build()
    _mock_research(monkeypatch, g6, 6)
    b = R.build()
    a.pop("generated_at"), b.pop("generated_at")
    assert a == b
    assert g6.peak > 1 and sorted(g1.calls) == sorted(g6.calls)
    assert any(c.get("vs") == "股票池平均" for c in b["cards"]) or "pool" in b["errors"]
