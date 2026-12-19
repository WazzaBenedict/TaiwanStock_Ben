/* 每日報告（v15.1）：讀排程自動存檔的 data/reports.json。盤前與收盤各一段，另有當沖 5 檔候選的模擬追蹤。 */
var REPORTS=(function(){
  // 首頁／當沖卡先讀精簡的 reports-home.json（最新一天 + next_picks）；完整歷史等打開「報告」才下載。
  var data=null,loading=false,full=false,want=false,fail=false;
  function $(id){return document.getElementById(id);}
  function e(s){return String(s==null?"":s).replace(/[&<>'"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c];});}
  function pc(v,d){if(v==null||isNaN(v))return '<span class="rp-na">—</span>';return '<span class="'+(v>0?"up":v<0?"down":"")+'">'+(v>0?"+":"")+Number(v).toFixed(d==null?2:d)+'%</span>';}
  function nt(v){if(v==null||isNaN(v))return '<span class="rp-na">—</span>';return '<span class="'+(v>0?"up":v<0?"down":"")+'">'+(v>0?"+":v<0?"−":"")+Math.abs(Math.round(v)).toLocaleString("en-US")+'</span>';}
  function wk(d){try{return "週"+"日一二三四五六".charAt(new Date(d+"T12:00:00Z").getUTCDay());}catch(x){return "";}}
  function sg(v){return v>0.05?1:v<-0.05?-1:0;}  // ±0.05% 內算持平
  function hm(iso){return iso?String(iso).slice(11,16):"";}
  // 台股升降單位
  function tk(p){return p<10?0.01:p<50?0.05:p<100?0.1:p<500?0.5:p<1000?1:5;}
  function fl(x){var t=tk(x);return +(Math.floor(x/t+1e-9)*t).toFixed(2);}
  function ce(x){var t=tk(x);return +(Math.ceil(x/t-1e-9)*t).toFixed(2);}
  // 進場價 = B 版買進上限（掛限價）；停損約 = 進場價 × 0.97（實際以開盤價 × 0.97）；參考目標 = 進場價 + 一日平均波動（ATR），沒有回測過
  function planCells(x){var lim=Number(x.entry_limit||x.buy_b_max),atr=Number(x.atr_pct)/100;
    var stop=x.stop_est||fl(lim*0.97),tgt=x.ref_target||(atr>0?ce(lim*(1+atr)):null);
    return '<td><b>'+e(lim)+'</b></td><td class="down">'+e(stop)+'</td><td>'+(tgt!=null?e(tgt):'—')+'</td>';}
  function planNote(sim){return '<div class="rp-plan">'+(sim?'<b>模擬規則（只記帳，不下單）</b><br>':'')+'<b>入場時間</b>：08:30–09:00 '+(sim?'假設':'')+'用「進場價」掛限價買 1 張，09:00 開盤集合競價成交；開盤價高於進場價就不會成交，那檔今天就不做。'
    +'<br><b>出場</b>：盤中跌破開盤價 × 0.97 停損賣出；沒停損就在 13:25–13:30 收盤集合競價賣出（規則 R1 是收盤賣，沒有固定目標價）。'
    +'<br><b>參考目標</b>：進場價加一天的平均波動。要不要「漲到就賣」，看下方回測表的「到目標賣」是否比「收盤賣」好；兩者差不多時照規則收盤賣。</div>';}
  // 個股回測（2023-06 起，每天日線；扣元大 6 折手續費與當沖稅；集合競價成交）
  function pv(v){return v==null?'<span class="rp-na">—</span>':'<span class="'+(v>0?"up":v<0?"down":"")+'">'+(v>0?"+":"")+Number(v).toFixed(2)+'%</span>';}
  function btTable(items){
    var rows=items.filter(function(x){return x.bt;});if(!rows.length)return '';
    var h='<div class="rp-sub">個股回測<span class="rp-hint">'+e(rows[0].bt.from)+' 起，每筆 1 張，已扣元大手續費與當沖稅</span></div><div class="rp-scroll"><table class="rp-table rp-bt"><thead><tr><th>股票<br><small>B 版筆數</small></th><th>收盤賣<br><small>勝率·2025後</small></th><th>到目標賣<br><small>勝率</small></th><th>對照<br><small>天天買</small></th></tr></thead><tbody>';
    rows.forEach(function(x){var b=x.bt,bc=b.B_close||{},bt=b.B_target||{},ac=b.A_close||{};
      h+='<tr><td>'+e(x.code)+' <small class="rp-nm">'+e(x.name)+'</small><br><small class="rp-nm">'+e(bc.n)+' 筆</small> '+(b.pass?'<span class="rp-ok">通過</span>':'<span class="rp-warn">只模擬</span>')+'</td><td>'+pv(bc.avg)+'<br><small class="rp-nm">'+(bc.win!=null?bc.win+'%':'—')+' · '+(bc.oos!=null?(bc.oos>0?'+':'')+bc.oos.toFixed(2)+'%':'—')+'</small></td><td>'+pv(bt.avg)+'<br><small class="rp-nm">'+(bt.win!=null?bt.win+'%':'—')+'</small></td><td>'+pv(ac.avg)+'</td></tr>';});
    var tot=function(k){var n=0,s=0;rows.forEach(function(x){var v=x.bt[k]||{};if(v.n&&v.avg!=null){n+=v.n;s+=v.avg*v.n;}});return n?{n:n,avg:s/n}:null;};
    var c=tot("B_close"),t=tot("B_target"),c1=tot("B_close_t1");
    h+='</tbody></table></div><div class="rp-hint">5 檔合計 B 版 '+(c?c.n:0)+' 筆：收盤賣平均 '+pv(c&&c.avg)+'，到目標賣平均 '+pv(t&&t.avg)+'；若買賣各多付 1 檔，收盤賣變成 '+pv(c1&&c1.avg)+'。'
      +'「通過」＝B 版至少 20 筆、平均賺錢、2025 年後也賺錢；沒通過的只做模擬，不建議真錢。對照組是同一檔每天開盤都買，用來看「挑日子」有沒有用。'
      +'日線看不出盤中先碰到停損還是目標，同一天兩個都碰到時一律算停損（保守）。每檔筆數只有幾十筆，誤差很大，只能當參考。</div>';
    return h;}
  function picksTable(day){
    var p=day.picks,res={};(day.results||[]).forEach(function(r){res[r.code]=r;});
    if(!p||!p.items||!p.items.length)return "";
    var has=!!(day.results&&day.results.length);
    // 下個交易日的候選還沒有盤前報告：用目前的今日結論判斷
    var noDt=!has&&/不做/.test((day.pre&&day.pre.conclusion)||(!day.pre&&window.TODAY&&TODAY.conclusion)||"");
    var h='<div class="rp-sub">當沖 5 檔候選<span class="rp-hint">規則 '+e(p.version)+'，母體 '+e(p.universe_n)+' 檔，模擬追蹤</span></div>'+(noDt?'<div class="rp-caution"><b>目前結論「當沖不做」</b>：以下 5 檔只做模擬追蹤，不要真的掛單。</div>':'')+'<div class="rp-scroll">'+(has?'':planNote(noDt))+'<table class="rp-table"><thead><tr><th>股票</th><th>昨收</th>'+(has?'<th>開盤</th><th>收盤</th><th>A 版損益</th><th>B 版損益</th>':'<th>進場價<br><small>限價</small></th><th>停損<br><small>約</small></th><th>參考目標<br><small>見回測</small></th>')+'</tr></thead><tbody>';
    p.items.forEach(function(x){var r=res[x.code];
      h+='<tr><td><button class="td-link" data-rp-stock="'+e(x.code)+'">'+e(x.code)+'</button><br><small class="rp-nm">'+e(x.name)+(has?'<br>進場 '+e(x.entry_limit||x.buy_b_max):'')+'</small></td><td>'+e(x.close)+'</td>'
        +(has?(r?'<td>'+e(r.open)+'<br><small>'+pc(r.gap_pct)+'</small></td><td>'+e(r.close)+(r.stop_hit?'<br><span class="rp-warn">停損</span>':'')+(r.stale?'<br><small class="rp-na" title="當天候選誤用了前一天的收盤資料；B 版已改用真正的昨收重算">資料晚一天</small>':'')+'</td><td>'+(r.over_cap?'<span class="rp-na">超過上限沒買</span>':nt(r.a_net))+'</td><td>'+(r.b_taken?nt(r.b_net):'<span class="rp-na">沒買</span>')+'</td>':'<td colspan="4" class="rp-na">沒有成交資料</td>'):planCells(x))+'</tr>';
    });
    h+='</tbody></table></div>'+btTable(p.items)+'<div class="rp-hint">A 版：開盤買、收盤賣。B 版：開盤價不高於「買進上限」（＝進場價）才買。兩版都是每檔 1 張、跌破開盤價 3% 停損，損益已扣元大手續費與當沖稅。</div>';
    return h;
  }
  function dayHtml(d,open){
    var pre=d.pre,cl=d.close,h='<details class="rp-day"'+(open?" open":"")+'><summary><span class="rp-date">'+e(String(d.date||"").slice(5).replace("-","/"))+' '+wk(d.date)+'</span><span class="rp-tags">'+(pre?'<span class="rp-tag">盤前</span>':'')+(cl?'<span class="rp-tag done">收盤</span>':'')+(d.picks?'<span class="rp-tag pk">5 檔</span>':'')+'</span><span class="rp-one">'+e(pre&&pre.conclusion||(cl?"0050 收盤 "+(cl.close_chg_pct>0?"+":"")+cl.close_chg_pct+"%":""))+'</span></summary><div class="rp-body">';
    if(pre){
      h+='<div class="rp-sub">盤前報告<span class="rp-hint">'+e(hm(pre.at))+' 產生</span></div><div class="rp-concl">'+e(pre.conclusion||"")+'</div><div class="rp-kpis">'
        +'<div class="rp-kpi"><span>0050 開盤預估</span><b>'+(pre.gap&&pre.gap.ok?pc(pre.gap.pct):"—")+'</b></div>'
        +'<div class="rp-kpi"><span>大盤風險燈</span><b class="rp-light '+e(pre.risk&&pre.risk.color||"")+'">'+e(pre.risk&&pre.risk.label||"—")+'</b></div>'
        +'<div class="rp-kpi"><span>加權距 200 日線</span><b>'+pc(pre.risk&&pre.risk.dist_ma200_pct,1)+'</b></div></div>';
      if(pre.overnight&&pre.overnight.length)h+='<div class="td-chips">'+pre.overnight.map(function(x){return '<span class="td-chip">'+e(x.name)+' '+pc(x.chg_pct)+'</span>';}).join("")+'</div>';
    }
    h+=picksTable(d);
    if(cl){
      h+='<div class="rp-sub">收盤總結<span class="rp-hint">'+e(hm(cl.at))+' 產生</span></div><div class="rp-kpis"><div class="rp-kpi"><span>0050 實際開盤</span><b>'+pc(cl.gap_pct)+'</b></div><div class="rp-kpi"><span>0050 收盤</span><b>'+pc(cl.close_chg_pct)+'</b></div>'
        +(pre&&pre.gap&&pre.gap.ok&&cl.gap_pct!=null?'<div class="rp-kpi"><span>開盤方向</span><b>'+(sg(pre.gap.pct)===sg(cl.gap_pct)?"猜對":(sg(cl.gap_pct)===0?"持平":"猜錯"))+'</b></div>':'')+'</div>';
      if(cl.watchlist&&cl.watchlist.length)h+='<div class="td-chips">'+cl.watchlist.map(function(x){return '<span class="td-chip">'+e(x.code)+' '+pc(x.chg_pct)+'</span>';}).join("")+'</div>';
    }else if(pre){h+='<div class="rp-hint">收盤總結會在收盤後自動補上（排程可能延後幾小時）。</div>';}
    if(pre&&pre.news&&pre.news.length)h+='<details class="rp-news"><summary>盤前新聞標題（'+pre.news.length+'）</summary><ul>'+pre.news.map(function(t){return '<li>'+e(t)+'</li>';}).join("")+'</ul></details>';
    return h+'</div></details>';
  }
  function totalsHtml(){
    var t=data.picks_totals||{},a=t.a||{},b=t.b||{};
    if(!a.n)return '<div class="rp-hint">當沖 5 檔的模擬成績會從第一個交易日收盤後開始累積。</div>';
    function box(name,x){return '<div class="rp-kpi"><span>'+name+'（'+x.n+' 筆）</span><b>'+nt(x.net)+' 元</b><small>勝率 '+(x.win_rate_pct==null?"—":x.win_rate_pct+"%")+'，買賣各差 1 檔：'+nt(x.net_tick1)+' 元</small></div>';}
    return '<div class="rp-kpis">'+box("A 版累計",a)+box("B 版累計",b)+'</div>';
  }
  function render(){
    var box=$("rpBody");if(!box)return;
    if(!data){box.innerHTML='<div class="rp-na">報告還沒產生。</div>';return;}
    if(!full&&!data.err){box.innerHTML='<div class="rp-na">'+(fail?'報告載入失敗，請稍後重新整理。':'載入中…')+'</div>';return;}
    if(data.err){box.innerHTML='<div class="rp-na">報告載入失敗，請稍後重新整理。</div>';return;}
    var days=data.days||[],nx=nextDay();
    var h='<div class="rp-sub">當沖 5 檔模擬成績<span class="rp-hint">已對答案 '+(data.picks_days||0)+' 天</span></div>'+totalsHtml()+'<div class="rp-caution">'+e((data.picks_rule||{}).note||"")+'</div>';
    if(nx)h+='<div class="rp-sub">'+nxLabel(nx)+'的當沖 5 檔<span class="rp-hint">'+e(nx.date.slice(5).replace("-","/"))+' '+wk(nx.date)+'，根據 '+e(String(nx.picks.signal_date||"").slice(5).replace("-","/"))+' 收盤算出</span></div>'+picksTable(nx);
    h+='<div class="rp-sub">歷史報告<span class="rp-hint">交易日開盤前與收盤後自動存檔，保留最近 60 天</span></div>';
    h+=days.length?days.map(function(d,i){return dayHtml(d,i===0);}).join(""):'<div class="rp-empty">第一份報告會在下一個交易日開盤前自動出現，之後每天累積。</div>';
    box.innerHTML=h;bind(box);
  }
  function bind(root){root.querySelectorAll("[data-rp-stock]").forEach(function(b){b.addEventListener("click",function(){if(typeof showPage==="function"&&typeof loadStock==="function"){showPage("p-trade");loadStock(b.getAttribute("data-rp-stock"));}});});}
  // 收盤後就先算好的下一個交易日候選（還沒到那一天）
  function nxLabel(nx){return nx&&typeof twToday==="function"&&nx.date===twToday()?"今日":"下個交易日";}
  function nextDay(){var n=data&&data.next_picks;if(!n||!n.for_date||!n.items||!n.items.length)return null;
    var p={};Object.keys(n).forEach(function(k){if(k!=="for_date")p[k]=n[k];});return {date:n.for_date,picks:p};}
  function home(){
    var box=$("rpHome");if(!box)return;
    if(data&&data.err){box.innerHTML='<div class="rp-home-h"><b>每日報告</b></div><div class="rp-hint">報告載入失敗，請稍後重新整理。</div>';box.style.display="block";return;}
    var nx=nextDay();
    if(nx){dtCard(box);return;}  // 首頁只放精簡 5 檔（進場、停損）；完整計畫與回測表在「報告」
    var d=data&&(data.days||[])[0];
    if(!d){box.innerHTML='<div class="rp-home-h"><b>每日報告</b><button class="ghost sm" data-hq-go="p-reports">全部報告</button></div><div class="rp-hint">第一份報告會在下一個交易日開盤前自動出現。</div>';box.style.display="block";return;}
    var h='<div class="rp-home-h"><b>每日報告</b><span class="rp-hint">'+e(String(d.date||"").slice(5).replace("-","/"))+' '+wk(d.date)+(d.close?"，已收盤":"，盤前")+'</span><button class="ghost sm" data-hq-go="p-reports">全部報告</button></div>';
    if(d.close)h+='<div class="rp-concl">0050 開盤 '+pc(d.close.gap_pct)+'，收盤 '+pc(d.close.close_chg_pct)+'</div>';
    var why=d.pre&&d.pre.conclusion?'盤前結論：'+e(d.pre.conclusion):'';
    h+=picksTable(d)||'<div class="rp-hint">這天沒有當沖 5 檔候選。'+why+'</div>';
    box.innerHTML=h;box.style.display="block";bind(box);
  }
  // 今日快照（TODAY）比報告晚到時重畫一次，「當沖不做」提醒才不會漏掉
  window.REPORTS_REDRAW=function(){if(data){home();render();dtCard();}};
  // v15.6.1 ⚡ 當沖分頁頂端：每天固定 5 檔的精簡卡，完整計畫在「報告」
  function dtCard(target){
    var box=target||$("rpDt");if(!box)return;
    var nx=nextDay(),d=data&&!data.err&&(data.days||[])[0],src=nx||(d&&d.picks?{date:d.date,picks:d.picks,pre:d.pre,done:!!(d.results&&d.results.length)}:null);
    if(!src){box.style.display="none";return;}
    var concl=(src.pre&&src.pre.conclusion)||(window.TODAY&&TODAY.conclusion)||"";
    var sim=/不做/.test(concl)&&!src.done;
    var h='<div class="rp-home-h"><b>'+(nx?nxLabel(nx):"")+'當沖 5 檔</b><span class="rp-hint">'+e(String(src.date).slice(5).replace("-","/"))+' '+wk(src.date)+(src.done?"，已收盤":"")+'</span><button class="ghost sm" data-hq-go="p-reports">完整計畫</button></div>'
      +(sim?'<div class="rp-caution"><b>目前結論「當沖不做」</b>：只做模擬追蹤，不要真的掛單。</div>':'')
      +'<div class="dt5">'+src.picks.items.map(function(x){return '<button class="dt5-i" data-rp-stock="'+e(x.code)+'"><b>'+e(x.code)+'</b>'+e(x.name)+'<span>進場 '+e(x.entry_limit||x.buy_b_max)+'</span><span>停損約 '+e(x.stop_est||fl(Number(x.entry_limit||x.buy_b_max)*0.97))+'</span></button>';}).join("")+'</div>'
      +'<div class="rp-hint">'+(sim?'模擬規則：假設 08:30–09:00 用進場價掛限價買 1 張':'08:30–09:00 用進場價掛限價買 1 張')+'，開盤價高於進場價就不做；出場規則與回測見「完整計畫」。</div>';
    box.innerHTML=h;box.style.display="block";bind(box);
  }
  function get(name){return fetch("data/"+name+"?t="+Math.floor(Date.now()/60000),{cache:"no-store"}).then(function(r){if(!r.ok)throw new Error("HTTP "+r.status);return r.json();});}
  function load(){
    if(loading)return Promise.resolve();loading=true;var big=want;
    // 精簡檔不存在（舊部署）時 Hosting 會回首頁 HTML，r.json() 失敗就改讀完整檔
    var p=big?get("reports.json"):get("reports-home.json").then(function(d){if(!d||!Array.isArray(d.days))throw 0;return d;}).catch(function(){big=true;return get("reports.json");});
    return p.then(function(d){fail=false;if(big||!full){data=d;full=big;}var had=window.NEXT_PICKS;window.NEXT_PICKS=d&&d.next_picks||null;if(!had&&window.NEXT_PICKS&&typeof window.TODAY_RERENDER==="function")window.TODAY_RERENDER();}).catch(function(){fail=big;data=data||{days:[],err:1};}).then(function(){loading=false;home();render();dtCard();if(want&&!full&&!big)load();});
  }
  if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",load);else load();
  setInterval(function(){if(!document.hidden)load();},10*60*1000);
  return {open:function(){want=true;render();load();}};
})();
