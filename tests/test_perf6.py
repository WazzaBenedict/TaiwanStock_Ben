"""每週體檢第 6 輪（效能）：自選股批次報價、MIS 上櫃空殼、宏觀資料並行（全部 mock，不連網）。"""
import asyncio

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app as appmod

REAL_CLIENT = httpx.AsyncClient


def _row(code, ex, name, z="100.0000", y="98.0000", a="101.0000_102.0000_", b="99.0000_98.0000_"):
    return {"c": code, "ex": ex, "n": name, "z": z, "y": y, "a": a, "b": b, "o": "99.0000", "h": "101.0000",
            "l": "97.0000", "v": "1234", "d": "20261218", "t": "13:30:00"}


# 2026-12-19 實測：查錯市場（tse_6488）時 MIS 回 {"tv":"-","s":"-","c":"","z":"-"}，不是空陣列
SHELL = {"tv": "-", "s": "-", "c": "", "z": "-"}
LISTED = {"2330": "台積電", "2317": "鴻海", "0050": "元大台灣50"}
OTC = {"6488": "環球晶"}


@pytest.fixture
def mis(monkeypatch):
    """假的 MIS：依 ex_ch 回對應的列；查錯市場回空殼。記下每次請求的 ex_ch。"""
    calls = []

    def handler(req: httpx.Request):
        if "mis.twse.com.tw" not in req.url.host:
            return httpx.Response(404)
        keys = req.url.params["ex_ch"].split("|")
        calls.append(keys)
        rows = []
        for k in keys:
            mkt, rest = k.split("_", 1)
            code = rest[:-3]
            book = LISTED if mkt == "tse" else OTC
            rows.append(_row(code, mkt, book[code]) if code in book else dict(SHELL))
        return httpx.Response(200, json={"msgArray": rows, "rtcode": "0000"})

    def fake_client(*a, **kw):
        kw.pop("transport", None)
        return REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(appmod.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(appmod, "_mis_mkt", {})
    return calls


def test_otc_shell_is_not_a_quote(mis):
    q = asyncio.run(appmod.fetch_tw_quote("6488"))
    assert q["market"] == "otc" and q["price"] == 100.0 and q["realtime"] is True
    assert q["stock_name"] == "環球晶"                       # 名稱取 MIS 的 n，上櫃股不再顯示代號
    assert [len(c) for c in mis] == [1, 1]                  # tse 空殼 → 再查 otc
    asyncio.run(appmod.fetch_tw_quote("6488"))
    assert mis[-1] == ["otc_6488.tw"]                       # 記住市場，第二次只打 1 次


def test_quote_shape_unchanged(mis):
    q = asyncio.run(appmod.fetch_tw_quote("2330"))
    assert set(q) == {"stock_id", "stock_name", "market", "realtime", "price", "open", "high", "low",
                      "previous_close", "change", "change_pct", "volume", "quote_time", "source"}
    assert q["change"] == 2.0 and q["change_pct"] == 2.04 and q["volume"] == 1234


def test_no_trade_uses_first_level_of_book():
    q = appmod._parse_mis_row(_row("2330", "tse", "台積電", z="-"), "2330", "tse")
    assert q["price"] == 101.0                              # 原本 _num("101.0000_102.0000_") 是 None
    assert appmod._parse_mis_row(SHELL, "2330", "tse") is None


def test_batch_hits_mis_once_per_15(mis):
    got = asyncio.run(appmod.fetch_tw_quotes(["2330", "2317", "6488", "0050"]))
    assert set(got) == {"2330", "2317", "6488", "0050"}
    assert len(mis) == 2 and mis[1] == ["otc_6488.tw"]      # 一次 4 檔 + 上櫃補查 1 次（原本 5 次）
    mis.clear()
    ids = ["2330"] * 3 + [f"{9000 + i}" for i in range(20)]
    asyncio.run(appmod.fetch_tw_quotes(ids))
    assert all(len(c) <= appmod.MIS_BATCH_MAX for c in mis)
    assert len(mis) == 4                                    # 21 檔：上市 15+6、補查上櫃 15+5（查不到的不再重試）


def _fake_hist(n=120):
    d = pd.date_range("2026-06-01", periods=n, freq="B")
    c = 90 + np.cumsum(np.sin(np.arange(n) / 5))
    return pd.DataFrame({"日期": d, "成交股數": 1e6, "開盤價": c, "最高價": c + 1, "最低價": c - 1, "收盤價": c})


@pytest.fixture
def api(mis, monkeypatch):
    async def hist(sid, lookback_days=400):
        return _fake_hist(), "Yahoo Finance"

    async def macro():
        return {"macro_adj": 0}

    monkeypatch.setattr(appmod, "fetch_tw_history", hist)
    monkeypatch.setattr(appmod, "fetch_macro_context", macro)
    monkeypatch.setattr(appmod, "record_ai_signal", lambda *a, **k: None)
    monkeypatch.setattr(appmod, "_tw_lite_cache", {})
    return TestClient(appmod.app)


def test_batch_items_identical_to_single(api, mis):
    single = {s: api.get(f"/api/stock-lite/{s}").json() for s in ("2330", "6488")}
    appmod._tw_lite_cache.clear(); mis.clear()
    r = api.get("/api/stock-lite-batch?ids=2330,6488,2330")
    assert r.status_code == 200
    items = r.json()["items"]
    assert [x["stock_id"] for x in items] == ["2330", "6488"]   # 去重、保持順序
    for x in items:
        assert x == single[x["stock_id"]]                       # 每檔 JSON 和單檔端點完全一樣
    assert len(mis) == 1                                        # 6488 市場已記住：2 檔只打 1 次 MIS


def test_batch_uses_lite_cache(api, mis):
    api.get("/api/stock-lite-batch?ids=2330,2317"); mis.clear()
    api.get("/api/stock-lite-batch?ids=2330,2317")
    assert mis == []                                            # 30 秒內不再打 TWSE


def test_batch_rejects_bad_input(api):
    assert api.get("/api/stock-lite-batch?ids=2330,abc").status_code == 400
    assert api.get("/api/stock-lite-batch?ids=" + ",".join(str(1101 + i) for i in range(16))).status_code == 400
    assert api.get("/api/stock-lite-batch?ids=").status_code == 400


def test_macro_parallel_single_flight(monkeypatch):
    n = {"req": 0, "live": 0, "peak": 0}

    async def handler(req):
        n["req"] += 1; n["live"] += 1; n["peak"] = max(n["peak"], n["live"])
        await asyncio.sleep(0.05); n["live"] -= 1
        return httpx.Response(200, json={"chart": {"result": [{"indicators": {"quote": [{"close": [31.0]}]}}]}})

    def fake_client(*a, **kw):
        return REAL_CLIENT(*a, transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(appmod.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(appmod, "_macro_cache", {}); monkeypatch.setattr(appmod, "_macro_task", None)

    async def go():
        return await asyncio.gather(*[appmod.fetch_macro_context() for _ in range(6)])

    res = asyncio.run(go())
    assert n["req"] == 5 and n["peak"] == 5                     # 6 個同時請求只抓一輪，5 檔同時送
    assert all(r["usd_twd"] == 31.0 for r in res)
