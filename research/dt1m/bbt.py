import os,json,glob,pandas as pd,numpy as np
import bt
px=pd.read_csv("TaiwanStockPrice.csv",dtype={"stock_id":str}).sort_values(["stock_id","date"])
px["ret"]=px.close/px.groupby("stock_id").close.shift(1)-1
px["next"]=px.groupby("stock_id").date.shift(-1)
div=pd.read_csv("TaiwanStockDividendResult.csv",dtype={"stock_id":str}); exd=set(zip(div.stock_id,div.date))|bt.price_breaks()
rows=[];miss=0
for r in px[(px.ret.abs()>=0.03)&(px.date>="2025-07-01")&(px.date<="2026-12-23")].itertuples():
    f=f"br/{r.stock_id}_{r.date}.json"
    if not os.path.exists(f) or not isinstance(r.next,str): miss+=1; continue
    b=json.load(open(f))
    if not b.get("tot"): miss+=1; continue
    if (r.stock_id,r.next) in exd or (r.stock_id,r.date) in exd: continue
    kf=f"kb/{r.stock_id}_{r.next}.json.gz"
    if not os.path.exists(kf): continue
    d=bt.load_day(kf)
    if d is None: continue
    conc=(b["top5buy"]-b["top5sell"])/b["tot"]; top1=b["top1"]/b["tot"]
    def put(k,dr):
        x=bt.sim(d,dr,1)
        if x: rows.append((k,r.stock_id,r.next,x[0],x[1],conc))
    for th,nm in ((0.03,"U3"),(0.06,"U6")):
        if r.ret>=th:
            for fl,ok in (("conc",conc>=0.10),("top1",top1>=0.05),("none",True)):
                if ok: put(f"B_{nm}_{fl}_L",1); put(f"B_{nm}_{fl}_S",-1)
    for th,nm in ((0.03,"D3"),(0.06,"D6")):
        if r.ret<=-th:
            for fl,ok in (("conc",conc<=-0.10),("none",True)):
                if ok: put(f"B_{nm}_{fl}_L",1)
df=pd.DataFrame(rows,columns=["rule","stock","date","ret","pnl","dtr_prev"]);df.to_pickle(os.environ.get("OUT","btrades.pkl"));print(len(df),"miss",miss)
