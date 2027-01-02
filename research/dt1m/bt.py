import os,json,gzip,glob,sys,math,numpy as np,pandas as pd
NB=271  # 09:00..13:30
def idx(hm): h,m=map(int,hm.split(":")); return (h-9)*60+m
def tick(p):
    return 0.01 if p<10 else 0.05 if p<50 else 0.1 if p<100 else 0.5 if p<500 else 1.0 if p<1000 else 5.0
FEE=0.001425*0.6; TAX=0.0015
SLIP=float(os.environ.get('SLIP','1'))
OUT=os.environ.get('OUT','trades.pkl')
def load_day(path):
    rows=json.load(gzip.open(path,"rt"))
    if len(rows)<200: return None
    o=np.full(NB,np.nan);h=o.copy();l=o.copy();c=o.copy();v=np.zeros(NB)
    for hm,O,Hh,L,C,V in rows:
        i=idx(hm)
        if 0<=i<NB: o[i],h[i],l[i],c[i],v[i]=O,Hh,L,C,V
    if np.isnan(o[0]):
        f=np.where(~np.isnan(o))[0]
        if len(f)==0 or f[0]>5: return None
        o[:f[0]]=h[:f[0]]=l[:f[0]]=c[:f[0]]=o[f[0]]
    for i in range(1,NB):
        if np.isnan(o[i]): o[i]=h[i]=l[i]=c[i]=c[i-1]
    tp=(h+l+c)/3; cv=np.cumsum(v); vw=np.where(cv>0,np.cumsum(tp*v)/np.maximum(cv,1e-9),c)
    return dict(o=o,h=h,l=l,c=c,v=v,vw=vw)
def price_breaks():
    """面額變更、減資恢復買賣的日子（昨收和今天不可比、量的單位也變了）。
    檔案由 daily.py 抓；沒有檔案就回空集合（舊資料夾照跑）。"""
    out=set()
    for fn in ("TaiwanStockSplitPrice.csv","TaiwanStockCapitalReductionReferencePrice.csv"):
        if os.path.exists(fn):
            t=pd.read_csv(fn,dtype={"stock_id":str})
            if len(t): out|=set(zip(t.stock_id,t.date.astype(str)))
    return out
def sim(d,dr,ei,stop=None,target=None,xi=260,xclose=False):
    """dr=+1 long/-1 short. entry at open[ei]+dr*tick. returns net return, pnl"""
    o,h,l,c=d["o"],d["h"],d["l"],d["c"]
    if ei>=xi: return None
    ep=o[ei]; tk=tick(ep)*SLIP; en=ep+dr*tk; ex=None
    if en*1000>200000: return None  # 1 張超過每筆 20 萬上限，做不了
    for i in range(ei,xi):
        if dr>0:
            if stop is not None and l[i]<=stop: ex=min(stop,o[i]) - tk; break
            if target is not None and h[i]>=target: ex=target; break
        else:
            if stop is not None and h[i]>=stop: ex=max(stop,o[i]) + tk; break
            if target is not None and l[i]<=target: ex=target; break
    if ex is None:
        ex=(c[xi] if xclose else o[xi]) - dr*tk
    sh=max(1,int(200000//(en*1000)))*1000
    buy,sell=(en,ex) if dr>0 else (ex,en)
    ba,sa=buy*sh,sell*sh
    pnl=sa-ba-max(20,ba*FEE)-max(20,sa*FEE)-sa*TAX
    return pnl/(en*sh),pnl
# ---------- rules: each returns list of (key, simargs) ----------
def rules(d,pc,vr5,rng):
    o,h,l,c,v,vw=d["o"],d["h"],d["l"],d["c"],d["v"],d["vw"]; o0=o[0]; out={}
    def put(k,dr,ei,stop=None,target=None,xi=260,xclose=False):
        r=sim(d,dr,ei,stop,target,xi,xclose)
        if r: out[k]=r
    # F1 ORB
    for N in (5,15,30):
        orh=h[:N].max(); orl=l[:N].min(); mid=(orh+orl)/2
        iL=next((i for i in range(N,120) if c[i]>orh),None)
        iS=next((i for i in range(N,120) if c[i]<orl),None)
        for sname,sL,sS in (("mid",mid,mid),("far",orl,orh)):
            if iL is not None:
                ep=o[iL+1]; R=ep-sL
                if R>=tick(ep):
                    for tn,k in (("1R",1),("2R",2),("cls",None)):
                        put(f"F1_L_N{N}_{sname}_{tn}",1,iL+1,sL,ep+k*R if k else None)
            if iS is not None:
                ep=o[iS+1]; R=sS-ep
                if R>=tick(ep):
                    for tn,k in (("1R",1),("2R",2),("cls",None)):
                        put(f"F1_S_N{N}_{sname}_{tn}",-1,iS+1,sS,ep-k*R if k else None)
    # F2a VWAP pullback
    r30=c[29]/o0-1
    if r30>=0.01 and c[29]>vw[29]:
        i=next((i for i in range(30,210) if l[i]<=vw[i]),None)
        if i is not None:
            ep=o[i+1]
            for tn,t in (("1",.01),("2",.02),("cls",None)): put(f"F2a_L_t{tn}",1,i+1,ep*0.99,ep*(1+t) if t else None)
    if r30<=-0.01 and c[29]<vw[29]:
        i=next((i for i in range(30,210) if h[i]>=vw[i]),None)
        if i is not None:
            ep=o[i+1]
            for tn,t in (("1",.01),("2",.02),("cls",None)): put(f"F2a_S_t{tn}",-1,i+1,ep*1.01,ep*(1-t) if t else None)
    # F2b VWAP deviation reversion
    for X in (0.015,0.025):
        i=next((i for i in range(15,210) if c[i]<=vw[i]*(1-X)),None)
        if i is not None:
            ep=o[i+1]
            if vw[i]>ep: put(f"F2b_L_X{X}",1,i+1,ep*(1-X),vw[i])
        i=next((i for i in range(15,210) if c[i]>=vw[i]*(1+X)),None)
        if i is not None:
            ep=o[i+1]
            if vw[i]<ep: put(f"F2b_S_X{X}",-1,i+1,ep*(1+X),vw[i])
    # F3 gap fill
    if pc:
        gap=o0/pc-1
        for G in (0.01,0.02):
            for fr in (0.5,1.0):
                for s in (0.01,0.02):
                    if gap<=-G:
                        ep=o[1]; tg=o0+fr*(pc-o0)
                        if tg>ep: put(f"F3_L_G{G}_f{fr}_s{s}",1,1,ep*(1-s),tg)
                    if gap>=G:
                        ep=o[1]; tg=o0-fr*(o0-pc)
                        if tg<ep: put(f"F3_S_G{G}_f{fr}_s{s}",-1,1,ep*(1+s),tg)
    # F4 V-turn
    rl=np.minimum.accumulate(l)
    for D in (0.02,0.03):
        i=next((i for i in range(1,120) if rl[i]<=o0*(1-D) and c[i]>=rl[i]*1.005),None)
        if i is not None:
            ep=o[i+1]
            if ep>rl[i]:
                for tn,t in (("1",.01),("2",.02),("cls",None)): put(f"F4_D{D}_t{tn}",1,i+1,rl[i],ep*(1+t) if t else None)
    # F5a open momentum
    for X in (0.01,0.02):
        for sn,s in (("s1",0.01),("ns",None)):
            ep=o[30]
            if r30>=X: put(f"F5a_L_X{X}_{sn}",1,30,ep*(1-s) if s else None)
            if r30<=-X: put(f"F5a_S_X{X}_{sn}",-1,30,ep*(1+s) if s else None)
    # F5b late momentum
    if pc:
        rd=c[239]/pc-1
        for X in (0.02,0.04):
            if rd>=X:
                put(f"F5b_momL_X{X}",1,240,xi=264,xclose=True); put(f"F5b_revS_X{X}",-1,240,xi=264,xclose=True)
            if rd<=-X:
                put(f"F5b_momS_X{X}",-1,240,xi=264,xclose=True); put(f"F5b_revL_X{X}",1,240,xi=264,xclose=True)
    # F6 open volume surge
    if vr5 is not None:
        for K in (3,5):
            if vr5>=K:
                ep=o[5]
                if c[4]>o0:
                    st=l[:5].min(); R=ep-st
                    if R>=tick(ep):
                        for tn,k in (("1R",1),("2R",2),("cls",None)): put(f"F6_L_K{K}_{tn}",1,5,st,ep+k*R if k else None)
                elif c[4]<o0:
                    st=h[:5].max(); R=st-ep
                    if R>=tick(ep):
                        for tn,k in (("1R",1),("2R",2),("cls",None)): put(f"F6_S_K{K}_{tn}",-1,5,st,ep-k*R if k else None)
    # F8 random control
    for ti in (5,30,60,120):
        put(f"F8_rand_{ti}",1 if rng.random()<0.5 else -1,ti)
    return out
def main():
    px=pd.read_csv("TaiwanStockPrice.csv",dtype={"stock_id":str}).sort_values(["stock_id","date"])
    px["pc"]=px.groupby("stock_id").close.shift(1)
    dt=pd.read_csv("TaiwanStockDayTrading.csv",dtype={"stock_id":str})
    px=px.merge(dt[["stock_id","date","Volume"]],on=["stock_id","date"],how="left")
    px["dtr"]=px.Volume/px.Trading_Volume
    px["dtr_prev"]=px.groupby("stock_id").dtr.shift(1)
    div=pd.read_csv("TaiwanStockDividendResult.csv",dtype={"stock_id":str})
    exd=set(zip(div.stock_id,div.date))
    brk=price_breaks()
    meta={(r.stock_id,r.date):(r.pc,r.dtr_prev) for r in px.itertuples()}
    rng=np.random.default_rng(20261226)
    rows=[]
    files=sorted(glob.glob("kb/*.json.gz"))
    bystock={}
    for f in files:
        s,dd=os.path.basename(f)[:-8].split("_"); bystock.setdefault(s,[]).append((dd,f))
    for s,lst in bystock.items():
        v5hist=[]
        for dd,f in sorted(lst):
            try: d=load_day(f)
            except Exception as e: print('bad',f); d=None
            if d is None: continue
            if (s,dd) in brk: v5hist=[]  # 分割／減資後股數單位變了，舊的量不能比
            v5=d["v"][:5].sum()
            vr5=v5/np.median(v5hist[-20:]) if len(v5hist)>=20 and np.median(v5hist[-20:])>0 else None
            v5hist.append(v5)
            pc,dtrp=meta.get((s,dd),(None,None))
            if pc is not None and (math.isnan(pc) or (s,dd) in exd): pc=None
            if (s,dd) in exd or (s,dd) in brk: continue
            for k,(ret,pnl) in rules(d,pc,vr5,rng).items():
                rows.append((k,s,dd,ret,pnl,dtrp))
    df=pd.DataFrame(rows,columns=["rule","stock","date","ret","pnl","dtr_prev"])
    df.to_pickle(OUT);print(len(df),df.date.min(),df.date.max(),df.stock.nunique())
if __name__=="__main__": main()
