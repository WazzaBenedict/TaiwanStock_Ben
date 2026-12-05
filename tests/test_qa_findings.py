from datetime import datetime
from pipeline import picks as P
from pipeline import report as R
from tests.test_report import SNAP, PICKS

def at(y, mo, d, h, m):
    return datetime(y, mo, d, h, m, tzinfo=R.TPE)

ITEMS = [dict(PICKS["items"][0], code=c) for c in "ABCDE"]
BAR = {"o": 35.0, "h": 35.6, "l": 34.8, "c": 35.5}

def test_partial_rescore_overwrites_full_results():
    day = "2026-12-04"
    arch = {"days": [{"date": day, "picks": {"items": ITEMS}}]}
    snap = dict(SNAP, generated_at=day + "T13:50:00+08:00", actual={"date": day, "gap_pct": 0.1, "close_chg_pct": 0.2})
    full = [dict(P.score(x, BAR), stale=False) for x in ITEMS]
    a = R.update(arch, snap, at(2026, 12, 4, 13, 50), None, full)
    assert a["picks_totals"]["a"]["n"] == 5
    # 23:19 late schedule run: Yahoo timed out for 2 symbols -> score_day returns 3
    a = R.update(a, dict(snap, generated_at=day + "T23:19:00+08:00"), at(2026, 12, 4, 23, 19), None, full[:3])
    assert len(a["days"][0]["results"]) == 5, "full results were replaced by a partial re-score"

def test_holidays_skip_phase_and_target_day(monkeypatch):
    monkeypatch.setattr(R, "HOLIDAYS", {"2026-12-25", "2027-01-01"})
    assert R.target_day(at(2026, 12, 24, 19, 15)) == "2026-12-28"
    assert R.target_day(at(2026, 12, 31, 19, 15)) == "2027-01-04"
    assert R.target_day(at(2026, 12, 25, 6, 30)) == "2026-12-28"
    assert R.phase(at(2026, 12, 25, 6, 30)) is None and R.phase(at(2026, 12, 25, 13, 50)) is None

from pipeline import snapshot as S

class _Resp:
    def __init__(self, j): self._j = j
    def raise_for_status(self): pass
    def json(self): return self._j

class _Cl:
    """Yahoo chart: 3 days, the middle day's close not published yet (seen live: 0050 2026-12-04 close=null on 12-05)."""
    def __init__(self, closes, opens):
        ts = [1796346000 - 86400 * k for k in (2, 1, 0)]   # 3 consecutive TW sessions
        self.j = {"chart": {"result": [{"meta": {"gmtoffset": 28800, "regularMarketPrice": closes[-1]},
            "timestamp": ts, "indicators": {"quote": [{"open": opens, "high": [x + 1 for x in opens], "low": [x - 1 for x in opens],
            "close": closes, "volume": [1000, 1000, 1000]}]}}]}}
    def get(self, *a, **k): return _Resp(self.j)

def test_snapshot_gap_uses_two_day_old_close_when_prev_close_missing():
    bars = S.yahoo_daily(_Cl([87.0, None, 96.0], [86.0, 95.7, 91.7]), "0050.TW")
    assert len(bars) == 2 and bars[-1].get("after_gap") is True
    assert S.watch_row("0050", bars, {}, set())["chg_pct"] is None

def test_score_day_marks_stale_when_prev_bar_missing():
    bars = P.daily(_Cl([30.0, None, 30.5], [29.9, 31.0, 30.2]), "1102", "TW", "1mo")
    assert bars[-1].get("after_gap") is True and not bars[0].get("after_gap")
