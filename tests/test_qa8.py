"""每週體檢第 8 輪：假日／盤前 MIS 昨收、ETF 跳動單位與稅率。全部不連網。"""
from fastapi.testclient import TestClient

import app as appmod
from daytrade import precheck as pc
from sponsor import calc, data


def test_mis_prev_close_uses_last_close_when_quote_is_from_previous_session():
    # 2027-01-02（週六）MIS 還是 12/31 那一盤：y=2175 是 12/30 收盤，下一盤昨收應該是 z=2150
    rt = {"price": 2150.0, "previous_close": 2175.0, "high": 2165.0, "quote_time": "20261231 13:30:00"}
    assert pc.mis_prev_close(rt, "2027-01-02") == (2150.0, False)
    assert pc.mis_prev_close(dict(rt, quote_time="20270104 09:05:00"), "2027-01-04") == (2175.0, True)
    assert pc.mis_prev_close(dict(rt, high=None), "2027-01-02") == (None, False)   # 那天沒成交，price 可能是委買價
    assert pc.mis_prev_close(None, "2027-01-02") == (None, False)


def test_api_precheck_does_not_cache_stale_mis_prev_close(monkeypatch):
    calls = []
    today = pc.taipei_today().isoformat().replace("-", "")

    async def quote(sid):
        calls.append(sid)
        if len(calls) == 1:   # 盤前：還是上一盤
            return {"price": 604.0, "previous_close": 571.0, "high": 628.0, "quote_time": "20000103 13:30:00", "stock_name": "測試"}
        return {"price": 610.0, "previous_close": 604.0, "high": 612.0, "quote_time": today + " 09:01:00", "stock_name": "測試"}
    monkeypatch.setattr(appmod, "fetch_tw_quote", quote)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: {"vwap": None, "prev_close": None, "note": ""})
    c = TestClient(appmod.app)
    d = c.get("/api/dt-precheck/6488", params={"price": 604}).json()
    assert d["prev_close"] == 604.0 and d["change_pct"] == 0.0 and "上一交易日" in d["source"]["prev_close"]
    d = c.get("/api/dt-precheck/6488", params={"price": 610}).json()
    assert d["prev_close"] == 604.0 and len(calls) == 2   # 盤前那次沒被快取成一整天


def test_etf_limit_prices_use_etf_ticks():
    assert pc.limit_prices(28.42, etf=True) == (31.26, 25.58)   # 00878：ETF 50 元以下跳 0.01
    assert pc.limit_prices(90.9, etf=True) == (99.95, 81.85)    # 0050：50 元以上跳 0.05（股票級距會算成 99.9 / 81.9）
    assert pc.limit_prices(28.42) == (31.25, 25.6)              # 股票照舊
    out = pc.evaluate(31.26, prev_close=28.42, etf=True)
    assert out["range_warning"] is None and out["limit_up"] == 31.26


def _ticks(p0=90.9):
    rows = []
    for i in range(60):
        s = 9 * 3600 + 60 + i * 60
        t = "%02d:%02d:%02d.000000" % (s // 3600, s // 60 % 60, s % 60)
        up = i % 2 == 0
        rows.append({"Time": t, "deal_price": p0 + (0.05 if up else 0), "volume": 5, "TickType": 1 if up else 2})
    return rows


def test_tick_summary_etf_tick_size():
    s = calc.tick_summary(_ticks(), etf=True)
    assert s["tick_size"] == 0.05 and s["spread_ticks"] == 1.0
    assert calc.tick_summary(_ticks())["spread_ticks"] == 0.5   # 用股票級距會得到不存在的 0.5 檔


def test_api_sponsor_etf_uses_etf_tax_and_ticks(monkeypatch):
    def fake_fetch(dataset, data_id="", start="", end="", ttl=3600, timeout=25):
        if dataset == "TaiwanStockPrice":
            return [{"date": "2026-12-31", "Trading_Volume": 1000}]
        if dataset == "TaiwanStockPriceTick":
            for r in (rows := _ticks()):
                r["date"] = "2026-12-31"
            return rows
        return []
    monkeypatch.setattr(data, "fetch", fake_fetch)
    d = TestClient(appmod.app).get("/api/sponsor/stock/0050").json()
    t = d["ticks"]["data"]
    assert t["tick_size"] == 0.05 and t["cost_pct"] == 0.268   # 1 張實算：手續費捨去 ×2 + ETF 稅 0.1%（不是當沖 0.15%）
    d = TestClient(appmod.app).get("/api/sponsor/stock/2409").json()
    assert d["ticks"]["data"]["cost_pct"] == 0.319   # 股票當沖稅 0.15%，1 張實算
