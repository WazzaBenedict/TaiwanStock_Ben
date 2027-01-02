"""Sponsor 資料的純計算（不連網，方便測試）。

- broker_summary：券商分點進出 → 買超／賣超前幾名與集中度
- tick_summary：逐筆成交 → 實際價差（檔）、大單流向、打平需要的檔數
- day_heat：當沖成交量占比
- active_flags：處置、暫停融券賣出、停牌
"""
from __future__ import annotations

import math
from collections import defaultdict

from daytrade.costs import DayTradeCosts, tick_size

BIG_ORDER_NT = 1_000_000  # 單筆成交金額達 100 萬元算大單


def broker_summary(rows: list[dict], top: int = 5) -> dict | None:
    """rows: TaiwanStockTradingDailyReport（一檔一天，buy/sell 單位是股）。"""
    agg: dict[str, list] = {}
    for r in rows:
        k = str(r.get("securities_trader_id", ""))
        a = agg.setdefault(k, [str(r.get("securities_trader", k)), 0.0, 0.0])
        a[1] += float(r.get("buy") or 0)
        a[2] += float(r.get("sell") or 0)
    total = sum(a[1] for a in agg.values())
    if not agg or total <= 0:
        return None
    items = [{"id": k, "name": a[0], "buy_lots": round(a[1] / 1000), "sell_lots": round(a[2] / 1000),
              "net_lots": round((a[1] - a[2]) / 1000)} for k, a in agg.items()]
    buyers = sorted([x for x in items if x["net_lots"] > 0], key=lambda x: -x["net_lots"])[:top]
    sellers = sorted([x for x in items if x["net_lots"] < 0], key=lambda x: x["net_lots"])[:top]
    top_buy = sum(x["net_lots"] for x in buyers)
    top_sell = -sum(x["net_lots"] for x in sellers)
    total_lots = total / 1000
    return {
        "total_lots": round(total_lots),
        "branches": len(items),
        "net_buy_branches": sum(1 for x in items if x["net_lots"] > 0),
        "net_sell_branches": sum(1 for x in items if x["net_lots"] < 0),
        "top_buyers": buyers,
        "top_sellers": sellers,
        # 籌碼集中度：（前 N 大買超 − 前 N 大賣超）÷ 成交量。正值 = 買方集中在少數分點
        "concentration_pct": round((top_buy - top_sell) / total_lots * 100, 2),
        "top_buy_share_pct": round(top_buy / total_lots * 100, 2),
        "top_sell_share_pct": round(top_sell / total_lots * 100, 2),
    }


def _tick(price: float, etf: bool = False) -> float:
    """ETF 跳動單位：50 元以下 0.01、以上 0.05；股票用證交所股票級距。"""
    if etf:
        return 0.01 if price < 50 else 0.05
    return tick_size(price)


def tick_summary(rows: list[dict], costs: DayTradeCosts | None = None, etf: bool = False) -> dict | None:
    """rows: TaiwanStockPriceTick（一檔一天；volume 單位是張；TickType 1/2 = 成交在賣價／買價）。

    只看 09:00–13:25 的逐筆撮合，不含開盤、收盤集合競價與盤後定價。
    價差估法：相鄰兩筆方向相反（一筆外盤、一筆內盤）時的價格差，取中位數。
    """
    costs = costs or DayTradeCosts()
    ticks = [(str(r.get("Time", "")), float(r.get("deal_price") or 0), float(r.get("volume") or 0),
              int(r.get("TickType") or 0)) for r in rows]
    ticks = [t for t in ticks if "09:00:10" <= t[0] < "13:25:00" and t[1] > 0]
    if len(ticks) < 50:
        return None
    ticks.sort(key=lambda t: t[0])
    gaps = []
    for a, b in zip(ticks, ticks[1:]):
        if a[3] != b[3] and a[3] in (1, 2) and b[3] in (1, 2):
            gaps.append(abs(a[1] - b[1]) / _tick(min(a[1], b[1]), etf))
    gaps.sort()
    spread_ticks = gaps[len(gaps) // 2] if gaps else None
    vol = sum(t[2] for t in ticks)
    vwap = sum(t[1] * t[2] for t in ticks) / vol if vol else ticks[-1][1]
    buy_v = sum(t[2] for t in ticks if t[3] == 1)
    sell_v = sum(t[2] for t in ticks if t[3] == 2)
    big_buy = sum(t[1] * t[2] * 1000 for t in ticks if t[3] == 1 and t[1] * t[2] * 1000 >= BIG_ORDER_NT)
    big_sell = sum(t[1] * t[2] * 1000 for t in ticks if t[3] == 2 and t[1] * t[2] * 1000 >= BIG_ORDER_NT)
    px = ticks[-1][1]
    tk = _tick(px, etf)
    # 用 1 張實算（手續費無條件捨去、每筆低消 20 元、稅捨去），低價股低消會讓成本高過費率
    one = px * 1000
    cost_pct = (costs.fee(one) * 2 + math.floor(one * costs.tax_rate)) / one * 100
    cost_ticks = px * cost_pct / 100 / tk
    sp = spread_ticks if spread_ticks is not None else 1.0
    return {
        "ticks": len(ticks),
        "price": px,
        "tick_size": tk,
        "tick_pct": round(tk / px * 100, 3),
        "spread_ticks": None if spread_ticks is None else round(spread_ticks, 2),
        "outer_pct": round(buy_v / (buy_v + sell_v) * 100, 1) if buy_v + sell_v else None,
        "big_buy_nt": round(big_buy),
        "big_sell_nt": round(big_sell),
        "big_net_nt": round(big_buy - big_sell),
        "vwap": round(vwap, 2),
        "cost_pct": round(cost_pct, 3),
        # 市價買進再市價賣出：要付一次價差，加上手續費與稅。要漲這麼多檔才打平
        "breakeven_ticks": math.ceil(cost_ticks + sp - 1e-9),
        "breakeven_pct": round((cost_ticks + sp) * tk / px * 100, 2),
    }


def day_heat(dt_rows: list[dict], px_rows: list[dict], days: int = 20) -> dict | None:
    """當沖量 ÷ 總成交量。dt_rows: TaiwanStockDayTrading；px_rows: TaiwanStockPrice。"""
    vol = {str(r["date"]): float(r.get("Trading_Volume") or 0) for r in px_rows}
    out = []
    for r in sorted(dt_rows, key=lambda r: str(r["date"])):
        d = str(r["date"])
        if vol.get(d):
            out.append({"date": d, "ratio_pct": round(float(r.get("Volume") or 0) / vol[d] * 100, 1)})
    out = out[-days:]
    if not out:
        return None
    avg = sum(x["ratio_pct"] for x in out) / len(out)
    last = out[-1]
    level = "很高" if last["ratio_pct"] >= 50 else "偏高" if last["ratio_pct"] >= 35 else "普通" if last["ratio_pct"] >= 20 else "偏低"
    return {"last": last, "avg_pct": round(avg, 1), "days": len(out), "level": level, "series": out}


def active_flags(stock_id: str, today: str, disposition: list[dict], short_suspension: list[dict],
                 suspended: list[dict]) -> list[dict]:
    """今天還有效的限制。today: YYYY-MM-DD。"""
    flags = []
    for r in disposition:
        if str(r.get("stock_id")) == stock_id and str(r.get("period_start", "")) <= today <= str(r.get("period_end", "")):
            flags.append({"kind": "處置", "block_daytrade": True,
                          "text": "處置股（%s，%s 到 %s）：分盤撮合、可能要預收款券，不能當沖" % (
                              r.get("measure") or "處置", r.get("period_start"), r.get("period_end"))})
            break
    for r in short_suspension:
        if str(r.get("stock_id")) == stock_id and str(r.get("date", "")) <= today <= str(r.get("end_date", "")):
            flags.append({"kind": "暫停融券賣出", "block_daytrade": False,
                          "text": "暫停融券賣出（%s，%s 到 %s）：這段期間通常也不能先賣後買" % (
                              r.get("reason") or "", r.get("date"), r.get("end_date"))})
            break
    for r in suspended:
        if str(r.get("stock_id")) == stock_id and str(r.get("date", "")) <= today and (
                not r.get("resumption_date") or today < str(r.get("resumption_date"))):
            flags.append({"kind": "停牌", "block_daytrade": True,
                          "text": "暫停交易（%s 起，預計 %s 恢復）" % (r.get("date"), r.get("resumption_date") or "未定")})
            break
    return flags
