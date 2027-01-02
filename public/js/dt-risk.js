  (function(){
    var DEF={cash:5000,credit:200000,maxN:50000,day:1000,total:10000};
    function ld(k,d){try{var v=JSON.parse(localStorage.getItem(k));return v==null?d:v;}catch(e){return d;}}
    function sv(k,v){try{localStorage.setItem(k,JSON.stringify(v));}catch(e){}}
    function cfg(){var c=ld("tw_dt_risk_cfg",{});if(Number(c.total)===2500){c.total=10000;sv("tw_dt_risk_cfg",c);}var o={};for(var k in DEF)o[k]=Number(c[k])>0?Number(c[k]):DEF[k];return o;}
    function log(){var l=ld("tw_dt_risk_log",[]);return Array.isArray(l)?l:[];}
    function twNow(){var d=new Date(Date.now()+8*3600e3);return {date:d.toISOString().slice(0,10),min:d.getUTCHours()*60+d.getUTCMinutes()};}
    function disc(){return window.feeDisc?feeDisc():0.6;}
    function fee(n){return Math.max(20,Math.floor(n*0.001425*disc()));}
    function nt(x){x=Math.round(x);return (x<0?"-":"")+"NT$"+Math.abs(x).toLocaleString();}
    function tick(p){return p<10?0.01:p<50?0.05:p<100?0.1:p<500?0.5:p<1000?1:5;}
    function totals(){var t=twNow().date,day=0,all=0;log().forEach(function(e){all+=e.p;if(e.d===t)day+=e.p;});return {day:day,all:all};}
    function fill(){var c=cfg();["cash","credit","maxN","day","total"].forEach(function(k){var i=$I("rk"+k.charAt(0).toUpperCase()+k.slice(1));if(i)i.value=c[k];});}
    function drawLog(){var c=cfg(),T=totals(),el=$I("rkLog");if(!el)return;
      var cls=function(x){return x>0?"up":x<0?"down":"flat";};
      el.innerHTML='今日損益 <b class="'+cls(T.day)+'">'+nt(T.day)+'</b>（每日停損 '+nt(-c.day)+'）　累計 <b class="'+cls(T.all)+'">'+nt(T.all)+'</b>（總停損 '+nt(-c.total)+'）'+
        (T.all<=-c.total?'<br><b class="dt-neg">⛔ 已到總停損：停止真錢當沖，回到模擬交易。</b>':T.day<=-c.day?'<br><b class="dt-neg">⛔ 今天已到每日停損：收工，明天再說。</b>':'');}
    var seq=0;
    // 三條「不要做」：昨收和均價由後端抓（或用手動填的），規則也在後端算（daytrade/precheck.py），前端只負責顯示。
    function dontRules(px,cb){
      var id=String($I("rkId").value||"").trim().toUpperCase(),pv=Number($I("rkPrev").value),vw=Number($I("rkVwap").value);
      if(!id&&!(pv>0)&&!(vw>0)){cb(null,"none");return;}
      if(id&&!/^\d{4,6}[A-Z]?$/.test(id)){cb(null,"err","代號格式不對");return;}
      var url=API+"/api/dt-precheck/"+(id||"0000")+"?price="+px+(pv>0?"&prev_close="+pv:"")+(vw>0?"&vwap="+vw:"");
      apiFetch(url,null,60000).then(function(r){if(!r.ok)throw new Error("主機回應 "+r.status);return r.json();})
        .then(function(d){cb(d,"ok");}).catch(function(e){cb(null,"err",(e&&e.message)||"連不上主機");});
    }
    function dontHtml(d,st,msg){
      if(st==="none")return '<br><span style="color:var(--muted)">沒填代號，三條「不要做」沒檢查（不追 +7%、不接跌停、不買高於均價 3%）。</span>';
      if(st==="err")return '<br><span class="dt-neg">⚠️ 三條「不要做」沒檢查到：'+esc(String(msg||"").replace(/。$/,""))+'。可以自己填昨收和今日均價（券商 App 的「均價」）再按一次。</span>';
      var ico={hit:"⛔",ok:"✅",unknown:"❓"},SRC={"TWSE MIS":"證交所即時","FinMind 即時":"即時成交","FinMind":"收盤資料","Yahoo":"Yahoo","Yahoo 5 分 K 估算":"Yahoo 估算，慢 15～20 分","手動":"你填的"},src=function(k){return SRC[k]||k||"";},h='<br><b>三條不要做</b>'+($I("rkId").value?'（'+esc(d.stock_id)+' '+esc(d.stock_name||"")+'）':'')+
        '　昨收 '+(d.prev_close!=null?esc(d.prev_close)+' 元（'+esc(src(d.source.prev_close))+'）':'沒有')+
        '　今日均價 '+(d.vwap!=null?esc(d.vwap)+' 元（'+esc(src(d.source.vwap))+'）':'沒有');
      d.rules.forEach(function(r){h+='<br>'+ico[r.status]+' '+(r.status==="hit"?'<b class="dt-neg">'+esc(r.title)+'</b>':esc(r.title))+'：'+esc(r.detail)+
        (r.status==="hit"?'<br><span style="color:var(--muted)">　'+esc(r.evidence)+'</span>':'');});
      if(d.range_warning)h+='<br><span class="dt-neg">⚠️ '+esc(d.range_warning)+'</span>';
      if(d.notes&&d.notes.length)h+='<br><span style="color:var(--muted)">'+d.notes.map(esc).join("　")+'</span>';
      return h+'<br><span style="color:var(--muted)">'+esc(d.disclaimer||"")+'</span>';
    }
    function check(){
      var c=cfg(),px=Number($I("rkPx").value),lots=Math.floor(Number($I("rkLots").value)||0),sp=Number($I("rkStop").value)||0,out=$I("rkOut");
      if(!(px>0)||lots<1){out.innerHTML='<span class="dt-neg">請輸入股價和張數</span>';return;}
      var n=px*1000*lots,cost=fee(n)*2+Math.floor(n*0.0015),be=cost/n*100,loss=n*sp/100+cost,T=totals(),now=twNow(),bad=[],warn=[];
      if(n>c.maxN)bad.push("金額 "+nt(n)+" 超過每筆上限 "+nt(c.maxN));
      if(n>c.credit)bad.push("超過當沖額度 "+nt(c.credit));
      if(px<20||px>100)bad.push("股價不在 20～100 元（太低跳動比例大；超過 100 元 1 跳變 0.5 元，來回成本約加倍）");
      if(T.all<=-c.total)bad.push("已到總停損，停止真錢當沖");
      else if(T.day<=-c.day)bad.push("今天已到每日停損");
      else if(T.day-loss< -c.day)bad.push("這筆若停損，今天會虧到 "+nt(T.day-loss)+"，超過每日停損");
      if(now.min>=13*60&&now.min<13*60+30)bad.push("13:00 後不再進場");
      if(n>c.cash)warn.push("賣不掉時 T+2 要付 "+nt(n)+"，你的交割金只有 "+nt(c.cash)+"，請確定 2 天內拿得出差額 "+nt(n-c.cash));
      if(sp>2)warn.push("停損 "+sp+"% 偏寬");
      var my=++seq;
      function render(d,st,msg){
        if(my!==seq)return;   // 使用者又按了一次，舊的結果丟掉
        var b=bad.slice(),unk=st!=="ok"||(d&&d.unknown>0);
        if(d)d.rules.forEach(function(r){if(r.status==="hit")b.push(r.title+"："+r.detail.replace(/。$/,""));});
        out.innerHTML=(b.length?'<b class="dt-neg">⛔ 不要下單</b>：'+b.map(esc).join("；"):st==="wait"?'<b>金額在上限內，正在檢查三條不要做…</b>':unk?'<b class="dt-neg">⚠️ 金額在上限內，但三條「不要做」沒檢查完</b>（看下面，補填昨收或今日均價再按一次）':'<b class="dt-pass">✅ 在上限內</b>（仍然只是風控，不代表會賺）')+
          '<br>買進金額 '+nt(n)+'　來回成本 '+nt(cost)+'（要漲 '+be.toFixed(2)+'% ＋ 滑價才打平；1 跳 = '+(tick(px)/px*100).toFixed(2)+'%）'+
          '<br>停損 '+sp+'% 的虧損約 '+nt(loss)+'　停損價 ≈ '+(px*(1-sp/100)).toFixed(2)+
          (warn.length?'<br><span class="dt-neg">⚠️ '+warn.map(esc).join("<br>⚠️ ")+'</span>':'')+
          (st==="wait"?'<br><span style="color:var(--muted)">正在檢查三條「不要做」…（主機剛醒時約 1 分鐘）</span>':dontHtml(d,st,msg));
      }
      render(null,"wait");
      dontRules(px,render);
    }
    function init(){
      if(!$I("rkCheck")||$I("rkCheck").dataset.on)return; $I("rkCheck").dataset.on="1"; fill(); drawLog();
      $I("rkCheck").onclick=check;
      $I("rkSave").onclick=function(){var o={};["cash","credit","maxN","day","total"].forEach(function(k){o[k]=Number($I("rk"+k.charAt(0).toUpperCase()+k.slice(1)).value);});sv("tw_dt_risk_cfg",o);fill();drawLog();};
      $I("rkAdd").onclick=function(){var p=Number($I("rkPnl").value);if(!isFinite(p)||$I("rkPnl").value==="")return;var l=log();l.push({d:twNow().date,p:Math.round(p)});sv("tw_dt_risk_log",l.slice(-500));$I("rkPnl").value="";drawLog();};
      $I("rkReset").onclick=function(){if(confirm("清除所有損益紀錄？"))sv("tw_dt_risk_log",[]);drawLog();};
    }
    if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",init);else init();
  })();
