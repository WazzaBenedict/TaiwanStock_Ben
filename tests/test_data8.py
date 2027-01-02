"""每週體檢第 8 輪（資料與元大成本）。"""
import sys
from pathlib import Path

import twcosts
from sponsor import calc

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "research" / "dt1m"))


def test_foreign_currency_bond_etf_units_are_bond():
    # 00687C = 00687B（國泰20年美債）的美元加掛級別；00774C = 新光中政金綠債的人民幣級別
    for c in ("00687C", "00774C"):
        assert twcosts.is_etf(c) == "bond"
        assert twcosts.BrokerFees().tax_rate(etf=twcosts.is_etf(c), on="2027-01-04") == 0.0
    assert twcosts.is_etf("00668K") is True       # 股票型 ETF 的外幣加掛（K）仍 0.1%
    assert twcosts.is_etf("00680L") is True and twcosts.is_etf("00981D") == "bond_active"


def _ticks(px, n=60):
    from daytrade.costs import tick_size
    tk = tick_size(px)
    return [{"Time": "09:%02d:%02d.0" % (1 + i // 60, i % 60), "deal_price": px + (tk if i % 2 == 0 else 0),
             "volume": 2, "TickType": 1 if i % 2 == 0 else 2} for i in range(n)]


def test_tick_summary_cost_uses_min_fee_for_cheap_stocks():
    s = calc.tick_summary(_ticks(15.0))           # 最後一筆 15 元：1 張 15,000 元，手續費 12.8 → 低消 20
    assert s["price"] == 15.0
    assert s["cost_pct"] == round((20 + 20 + 22) / 15000 * 100, 3)   # 0.413%，不是 0.321%
    assert s["breakeven_ticks"] == 3                # 1.24 檔成本 + 1 檔價差
    s = calc.tick_summary(_ticks(100.0))          # 100 元：費率大於低消，85×2 + 150
    assert s["cost_pct"] == 0.32


def test_dt1m_price_breaks_skip_split_days(tmp_path, monkeypatch):
    import bt
    monkeypatch.chdir(tmp_path)
    assert bt.price_breaks() == set()               # 舊資料夾沒有檔案也能跑
    (tmp_path / "TaiwanStockSplitPrice.csv").write_text(
        "date,stock_id,type,before_price,after_price\n2025-08-25,2327,面額變更,546.0,136.5\n", encoding="utf-8")
    (tmp_path / "TaiwanStockCapitalReductionReferencePrice.csv").write_text(
        "date,stock_id,ClosingPriceonTheLastTradingDay\n2022-10-11,2409,14.7\n", encoding="utf-8")
    assert bt.price_breaks() == {("2327", "2025-08-25"), ("2409", "2022-10-11")}
