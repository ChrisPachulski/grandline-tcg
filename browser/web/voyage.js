'use strict';
const voyage=(()=>{
  const key='grandline.voyage.v1';
  const read=()=>{if(harbor.profile)return harbor.voyage();return localRecords.read(key,{});};
  const classes=['Pirate','Supernova','Warlord','Emperor','Pirate King'];
  const tier=step=>step>=96?classes[4]:classes[Math.floor(step/24)]+' '+(4-Math.floor(step/6)%4);
  const rank=kind=>tier(read()[kind]||0);
  function record(match){
    const state=read(),mode=match.settings.mode||'friendly';
    state.receipts??={};
    const id=match.token;
    if(!state.receipts[id]){
      const result=match.view.result,won=result.winner===match.view.seat;
      const kind=['draft','pool'].includes(mode)?'draft':mode.endsWith('_ranked')?'deck':null;
      const before=state[kind]||0;
      const after=Math.min(96,before+(result.draw?0:won?1:before%6?-1:0));
      if(kind)state[kind]=after;
      const rival=match.players?.[2-match.view.seat];
      state.receipts[id]={mode,won,kind,after,before,you:match.view.you.leader.number,turn:match.view.turn,
        completed:Date.now(),draw:result.draw,opponent:rival?.name,face:rival?.face,conceded:result.reason==='concession'};
      if(match.earned===0)state.receipts[id].earned=0;
      if(match.takebacks)state.receipts[id].takebacks=match.takebacks;
      if(mode==='bot'&&match.settings.style)Object.assign(state.receipts[id],{style:match.settings.style,level:match.settings.level});
      try{localRecords.write(key,state);}catch{}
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
  const pad=n=>String(n).padStart(2,'0');
  const stamp=d=>[d.getFullYear(),pad(d.getMonth()+1),pad(d.getDate())].join('-');
  // Bounties count games this host or browser recorded; results brought in with a library stay in history only,
  // and so does a match the server said earned nothing.
  const played=()=>Object.values(read().receipts||{}).filter(r=>r.mode!=='guided'&&!r.brought&&r.earned!==0);
  const shown=()=>Object.values(read().receipts||{}).filter(r=>r.mode!=='guided');
  function goals(games,now=new Date()){
    const day=stamp(now),month=day.slice(0,7);
    const monday=new Date(now);
    monday.setDate(now.getDate()-(now.getDay()+6)%7);
    const week=stamp(monday);
    const recent=games.filter(r=>r.completed&&r.completed<=now.getTime()&&!r.conceded);
    const today=recent.filter(r=>stamp(new Date(r.completed))===day);
    const weekly=recent.filter(r=>r.won&&stamp(new Date(r.completed))>=week&&
      ['draft','pool','standard','extra','standard_ranked','extra_ranked'].includes(r.mode));
    const monthly=recent.filter(r=>stamp(new Date(r.completed)).startsWith(month));
    const tasks=[
      ['Finish two battles',today.length,2],
      ['Win a battle',today.filter(r=>r.won).length,1],
      ['Play two different Leaders',new Set(today.map(r=>r.you)).size,2]
    ];
    const swapped=read().swap===day;
    const idx=(Math.floor(Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())/86400000)+Number(swapped))%tasks.length;
    return [
      ['day-'+day,'Daily bounty',...tasks[idx],!swapped],
      ['week-'+week,'Weekly chest',trial.on()?'Win three: online, in Draft or Sealed, or against a rival with your own cards':'Win three Standard, Extra, Draft or Sealed games',trial.on()&&harbor.profile?harbor.profile.chest||0:weekly.length,3],
      ['month-'+month,now.toLocaleDateString(undefined,{month:'long'})+' voyage','Finish ten battles',monthly.length,10]
    ];
  }
  function badge(){
    const ready=goals(played()).filter(([id,,,n,max])=>n>=max&&!crew.claimed(id)).length;
    return ready?'<small class="duePack">'+ready+' ready</small>':'';
  }
  // A captain on the Mac is paid in Berries; a browser-only captain still gets a free pack.
  const prize=id=>{
    if(!harbor.profile)return '1 pack';
    const rules=catalogRules();
    const kind=id.split('-')[0];
    return (rules?rules.bounty[['day','week','month'].includes(kind)?kind:'once']:0).toLocaleString()+' Berries';
  };
  const catalogRules=()=>shop.rules();
  function claimedLabel(id,receipt){
    return receipt?.id===id?'<small role="status" class="rewardPaid">Claimed · +'+esc(receipt.reward)+'</small>':'<small>Claimed</small>';
  }
  function board(games,receipt){
    return '<section class="bountyBoard">'+goals(games).map(([id,title,text,n,max,swap])=>{
      const complete=n>=max, claimed=crew.claimed(id);
      const action=claimed?claimedLabel(id,receipt):complete?'<button class="gold" data-claim="'+id+'">Claim '+(harbor.profile?prize(id):'pack')+'</button>':
        swap?'<button data-swap-bounty="'+id+'">Swap</button>':'';
      return '<article class="'+(complete?'complete':'')+'"><div><small>'+title+'</small><b>'+Math.min(n,max)+' / '+max+'</b></div>'+
        '<strong>'+text+'</strong><progress value="'+Math.min(n,max)+'" max="'+max+'"></progress><div><span>'+icon(harbor.profile?'chest':'stack')+' '+prize(id)+'</span>'+action+'</div></article>';
    }).join('')+'</section>';
  }
  function rivals(games){
    const recent=games.filter(r=>r.opponent).reverse().slice(0,5);
    if(!recent.length)return '';
    return '<h2>Recent opponents</h2><div class="rivals">'+recent.map(r=>'<article>'+
      '<img src="/thumb/'+encodeURIComponent(r.face)+'" alt=""><div><strong>'+esc(r.opponent)+'</strong><small>'+
      esc(selection.modes[r.mode]?.[0]||'Friendly Battle')+' · '+(r.draw?'Draw':r.won?'Victory':'Defeat')+'</small></div></article>').join('')+'</div>';
  }
  function page(paid=null){
    const games=played();
    const achievements=/** @type {[string,string,number,number][]} */([['First voyage','Finish a match',games.length,1],['Helmsman','Win three duels',games.filter(r=>r.won).length,3],
      ['New waters','Play three formats',new Set(games.map(r=>r.mode)).size,3],
      ['Draft crew','Finish a Draft or Sealed match',games.filter(r=>r.kind==='draft').length,1],['Captain','Play five Leaders',new Set(games.map(r=>r.you)).size,5]]);
    $('#pageBody').innerHTML='<div class="pageTitle"><h1>Voyage</h1>'+crew.packLink()+'<a href="#play" class="setSail">Set sail</a></div>'+
      board(games,paid)+'<p class="subtle bountyNote">Local resets at midnight, Monday and the first of each month. Lessons, concessions and matches with a move taken back don’t count toward these rewards'+
        (shown().some(r=>r.brought&&!r.conceded&&!r.takebacks)?', nor games brought from another device':'')+'.</p>'+
      '<div class="rankPair">'+progress('deck')+progress('draft')+'</div>'+
      rivals(shown())+'<h2>Captain’s log</h2><p class="subtle">Complete each bounty to claim '+(harbor.profile?prize('once'):'a pack')+'.</p><div class="milestones">'+achievements.map(([title,desc,n,max])=>
        '<article>'+icon(n>=max?'check':'sail')+'<div><strong>'+title+'</strong><p>'+desc+'</p></div><b>'+Math.min(max,n)+' / '+max+'</b>'+(n>=max?(crew.claimed(title)?claimedLabel(title,paid):'<button class="gold" data-claim="'+title+'">Claim '+(harbor.profile?prize(title):'pack')+'</button>'):'')+'</article>').join('')+
      '</div><p class="subtle">Local ranks track ranked, Draft and Sealed games. Six wins advance a tier. A loss costs one step, down to your current tier’s floor.</p>';
  }
  document.addEventListener('click',async e=>{
    if(location.hash!=='#voyage')return;
    const swap=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-swap-bounty]'));
    if(swap){
      const [id,,,n,max,allowed]=goals(played())[0];
      if(id===swap.dataset.swapBounty&&allowed&&n<max&&await question('Swap today’s bounty? You can do this once per day.','Swap')){
        // The day can turn or another device can swap while the question is open.
        const [now,,,done,goal,still]=goals(played())[0];
        if(location.hash!=='#voyage')return;
        if(now!==id||!still||done>=goal){page();return;}
        if(harbor.profile){try{await harbor.change('swap',{});page();}catch{}return;}
        const state=read();state.swap=stamp(new Date());
        localRecords.write(key,state);
      }
      if(location.hash==='#voyage')page();
      return;
    }
    const claim=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-claim]'));
    if(!claim || location.hash!=='#voyage')return;
    if(/^(day|week|month)-/.test(claim.dataset.claim)&&!goals(played()).some(([id,,,n,max])=>id===claim.dataset.claim&&n>=max)){
      page();return;
    }
    const id=claim.dataset.claim;
    if(claim.hasAttribute('disabled')||crew.claimed(id))return;
    claim.setAttribute('disabled','');
    let reward='1 pack';
    if(harbor.profile){
      try{reward=(await harbor.change('claim',{claim:id})).paid.toLocaleString()+' Berries';}
      catch{claim.removeAttribute('disabled');return;}
    }else crew.claim(id);
    if(location.hash!=='#voyage')return;
    page({id,reward});
    audioDeck.cue('pack');
  });
  function receipt(){
    const r=match.receipt;
    if(!r)return '';
    const promoted=r.kind&&r.after>r.before&&tier(r.after)!==tier(r.before);
    const earned=promoted?'earned promotion':'earned';
    if(r.kind==='draft')return '<a class="'+earned+'" href="#'+(r.mode==='pool'?'pool':'events')+'">'+(promoted?'Rank up · ':'')+(r.mode==='pool'?'Return to Sealed →':'Return to draft →')+'</a>'+progress('draft');
    if(r.kind)return '<a class="'+earned+'" href="#voyage">'+(promoted?'Rank up · ':'')+tier(r.after)+' · '+(r.after===96?'Max rank':(r.after%6)+' / 6')+' →</a>';
    return r.mode==='guided'?'<a class="earned" href="#course">See the whole course →</a>':'<a class="earned" href="#voyage">View voyage →</a>';
  }
  return {rank,record,recent,page,receipt,badge};
})();
