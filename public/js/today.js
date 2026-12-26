/* 今日頁：讀每日快照 data/today.json（由 GitHub Actions 定時產生），不經過後端，所以不必等主機喚醒。 */
var TODAY=null;
(function(){
  function $(id){return document.getElementById(id);}
  function e(s){return String(s==null?"":s).replace(/[&<>'"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c];});}
  function pc(v,d){if(v==null||isNaN(v))return '<span class="td-na">—</span>';var cls=v>0?"up":(v<0?"down":"");return '<span class="'+cls+'">'+(v>0?"+":"")+Number(v).toFixed(d==null?2:d)+'%</span>';}
  function ageText(iso){
    var t=new Date(iso),h=(Date.now()-t.getTime())/36e5;
    var hh=("0"+((t.getUTCHours()+8)%24)).slice(-2)+":"+("0"+t.getUTCMinutes()).slice(-2);
    var day=new Date(t.getTime()+8*36e5).toISOString().slice(5,10).replace("-","/");
    return {text:day+" "+hh+" 更新",stale:h>30,hours:h};
  }
  function render(d){
    var box=$("todayCard");if(!box)return;
    var g=d.gap_estimate||{},r=d.risk||{},ov=d.overnight||{},age=ageText(d.generated_at),hl=d.hit_log||{};
    var off=false;try{off=typeof twClosedToday==="function"?twClosedToday():/Sat|Sun/.test(new Intl.DateTimeFormat("en-US",{timeZone:"Asia/Taipei",weekday:"short"}).format(new Date()));}catch(x){}  // 週末與休市日：卡片內容是下個交易日的預估
    var nd=off&&window.NEXT_PICKS&&window.NEXT_PICKS.for_date,ndt=nd?" "+nd.slice(5).replace("-","/")+" 週"+"日一二三四五六".charAt(new Date(nd+"T12:00:00Z").getUTCDay()):"";
    // 平日收盤後（有今日實際結果）：快照的開盤預估仍是今天早上那一盤（夜盤隔天清晨才有資料），不是明天的
    var done=!off&&!!d.actual&&(typeof twToday!=="function"||d.actual.date===twToday());
    var h='<div class="td-head"><span class="td-kicker">'+(off?(ndt?"休市 · 預估"+ndt:"休市 · 下個交易日預估"):(done?"今日 · 已收盤":"今日"))+'</span><span class="td-age'+(age.stale?" stale":"")+'">'+e(age.text)+(age.stale?"（資料較舊）":"")+'</span></div>';
    h+='<div class="td-grid">';
    h+='<div class="td-box"><div class="td-label">'+(done?"今早開盤預估（已開過）":"0050 開盤預估")+'</div><div class="td-big">'+(g.ok?pc(g.pct):"—")+'</div><div class="td-sub">'+e(g.note||"")+'</div><div class="td-sub">'+(done?"實際結果見下方「今日結果」；下個交易日的預估明早盤前更新":"只預估開盤，不預測收盤")+'</div></div>';
    h+='<div class="td-box td-risk td-'+e(r.color||"unknown")+'"><div class="td-label">大盤風險燈</div><div class="td-big"><span class="td-dot"></span>'+e(r.label||"—")+'</div><div class="td-sub">'+e(r.text||"")+'</div>'+(r.ok?'<div class="td-sub">距 200 日線 '+pc(r.dist_ma200_pct,1)+' · 20 日波動（年化）'+e(r.vol20_pct)+'% · '+e(r.note)+'</div>':"")+'</div>';
    h+='</div>';
    var us=(ov.us||[]);
    if(us.length||ov.night){
      h+='<div class="td-label td-sec">隔夜</div><div class="td-chips">';
      if(ov.night)h+='<span class="td-chip'+(ov.night.fresh?"":" td-old")+'">台指期夜盤 '+pc(ov.night.pct)+(ov.night.fresh?"":"（"+e(ov.night.date.slice(5))+"，已開過盤）")+'</span>';
      us.forEach(function(x){h+='<span class="td-chip">'+e(x.name)+' '+pc(x.chg_pct)+'</span>';});
      h+='</div>';
    }
    var w=d.watchlist||[];
    if(w.length){
      h+='<div class="td-label td-sec">觀察名單</div><div class="td-scroll"><table class="td-table"><thead><tr><th>代號</th><th>收盤</th><th>漲跌</th><th>距<br>200 日線</th><th>年化<br>波動</th><th>月營收<br>年增</th></tr></thead><tbody>';
      w.forEach(function(x){
        h+='<tr><td><button class="td-link" data-td-stock="'+e(x.code)+'">'+e(x.code)+'</button>'+(x.disposition?' <span class="td-warn">處置</span>':"")+'</td><td>'+e(x.close)+'</td><td>'+pc(x.chg_pct)+'</td><td>'+pc(x.dist_ma200_pct,1)+'</td><td>'+(x.vol20_pct==null?"—":e(x.vol20_pct)+"%")+'</td><td>'+(x.rev_yoy_pct==null?'<span class="td-na">—</span>':pc(x.rev_yoy_pct,1))+'</td></tr>';
      });
      h+='</tbody></table></div><div class="td-sub">收盤日 '+e(w[0].date)+' · 觀察名單（波段持有）：要買在尾盤 13:25–13:30、要賣在開盤（報酬集中在隔夜）；當沖 5 檔的時點見下方</div>';
    }
    if(d.actual){h+='<div class="td-label td-sec">今日結果</div><div class="td-sub td-result">0050 實際開盤 '+pc(d.actual.gap_pct)+'，收盤 '+pc(d.actual.close_chg_pct)+'</div>';}
    h+='<div class="td-label td-sec">開盤預估命中率</div><div class="td-sub">'+(hl.n?('預估 '+hl.hits+'/'+hl.n+'（'+hl.hit_rate_pct+'%），基準「跟費半同向」'+hl.baseline_hits+'/'+hl.n+'（'+hl.baseline_rate_pct+'%），平均誤差 '+e(hl.mean_abs_error_pct)+' 個百分點。'
      +(hl.hits<hl.baseline_hits?'白話：到目前為止，直接照費半漲跌猜開盤方向，比這個預估多猜對 '+(hl.baseline_hits-hl.hits)+' 天。樣本還少，不代表長期都這樣；方向判斷要兩邊一起看。':hl.hits===hl.baseline_hits?'白話：到目前為止，這個預估猜方向和「照費半猜」一樣準，還看不出額外幫助。':'白話：到目前為止，這個預估比「照費半猜」多猜對 '+(hl.hits-hl.baseline_hits)+' 天。')
      +(hl.n<30?"樣本不到 30 天，先不要下結論。":"")):"從今天開始累積，還沒有樣本。")+'</div>';
    var nw=d.news||[];
    if(nw.length){
      h+='<details class="td-news"><summary>盤前新聞標題（'+nw.length+'）</summary><ul>';
      nw.forEach(function(n){h+='<li><span class="td-time">'+e(n.time)+'</span> <a href="'+e(n.link)+'" target="_blank" rel="noopener noreferrer">'+e(n.title)+'</a></li>';});
      h+='</ul></details>';
    }
    box.innerHTML=h;box.style.display="block";box.classList.remove("fresh");void box.offsetWidth;box.classList.add("fresh");if(typeof countUp==="function")countUp(box);
    box.querySelectorAll("[data-td-stock]").forEach(function(b){b.addEventListener("click",function(){
      var id=b.getAttribute("data-td-stock");
      if(typeof loadStock==="function"&&typeof showPage==="function"){showPage("p-trade");loadStock(id);}
    });});
    if(typeof renderHQ==="function"){try{renderHQ();}catch(x){}}else{var be=$("hqBrief");if(be&&d.conclusion)be.textContent=d.conclusion;}
  }
  window.TODAY_RERENDER=function(){if(TODAY)render(TODAY);};  // 報告檔（含休市判斷）晚到時重畫
  function fail(msg){var box=$("todayCard");if(box){box.innerHTML='<div class="td-head"><span class="td-kicker">今日</span></div><div class="td-sub">'+e(msg)+'</div>';box.style.display="block";}}
  window.loadToday=function(){
    return fetch("data/today.json?t="+Math.floor(Date.now()/60000),{cache:"no-store"}).then(function(r){
      if(!r.ok)throw new Error("HTTP "+r.status);return r.json().catch(function(){throw new Error("還沒有資料");});
    }).then(function(d){
      if(!d||!d.generated_at)throw new Error("格式錯誤");
      TODAY=d;window.TODAY=d;render(d);if(typeof window.renderGooaye==="function")window.renderGooaye(d);
      if(typeof window.REPORTS_REDRAW==="function")window.REPORTS_REDRAW();
    }).catch(function(err){fail("今日快照載入失敗，請稍後重新整理。排程會在交易日盤前、收盤後與晚上更新。");});
  };
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",window.loadToday);else window.loadToday();
  setInterval(function(){if(!document.hidden)window.loadToday();},10*60*1000);
})();
