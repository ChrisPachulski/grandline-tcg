'use strict';
// A question about the list in the editor. No live state, random deals, changes of list or host requests.
const drawOdds=(()=>{
 function ways(n,k){
  if(k<0||k>n)return 0;
  let total=1;
  for(let i=1;i<=Math.min(k,n-k);i++)total=total*(n-i+1)/i;
  return Math.round(total);
 }
 function chance(total,counts,draw,goal){
  if(!counts.length||!draw||draw>total)return 0;
  const hits=counts.reduce((sum,n)=>sum+n,0),others=total-hits;
  const whole=ways(total,draw);
  if(goal!=='each'){
   const misses=ways(others,draw)+(goal==='two'?hits*ways(others,draw-1):0);
   return (whole-misses)/whole;
  }
  // At least one copy of every selected number. Count hands by the running number of cards taken.
  if(counts.length>draw)return 0;
  let table=[1,...Array(draw).fill(0)];
  for(const count of counts){
   const next=Array(draw+1).fill(0);
   for(let i=0;i<draw;i++)for(let n=1;n<=Math.min(count,draw-i);n++)next[i+n]+=table[i]*ways(count,n);
   table=next;
  }
  return table.reduce((sum,w,k)=>sum+w*ways(others,draw-k),0)/whole;
 }
 const percent=x=>x>0&&x<.0005?'<0.1%':x<1&&x>.9995?'>99.9%':(x*100).toFixed(1)+'%';
 const link=()=>'<button type="button" data-odds>'+icon('rose')+' Draw odds '+icon('forward')+'</button>';
 function open(rows,card,sheet){
  const copies=new Map();
  for(const [number,n] of rows)if(n>0&&card(number))copies.set(number,(copies.get(number)||0)+n);
  const list=[...copies.keys()],total=[...copies.values()].reduce((a,b)=>a+b,0);
  if(!list.length)return;
  const hand=Math.min(total,5);
  const chosen=new Set([list[0]]);
  sheet('<div id="drawOdds"><div class="oddsHead"><div><small>'+total+' cards · Before the shuffle</small><h2>Draw odds</h2></div>'+
   '<div class="oddsFields"><label>Look for<select id="drawGroup"><option value="own">Selected cards</option>'+
   '<option value="early">Characters costing 2 or less</option><option value="counter">+2,000 Counter or more</option>'+
   '<option value="events">Events</option></select></label>'+
   '<label>Goal<select id="drawGoal"><option value="any">At least one</option><option value="two">At least two copies total</option>'+
   '<option value="each">One of each number</option></select></label></div></div>'+
   '<div class="oddsColumns"><div class="oddsResults" aria-live="polite" id="oddsResults"></div>'+
   '<div class="oddsLibrary"><div><strong>Select cards</strong><button type="button" id="oddsClear">Clear</button></div>'+
   '<div id="oddsList">'+list.map(n=>'<button type="button" data-odds-card="'+esc(n)+'" data-copies="'+copies.get(n)+'" aria-pressed="false">'+
    '<img loading="lazy" src="/thumb/'+esc(n)+'" alt=""><span>'+esc(card(n).name)+'<small>'+esc(n)+'</small></span>'+
    '<b>×'+copies.get(n)+'</b>'+icon('check')+'</button>').join('')+'</div></div></div></div>','#drawGroup');
  $('#print').classList.add('oddsSheet');
  const group=$('#drawGroup'),mode=$('#drawGoal'),output=$('#oddsResults');
  const offers=/** @type {NodeListOf<HTMLButtonElement>} */(document.querySelectorAll('[data-odds-card]'));
  function render(){
   const targets=list.filter(n=>chosen.has(n)),counts=targets.map(n=>copies.get(n));
   const count=counts.reduce((a,b)=>a+b,0),goal=mode.value;
   for(const button of offers)button.setAttribute('aria-pressed',String(chosen.has(button.dataset.oddsCard)));
   if(!count){
    output.innerHTML='<h3>'+(group.value==='own'?'Select at least one card':'No matches in this list')+'</h3><p>Choose a printing or group to see the odds.</p>';
    return;
   }
   const main=chance(total,counts,hand,goal);
   const redraw=main+(1-main)*main;
   const row=(label,p,current=false)=>'<li'+(current?' class="current"':'')+'><span>'+esc(label)+'</span><i><i style="width:'+
    (100*p)+'%"></i></i><b>'+esc(percent(p))+'</b></li>';
   const extra=Array.from({length:Math.min(6,total-hand+1)},(_,i)=>row((hand+i)+' cards',chance(total,counts,hand+i,goal)));
   const single=targets.length===1&&goal!=='two';
   const estimates=single?Array.from({length:Math.min(total,4)},(_,i)=>row((i+1)+(i?' copies':' copy'),chance(total,[i+1],hand,goal),i+1===count)):[];
   const wording=goal==='each'?'At least one of every chosen number':goal==='two'?'At least two cards from your selection':'At least one card from your selection';
   output.innerHTML='<small>'+count+' of '+total+' cards selected</small><h3>'+esc(single?card(targets[0]).name+' · '+targets[0]:wording)+'</h3>'+
    '<dl><div><dt>First '+hand+' cards</dt><dd id="openingChance">'+esc(percent(main))+'</dd></div>'+
    '<div><dt>With one redraw</dt><dd id="redrawChance">'+esc(percent(redraw))+'</dd></div></dl>'+
    '<p>'+(goal==='each'&&targets.length>hand?'More card numbers than opening slots. ':'')+
    'Keep a hit. On a miss, shuffle all '+hand+' cards back and draw once more.</p>'+
    '<h4>Cards seen without a redraw</h4><ol>'+extra.join('')+'</ol>'+
    (single?'<h4>Opening hand by copy count</h4><ol id="copyExample">'+estimates.join('')+'</ol>'+
     '<p>Same list size, varying this printing only. Your deck stays unchanged.</p>':'')+
    '<p>Exact random draw, rounded for display. No searches or effects.'+(total<5?' This list has fewer than five cards.':'')+'</p>';
  }
  group.onchange=()=>{
   if(group.value==='own')return;
   chosen.clear();
   for(const n of list){
    const c=card(n);
    if(group.value==='early'&&c.category==='character'&&c.cost!=null&&Number(c.cost)<=2||
      group.value==='counter'&&Number(c.counter)>=2000||group.value==='events'&&c.category==='event')chosen.add(n);
   }
   mode.value='any';render();
  };
  mode.onchange=render;
  $('#oddsClear').onclick=()=>{chosen.clear();group.value='own';render();};
  for(const button of offers)button.onclick=()=>{
   const n=button.dataset.oddsCard;
   if(chosen.has(n))chosen.delete(n);else chosen.add(n);
   group.value='own';render();
  };
  render();
 }
 return {open,link,chance};
})();
