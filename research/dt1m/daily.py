import os,requests,pandas as pd,time
T=os.environ["FINMIND_TOKEN"];H={"Authorization":f"Bearer {T}"}
B="https://api.finmindtrade.com/api/v4/data"
STK="2409 3481 1802 1815 2426 2324 2344 2408 2303 1303 3189 3105 2313 4958 3711 8046 3037 2327 6285 6213 2891 2449 6770 2301 3231 3260 3715 2603 6239 2464".split()
def get(ds,sid,sd="2025-05-01"):
  for a in range(4):
    try:
      r=requests.get(B,headers=H,params={"dataset":ds,"data_id":sid,"start_date":sd,"end_date":"2026-12-24"},timeout=60)
      if r.status_code==200: return pd.DataFrame(r.json()["data"])
    except Exception as e: pass
    time.sleep(3)
  print("fail",ds,sid);return pd.DataFrame()
for ds in ["TaiwanStockPrice","TaiwanStockDayTrading","TaiwanStockDividendResult","TaiwanStockCapitalReductionReferencePrice"]:
  pd.concat([get(ds,s) for s in STK]).to_csv(f"{ds}.csv",index=False);print(ds)
get("TaiwanStockSplitPrice","").to_csv("TaiwanStockSplitPrice.csv",index=False);print("TaiwanStockSplitPrice")  # 全市場，不分檔
for ds in ["TaiwanStockPriceAdj","TaiwanStockPrice"]:
  d=get(ds,"0050");d.to_csv(f"0050_{ds}.csv",index=False);print(ds,len(d))
