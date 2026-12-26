"""每日報告存檔：每次排程把「今日」快照整理成當天的盤前／收盤報告，累積成 public/data/reports.json。

用法：python -m pipeline.report [today.json] [輸出檔]
- 盤前（交易日 09:00 前）：存結論、開盤預估、風險燈、隔夜、觀察名單、新聞標題，並算出當沖 5 檔候選。
- 收盤（13:35 後且當天有成交）：存 0050 實際開盤與收盤、觀察名單收盤，並替當天的候選對答案。
- 歷史存在 Firestore（cloudstore），因為 GitHub Actions 每次都是全新機器。任何一段失敗都不影響其他段。
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

import cloudstore
from pipeline import picks as P

TPE = timezone(timedelta(hours=8))
STORE = Path(__file__).resolve().parent / "reports.json"
MAX_DAYS = 60
# TWSE 平日休市日。openapi 只列下一年度，當年度剩下的寫死（2025-12-25 起行憲紀念日恢復放假）。
# 下一年度的元旦也寫死：openapi 在跨年那幾天抓不到時，12/31 收盤後才不會把 1/1 當成下個交易日。
# 2027 年底的平日休市（12/24 行憲紀念日補假、12/31 補 2028 元旦）也先寫死：到時 openapi 若已換成 2028 年的表就查不到。
# 每年 12 月要把「下一年度年底」的平日休市補進來（來源：openapi 目前那一年的清單）。
HOLIDAYS: set[str] = {"2026-12-25", "2027-01-01", "2027-12-24", "2027-12-31"}


def load_holidays() -> None:
    """從 TWSE openapi 補休市日（民國 1160101 → 2027-01-01）。抓不到就只用寫死的清單。"""
    try:
        for r in httpx.get("https://openapi.twse.com.tw/v1/holidaySchedule/holidaySchedule", timeout=20).json():
            d, name = str(r.get("Date", "")), r.get("Name", "")
            if len(d) == 7 and d.isdigit() and "交易日" not in name:   # 「開始交易日／最後交易日」有開盤
                HOLIDAYS.add(f"{int(d[:3]) + 1911}-{d[3:5]}-{d[5:]}")
    except Exception as e:
        print("holidays failed:", type(e).__name__)


def is_trading_day(d) -> bool:
    return d.weekday() < 5 and d.isoformat() not in HOLIDAYS


def phase(now: datetime) -> str | None:
    if not is_trading_day(now.date()):
        return None
    hm = (now.hour, now.minute)
    return "pre" if hm < (9, 0) else ("close" if hm >= (13, 35) else None)


def pre_section(snap: dict) -> dict:
    g, r, ov = snap.get("gap_estimate") or {}, snap.get("risk") or {}, snap.get("overnight") or {}
    night = ov.get("night") or {}
    return {
        "at": snap.get("generated_at"), "conclusion": snap.get("conclusion"),
        "gap": {"ok": bool(g.get("ok")), "pct": g.get("pct"), "note": g.get("note")},
        "risk": {k: r.get(k) for k in ("ok", "color", "label", "text", "dist_ma200_pct", "vol20_pct")},
        "overnight": [{"name": x["name"], "chg_pct": x["chg_pct"]} for x in ov.get("us") or []]
                     + ([{"name": "台指期夜盤", "chg_pct": night.get("pct")}] if night.get("fresh") else []),
        "watchlist": [{k: w.get(k) for k in ("code", "close", "chg_pct", "dist_ma200_pct", "vol20_pct", "rev_yoy_pct", "disposition")}
                      for w in snap.get("watchlist") or []],
        "news": [n.get("title") for n in (snap.get("news") or [])[:8]],
    }


def close_section(snap: dict, day: str) -> dict | None:
    act = snap.get("actual") or {}
    if act.get("date") != day:
        act = snap.get("last_bar") or {}
    if act.get("date") != day:
        return None
    return {"at": snap.get("generated_at"), "gap_pct": act.get("gap_pct"), "close_chg_pct": act.get("close_chg_pct"),
            "watchlist": [{k: w.get(k) for k in ("code", "close", "chg_pct")} for w in snap.get("watchlist") or [] if w.get("date") == day]}


def update(arch: dict, snap: dict, now: datetime, picks: dict | None = None, results: list[dict] | None = None,
           late_results: dict | None = None) -> dict:
    """純函式：把這次的資料併進存檔。同一天重跑只會更新，不會重複。"""
    days = {d["date"]: dict(d) for d in arch.get("days", [])}
    day, ph = now.date().isoformat(), phase(now)
    if ph == "pre":
        e = days.setdefault(day, {"date": day})
        e["pre"] = pre_section(snap)
        if picks and picks.get("items") and not e.get("picks"):
            e["picks"] = picks
    elif ph == "close":
        sec = close_section(snap, day)
        if sec:
            e = days.setdefault(day, {"date": day})
            e["close"] = sec
            # 19:00 收盤價定稿時重算，蓋掉 13:45 的初步結果；抓不齊（部分 Yahoo 失敗）時不蓋掉較完整的那份
            if results and len(results) >= len(e.get("results") or []):
                e["results"] = results
    # 排程延後到隔天（甚至過了午夜）才跑：補上前一個交易日漏掉的收盤總結與對答案
    lb = (snap.get("last_bar") or {}).get("date")
    if lb and lb < day and lb in days:
        e = days[lb]
        if not e.get("close"):
            sec = close_section(snap, lb)
            if sec:
                sec["late"] = True
                e["close"] = sec
    # 過去幾天有候選卻沒對答案（排程沒跑到）：用日線補對答案
    for k, res in (late_results or {}).items():
        n = len(((days.get(k) or {}).get("picks") or {}).get("items") or [])
        if k < day and k in days and res and len(res) == n:   # 5 檔都有資料才存，不然下次再補
            days[k]["results"] = res
    ordered = [days[k] for k in sorted(days, reverse=True)][:MAX_DAYS]
    keep = all_results({"results_all": arch.get("results_all"), "days": list(days.values())})
    done = [r for k in sorted(keep) for r in keep[k]]
    out = {"schema": 1, "updated_at": now.isoformat(timespec="seconds"), "days": ordered, "results_all": keep,
            "picks_totals": P.totals(done), "picks_days": len(keep),
            "picks_rule": {"version": P.VERSION, "note": "模擬追蹤，不是買賣建議。A 版回測扣成本後為負；B 版（開盤跌 1% 以上才買）要累積 100 筆以上才下結論。每檔 1 張，成本用元大費率。"}}
    if arch.get("next_picks"):
        out["next_picks"] = arch["next_picks"]
    return out


def target_day(now: datetime) -> str:
    """下一份當沖候選是給哪一天用的：交易日 09:00 前是今天，否則是下一個交易日（跳過週末與休市日）。"""
    d = now.date()
    if is_trading_day(d) and (now.hour, now.minute) < (9, 0):
        return d.isoformat()
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d.isoformat()


def place_next_picks(arch: dict, today: str) -> dict:
    """純函式：next_picks 的日期到了（或已過），就放進那一天的報告；尚未到的留著給畫面顯示「下個交易日」。"""
    np = arch.get("next_picks")
    if not np or np.get("for_date", "9999") > today:
        return arch
    days = {d["date"]: dict(d) for d in arch.get("days", [])}
    e = days.setdefault(np["for_date"], {"date": np["for_date"]})
    if not e.get("picks"):
        e["picks"] = {k: v for k, v in np.items() if k != "for_date"}
    out = dict(arch, days=[days[k] for k in sorted(days, reverse=True)][:MAX_DAYS])
    out.pop("next_picks", None)
    return out


def all_results(arch: dict) -> dict:
    """累計成績不受 60 天保存上限影響：每天的對答案另外留一份（date -> results）。"""
    keep = dict(arch.get("results_all") or {})
    for d in arch.get("days", []):
        if d.get("results"):
            keep[d["date"]] = d["results"]
    return keep


def mark_stale(r: dict, pick: dict, prev_close: float | None, bar: dict | None = None) -> dict:
    """候選用的「昨收」跟實際前一天收盤差太多 = 當初用了過期資料算的。
    A 版（開盤買、收盤賣）不受影響；B 版改用真正的昨收 × 0.99 當買進上限重算，避免把不該成交的算成成交。"""
    stale = bool(prev_close and pick.get("close") and abs(prev_close - pick["close"]) / pick["close"] > 0.002)
    if stale and bar:
        r = P.score(dict(pick, close=prev_close, buy_b_max=P.floor_tick(prev_close * P.B_GAP)), bar)
    r["stale"] = stale
    return r


def score_day(entry: dict, day: str) -> list[dict]:
    out = []
    with httpx.Client(timeout=30, headers=P.UA, follow_redirects=True) as cl:
        for p in (entry.get("picks") or {}).get("items") or []:
            try:
                bars = P.daily(cl, p["code"], p["mkt"], "1mo")
                i = next((k for k, b in enumerate(bars) if b["d"] == day), None)
                if i is not None:
                    prev = bars[i - 1]["c"] if i and not bars[i].get("after_gap") else None
                    out.append(mark_stale(P.score(p, bars[i]), p, prev, bars[i]))
            except Exception as e:
                print("score failed", p["code"], type(e).__name__, str(e)[:80])
    return out


LIVE = "https://taiwanstock-ben.web.app/data/reports.json"
HOME_KEYS = ("schema", "updated_at", "next_picks", "picks_totals", "picks_days", "picks_rule")


def home_view(arch: dict) -> dict:
    """首頁與當沖卡只用最新一天 + next_picks：另存精簡版，完整歷史（含 results_all）只在打開「報告」時才下載。
    load() 的線上備援仍讀完整的 reports.json，所以 results_all 只能留在完整檔。"""
    out = {k: arch[k] for k in HOME_KEYS if k in arch}
    out["days"] = (arch.get("days") or [])[:1]
    out["home"] = True
    return out


def load() -> dict:
    """先從 Firestore 拉；拉不到就用線上那份，避免把歷史洗掉。"""
    cloudstore.pull(STORE)
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except Exception:
        pass
    try:
        r = httpx.get(LIVE, timeout=30, follow_redirects=True)
        if r.status_code == 200 and isinstance(r.json().get("days"), list):
            return r.json()
    except Exception:
        pass
    return {"days": []}


def main(argv: list[str]) -> int:
    root = Path(__file__).resolve().parent.parent
    src = Path(argv[1]) if len(argv) > 1 else root / "public" / "data" / "today.json"
    out = Path(argv[2]) if len(argv) > 2 else root / "public" / "data" / "reports.json"
    now = datetime.now(TPE)
    load_holidays()
    arch = load()
    try:
        snap = json.loads(src.read_text(encoding="utf-8"))
        if snap.get("generated_at", "")[:10] != now.date().isoformat():
            snap = None   # 快照不是今天產生的（例如沿用舊檔），不能當今天的報告
    except Exception:
        snap = None
    # 舊的候選還沒有個股回測就補上（只補最近一天，約 5 次抓取）
    for d in (arch.get("days") or [])[:1]:
        items = (d.get("picks") or {}).get("items") or []
        if items and any("bt" not in x for x in items):
            try:
                P.attach_bt(items)
            except Exception as e:
                print("bt backfill failed:", type(e).__name__, str(e)[:120])
    # 當沖 5 檔：收盤後（或隔天清晨）就先算好「下個交易日」的候選。
    # GitHub 的定時工作常延後好幾個小時，不能只靠 06:50 那一次。
    tday = target_day(now)
    have = any(d.get("date") == tday and d.get("picks") for d in arch.get("days", [])) \
        or (arch.get("next_picks") or {}).get("for_date") == tday
    after_close = is_trading_day(now.date()) and (now.hour, now.minute) >= (13, 35)
    if not have and (after_close or tday == now.date().isoformat() or not is_trading_day(now.date())):
        try:
            picks = P.build()
            if picks.get("stale"):
                print("picks skipped: stale data, newer share", picks.get("newer_share"), "used", picks.get("signal_date"))
            elif picks.get("items") and after_close and picks.get("signal_date") != now.date().isoformat():
                # 收盤後跑，但 Yahoo 還沒有今天的日線：先不存，等下一次排程再算
                print("picks skipped: signal_date", picks.get("signal_date"), "not today")
            elif picks.get("items"):
                arch["next_picks"] = dict(picks, for_date=tday)
                print("picks built for", tday, "from", picks.get("signal_date"), [x["code"] for x in picks["items"]])
            else:
                print("picks empty: universe", picks.get("universe_n"))
        except Exception as e:
            print("picks failed:", type(e).__name__, str(e)[:160])
    arch = place_next_picks(arch, now.date().isoformat())
    if snap:
        day, ph = now.date().isoformat(), phase(now)
        entry = next((d for d in arch.get("days", []) if d["date"] == day), {})
        picks = results = late = None
        if ph == "close" and entry.get("picks"):
            results = score_day(entry, day) or None
        late = {}
        for d in (arch.get("days") or [])[:8]:   # 最近幾天漏掉的對答案
            res = d.get("results") or []
            n = len((d.get("picks") or {}).get("items") or [])
            # 沒對答案、只對到一部分、或舊版沒檢查過期資料的，都重算一次
            if d["date"] < day and n and (len(res) < n or any("stale" not in r for r in res)):
                late[d["date"]] = score_day(d, d["date"])
                print("late scoring", d["date"], len(late[d["date"]]))
        arch = update(arch, snap, now, picks, results, late)
    text = json.dumps(arch, ensure_ascii=False, separators=(",", ":"))
    STORE.write_text(text, encoding="utf-8")
    print("reports stored:", cloudstore.push(STORE), "days:", len(arch.get("days", [])))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    out.with_name("reports-home.json").write_text(
        json.dumps(home_view(arch), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
