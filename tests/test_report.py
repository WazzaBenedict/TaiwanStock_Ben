"""每日報告存檔與當沖 5 檔候選的純計算。"""
from datetime import datetime

from pipeline import picks as P
from pipeline import report as R
from twcosts import BrokerFees

SNAP = {"generated_at": "2026-11-16T06:52:00+08:00", "conclusion": "0050 持有",
        "gap_estimate": {"ok": True, "pct": -0.3, "note": "n"}, "risk": {"ok": True, "color": "yellow", "label": "黃燈"},
        "overnight": {"us": [{"symbol": "^SOX", "name": "費城半導體", "chg_pct": -3.4}], "night": {"pct": -0.3, "fresh": True}},
        "watchlist": [{"code": "0050", "date": "2026-11-13", "close": 102.5, "chg_pct": 1.5}],
        "news": [{"title": "t%d" % i, "link": "x"} for i in range(12)]}
PICKS = {"signal_date": "2026-11-13", "version": "R1", "universe_n": 80,
         "items": [{"code": "1102", "name": "亞泥", "mkt": "TW", "close": 35.75, "score": 4.25, "atr_pct": 2.36, "buy_b_max": 35.35}]}


def at(h, m, day=16):
    return datetime(2026, 11, day, h, m, tzinfo=R.TPE)


def test_phase_windows():
    assert R.phase(at(6, 50)) == "pre" and R.phase(at(10, 0)) is None and R.phase(at(13, 45)) == "close"
    assert R.phase(at(6, 50, day=15)) is None   # 週日


def test_pre_then_close_same_day_merges_and_is_idempotent():
    a = R.update({"days": []}, SNAP, at(6, 52), PICKS)
    a = R.update(a, SNAP, at(6, 58), {"items": [{"code": "9999"}]})   # 重跑不換掉已發布的候選
    assert len(a["days"]) == 1 and a["days"][0]["picks"]["items"][0]["code"] == "1102"
    assert len(a["days"][0]["pre"]["news"]) == 8 and a["days"][0]["pre"]["overnight"][-1]["name"] == "台指期夜盤"
    close = dict(SNAP, generated_at="2026-11-16T13:47:00+08:00", actual={"date": "2026-11-16", "gap_pct": -0.4, "close_chg_pct": 0.2})
    res = [P.score(PICKS["items"][0], {"o": 35.0, "h": 35.6, "l": 34.8, "c": 35.5})]
    a = R.update(a, close, at(13, 47), None, res)
    d = a["days"][0]
    assert d["close"]["gap_pct"] == -0.4 and d["results"][0]["b_taken"] is True
    assert a["picks_totals"]["a"]["n"] == 1 and a["picks_days"] == 1


def test_close_without_todays_bar_adds_nothing():
    a = R.update({"days": []}, dict(SNAP, actual={"date": "2026-11-13", "gap_pct": 1}), at(13, 47))
    assert a["days"] == []


def test_archive_is_capped():
    days = [{"date": "2026-%02d-%02d" % (m, d)} for m in (7, 8, 9) for d in range(1, 29)]
    assert len(R.update({"days": days}, SNAP, at(6, 52))["days"]) == R.MAX_DAYS


def test_score_uses_broker_costs_and_stop():
    f = BrokerFees()
    p = PICKS["items"][0]
    win = P.score(p, {"o": 35.0, "h": 35.6, "l": 34.8, "c": 35.5}, f)
    assert win["a_net"] == round(f.round_trip(35.0, 35.5, 1000, daytrade=True)["net_pnl"]) and win["a_net_tick1"] < win["a_net"]
    stopped = P.score(p, {"o": 36.0, "h": 36.0, "l": 34.0, "c": 35.9}, f)
    assert stopped["stop_hit"] and stopped["a_net"] < -1000 and stopped["b_taken"] is False and stopped["b_net"] == 0


def test_rank_filters_and_orders():
    base = {"date": "2026-11-13", "mkt": "TW", "val20": 3e8, "close": 30.0, "atr": 0.02, "on20": 0.0, "max20": 0.03, "h52": 0.9, "r5": 0.0}
    rows = [dict(base, code="A", name="a", on20=-0.05, h52=0.99), dict(base, code="B", name="b", on20=0.05, h52=0.7),
            dict(base, code="C", name="c", close=80.0), dict(base, code="D", name="d", val20=1e8), dict(base, code="E", name="e", date="2026-11-12")]
    top, n = P.rank(rows)
    assert n == 2 and [x["code"] for x in top] == ["A", "B"] and top[0]["buy_b_max"] == 29.7


def test_features_need_260_bars():
    bars = [{"d": "d%d" % i, "o": 30.0, "h": 30.5, "l": 29.5, "c": 30.0, "v": 1e7} for i in range(260)]
    assert P.features(bars[:259]) is None
    f = P.features(bars)
    assert abs(f["atr"] - 1 / 30) < 1e-9 and f["h52"] == 1 and f["val20"] == 3e8


def test_plan_levels_ticks():
    from pipeline.picks import plan_levels
    p = plan_levels(35.75, 0.0236)
    assert p["entry_limit"] == 35.35 and p["stop_est"] == 34.25 and p["ref_target"] == 36.2
    assert plan_levels(26.0, 0.0249)["ref_target"] == 26.35


def test_backtest_target_and_stop():
    from pipeline import picks as P
    def bar(d, o, h, l, c): return {"d": d, "o": o, "h": h, "l": l, "c": c, "v": 1}
    bars = [bar(f"2023-05-{i:02d}", 30, 30.6, 29.4, 30) for i in range(1, 17)]
    bars += [bar("2023-06-01", 29.5, 31.0, 29.4, 29.6),   # 開低 → B；碰到目標（約 29.5×1.04）就賣
             bar("2023-06-02", 29.0, 29.2, 28.0, 28.9),   # 開低，跌破停損
             bar("2023-06-03", 29.0, 30.6, 28.0, 30.0)]   # 同一天兩邊都碰到 → 算停損
    r = P.backtest(bars)
    assert r["A_close"]["n"] == 3 and r["B_close"]["n"] == 2  # 第 3 天開盤沒有比昨收低 1%
    assert r["B_target"]["avg"] > r["B_close"]["avg"] - 5
    stop_day = P.bt_trade(29.0, 30.6, 28.0, 30.0, 30.2, P.BrokerFees())
    assert stop_day < 0


def test_next_picks_flow():
    from datetime import datetime
    from pipeline import report as R
    tpe = R.TPE
    assert R.target_day(datetime(2026, 11, 20, 22, 0, tzinfo=tpe)) == "2026-11-23"   # 週五晚上 → 下週一
    assert R.target_day(datetime(2026, 11, 23, 3, 0, tzinfo=tpe)) == "2026-11-23"    # 週一清晨 → 當天
    assert R.target_day(datetime(2026, 11, 23, 11, 0, tzinfo=tpe)) == "2026-11-24"   # 盤中 → 明天
    arch = {"days": [{"date": "2026-11-20", "results": [{"code": "1"}]}],
            "next_picks": {"for_date": "2026-11-23", "version": "R1", "items": [{"code": "1102"}]}}
    assert R.place_next_picks(arch, "2026-11-21") is arch                              # 還沒到，不動
    out = R.place_next_picks(arch, "2026-11-23")
    assert "next_picks" not in out and out["days"][0]["date"] == "2026-11-23"
    assert out["days"][0]["picks"]["items"][0]["code"] == "1102" and "for_date" not in out["days"][0]["picks"]
    keep = R.all_results({"results_all": {"2026-01-01": [{"code": "x"}]}, "days": arch["days"]})
    assert set(keep) == {"2026-01-01", "2026-11-20"}


def test_rank_uses_common_date():
    from pipeline import picks as P
    base = {"val20": 3e8, "close": 30.0, "atr": 0.02, "on20": 0, "max20": 0.01, "h52": 0.9, "r5": 0}
    rows = [dict(base, code=str(1000 + i), name="x", mkt="TW", date="2026-11-20", on20=i / 100) for i in range(20)]
    rows += [dict(base, code=str(2000 + i), name="y", mkt="TW", date="2026-11-21") for i in range(3)]
    items, n = P.rank(rows)
    assert n == 20 and len(items) == 5


def test_late_run_fills_previous_close_and_results():
    a = R.update({"days": []}, SNAP, at(6, 52), PICKS)
    # 收盤排程延後到隔天 00:30 才跑：snapshot 沒有 actual，只有 last_bar
    late = dict(SNAP, generated_at="2026-11-17T00:30:00+08:00",
                last_bar={"date": "2026-11-16", "gap_pct": -0.4, "close_chg_pct": 0.2},
                watchlist=[{"code": "0050", "date": "2026-11-16", "close": 100, "chg_pct": 0.2}])
    res = [P.score(PICKS["items"][0], {"o": 35.0, "h": 35.6, "l": 34.8, "c": 35.5})]
    a = R.update(a, late, at(0, 30, day=17), None, None, {"2026-11-16": res})
    d = next(x for x in a["days"] if x["date"] == "2026-11-16")
    assert d["close"]["close_chg_pct"] == 0.2 and d["close"]["late"] is True and d["close"]["watchlist"][0]["code"] == "0050"
    assert d["results"] and a["picks_days"] == 1
    t = next(x for x in a["days"] if x["date"] == "2026-11-17")
    assert "close" not in t   # 不會把前一天的收盤當成今天的
    # 再跑一次不重複、不覆蓋
    a2 = R.update(a, late, at(0, 45, day=17), None, None, {"2026-11-16": []})
    assert next(x for x in a2["days"] if x["date"] == "2026-11-16")["results"] == d["results"]


def test_freshness_detects_pending_bars():
    rows = [{"date": "2026-11-25"} for _ in range(8)] + [{"date": "2026-11-25", "pending": "2026-11-26"} for _ in range(2)]
    used, newer = P.freshness(rows)
    assert used == "2026-11-25" and abs(newer - 0.2) < 1e-9
    assert P.freshness([{"date": "2026-11-26"}] * 9 + [{"date": "2026-11-25"}])[1] == 0


def test_stale_results_rescore_b_with_real_prev_close():
    pick = {"code": "2880", "name": "玉山金", "close": 47.5, "buy_b_max": 47.0}
    bar = {"o": 42.65, "h": 43, "l": 42.5, "c": 42.9}
    r = R.mark_stale(P.score(pick, bar), pick, 42.75, bar)
    assert r["stale"] is True and r["b_taken"] is False   # 真正的上限 42.30，開 42.65 不會成交
    ok = R.mark_stale(P.score(pick, {"o": 46.9, "h": 47.5, "l": 46.8, "c": 47.3}), pick, 47.5)
    assert ok["stale"] is False
    t = P.totals([r, ok])
    assert t["a"]["n"] == 2 and t["b"]["n"] == 1


def test_daily_fills_late_last_close(monkeypatch):
    class Resp:
        def raise_for_status(self): pass
        def json(self):
            return {"chart": {"result": [{"meta": {"gmtoffset": 28800, "regularMarketPrice": 42.15, "regularMarketVolume": 9},
                "timestamp": [1764122400, 1764208800],
                "indicators": {"quote": [{"open": [42.65, 43.85], "high": [44.8, 44.1], "low": [42.45, 41.25],
                                          "close": [44.2, None], "volume": [100, None]}]}}]}}
    class Cl:
        def get(self, *a, **k): return Resp()
    b = P.daily(Cl(), "2880", "TW", "1mo")
    assert len(b) == 2 and b[-1]["c"] == 42.15


def test_tax_uses_fill_date():
    f = BrokerFees()
    assert f.tax_rate(daytrade=True, on="2026-11-20") == 0.0015
    assert f.tax_rate(daytrade=True, on="2028-01-03") == 0.003
    assert f.tax_rate(daytrade=True, on="2017-01-10") == 0.003
    assert f.tax_rate(etf="bond", on="2026-12-22") == 0.0 and f.tax_rate(etf="bond", on="2027-01-04") == 0.0 and f.tax_rate(etf="bond", on="2037-01-02") == 0.001


def test_score_ex_div_gap_vs_reference_rule_unchanged():
    from pipeline import picks as P
    pick = {"code": "1102", "name": "亞泥", "close": 40.0, "buy_b_max": P.floor_tick(40.0 * P.B_GAP)}
    bar = {"o": 37.25, "h": 38.0, "l": 37.0, "c": 37.8, "div": 2.2}   # 1102 2025-07-17 除息 2.2
    r = P.score(pick, bar)
    assert r["ex_div"] and r["gap_pct"] == round((37.25 / 37.8 - 1) * 100, 2) and r["gap_pct_raw"] == -6.87
    assert r["b_taken"] is True          # B 觸發規則沒改（要不要改是使用者決定）


def test_home_view_is_slim_and_keeps_full_archive_intact():
    a = R.update({"days": [], "next_picks": dict(PICKS, for_date="2026-11-17")}, SNAP, at(6, 52), PICKS)
    a = R.update(a, SNAP, at(6, 52, day=17), PICKS)
    a["results_all"]["2026-10-01"] = [{"code": "1102"}]
    h = R.home_view(a)
    assert [d["date"] for d in h["days"]] == ["2026-11-17"] and "results_all" not in h
    assert h["next_picks"]["for_date"] == "2026-11-17" and h["picks_totals"] == a["picks_totals"] and h["home"] is True
    assert len(a["days"]) == 2 and "2026-10-01" in a["results_all"]   # 不動到完整檔（load() 備援靠它）
    assert R.home_view({"days": []}) == {"days": [], "home": True}


def test_main_writes_home_file_next_to_full(tmp_path, monkeypatch):
    import json
    arch = R.update({"days": []}, SNAP, at(6, 52), PICKS)
    monkeypatch.setattr(R, "STORE", tmp_path / "store.json")
    monkeypatch.setattr(R, "load", lambda: arch)
    monkeypatch.setattr(R, "load_holidays", lambda: None)
    monkeypatch.setattr(R.cloudstore, "push", lambda p: False)
    monkeypatch.setattr(R.P, "attach_bt", lambda items: None)
    monkeypatch.setattr(R, "target_day", lambda now: "2026-11-16")   # 已有候選：不去抓網路
    out = tmp_path / "reports.json"
    assert R.main(["x", str(tmp_path / "missing.json"), str(out)]) == 0
    full, home = json.loads(out.read_text("utf-8")), json.loads((tmp_path / "reports-home.json").read_text("utf-8"))
    assert full["days"] == arch["days"] and home["days"] == arch["days"][:1] and "results_all" not in home
