/* 研究室：1 分 K 當沖規則成績單（v16）。讀 data/dt1m.json，由 research/dt1m 的回測產生。 */
var D1M=(function(){
  var data=null,loading=false,failed=false;
  function $(id){return document.getElementById(id);}
  function e(s){return String(s==null?"":s).replace(/[&<>'"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;","'":"&#39;",'"':"&quot;"}[c];});}
  function pc(v){if(v==null||isNaN(v))return "—";return '<span class="'+(v>0?"up":v<0?"down":"")+'">'+(v>0?"+":"")+Number(v).toFixed(2)+'%</span>';}
  function row(r){
    return '<tr><td>'+(r.pass?'<span class="lb-tag ok">通過</span> ':'')+e(r.name)+'</td><td>'+r.is.n+'</td><td>'+pc(r.is.avg)+'</td><td>'+r.is.win+'%</td><td>'+r.is.t.toFixed(1)+'</td>'
      +'<td>'+r.oos.n+'</td><td>'+pc(r.oos.avg)+'</td><td>'+r.oos.win+'%</td><td>'+r.oos.t.toFixed(1)+'</td><td>'+pc(r.ex10)+'</td></tr>';
  }
  function table(rows){
    return '<div class="d1-wrap"><table class="d1-tb"><thead><tr><th>規則</th><th>樣本內筆數</th><th>每筆平均</th><th>勝率</th><th>t 值</th><th>樣本外筆數</th><th>每筆平均</th><th>勝率</th><th>t 值</th><th>去掉最賺 10 天</th></tr></thead><tbody>'+rows.map(row).join("")+'</tbody></table></div>';
  }
  function render(){
    var box=$("d1Body");if(!box)return;
    if(!data){box.innerHTML='<div class="lb-na">'+(failed?"成績單載入失敗，請稍後重新整理。":"回測還在跑，結果出來後會出現在這裡。")+'</div>';return;}
    var rs=(data.rules||[]).slice().sort(function(a,b){return (b.pass-a.pass)||(b.oos.avg-a.oos.avg);});
    var h='<div class="lb-verdict">'+e(data.verdict)+'</div>';
    h+='<div class="lb-counts"><span class="lb-tag ok">通過 '+data.n_pass+'</span><span class="lb-tag bad">未通過 '+(data.n_rules-data.n_pass)+'</span><span class="lb-age">'+e(data.generated)+' 產生　'+e(data.universe_text)+'</span></div>';
    h+='<div class="lb-desc">'+e(data.summary)+'</div>';
    h+=table(rs.slice(0,12));
    h+='<details class="lb-old"><summary>看全部 '+rs.length+' 組</summary>'+table(rs)+'</details>';
    h+='<div class="lb-note">'+(data.notes||[]).map(e).join(" ")+' 名詞：「停利 1R」＝停利距離等於停損距離的 1 倍；t 值越大越不像運氣，2 以上才算數；樣本內＝拿來定規則的期間，樣本外＝規則定好後才發生的期間。</div>';
    box.innerHTML=h;
  }
  async function open(){
    if(data||loading){render();return;}
    loading=true;failed=false;
    try{var r=await fetch("data/dt1m.json?v="+(window.FRONTEND_VERSION||""));if(r.ok)data=await r.json();else failed=r.status!==404;}catch(x){failed=true;}
    loading=false;render();
  }
  return {open:open};
})();
