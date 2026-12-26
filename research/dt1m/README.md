# 1 分 K 當沖規則回測（2026-12-26）

用 FinMind Sponsor 的 1 分 K 與券商分點，測 120 組預先登記的當沖規則。結果：0 組通過。
成績單由 `mkjson.py` 產生到 `public/data/dt1m.json`，App 研究室直接讀這個檔。

重跑順序（需要 Sponsor 等級的 `FINMIND_TOKEN`，抓資料約 3 小時）：

```bash
python daily.py      # 日線、當沖統計、除權息
python fetch.py      # 30 檔 × 364 天的 1 分 K → kb/
python bt.py         # 104 組 → trades.pkl
python stats.py      # → results.json
python bfetch.py     # 漲跌 ≥ 3% 那些天的分點 → br/
python bbt.py && python bstats.py   # 分點 16 組 → bresults.json
python mkjson.py     # 合併成 dt1m.json（先把 results.json 與 bresults.json 併在一起，並準備 meta.json）
```

規則與通過條件見 `prereg.md`。環境變數 `SLIP` 可改滑價檔數（預設 1）做敏感度測試。
