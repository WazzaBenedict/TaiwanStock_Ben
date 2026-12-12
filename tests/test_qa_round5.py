"""每週體檢第 5 輪：休市日命中紀錄、融資融券新格式、依成交日計稅（不連網）。"""
import asyncio

import app as appmod
from pipeline import history as Hh
from pipeline import picks as P
from pipeline import report as R

PRE = {"phase": "premarket", "gap_estimate": {"ok": True, "pct": 0.4, "basis": "night"},
       "overnight": {"us": [{"symbol": "^SOX", "chg_pct": 1.0}]}}


def test_hit_log_skips_twse_holiday(monkeypatch):
    monkeypatch.setattr(R, "HOLIDAYS", {"2026-12-25"})
    assert Hh.update([], dict(PRE, generated_at="2026-12-25T06:40:00+08:00")) == []      # 週五休市
    assert Hh.update([], dict(PRE, generated_at="2026-12-26T06:40:00+08:00")) == []      # 週六
    assert len(Hh.update([], dict(PRE, generated_at="2026-12-28T06:40:00+08:00"))) == 1  # 週一照記


# TWSE MI_MARGN 2026-12-11 實際回傳格式（節錄）：沒有頂層 data，個股在 tables[1]
MARGN = {"stat": "OK", "date": "20261211", "tables": [
    {"title": "信用交易統計", "fields": ["項目", "買進", "賣出", "現金(券)償還", "前日餘額", "今日餘額"],
     "data": [["融資(交易單位)", "334,746", "357,719", "10,384", "8,530,747", "8,497,390"]]},
    {"title": "融資融券彙總 (全部)",
     "fields": ["代號", "名稱", "買進", "賣出", "現金償還", "前日餘額", "今日餘額", "次一營業日限額",
                "買進", "賣出", "現券償還", "前日餘額", "今日餘額", "次一營業日限額", "資券互抵", "註記"],
     "data": [["2330", "台積電", "1,200", "1,500", "10", "20,000", "19,690", "999,999",
               "30", "50", "0", "400", "380", "999,999", "5", " "]]}]}


def test_day_index_reads_tables_and_legacy_data():
    assert appmod._day_index(MARGN)["2330"][1] == "台積電"
    assert appmod._day_index({"data": [["2330 ", "x"]]})["2330"] == ["2330 ", "x"]   # T86 仍是頂層 data
    assert appmod._day_index({"stat": "很抱歉，沒有符合條件的資料!"}) is None


def test_margin_uses_balance_columns(monkeypatch):
    async def fake(url):
        return appmod._day_index(MARGN)
    monkeypatch.setattr(appmod, "_twse_day_table", fake)
    m = asyncio.run(appmod.fetch_margin_data("2330"))
    assert m["data_available"] and m["margin_balance"] == 19690 and m["margin_change"] == -310
    assert m["short_balance"] == 380 and m["short_change"] == -20
    # 融資減少 → 籌碼分數 +5（修正前因抓不到資料，這一項永遠不計分）
    chip = {"data_available": True, "foreign_net_buy": 0, "investment_trust_net_buy": 0, "dealer_net_buy": 0}
    assert appmod.analyze_chip_4d(chip, m)["score"] == 55


def test_score_uses_trade_date_tax():
    pick = {"code": "1101", "name": "x", "close": 24.4, "buy_b_max": 24.15}
    bar = {"o": 24.0, "h": 24.5, "l": 23.9, "c": 24.4}
    half = P.score(pick, dict(bar, d="2027-12-31"))["a_net"]
    full = P.score(pick, dict(bar, d="2028-01-03"))["a_net"]
    assert half - full == 73 - 36     # 證交稅 floor(24400×0.3%)=73 對 floor(24400×0.15%)=36
