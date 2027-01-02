"""下單前的三條「不要做」（只做先買後賣）。

門檻來自 1 分 K 研究（research/dt1m 與 70～190 元研究，2025-07～2026-12）：
前 12 個月與後 6 個月都成立的現象才放進來。這裡只有純函式和一個抓今日均價的小工具，
不下單，也不保證照做會賺。
"""
from __future__ import annotations

import json
import math
import os
import time
import urllib.parse
import urllib.request

from .costs import tick_size

from .data import bar_time, parse_yahoo_chart, taipei_today

CHASE_PCT = 7.0        # 已漲這麼多就不追
LIMIT_DOWN_PCT = -9.5  # 跌到這裡算「跌停附近」
VWAP_PCT = 3.0         # 高於當日均價這麼多就不買


def _tick(price: float, etf: bool = False) -> float:
    """ETF 的跳動單位和股票不同：50 元以下 0.01、以上 0.05。"""
    if etf:
        return 0.01 if price < 50 else 0.05
    return tick_size(price)


def limit_prices(prev_close: float, etf: bool = False) -> tuple[float, float]:
    """(漲停價, 跌停價)：昨收 ±10%，漲停往下、跌停往上取到最小跳動單位。"""
    up = prev_close * 1.10
    t = _tick(up, etf)
    up = math.floor(up / t + 1e-9) * t
    dn = prev_close * 0.90
    t = _tick(dn, etf)
    dn = math.ceil(dn / t - 1e-9) * t
    return round(up, 2), round(dn, 2)


def mis_prev_close(rt: dict | None, today: str) -> tuple[float | None, bool]:
    """MIS 報價 → (下一盤要用的昨收, 是不是今天的報價)。
    假日或盤前，MIS 還停在上一個交易日（d 不是今天），那時的 y 是「上一個交易日的昨收」，
    下一盤的昨收其實是那天的收盤 z。不是今天的報價不要快取一整天。"""
    if not rt:
        return None, False
    qd = str(rt.get("quote_time") or "")[:8]
    if qd and qd != today.replace("-", ""):
        # 那天有成交（有最高價）時 price 就是收盤；沒成交時 price 可能是委買賣價，不能當昨收
        return (_f(rt.get("price")) if rt.get("high") else None), False
    return _f(rt.get("previous_close")), True


def session_vwap(bars: list) -> float | None:
    """今日均價的估計值：每根 K 的 (高+低+收)/3 乘成交量，再除以總量。沒有量就回 None。"""
    pv = vol = 0.0
    for b in bars or []:
        if not b or len(b) < 5 or not b[4] or b[4] <= 0:
            continue
        pv += (b[1] + b[2] + b[3]) / 3.0 * b[4]
        vol += b[4]
    return pv / vol if vol > 0 else None


def yahoo_today(stock_id: str, timeout: int = 15) -> tuple[str, list, dict] | None:
    """最新一個交易日到目前為止的 5 分 K，連同 Yahoo 的 meta（裡面有昨收）。"""
    for suffix in (".TW", ".TWO"):
        url = "https://query2.finance.yahoo.com/v8/finance/chart/%s?range=1d&interval=5m" % \
            urllib.parse.quote(stock_id + suffix)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (taiwanstock-daytrade/1.0)"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                payload = json.loads(r.read().decode("utf-8"))
            out = parse_yahoo_chart(payload, partial=True)
            if out:
                ds = max(out)
                meta = ((payload.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}
                return ds, out[ds], meta
        except Exception:
            continue
    return None


FINMIND_SNAPSHOT_URL = "https://api.finmindtrade.com/api/v4/taiwan_stock_tick_snapshot"
_SNAP_CACHE: dict[str, tuple[float, float, dict | None]] = {}  # stock_id -> (抓的時間, 有效秒數, 結果)
SNAP_TTL_LIVE = 15    # 今天的即時快照：15 秒內重按檢查不再打 FinMind
SNAP_TTL_IDLE = 60    # 盤前／休市／抓不到：1 分鐘


def finmind_snapshot_cached(stock_id: str) -> dict | None:
    """同一檔在很短時間內重按「檢查」時共用快照，省 FinMind 額度也省約 0.5 秒。"""
    now = time.time()
    hit = _SNAP_CACHE.get(stock_id)
    if hit and now - hit[0] < hit[1]:
        return hit[2]
    snap = finmind_snapshot(stock_id)
    live = bool(snap and snap.get("date") == taipei_today().isoformat())
    if len(_SNAP_CACHE) > 200:
        _SNAP_CACHE.clear()
    _SNAP_CACHE[stock_id] = (now, SNAP_TTL_LIVE if live else SNAP_TTL_IDLE, snap)
    return snap


def finmind_snapshot(stock_id: str, token: str | None = None, timeout: int = 10) -> dict | None:
    """FinMind 即時快照（Sponsor）：average_price 就是交易所算的當日均價，沒有延遲。
    沒有金鑰、不是 Sponsor、或抓不到都回 None，由呼叫端退回 Yahoo。"""
    token = token if token is not None else os.getenv("FINMIND_TOKEN", "")
    if not token:
        return None
    url = FINMIND_SNAPSHOT_URL + "?data_id=" + urllib.parse.quote(stock_id)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            rows = (json.loads(r.read().decode("utf-8")) or {}).get("data") or []
    except Exception:
        return None
    for row in rows:
        if str(row.get("stock_id")) != stock_id:
            continue
        stamp = str(row.get("date") or "")
        close, chg = _f(row.get("close")), row.get("change_price")
        try:
            prev = _f(close - float(chg)) if close is not None and chg is not None else None
        except (TypeError, ValueError):
            prev = None
        has_vol = (row.get("total_volume") or 0) > 0
        return {"date": stamp[:10], "time": stamp[11:19], "close": close, "prev_close": prev,
                "vwap": _f(row.get("average_price")) if has_vol else None}
    return None


def today_vwap(stock_id: str) -> dict:
    """今日均價與昨收。先用 FinMind 即時快照（交易所的均價，不延遲）；拿不到才用 Yahoo 5 分 K 估
    （實測約慢 15～20 分鐘，剛開盤常常沒有量）。不是今天的資料就不給均價，
    這時「昨收」就是那一天的收盤。"""
    today = taipei_today().isoformat()
    snap = finmind_snapshot_cached(stock_id)
    if snap and snap["date"] == today and snap.get("vwap"):
        return {"vwap": snap["vwap"], "prev_close": snap.get("prev_close"), "as_of": snap["time"][:5],
                "source": "FinMind 即時", "prev_source": "FinMind 即時",
                "note": "均價是 FinMind 即時資料（%s）。" % snap["time"]}
    if snap and snap["date"] and snap["date"] < today and snap.get("close"):
        return {"vwap": None, "prev_close": snap["close"], "prev_source": "FinMind",
                "note": "今天還沒有成交（盤前或休市），均價開盤後才有。"}
    got = yahoo_today(stock_id)
    if not got:
        return {"vwap": None, "prev_close": None, "note": "抓不到今天的分 K，均價請自己填（券商 App 的「均價」）。"}
    ds, bars, meta = got
    if ds != today:
        last = [b for b in bars if b]
        prev = meta.get("regularMarketPrice") or (last[-1][3] if last else None)
        return {"vwap": None, "prev_close": _f(prev), "prev_source": "Yahoo",
                "note": "今天還沒有分 K（盤前或休市），均價開盤後才有。"}
    prev = _f(meta.get("previousClose") or meta.get("chartPreviousClose"))
    v = session_vwap(bars)
    if v is None:
        return {"vwap": None, "prev_close": prev, "prev_source": "Yahoo",
                "note": "今天的分 K 還沒有成交量，均價請自己填（券商 App 的「均價」）。"}
    return {"vwap": round(v, 2), "prev_close": prev, "as_of": bar_time(len(bars)),
            "source": "Yahoo 5 分 K 估算", "prev_source": "Yahoo",
            "note": "均價用 Yahoo 5 分 K 估算到約 %s，大約慢 15～20 分鐘；以券商 App 的均價為準，可以自己填。" % bar_time(len(bars))}


def _f(x) -> float | None:
    try:
        x = float(x)
        return round(x, 2) if x > 0 else None
    except (TypeError, ValueError):
        return None


def _rule(key: str, title: str, status: str, detail: str, evidence: str) -> dict:
    return {"key": key, "title": title, "status": status, "detail": detail, "evidence": evidence}


def evaluate(price: float, prev_close: float | None = None, vwap: float | None = None,
             etf: bool = False) -> dict:
    """三條規則各回 hit（不要下單）／ok／unknown（缺資料，沒檢查到）。"""
    rules = []
    ev_chase = "回測：漲到 +7% 以上再追，之後 60 分鐘平均跌 0.5%～0.7%；碰到漲停附近再追，平均跌 0.65%～0.75%。"
    ev_ld = "回測：接跌停約四成當天賣不掉，後 6 個月平均每筆 −0.6%，最差一筆 −11%。賣不掉 T+2 要付整筆金額。"
    ev_vwap = "回測：高於當日均價 3% 才買，之後 60 分鐘平均跌 0.3%～0.4%。"
    chg = up = dn = None
    if prev_close and prev_close > 0:
        chg = round((price / prev_close - 1) * 100, 6)   # 四捨五入，免得 -9.5% 被浮點誤差算成 -9.4999
        up, dn = limit_prices(prev_close, etf)
        if chg >= CHASE_PCT:
            rules.append(_rule("chase", "不追已漲 7% 以上", "hit",
                               "現在已漲 %+.1f%%（昨收 %s，漲停 %s）。" % (chg, _px(prev_close), _px(up)), ev_chase))
        else:
            rules.append(_rule("chase", "不追已漲 7% 以上", "ok", "現在 %+.1f%%，沒到 +7%%。" % chg, ev_chase))
        if chg <= LIMIT_DOWN_PCT:
            rules.append(_rule("limit_down", "不接跌停", "hit",
                               "現在 %+.1f%%，在跌停附近（跌停 %s）。" % (chg, _px(dn)), ev_ld))
        else:
            rules.append(_rule("limit_down", "不接跌停", "ok", "現在 %+.1f%%，不在跌停附近。" % chg, ev_ld))
    else:
        rules.append(_rule("chase", "不追已漲 7% 以上", "unknown", "沒有昨收，沒檢查到。", ev_chase))
        rules.append(_rule("limit_down", "不接跌停", "unknown", "沒有昨收，沒檢查到。", ev_ld))
    if vwap and vwap > 0:
        dv = round((price / vwap - 1) * 100, 6)
        if dv > VWAP_PCT:
            rules.append(_rule("above_vwap", "不買高於當日均價 3%", "hit",
                               "現在比均價 %s 高 %.1f%%。" % (_px(vwap), dv), ev_vwap))
        else:
            rules.append(_rule("above_vwap", "不買高於當日均價 3%", "ok",
                               "現在比均價 %s %s %.1f%%，沒超過 3%%。" % (_px(vwap), "高" if dv >= 0 else "低", abs(dv)), ev_vwap))
    else:
        rules.append(_rule("above_vwap", "不買高於當日均價 3%", "unknown", "沒有今日均價，沒檢查到。", ev_vwap))
    range_warning = None
    if up is not None and (price > up + 1e-9 or price < dn - 1e-9):
        range_warning = "這個價格超出今天的漲跌停範圍（%s～%s），請確認股價或昨收有沒有填錯。" % (_px(dn), _px(up))
    return {"price": price, "prev_close": prev_close, "vwap": vwap, "range_warning": range_warning,
            "change_pct": round(chg, 2) if chg is not None else None,
            "limit_up": up, "limit_down": dn, "rules": rules,
            "block": any(r["status"] == "hit" for r in rules),
            "unknown": sum(r["status"] == "unknown" for r in rules)}


def _px(x: float) -> str:
    return ("%.2f" % x).rstrip("0").rstrip(".")
