import json,re,pandas as pd,datetime
res=json.load(open("results.json"))
def name(k):
    d="先買後賣" if ("_L" in k or "revL" in k or "momL" in k) else "先賣後買"
    m=re.match(r"F1_([LS])_N(\d+)_(mid|far)_(1R|2R|cls)",k)
    base=k
    if k.startswith("F7_"):
        inner,flt=k[3:].rsplit("_",1); return name(inner)+"｜只做昨日當沖比 "+("≥ 40%" if ">=" in flt else "< 20%")+" 的股票"
    if m: return f"開盤 {m[2]} 分鐘區間突破｜{'先買後賣' if m[1]=='L' else '先賣後買'}｜停損{'區間中點' if m[3]=='mid' else '區間另一端'}｜{'停利 '+m[4] if m[4]!='cls' else '抱到收盤'}"
    m=re.match(r"F2a_([LS])_t(1|2|cls)",k)
    if m: return f"強勢股回測均價｜{'先買後賣' if m[1]=='L' else '弱勢股反彈到均價先賣後買'}｜{'停利 '+m[2]+'%' if m[2]!='cls' else '抱到收盤'}"
    m=re.match(r"F2b_([LS])_X([\d.]+)",k)
    if m: return f"偏離均價 {float(m[2])*100:g}% 反向｜{'跌深買' if m[1]=='L' else '漲多先賣'}"
    m=re.match(r"F3_([LS])_G([\d.]+)_f([\d.]+)_s([\d.]+)",k)
    if m: return f"跳空{'開低買' if m[1]=='L' else '開高先賣'} ≥ {float(m[2])*100:g}%｜目標補{'一半' if m[3]=='0.5' else '滿'}｜停損 {float(m[4])*100:g}%"
    m=re.match(r"F4_D([\d.]+)_t(1|2|cls)",k)
    if m: return f"急殺 {float(m[1])*100:g}% 後 V 轉買進｜{'停利 '+m[2]+'%' if m[2]!='cls' else '抱到收盤'}"
    m=re.match(r"F5a_([LS])_X([\d.]+)_(s1|ns)",k)
    if m: return f"開盤 30 分鐘{'漲' if m[1]=='L' else '跌'} ≥ {float(m[2])*100:g}% 順勢{'買' if m[1]=='L' else '先賣'}｜{'停損 1%' if m[3]=='s1' else '不設停損'}"
    m=re.match(r"F5b_(mom|rev)([LS])_X([\d.]+)",k)
    if m:
        up=(m[1]=='mom')==(m[2]=='L')
        return f"13:00 當日{'漲' if up else '跌'} ≥ {float(m[3])*100:g}%｜尾盤{'順勢' if m[1]=='mom' else '反向'}{'買' if m[2]=='L' else '先賣'}"
    m=re.match(r"F6_([LS])_K(\d)_(1R|2R|cls)",k)
    if m: return f"開盤 5 分鐘爆量 {m[2]} 倍且收{'紅買進' if m[1]=='L' else '黑先賣'}｜{'停利 '+m[3] if m[3]!='cls' else '抱到收盤'}"
    m=re.match(r"F8_rand_(\d+)",k)
    if m: t=int(m[1]); return f"對照組：{9+t//60:02d}:{t%60:02d} 隨機方向進場抱到收盤"
    m=re.match(r"B_(U|D)(\d)_(conc|top1|none)_([LS])",k)
    if m: return f"分點：前一天{'漲' if m[1]=='U' else '跌'} ≥ {m[2]}%｜{('買超集中在前 5 大分點' if m[1]=='U' else '賣超集中在前 5 大分點') if m[3]=='conc' else '第一大分點占 ≥ 5%' if m[3]=='top1' else '不看分點（對照）'}｜隔天開盤{'買' if m[4]=='L' else '先賣'}"
    return base
def slim(s): return dict(n=s["n"],avg=s["avg"],win=s["win"],t=s["t"])
rules=[dict(key=r["key"],name=name(r["key"]),**{"is":slim(r["is"]),"oos":slim(r["oos"])},ex10=r["ex10"],**{"pass":r["pass"]}) for r in res]
meta=json.load(open("meta.json"))
out=dict(generated=meta["generated"],n_rules=len(rules),n_pass=sum(r["pass"] for r in rules),verdict=meta["verdict"],summary=meta["summary"],universe_text=meta["universe_text"],notes=meta["notes"],rules=rules)
json.dump(out,open("dt1m.json","w"),ensure_ascii=False,separators=(",",":"))
print(len(rules),out["n_pass"]);[print(r["key"],"→",r["name"]) for r in rules[::9]]
