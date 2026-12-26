"""QA 第 7 輪：跨年與年底休市。"""
from datetime import datetime
from pathlib import Path

from pipeline import report as R

TPE = R.TPE
ROOT = Path(__file__).resolve().parent.parent


def test_late_2027_weekday_holidays_known_without_openapi():
    # 2027-12-24（週五，行憲紀念日補假）與 2027-12-31（週五，2028 元旦補假）：openapi 到時可能只列 2028 年
    for d in ("2027-12-24", "2027-12-31"):
        assert not R.is_trading_day(datetime.fromisoformat(d).date())
    assert R.target_day(datetime(2027, 12, 23, 19, 15, tzinfo=TPE)) == "2027-12-27"
    assert R.target_day(datetime(2027, 12, 30, 19, 15, tzinfo=TPE)) == "2028-01-03"


def test_twse_months_do_not_skip_on_the_31st():
    import app
    assert app._twse_months(datetime(2027, 3, 31)) == ["202703", "202702", "202701"]
    assert app._twse_months(datetime(2026, 12, 31)) == ["202612", "202611", "202610"]
    assert app._twse_months(datetime(2027, 1, 31)) == ["202701", "202612", "202611"]


def test_journal_exit_date_uses_taipei_day():
    js = (ROOT / "public" / "js" / "app.js").read_text(encoding="utf-8")
    assert "exit_date:new Date().toISOString().slice(0,10)" not in js   # UTC 日期：台北 00:00–08:00 會記成前一天
    assert "exit_date:twToday()" in js
