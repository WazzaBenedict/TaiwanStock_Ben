import os,requests,time,json,gzip,threading,queue,pandas as pd
T=os.environ["FINMIND_TOKEN"];H={"Authorization":f"Bearer {T}"}
B="https://api.finmindtrade.com/api/v4/data"
STK="2409 3481 1802 1815 2426 2324 2344 2408 2303 1303 3189 3105 2313 4958 3711 8046 3037 2327 6285 6213 2891 2449 6770 2301 3231 3260 3715 2603 6239 2464".split()
cal=sorted(pd.read_csv("cal.csv").iloc[:,0].tolist(),reverse=True)
os.makedirs("kb",exist_ok=True)
q=queue.Queue()
for d in cal:
  for s in STK:
    if not os.path.exists(f"kb/{s}_{d}.json.gz"): q.put((s,d))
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
        r=requests.get(B,headers=H,params={"dataset":"TaiwanStockKBar","data_id":s,"start_date":d,"end_date":d},timeout=60)
        if r.status_code==200:
          rows=[[x["minute"][:5],x["open"],x["high"],x["low"],x["close"],x["volume"]] for x in r.json().get("data",[])]
          with gzip.open(f"kb/{s}_{d}.json.gz","wt") as f: json.dump(rows,f)
          break
        if r.status_code==402: print("402 quota, sleep",flush=True); time.sleep(300)
        else: time.sleep(5)
      except Exception as e: time.sleep(5)
ths=[threading.Thread(target=work) for _ in range(4)]
[t.start() for t in ths];[t.join() for t in ths];print("done",flush=True)
