"""Sponsor 資料卡的純計算與 API（不連網）。"""
import pytest
from fastapi.testclient import TestClient

from sponsor import calc, data


def test_broker_summary_top_and_concentration():
    rows = [
        {"securities_trader_id": "A", "securities_trader": "甲", "buy": 500_000, "sell": 100_000, "price": 10},
        {"securities_trader_id": "A", "securities_trader": "甲", "buy": 100_000, "sell": 0, "price": 10.05},
        {"securities_trader_id": "B", "securities_trader": "乙", "buy": 0, "sell": 300_000, "price": 10},
        {"securities_trader_id": "C", "securities_trader": "丙", "buy": 400_000, "sell": 600_000, "price": 10},
    ]
    s = calc.broker_summary(rows, top=5)
    assert s["total_lots"] == 1000 and s["branches"] == 3
    assert s["top_buyers"][0] == {"id": "A", "name": "甲", "buy_lots": 600, "sell_lots": 100, "net_lots": 500}
    assert [x["id"] for x in s["top_sellers"]] == ["B", "C"]
    assert s["top_buy_share_pct"] == 50.0 and s["top_sell_share_pct"] == 50.0 and s["concentration_pct"] == 0.0
    assert calc.broker_summary([]) is None


def _ticks(n=60, bid=20.0, ask=20.05):
    out = []
    for i in range(n):
        t = "09:%02d:%02d.000000" % (1 + i // 60, i % 60)
        out.append({"Time": t, "deal_price": ask if i % 2 == 0 else bid, "volume": 60 if i == 0 else 2,
                    "TickType": 1 if i % 2 == 0 else 2})
    return out


def test_tick_summary_spread_big_order_and_breakeven():
    s = calc.tick_summary(_ticks())
    assert s["spread_ticks"] == 1.0 and s["tick_size"] == 0.05
    # 第一筆 60 張 × 20.05 = 120.3 萬，是唯一的大單，方向為外盤
    assert s["big_buy_nt"] == 1_203_000 and s["big_sell_nt"] == 0
    # 成本 0.35% ÷ 每檔 0.25% = 1.4 檔，加 1 檔價差 → 無條件進位 3 檔
    assert s["cost_pct"] == 0.35 and s["breakeven_ticks"] == 3   # 20 元 1 張：手續費低消 20×2 + 稅 30 = 70 元
    assert calc.tick_summary(_ticks(10)) is None


def test_tick_summary_ignores_auction_and_after_hours():
    rows = _ticks() + [{"Time": "13:30:00.000000", "deal_price": 25.0, "volume": 9999, "TickType": 1},
                       {"Time": "09:00:05.000000", "deal_price": 15.0, "volume": 9999, "TickType": 2}]
    s = calc.tick_summary(rows)
    assert s["ticks"] == 60 and s["price"] == 20.0


def test_day_heat_ratio_and_level():
    px = [{"date": "2026-12-23", "Trading_Volume": 1000}, {"date": "2026-12-24", "Trading_Volume": 2000}]
    dt = [{"date": "2026-12-23", "Volume": 100}, {"date": "2026-12-24", "Volume": 1100}]
    h = calc.day_heat(dt, px)
    assert h["last"] == {"date": "2026-12-24", "ratio_pct": 55.0} and h["level"] == "很高" and h["avg_pct"] == 32.5
    assert calc.day_heat([], px) is None


def test_active_flags_only_inside_period():
    disp = [{"stock_id": "6241", "measure": "再次處置", "period_start": "2026-12-23", "period_end": "2026-12-30"}]
    susp = [{"stock_id": "8299", "date": "2026-12-09", "end_date": "2026-12-14", "reason": "除息"}]
    halt = [{"stock_id": "1111", "date": "2026-12-01", "resumption_date": "2026-12-28"}]
    f = calc.active_flags("6241", "2026-12-26", disp, susp, halt)
    assert len(f) == 1 and f[0]["kind"] == "處置" and f[0]["block_daytrade"]
    assert calc.active_flags("6241", "2026-12-31", disp, susp, halt) == []
    assert calc.active_flags("8299", "2026-12-10", disp, susp, halt)[0]["kind"] == "暫停融券賣出"
    assert calc.active_flags("8299", "2026-12-15", disp, susp, halt) == []
    assert calc.active_flags("1111", "2026-12-26", disp, susp, halt)[0]["kind"] == "停牌"
    assert calc.active_flags("1111", "2026-12-28", disp, susp, halt) == []


@pytest.fixture
def client(monkeypatch):
    import app as appmod

    def fake_fetch(dataset, data_id="", start="", end="", ttl=3600, timeout=25):
        if dataset == "TaiwanStockPrice":
            return [{"date": "2026-12-23", "Trading_Volume": 1000}, {"date": "2026-12-24", "Trading_Volume": 2000}]
        if dataset == "TaiwanStockDayTrading":
            return [{"date": "2026-12-24", "Volume": 500}]
        if dataset in ("TaiwanStockTradingDailyReport", "TaiwanStockPriceTick"):
            raise data.SponsorError("後端的 FinMind 金鑰不是 Sponsor 等級", "tier")
        return []

    monkeypatch.setattr(data, "fetch", fake_fetch)
    return TestClient(appmod.app)


def test_api_card_degrades_without_sponsor_token(client):
    r = client.get("/api/sponsor/stock/2409")
    assert r.status_code == 200
    d = r.json()
    assert d["date"] == "2026-12-24" and d["sponsor_ok"] is False and "FINMIND_TOKEN" in d["setup_hint"]
    assert d["heat"]["ok"] and d["heat"]["data"]["last"]["ratio_pct"] == 25.0
    assert d["flags"]["ok"] and d["flags"]["data"] == []
    assert not d["brokers"]["ok"] and d["brokers"]["kind"] == "tier"


def test_api_rejects_bad_id(client):
    assert client.get("/api/sponsor/stock/abc").status_code == 400
