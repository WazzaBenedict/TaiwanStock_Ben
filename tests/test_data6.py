"""每週體檢第 6 輪：成本來源、除息日股利解析。"""
import twcosts
from pipeline import picks, snapshot


def test_tax_sources_cite_law_not_news():
    urls = [s["url"] for s in twcosts.SOURCES]
    assert any("law.moj.gov.tw" in u and "flno=2-2" in u for u in urls)   # 當沖減半
    assert any("law.moj.gov.tw" in u and "flno=2-1" in u for u in urls)   # 債券 ETF
    assert not any("ctee.com.tw" in u for u in urls)


def test_current_law_dates_unchanged():
    # 現行法（修正日期 114-01-02）；延長案未公布前不可提前改
    assert twcosts.BOND_ETF_EXEMPT_UNTIL == "2026-12-31"
    assert twcosts.DAYTRADE_HALF_UNTIL == "2027-12-31"


class _R:
    def __init__(self, j): self._j = j
    def raise_for_status(self): pass
    def json(self): return self._j


class _Cl:
    def __init__(self, j): self.j = j
    def get(self, *a, **k): return _R(self.j)


# 2330 除息 2026-12-10（現金股利 7），Yahoo 回 7.000001；收盤與 TWSE STOCK_DAY 相同
_TS = [1796778000, 1796864400]   # 2026-12-09、2026-12-10 09:00 +08:00
_YAHOO = {"chart": {"result": [{
    "meta": {"gmtoffset": 28800, "regularMarketPrice": 2110.0},
    "timestamp": _TS,
    "events": {"dividends": {str(_TS[1]): {"amount": 7.000001, "date": _TS[1]}}},
    "indicators": {"quote": [{"open": [2110.0, 2160.0], "high": [2135.0, 2160.0], "low": [2100.0, 2110.0],
                              "close": [2120.0, 2110.0], "volume": [30235682, 28217385]}]}}]}}


def test_exdiv_bar_and_ref_price_2330():
    bars = picks.daily(_Cl(_YAHOO), "2330", "TW")
    assert [b["d"] for b in bars] == ["2026-12-09", "2026-12-10"]
    assert bars[0]["div"] == 0.0 and bars[1]["div"] == 7.0
    assert snapshot.ref_prev(bars[0], bars[1]) == 2113.0
    s = snapshot.yahoo_daily(_Cl(_YAHOO), "2330.TW")
    assert s[1]["div"] == 7.0 and snapshot.ref_prev(s[0], s[1]) == 2113.0
    r = picks.score({"code": "2330", "name": "台積電", "close": 2120.0, "buy_b_max": 0}, bars[1])
    assert r["ex_div"] and r["gap_pct"] == round((2160 / 2113 - 1) * 100, 2)
