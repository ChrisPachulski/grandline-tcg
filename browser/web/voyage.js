'use strict';
const voyage=(()=>{
  const key='grandline.voyage.v1';
  const read=()=>{try{return JSON.parse(localStorage.getItem(key))||{}}catch{return {}}};
  const classes=['Pirate','Supernova','Warlord','Emperor','Pirate King'];
  const tier=step=>step>=96?classes[4]:classes[Math.floor(step/24)]+' '+(4-Math.floor(step/6)%4);
  const rank=kind=>tier(read()[kind]||0);
  function record(match){
    const state=read(),mode=match.settings.mode||'friendly';
    state.receipts??={};
    const id=match.token;
    if(!state.receipts[id]){
      const result=match.view.result,won=result.winner===match.view.seat;
      const kind=mode==='draft'?'draft':mode.endsWith('_ranked')?'deck':null;
      const before=state[kind]||0;
      const after=Math.min(96,before+(result.draw?0:won?1:before%6?-1:0));
      if(kind)state[kind]=after;
      state.receipts[id]={mode,won,kind,after,before,you:match.view.you.leader.number,turn:match.view.turn};
      try{localStorage.setItem(key,JSON.stringify(state));}catch{}
    }
    match.receipt=state.receipts[id];
  }
  function recent(){
    const list=Object.values(read().receipts||{}).reverse(), seen=new Set();
    return list.filter(r=>!seen.has(r.mode)&&seen.add(r.mode)&&selection.modes[r.mode])
      .map(r=>({...r,title:selection.modes[r.mode][0]}));
  }
  function progress(kind){
    const score=read()[kind]||0;
    return '<div class="ladder"><small>'+kind+' rank</small><h3>'+tier(score)+'</h3><div>'+
      Array.from({length:6},(_,i)=>'<i class="'+(i<score%6||score===96?'ink':'')+'"></i>').join('')+'</div></div>';
  }
  function page(){
    const all=Object.values(read().receipts||{}), games=all.filter(r=>r.mode!=='guided');
    const achievements=[['First voyage','Finish a match',games.length,1],['Helmsman','Win three duels',games.filter(r=>r.won).length,3],
      ['New waters','Play three formats',new Set(games.map(r=>r.mode)).size,3],
      ['Draft crew','Finish a draft match',games.filter(r=>r.kind==='draft').length,1],['Captain','Play five Leaders',new Set(games.map(r=>r.you)).size,5]];
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Voyage</h1><a href="#play" class="setSail">Set sail</a></div>'+
      '<div class="rankPair">'+progress('deck')+progress('draft')+'</div>'+
      '<h2>Captain’s log</h2><p class="subtle">Complete each bounty to claim a pack.</p><div class="milestones">'+achievements.map(([title,desc,n,max])=>
        '<article>'+icon(n>=max?'check':'sail')+'<div><strong>'+title+'</strong><p>'+desc+'</p></div><b>'+Math.min(max,n)+' / '+max+'</b>'+(n>=max?(crew.claimed(title)?'<small>Claimed</small>':'<button class="gold" data-claim="'+title+'">Claim pack</button>'):'')+'</article>').join('')+
      '</div><p class="subtle">Local ranks track ranked and draft games. Six wins advance a tier. A loss costs one step, down to your current tier’s floor.</p>';
  }
  document.addEventListener('click',e=>{
    const claim=e.target.closest('[data-claim]');
    if(!claim || location.hash!=='#voyage')return;
    crew.claim(claim.dataset.claim);
    page();
    audioDeck.cue('pack');
  });
  function receipt(){
    const r=match.receipt;
    if(!r)return '';
    if(r.mode==='draft')return '<a class="earned" href="#events">Return to draft →</a>'+progress('draft');
    if(r.kind)return '<a class="earned" href="#voyage">'+tier(r.after)+' · '+(r.after%6)+' / 6 →</a>';
    return r.mode==='guided'?'<a class="earned" href="#play">Choose your next match →</a>':'<a class="earned" href="#voyage">View voyage →</a>';
  }
  return {rank,record,recent,page,receipt};
})();
