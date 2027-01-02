/* Sponsor 資料卡（v16）：個股頁顯示交易限制、當沖熱度、券商分點、逐筆價差。資料來自 /api/sponsor/stock。 */
var SP=(function(){
  var seq=0;
  function $(id){return document.getElementById(id);}
  function e(s){return String(s==null?"":s).replace(/[&<>'"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c];});}
  function n(v){return v==null||isNaN(v)?"—":Number(v).toLocaleString("en-US");}
  function yi(v){if(v==null)return "—";var a=Math.abs(v);return (v<0?"−":"")+(a>=1e8?(a/1e8).toFixed(2)+" 億元":(a/1e4).toFixed(0)+" 萬元");}
  // 後端錯誤字串會帶資料集名稱、HTTP 碼，換成白話；原文留在 title 給自己除錯
  function why(p){if(!p)return "沒有資料";if(p.kind==="tier")return "這一塊要付費資料，還沒開通。";if(p.kind==="quota")return "這個小時的資料額度用完了，下個整點後再查。";if(p.kind==="net")return "這一塊暫時抓不到資料，稍後再查一次。";return p.error&&/[A-Za-z]{4,}/.test(p.error)?"這一塊暫時抓不到資料，稍後再查一次。":(p.error||"沒有資料");}
  function part(p,fn){return p&&p.ok?fn(p.data):'<div class="sp-na" title="'+e(p&&p.error||"")+'">'+e(why(p))+'</div>';}
  function bars(s){
    if(!s||!s.length)return "";
    var mx=Math.max.apply(null,s.map(function(x){return x.ratio_pct;}).concat([60]));
    return '<div class="sp-bars" role="img" aria-label="近 '+s.length+' 日當沖比">'+s.map(function(x){
      return '<i style="height:'+Math.max(4,Math.round(x.ratio_pct/mx*100))+'%" class="'+(x.ratio_pct>=50?"hot":x.ratio_pct>=35?"warm":"")+'" title="'+e(x.date)+'　'+x.ratio_pct+'%"></i>';}).join("")+'</div>';
  }
  function brokerRows(list,cls){
    if(!list.length)return '<tr><td colspan="2" class="sp-na">沒有</td></tr>';
    return list.map(function(b){return '<tr><td>'+e(b.name)+'</td><td class="'+cls+'">'+(b.net_lots>0?"+":"")+n(b.net_lots)+' 張</td></tr>';}).join("");
  }
  function render(d){
    var h='<div class="sp-head"><span class="sp-kicker">籌碼與當沖體檢</span><span class="sp-date">'+e(d.date)+' 收盤後資料</span></div>';
    if(!d.sponsor_ok)h+='<div class="sp-warn">券商分點和逐筆成交要付費資料（FinMind 贊助會員），還沒開通，這兩塊先空著；當沖熱度和處置照常顯示。<details><summary>怎麼開通</summary>'+e(d.setup_hint)+'</details></div>';
    h+=part(d.flags,function(f){
      if(!f.length)return '<div class="sp-flag ok">今天沒有處置、停券或停牌限制。</div>';
      return f.map(function(x){return '<div class="sp-flag '+(x.block_daytrade?"bad":"mid")+'"><b>'+e(x.kind)+'</b>　'+e(x.text)+'</div>';}).join("");
    });
    h+='<div class="sp-grid">';
    h+='<div class="sp-box"><div class="sp-t">當沖熱度</div>'+part(d.heat,function(x){
      return '<div class="sp-big">'+x.last.ratio_pct+'%<span class="sp-lv">'+e(x.level)+'</span></div><div class="sp-sub">當天成交量有這麼多是當沖。近 '+x.days+' 日平均 '+x.avg_pct+'%</div>'+bars(x.series)
        +'<div class="sp-hint">比例越高，代表盤中越多人在對做，尾盤被迫平倉的賣壓也越大。</div>';})+'</div>';
    h+='<div class="sp-box"><div class="sp-t">打平要漲幾檔</div>'+part(d.ticks,function(x){
      return '<div class="sp-big">'+x.breakeven_ticks+' 檔<span class="sp-lv">約 '+x.breakeven_pct+'%</span></div>'
        +'<div class="sp-sub">1 檔 = '+x.tick_size+' 元（'+x.tick_pct+'%）。手續費加稅 '+x.cost_pct+'%，實際買賣價差約 '+(x.spread_ticks==null?"—":x.spread_ticks)+' 檔</div>'
        +'<div class="sp-kv"><span>外盤成交占比（主動買進）</span><b>'+(x.outer_pct==null?"—":x.outer_pct+"%")+'</b></div>'
        +'<div class="sp-kv"><span>大單買 − 大單賣</span><b class="'+(x.big_net_nt>0?"up":x.big_net_nt<0?"down":"")+'">'+yi(x.big_net_nt)+'</b></div>'
        +'<div class="sp-hint">市價買進再市價賣出，至少要漲這麼多才不賠。大單買 '+yi(x.big_buy_nt)+'、賣 '+yi(x.big_sell_nt)+'。</div>';})+'</div>';
    h+='</div>';
    h+='<div class="sp-box"><div class="sp-t">券商分點（'+e(d.date)+'）</div>'+part(d.brokers,function(x){
      return '<div class="sp-sub">前 5 大買超占成交量 '+x.top_buy_share_pct+'%，前 5 大賣超占 '+x.top_sell_share_pct+'%，買賣集中度 <b class="'+(x.concentration_pct>0?"up":x.concentration_pct<0?"down":"")+'">'+(x.concentration_pct>0?"+":"")+x.concentration_pct+'%</b>。買超 '+x.net_buy_branches+' 家、賣超 '+x.net_sell_branches+' 家。</div>'
        +'<div class="sp-two"><table class="sp-tb"><thead><tr><th>買超前 5</th><th></th></tr></thead><tbody>'+brokerRows(x.top_buyers,"up")+'</tbody></table>'
        +'<table class="sp-tb"><thead><tr><th>賣超前 5</th><th></th></tr></thead><tbody>'+brokerRows(x.top_sellers,"down")+'</tbody></table></div>';})+'</div>';
    h+='<div class="sp-note">'+(d.notes||[]).map(e).join(" ")+'</div>';
    return h;
  }
  async function load(id){
    var card=$("spCard");if(!card)return;
    var my=++seq;
    card.style.display="block";card.innerHTML='<div class="sp-na">籌碼與當沖體檢讀取中…</div>';
    try{
      var r=await apiFetch(API+"/api/sponsor/stock/"+encodeURIComponent(id)+"?fee_discount="+(window.feeDisc?feeDisc():0.6),{},60000);
      var d=await r.json();
      if(my!==seq)return;
      if(!r.ok){card.innerHTML='<div class="sp-na">籌碼與當沖體檢：'+e(d.detail||r.status)+'</div>';return;}
      card.innerHTML=render(d);
    }catch(x){if(my===seq)card.innerHTML='<div class="sp-na">籌碼與當沖體檢讀取失敗，主機可能正在喚醒，約 1 分鐘後再查一次。</div>';}
  }
  return {load:load,_render:render};
})();
