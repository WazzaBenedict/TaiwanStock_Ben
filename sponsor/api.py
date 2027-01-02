"""/api/sponsor：個股的 Sponsor 資料卡（限制、當沖熱度、分點、逐筆價差）。掛在 app.py。"""
from __future__ import annotations

import datetime as dt
import re
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException, Query

from daytrade.costs import DayTradeCosts, DEFAULT_DISCOUNT
from twcosts import BrokerFees, is_etf
from . import calc, data

router = APIRouter(prefix="/api/sponsor", tags=["sponsor"])
_POOL = ThreadPoolExecutor(max_workers=6)


def _part(fn):
    """每一塊各自成功或失敗，不讓一塊壞掉整張卡消失。"""
    try:
        v = fn()
        return {"ok": v is not None, "data": v, "error": None if v is not None else "這一天沒有資料", "kind": None}
    except data.SponsorError as e:
        return {"ok": False, "data": None, "error": str(e), "kind": e.kind}
    except Exception as e:  # 資料格式變了
        return {"ok": False, "data": None, "error": "資料格式無法解析：%s" % e, "kind": "net"}


@router.get("/stock/{stock_id}")
def stock_card(stock_id: str, date: str | None = Query(None, description="YYYY-MM-DD，預設最近一個交易日"),
               fee_discount: float = Query(DEFAULT_DISCOUNT, ge=0, le=1)):
    """Sync def：FastAPI 會放到工作執行緒跑。"""
    if not re.fullmatch(r"\d{4,6}[A-Z]?", stock_id) or (date and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date)):
        raise HTTPException(400, "stock_id 或 date 格式錯誤")
    today = data.taipei_today().isoformat()
    try:
        dates, px = data.recent_trading_dates(stock_id, 25)
    except data.SponsorError as e:
        raise HTTPException(502, str(e))
    if not dates:
        raise HTTPException(404, "找不到 %s 的日線資料" % stock_id)
    day = date if date and date in dates else dates[-1]
    month_ago = (dt.date.fromisoformat(today) - dt.timedelta(days=45)).isoformat()
    etf = is_etf(stock_id)
    # ETF 沒有當沖減半稅：ETF 0.1%、債券 ETF 停徵期間 0%；股票當沖 0.15%
    costs = DayTradeCosts(fee_discount=fee_discount, tax_rate=BrokerFees().tax_rate(etf, daytrade=True, on=day))

    def flags():
        return calc.active_flags(
            stock_id, today,
            data.fetch("TaiwanStockDispositionSecuritiesPeriod", "", month_ago, ttl=3600),
            data.fetch("TaiwanStockMarginShortSaleSuspension", "", month_ago, ttl=3600),
            data.fetch("TaiwanStockSuspended", "", month_ago, ttl=3600))

    def heat():
        return calc.day_heat(data.fetch("TaiwanStockDayTrading", stock_id, dates[0], today, ttl=3600), px)

    def brokers():
        return calc.broker_summary(data.fetch("TaiwanStockTradingDailyReport", stock_id, day, day, ttl=6 * 3600))

    def ticks():
        return calc.tick_summary(data.fetch("TaiwanStockPriceTick", stock_id, day, day, ttl=6 * 3600), costs, etf=bool(etf))

    fs = {k: _POOL.submit(_part, f) for k, f in (("flags", flags), ("heat", heat), ("brokers", brokers), ("ticks", ticks))}
    out = {k: f.result() for k, f in fs.items()}
    tier = any(p["kind"] == "tier" for p in out.values())
    return {
        "stock_id": stock_id, "date": day, "today": today, "sponsor_ok": not tier,
        "setup_hint": "後端還沒有 Sponsor 金鑰：到 Render 的 Environment 新增 FINMIND_TOKEN 後重新部署" if tier else None,
        **out,
        "notes": ["分點與逐筆是收盤後的資料，盤中看到的是上一個交易日。",
                  "大單 = 單筆成交金額 ≥ %d 萬元。價差用相鄰內外盤成交價差的中位數估計。" % (calc.BIG_ORDER_NT // 10000),
                  "這是資料整理，不是買賣建議。分點買超不代表隔天會漲。"],
    }
