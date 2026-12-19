"""每週體檢第 6 輪：休市日假 K 棒、除息日平盤價（2330 2026-12-10）、跨年休市備援（不連網）。"""
from datetime import datetime

from pipeline import report as R
from pipeline import snapshot as S

TPE = R.TPE


class _Resp:
    def __init__(self, j): self._j = j
    def raise_for_status(self): pass
    def json(self): return self._j


class _Cl:
    def __init__(self, j): self.j = j
    def get(self, *a, **k): return _Resp(self.j)


def _chart(days, o, h, l, c, v, divs=None):
    ts = [int(datetime.fromisoformat(d + "T09:00:00+08:00").timestamp()) for d in days]
    ev = {"dividends": {str(ts[days.index(d)]): {"amount": a, "date": ts[days.index(d)]} for d, a in (divs or {}).items()}}
    return {"chart": {"result": [{"meta": {"gmtoffset": 28800, "regularMarketPrice": c[-1]}, "timestamp": ts,
                                  "events": ev, "indicators": {"quote": [{"open": o, "high": h, "low": l, "close": c, "volume": v}]}}]}}


def test_snapshot_drops_yahoo_holiday_bar():
    # Yahoo 2026-10-23（TWSE 休市）實際給了 0050 一根 106.9 一字線、量 0 的假 K 棒
    days = ["2026-10-21", "2026-10-22", "2026-10-23", "2026-10-27"]
    j = _chart(days, [108.8, 108.95, 106.9, 107.1], [109, 109.5, 106.9, 108], [108, 106.5, 106.9, 106.4],
               [108.15, 106.9, 106.9, 106.6], [76295858, 116952817, 0, 140567068])
    bars = S.yahoo_daily(_Cl(j), "0050.TW")
    assert [b["d"] for b in bars] == ["2026-10-21", "2026-10-22", "2026-10-27"]
    # 休市當天跑快照：最後一根仍是前一交易日，不會出現「今日 0.00%」，也不會把漲跌蓋成 0
    held = S.yahoo_daily(_Cl(_chart(days[:3], *(x[:3] for x in ([108.8, 108.95, 106.9], [109, 109.5, 106.9],
                                                                  [108, 106.5, 106.9], [108.15, 106.9, 106.9],
                                                                  [76295858, 116952817, 0])))), "0050.TW")
    assert held[-1]["d"] == "2026-10-22"
    assert S.watch_row("0050", held, {}, set())["chg_pct"] == -1.16


def test_snapshot_keeps_index_bars_without_volume():
    # ^SOX 在 Yahoo 永遠量 0，但不是一字線，不能被當成假 K 棒刪掉
    days = ["2026-12-16", "2026-12-17"]
    j = _chart(days, [7000, 7100], [7100, 7600], [6950, 7050], [7050, 7560], [0, 0])
    assert len(S.yahoo_daily(_Cl(j), "^SOX")) == 2


def test_ex_div_2330_ref_price_not_double_subtracted():
    # TWSE STOCK_DAY：12/09 收 2120；12/10 除息 7 元，開 2160 收 2110（平盤價 2113）
    days = ["2026-12-09", "2026-12-10"]
    j = _chart(days, [2110, 2160], [2130, 2170], [2100, 2105], [2120, 2110], [1, 1], divs={"2026-12-10": 7.000001})
    bars = S.yahoo_daily(_Cl(j), "2330.TW")
    assert bars[-1]["div"] > 6.99 and bars[0]["div"] == 0
    assert round(S.ref_prev(bars[0], bars[1]), 2) == 2113.0
    row = S.watch_row("2330", bars, {}, set())
    assert row["chg_pct"] == -0.14 and row["ex_div"] is True     # 不是 -0.47%（用昨收）也不是 +0.19%（扣兩次）


def test_new_year_holiday_known_without_openapi():
    # openapi 在 12/31 抓不到時，1/1（週五）仍要是休市；12/31 收盤後的候選要給 1/4
    assert not R.is_trading_day(datetime(2027, 1, 1).date())
    assert R.target_day(datetime(2026, 12, 31, 19, 15, tzinfo=TPE)) == "2027-01-04"
