import pandas as pd,numpy as np,json,sys
IS=("2025-07-01","2026-06-30");OOS=("2026-07-01","2026-12-24")
df=pd.read_pickle("trades.pkl")
def seg(d):
    if len(d)==0: return dict(n=0,avg=0.0,win=0.0,t=0.0,days=0,pnl=0)
    dm=d.groupby("date").ret.mean()
    t=dm.mean()/dm.std(ddof=1)*np.sqrt(len(dm)) if len(dm)>2 and dm.std(ddof=1)>0 else 0.0
    return dict(n=int(len(d)),avg=round(d.ret.mean()*100,3),win=round((d.ret>0).mean()*100,1),t=round(float(t),2),days=int(len(dm)),pnl=int(d.pnl.sum()),daysum=round(float(dm.sum()*100),1),worst=round(float(d.ret.min()*100),2))
def ex10(d):
    ds=d.groupby("date").pnl.sum().sort_values(ascending=False)
    keep=d[~d.date.isin(ds.index[:10])]
    return round(keep.ret.mean()*100,3) if len(keep) else 0.0
def evalrule(k,d):
    a=seg(d[(d.date>=IS[0])&(d.date<=IS[1])]);b=seg(d[(d.date>=OOS[0])&(d.date<=OOS[1])])
    e=ex10(d)
    p=bool(a["avg"]>0 and b["avg"]>0 and a["t"]>=2 and b["t"]>=1.5 and a["n"]>=100 and b["n"]>=100 and e>0)
    return dict(key=k,**{"is":a,"oos":b},ex10=e,**{"pass":p})
res=[evalrule(k,d) for k,d in df.groupby("rule")]
# F7: best F1 L / S by IS avg, filtered by prev-day daytrade ratio
f1=[r for r in res if r["key"].startswith("F1_")]
for side in ("L","S"):
    best=max([r for r in f1 if f"_{side}_" in r["key"]],key=lambda r:r["is"]["avg"])
    d=df[df.rule==best["key"]]
    res.append(evalrule(f"F7_{best['key']}_dtr>=40",d[d.dtr_prev>=0.40]))
    res.append(evalrule(f"F7_{best['key']}_dtr<20",d[d.dtr_prev<0.20]))
json.dump(res,open("results.json","w"),ensure_ascii=False,indent=0)
out=pd.DataFrame([dict(rule=r["key"],is_n=r["is"]["n"],is_avg=r["is"]["avg"],is_win=r["is"]["win"],is_t=r["is"]["t"],oos_n=r["oos"]["n"],oos_avg=r["oos"]["avg"],oos_win=r["oos"]["win"],oos_t=r["oos"]["t"],ex10=r["ex10"],ok=r["pass"]) for r in res])
pd.set_option("display.width",250);pd.set_option("display.max_rows",200)
print(len(out),"rules; pass:",int(out.ok.sum()))
print(out.sort_values("oos_avg",ascending=False).to_string(index=False))
