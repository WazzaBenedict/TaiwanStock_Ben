import os,requests,time,json,gzip,threading,queue,pandas as pd
T=os.environ["FINMIND_TOKEN"];H={"Authorization":f"Bearer {T}"}
B="https://api.finmindtrade.com/api/v4/data"
px=pd.read_csv("TaiwanStockPrice.csv",dtype={"stock_id":str}).sort_values(["stock_id","date"])
px["ret"]=px.close/px.groupby("stock_id").close.shift(1)-1
sig=px[(px.ret.abs()>=0.03)&(px.date>="2025-07-01")&(px.date<="2026-12-23")]
print("signals",len(sig),flush=True)
os.makedirs("br",exist_ok=True)
q=queue.Queue()
for r in sig.sort_values("date",ascending=False).itertuples():
    if not os.path.exists(f"br/{r.stock_id}_{r.date}.json"): q.put((r.stock_id,r.date))
print("todo",q.qsize(),flush=True)
lock=threading.Lock();last=[0.0]
def pace():
  with lock:
    w=last[0]+0.65-time.time()
    if w>0: time.sleep(w)
    last[0]=time.time()
def work():
  while True:
    try:s,d=q.get_nowait()
    except queue.Empty:return
    for a in range(6):
      pace()
      try:
        r=requests.get(B,headers=H,params={"dataset":"TaiwanStockTradingDailyReport","data_id":s,"start_date":d,"end_date":d},timeout=60)
        if r.status_code==200:
          agg={}
          for x in r.json().get("data",[]):
            a=agg.setdefault(x["securities_trader_id"],[0,0]);a[0]+=x["buy"];a[1]+=x["sell"]
          nets=sorted(a[0]-a[1] for a in agg.values()); tot=sum(a[0] for a in agg.values())
          if tot>0:
            json.dump(dict(tot=tot,top5buy=sum(x for x in nets[-5:] if x>0),top5sell=-sum(x for x in nets[:5] if x<0),top1=max(nets[-1],0),n=len(nets)),open(f"br/{s}_{d}.json","w"))
          else: json.dump(dict(tot=0),open(f"br/{s}_{d}.json","w"))
          break
        if r.status_code==402: print("402",flush=True); time.sleep(300)
        else: time.sleep(5)
      except Exception as e: time.sleep(5)
ths=[threading.Thread(target=work) for _ in range(4)]
[t.start() for t in ths];[t.join() for t in ths];print("done",flush=True)
