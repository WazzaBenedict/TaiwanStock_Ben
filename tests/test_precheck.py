"""下單前三條「不要做」：純函式 + /api/dt-precheck。全部不連網。"""
import pytest
from fastapi.testclient import TestClient

import app as appmod
from daytrade import precheck as pc


def by_key(out):
    return {r["key"]: r for r in out["rules"]}


def test_limit_prices_follow_tick_table():
    assert pc.limit_prices(85.0) == (93.5, 76.5)
    assert pc.limit_prices(95.3) == (104.5, 85.8)      # 漲停跨過 100 元，跳動變 0.5，往下取
    assert pc.limit_prices(33.35) == (36.65, 30.05)    # 30.015 往上取到 0.05
    assert pc.limit_prices(100.0) == (110.0, 90.0)


def test_session_vwap_weights_by_volume_and_skips_empty_bars():
    bars = [[10, 10, 10, 10, 100], None, [20, 20, 20, 20, 300], [99, 99, 99, 99, 0]]
    assert pc.session_vwap(bars) == pytest.approx(17.5)
    assert pc.session_vwap([]) is None
    assert pc.session_vwap([[10, 10, 10, 10, 0]]) is None


def test_chase_rule_hits_at_7_percent():
    r = by_key(pc.evaluate(107.0, prev_close=100.0, vwap=106.0))
    assert r["chase"]["status"] == "hit"
    assert r["limit_down"]["status"] == "ok"
    assert r["above_vwap"]["status"] == "ok"
    assert by_key(pc.evaluate(106.5, 100.0, 106.0))["chase"]["status"] == "ok"


def test_limit_down_rule():
    out = pc.evaluate(90.5, prev_close=100.0, vwap=95.0)
    r = by_key(out)
    assert r["limit_down"]["status"] == "hit" and out["block"] is True
    assert out["limit_down"] == 90.0
    assert by_key(pc.evaluate(91.0, 100.0, 95.0))["limit_down"]["status"] == "ok"


def test_vwap_rule_needs_more_than_3_percent():
    assert by_key(pc.evaluate(103.5, 102.0, 100.0))["above_vwap"]["status"] == "hit"
    assert by_key(pc.evaluate(103.0, 102.0, 100.0))["above_vwap"]["status"] == "ok"
    assert by_key(pc.evaluate(97.0, 102.0, 100.0))["above_vwap"]["status"] == "ok"


def test_missing_data_is_unknown_not_ok():
    out = pc.evaluate(50.0)
    assert [r["status"] for r in out["rules"]] == ["unknown"] * 3
    assert out["block"] is False and out["unknown"] == 3


def test_today_vwap_refuses_yesterdays_bars(monkeypatch):
    monkeypatch.setattr(pc, "yahoo_today", lambda sid: ("2000-01-03", [[10, 10, 10, 12, 5]], {"regularMarketPrice": 12.0}))
    got = pc.today_vwap("2330")
    assert got["vwap"] is None and got["prev_close"] == 12.0   # 盤前：上一個交易日的收盤就是今天的昨收
    today = pc.taipei_today().isoformat()
    monkeypatch.setattr(pc, "yahoo_today", lambda sid: (today, [[10, 11, 9, 10, 5]] * 3, {"previousClose": 9.8}))
    got = pc.today_vwap("2330")
    assert got["vwap"] == 10.0 and got["as_of"] == "09:15" and got["prev_close"] == 9.8
    monkeypatch.setattr(pc, "yahoo_today", lambda sid: None)
    assert pc.today_vwap("2330") == {"vwap": None, "prev_close": None, "note": pc.today_vwap("2330")["note"]}


@pytest.fixture
def client():
    appmod._dt_prev_cache.clear()
    return TestClient(appmod.app)


def test_api_uses_manual_values_without_fetching(client, monkeypatch):
    async def boom(*a, **k):
        raise AssertionError("不該連網")
    monkeypatch.setattr(appmod, "fetch_tw_quote", boom)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: (_ for _ in ()).throw(AssertionError("不該連網")))
    r = client.get("/api/dt-precheck/2303", params={"price": 91, "prev_close": 84.5, "vwap": 88})
    assert r.status_code == 200
    d = r.json()
    assert d["block"] is True and d["source"] == {"prev_close": "手動", "vwap": "手動"}
    assert {x["key"]: x["status"] for x in d["rules"]} == {"chase": "hit", "limit_down": "ok", "above_vwap": "hit"}


def test_api_fetches_missing_values_and_reports_gaps(client, monkeypatch):
    async def quote(sid):
        return {"previous_close": 80.0, "stock_name": "測試"}
    monkeypatch.setattr(appmod, "fetch_tw_quote", quote)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: {"vwap": None, "note": "今天還沒有分 K（盤前或休市），均價開盤後才有。"})
    d = client.get("/api/dt-precheck/2303", params={"price": 81}).json()
    assert d["prev_close"] == 80.0 and d["source"]["prev_close"] == "TWSE MIS"
    assert d["unknown"] == 1 and d["block"] is False and d["notes"]
    assert d["stock_name"] == "測試"


def test_api_falls_back_to_yahoo_prev_close_when_mis_fails(client, monkeypatch):
    async def quote(sid):
        raise RuntimeError("MIS down")
    monkeypatch.setattr(appmod, "fetch_tw_quote", quote)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: {"vwap": 50.0, "prev_close": 49.0, "as_of": "10:00", "note": "x"})
    d = client.get("/api/dt-precheck/2303", params={"price": 52}).json()
    assert d["prev_close"] == 49.0 and d["source"]["prev_close"] == "Yahoo" and d["unknown"] == 0
    assert {x["key"]: x["status"] for x in d["rules"]}["above_vwap"] == "hit"


def test_api_says_so_when_nothing_can_be_fetched(client, monkeypatch):
    async def quote(sid):
        return None
    monkeypatch.setattr(appmod, "fetch_tw_quote", quote)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: (_ for _ in ()).throw(RuntimeError("yahoo down")))
    d = client.get("/api/dt-precheck/2303", params={"price": 52}).json()
    assert d["prev_close"] is None and d["vwap"] is None and d["unknown"] == 3 and d["block"] is False
    assert any("昨收" in n for n in d["notes"])


def test_api_asks_mis_only_once_a_day_per_stock(client, monkeypatch):
    calls = []
    async def quote(sid):
        calls.append(sid)
        return {"previous_close": 80.0, "stock_name": "測試"}
    monkeypatch.setattr(appmod, "fetch_tw_quote", quote)
    monkeypatch.setattr(pc, "today_vwap", lambda sid: {"vwap": 80.0, "prev_close": None, "note": ""})
    for _ in range(3):
        assert client.get("/api/dt-precheck/2303", params={"price": 81}).json()["prev_close"] == 80.0
    assert calls == ["2303"]


def test_api_rejects_bad_input(client):
    assert client.get("/api/dt-precheck/abc", params={"price": 10}).status_code == 400
    assert client.get("/api/dt-precheck/2303", params={"price": 0}).status_code == 422
    assert client.get("/api/dt-precheck/2303").status_code == 422


def test_price_outside_daily_limits_is_flagged_as_probable_typo():
    assert pc.evaluate(60.0, prev_close=82.3)["range_warning"]
    assert pc.evaluate(95.0, prev_close=82.3)["range_warning"]
    assert pc.evaluate(90.5, prev_close=82.3)["range_warning"] is None
    assert pc.evaluate(60.0)["range_warning"] is None
