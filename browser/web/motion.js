'use strict';

// Only legal choices ever become drop targets. The engine rechecks the
// decision number and applies the move before any board state is replaced.
const motion = (() => {
  const reduced=matchMedia('(prefers-reduced-motion: reduce)');
  // A repeated gift of DON!! plays at Quick speed whatever the setting.
  let hurry=false;
  const speed=()=>reduced.matches || document.body.dataset.motion==='off' ? 0 :
    (hurry || document.body.dataset.motion==='quick' ? .5 : 1)*(window.watcher?.rate()??1);
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms*speed()));
  const rect=node=>node?.getBoundingClientRect();
  const element=id=>$('.mat [data-card="'+id+'"]');
  const center=r=>[r.x+r.width/2,r.y+r.height/2];
  const distance=(from,to)=>center(from).map((v,i)=>v-center(to)[i]);
  const translate=(x,y)=>'translate3d('+x+'px,'+y+'px,0)';
  const ease='cubic-bezier(.22,.72,.24,1)';
  function animate(node, frames, ms, wait=0, easing=ease) {
    if (!node || !speed()) return Promise.resolve();
    return node.animate(frames,{duration:ms*speed(),delay:wait*speed(),fill:'backwards',easing})
      .finished.catch(()=>{ /* resizing or another render can cancel a flight */ });
  }
  function floating(node,r) {
    const copy=node.cloneNode(true);
    copy.removeAttribute('id');
    copy.removeAttribute('data-card');
    copy.className='floating';
    copy.inert=true;
    Object.assign(copy.style,{left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px'});
    document.body.append(copy);
    return copy;
  }
  // Cards that sat in the hand at the last snapshot: one that lands on the board was played.
  let inHand=new Set();
  function snapshot() {
    const positions=new Map();
    for(const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.mat [data-card],.fan [data-card]'))){
      // A card leaves from the tray only if it was nowhere on the table.
      if(!node.closest('.tray') || !positions.has(+node.dataset.card)) positions.set(+node.dataset.card,rect(node));
    }
    inHand=new Set([...document.querySelectorAll('.hand [data-card]')].map(n=>+(/** @type {HTMLElement} */(n)).dataset.card));
    return positions;
  }
  // Sound follows the motion it belongs to; with motion off, audioDeck.events cues once per reply instead.
  const cue=kind=>{if(speed()) window.audioDeck?.cue(kind);};
  function shake(node,s=7) {
    return animate(node,[{transform:'none'},{transform:translate(-s,2)},{transform:translate(s*.8,-2)},
      {transform:translate(-s*.45,1)},{transform:translate(s*.2,0)},{transform:'none'}],270);
  }
  function flash(node) {
    if(!node || !speed()) return;
    const r=rect(node), veil=document.createElement('i');
    veil.className='veil';
    Object.assign(veil.style,{left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px'});
    document.body.append(veil);
    animate(veil,[{opacity:0},{opacity:1,offset:.18},{opacity:0}],520).then(()=>veil.remove());
  }
  function banner(text,ms=1100,style='') {
    const divider=$('.divide');
    if(!speed() || !divider) return;
    $('.turnBanner')?.remove();
    const label=document.createElement('strong'), r=rect(divider);
    label.className='turnBanner '+style;
    label.textContent=text;
    const [x,y]=center(r), width=Math.min(r.width,innerWidth), night=document.body.dataset.view==='night';
    // Size against the actual play area. The action panel can take half a phone's width.
    Object.assign(label.style,{left:x+'px',top:y+'px',width:width+'px',textAlign:'center',
      fontSize:Math.min(width*.072,innerHeight*.057,48)+'px',lineHeight:night?'1.1':'1.32',letterSpacing:'.04em',
      // On the night sea the rows stand close to the centre line: only a soft shade behind the words, so no card or number is covered.
      background:night?'radial-gradient(ellipse 34% 50% at center,#04121ed9 30%,#04121e00)':'linear-gradient(90deg,transparent,var(--ink) 10% 90%,transparent)',
      borderBlock:night?'0':'1px solid var(--line)'});
    animate(divider,[{opacity:0},{opacity:0,offset:.84},{opacity:1}],ms,0,'linear');
    // Keep the backdrop full width even during the entrance.
    document.body.append(label);
    // A long captain name takes smaller letters.
    if(label.scrollWidth>label.clientWidth)label.style.fontSize=parseFloat(label.style.fontSize)*label.clientWidth/label.scrollWidth+'px';
    animate(label,[{opacity:0,transform:'translate(-50%,-50%) scaleY(.35)'},
      {opacity:1,transform:'translate(-50%,-50%)',offset:.19},
      {opacity:1,transform:'translate(-50%,-50%)',offset:.72},
      {opacity:0,transform:'translate(-50%,-50%) scaleY(.7)'}],ms,0,'linear').then(()=>label.remove());
  }
  // The banner hangs on the page, so it has to go when the table does.
  function clear(){$('.turnBanner')?.remove();window.effects?.clear();}
  function burst(r, color) {
    if(!speed()) return;
    const [x,y]=center(r);
    document.dispatchEvent(new CustomEvent('ripple',{detail:{x,y:r.y+r.height,strength:1.6}}));
    for(let i=0;i<14;i++){
      const spark=document.createElement('i');
      spark.className='spark';
      Object.assign(spark.style,{left:x+'px',top:y+'px',color});
      document.body.append(spark);
      const angle='rotate('+(i*137)+'deg) ';
      animate(spark,[{transform:angle+'translateX(6px)',opacity:1},
        {transform:angle+'translateX('+r.width*(.45+(i%4)*.2)+'px) scaleX(.15)',opacity:0}],360+i*7)
        .then(()=>spark.remove());
    }
  }
  function callout(text,r){
    const label=document.createElement('strong');
    label.className='impact';
    label.textContent=text;
    const [x,y]=center(r);
    label.style.left=Math.max(87,Math.min(innerWidth-87,x))+'px';
    label.style.top=Math.max(64,y)+'px';
    document.body.append(label);
    animate(label,[{opacity:0,transform:'translate(-50%,0) scale(.75)'},
      {opacity:1,transform:'translate(-50%,-105%) scale(1.12)',offset:.36},
      {opacity:1,transform:'translate(-50%,-125%)',offset:.75},
      {opacity:0,transform:'translate(-50%,-170%)'}],710).then(()=>label.remove());
  }
  // Trace only the public board. The same reply can include a play, attack and KO of a
  // card that has no visible source in the old frame; never fly a card out of a hidden zone.
  const fighter=id=>$('.mat .board [data-card="'+id+'"]');
  // An arrow over the mat, in the mat's own coordinates. Offsets ignore transforms, so cards in flight don't bend it.
  function place(node){
    let x=0,y=0;
    for(let n=node;n && !n.matches('.mat');n=/** @type {HTMLElement|null} */(n.offsetParent)){x+=n.offsetLeft;y+=n.offsetTop;}
    return {x,y,width:node.offsetWidth,height:node.offsetHeight};
  }
  // Small cards get a small arrow, and so do the close rows of a landscape phone with the move list tucked away.
  const slight=node=>node.offsetHeight<100 || !!node.closest('.tucked') && matchMedia('(orientation:landscape) and (max-height:620px)').matches;
  // The middle of the edge that faces up or down the mat, clear of the power and DON!! tags hanging over it.
  function edge(node,up){
    const r=place(node), gap=slight(node)?8:14;
    // Upright phones put the seat's name between the Leaders: pass beside it.
    const across=matchMedia('(orientation:portrait) and (max-width:800px)').matches?.86:.5;
    // Given DON!! stands on the top edge, higher beside a cost tag: stay clear of it, the corners of the arrow's head too.
    const given=up&&/** @type {HTMLElement|null} */(node.querySelector('.given'));
    return [r.x+r.width*across,up?r.y-Math.max(gap,given?8-given.offsetTop:0):r.y+r.height+gap];
  }
  function arrow(style,from,to,size){
    const mat=$('.mat');
    let svg=mat.querySelector('.battleArrow'+(style.includes('live')?'.live':':not(.live)'));
    if(!svg){
      mat.insertAdjacentHTML('beforeend','<svg aria-hidden="true"><path class="halo" pathLength="1"/><path class="shaft" pathLength="1"/><path class="head"/></svg>');
      svg=mat.lastElementChild;
    }
    svg.setAttribute('class','battleArrow '+style);
    const [x,y]=from, dx=to[0]-x, dy=to[1]-y;
    // Leave and arrive steeply, so a long attack crosses the centre line instead of running along the cards.
    const bend=[to[0]-dx*.18,to[1]-dy*.5];
    const turn=Math.atan2(to[1]-bend[1],to[0]-bend[0]), cos=Math.cos(turn), sin=Math.sin(turn);
    const base=[to[0]-cos*size,to[1]-sin*size];
    const line='M'+x+' '+y+'C'+(x+dx*.18)+' '+(y+dy*.5)+' '+(bend[0]-cos*size*.5)+' '+(bend[1]-sin*size*.5)+' '+base[0]+' '+base[1];
    for(const path of svg.querySelectorAll('.halo,.shaft'))path.setAttribute('d',line);
    svg.querySelector('.head').setAttribute('d','M'+to[0]+' '+to[1]+'L'+(base[0]-sin*size*.62)+' '+(base[1]+cos*size*.62)+
      'L'+(base[0]+sin*size*.62)+' '+(base[1]-cos*size*.62)+'Z');
    svg.style.setProperty('--thick',size*.3+'px');
  }
  // The attack under decision, from the state alone: it shows with motion off too, and render() clears it with the mat.
  let drawn='';
  function battle(resizing=false){
    const {battle:now,result}=match.view, mat=$('.mat');
    // A resize moves the same fighters. Update the existing arrow without registering either fighter
    // or its parent for another notification inside the current ResizeObserver delivery.
    if(!resizing){
      mat?.querySelector('.battleArrow:not(.live)')?.remove();
      moved.disconnect();
    }
    const a=now && fighter(now.attacker), b=now && fighter(now.target);
    if(result || !a || !b || !['attack','block','counter'].includes(now.step)){drawn='';return;}
    const incoming=!!a.closest('.opponent'), pair=now.attacker+'>'+now.target;
    const [from,to]=ends(a,b);
    arrow((incoming?'incoming':'outgoing')+(pair===drawn?'':' fresh'),from,to,slight(a)?11:18);
    drawn=pair;
    shape=String([from,to]);
    if(!resizing)for(const node of [mat,a,b])moved.observe(node);
  }
  // A new window size reaches the cards over the next frames, so the cards themselves are watched.
  let shape='';
  const ends=(a,b)=>{const incoming=!!a.closest('.opponent');return [edge(a,!incoming),edge(b,incoming)];};
  const moved=new ResizeObserver(()=>{
    const {battle:now}=match?.view||{}, a=now && fighter(now.attacker), b=now && fighter(now.target);
    if(a && b && $('.battleArrow:not(.live)') && String(ends(a,b))!==shape)battle(true);
  });
  async function strike(a,b,result) {
    if(!a || !b || !speed()) return;
    const start=rect(a), end=rect(b), [x,y]=distance(end,start);
    const span=Math.hypot(x,y);
    if(!span) return;
    const win=result?.attacker_won;
    const tilt=x>0?8:-8, pull=Math.min(.12,start.width*.35/span);
    const contact=1-Math.min(.45,start.width*.75/span);
    const id=+a.dataset.card, target=+b.dataset.card;
    const actor=floating(a,start);
    a.classList.add('lifted');
    const hit=translate(x*contact,y*contact)+' rotate('+(-tilt)+'deg) scale(1.08)';
    try{
      // A drawn-back card accelerates towards the near edge of its target. Split the
      // flight at contact so the sound and recoil stay aligned even on a slow display.
      if(result) window.effects?.wake(id,start,end,88,112);
      const word=!result||win?window.effects?.name(id,start,result?'land':'block',target):null;
      // The word rides with its card: out, contact and back.
      const at=k=>({translate:x*k+'px '+y*k+'px'});
      animate(word,[{...at(0),easing:ease},{...at(-pull),offset:.44,easing:'ease-in'},at(contact)],200,0,'linear');
      await animate(actor,[
        {transform:'none',easing:ease},
        {transform:translate(-x*pull,-y*pull)+' rotate('+tilt+'deg) scale(1.16)',offset:.44,easing:'ease-in'},
        {transform:hit}],200,0,'linear');
      if(!a.isConnected || !b.isConnected || !speed()) return;
      const recoil=Math.min(.11,end.width*(win ? .25 : .055)/span);
      if(result) window.effects?.land(id,target,start,end,win);
      else window.effects?.wall(id,start,end);
      cue(result?'strike':'block');
      if(result || !word) callout(result?result.attacker_power+' vs '+result.target_power:'Block',end);
      const bounce=win ? .14 : .32;
      animate(word,[at(contact),{...at(contact),offset:.12},{...at(contact-bounce),offset:.4,easing:ease},at(0)],255,0,'linear');
      await Promise.all([
        animate(actor,[{transform:hit},{transform:hit,offset:.12},
          {transform:translate(x*(contact-bounce),y*(contact-bounce))+' rotate('+tilt+'deg)',offset:.4,easing:ease},
          {transform:'none'}],255,0,'linear'),
        animate(b,[{filter:'brightness(1.8)',transform:'none'},
          {transform:translate(x*recoil,y*recoil)+' rotate('+(win?tilt:-tilt/2)+'deg)',offset:.2},
          {transform:translate(-x*recoil*.22,-y*recoil*.22),offset:.63},
          {transform:'none',filter:'none'}],255,0,'ease-out')
      ]);
    }finally{
      a.classList.remove('lifted');
      actor.remove();
    }
  }
  async function knockOut(card){
    if(!card || !speed()) return;
    const trash=card.closest('.side')?.querySelector('[data-trash]');
    if(!trash) return;
    const start=rect(card), [x,y]=distance(rect(trash),start);
    const actor=floating(card,start);
    card.classList.add('lifted');
    try{
      callout('K.O.',start);
      window.effects?.sink(+card.dataset.card,start);
      cue('ko');
      const lift=Math.min(start.height*.58,Math.max(0,start.top-12));
      const turn=x>0?1:-1;
      await animate(actor,[{transform:'none',easing:ease},
        {transform:translate(0,-lift*.36)+' rotate('+(-15*turn)+'deg) scale(1.1)',offset:.25,easing:'ease-in'},
        {transform:translate(x*.43,y*.43-lift)+' rotate('+(32*turn)+'deg) scale(.76)',offset:.63},
        {transform:translate(x,y)+' rotate('+(100*turn)+'deg) scale(.16)',opacity:0}],330,0,'linear');
      card.style.visibility='hidden';
      // The new count is rendered from the reply. Its acknowledgement needn't hold the next input.
      animate(trash,[{color:'var(--gold)',transform:'scale(1.16)'},{transform:'none'}],190);
    }finally{
      card.classList.remove('lifted');
      actor.remove();
    }
  }
  async function combat(events,cards) {
    if(!speed()) return;
    window.effects?.begin(cards);
    // The cards act the attack out now; the next render draws the arrow for whatever is still pending.
    if(events.some(e=>['attack_declared','block_declared','battle_result'].includes(e.kind))) $('.battleArrow')?.remove();
    // A declaration and its result can arrive together, or on separate
    // decisions with a block and counters in between.
    let declared;
    for(const e of events){
      window.effects?.act(e);
      if(e.kind==='attack_declared') declared=e;
      if(e.kind==='block_declared'){
        declared=null;
        await strike(fighter(e.blocker),fighter(e.attacker));
      }
      if(e.kind==='battle_result'){
        await strike(fighter(e.attacker),fighter(e.target),e);
        declared=null;
      }
      if(e.kind==='knocked_out') await knockOut(fighter(e.card.id));
      if(e.kind==='counter_used'){
        const target=element(e.target);
        if(target){
          window.effects?.lift(e.card?.number,rect(target),e.power);
          callout(e.power?'+'+e.power:'Counter',rect(target));
        }
        cue('counter');
      }
      if(e.kind==='life_lost'){
        const own=e.seat===match.view.seat, life=$(own?'.you .life':'.opponent .life'), board=$(own?'.you .board':'.opponent .board');
        duelFX.life(own,life,board);
        const leader=board?.querySelector('.leader');
        if(leader && life) window.effects?.shatter(rect(leader),rect(life));
        cue('life');
        flash(board);
        animate(life,[{transform:'scale(1.35)',color:'white'},{transform:'none'}],310);
        await shake(board,own?9:6);
      }
    }
    if(declared && speed()){
      const a=fighter(declared.attacker),b=fighter(declared.target);
      if(a && b){
        const start=rect(a),[x,y]=distance(rect(b),start);
        window.effects?.wake(declared.attacker,start,rect(b),60,125);
        const word=window.effects?.name(declared.attacker,start,'attack',declared.target);
        animate(word,[{translate:'0 0'},{translate:.18*x+'px '+.18*y+'px',offset:.55},{translate:'0 0'}],330,0,'ease-in-out');
        await animate(a,[{transform:'none'},{transform:translate(.18*x,.18*y)+' scale(1.1)',offset:.55},
          {transform:'none'}],330,0,'ease-in-out');
      }
    }
  }
  async function attach(e,from) {
    const carrier=element(e.card);
    if(!carrier) return;
    const dest=rect(carrier), deck=rect($(e.seat===match.view.seat?'.you .resources':'.opponent .resources'));
    const token=document.createElement('img');
    token.src='/thumb/DON';
    const fromCard=from || deck;
    const copy=floating(token,dest);
    const [x,y]=distance(fromCard,dest);
    await animate(copy,[{transform:translate(x,y)+' rotate(-20deg) scale(.65)'},
      {transform:'translateY(-20%) rotate(7deg) scale(1.1)',offset:.65},
      {transform:'rotate(-9deg) scale(.92)'}],390);
    copy.remove();
    burst(dest,'#5fffe1');
    cue('don');
    await animate(carrier,[{transform:'scale(.95)'},{transform:'scale(1.09)'},{transform:'none'}],220);
  }
  async function settle(positions,previous,origin) {
    hurry=!!origin?.quick;
    // The match ends once: on the reply that brings the result. A match that earned XP already has its sound from audioDeck.events.
    const {result}=match.view, ended=previous?.view && !previous.view.result && result, won=ended && !result.draw && result.winner===match.view.seat;
    if(ended && !match.earned) window.audioDeck?.cue(won?'victory':'defeat');
    if(ended) banner(outcomeWord(result,match.view.seat),1600,won?'':'fallen');
    try{await arrive(positions,previous,origin);}finally{hurry=false;}
    const way=trial.demonstrate();
    if(way) show(...way);  // not awaited: the table is the player's already
  }
  async function arrive(positions,previous,origin) {
    reset();
    if(!speed()) return;
    const fan=[...document.querySelectorAll('.fan .card')];
    if(fan.length){
      const deck={x:innerWidth*.91,y:innerHeight*.72,width:0,height:0};
      // Lay the five physical backs over the fan, then roll onto the faces.
      const flights=fan.map((node,i)=>({node,i,r:rect(node),angle:getComputedStyle(node).transform}));
      await Promise.all(flights.map(async({node,i,r,angle})=>{
        const [x,y]=distance(deck,r);
        const back=document.createElement('span');
        back.className='cardBack';
        back.innerHTML=icon(crew.back());
        node.append(back);
        node.classList.add('dealing');
        // The back fades in, not the card: opacity on the card flattens it, and its face then shows through mirrored.
        animate(back,[{opacity:0},{opacity:1,offset:.18},{opacity:1}],690,i*98);
        await animate(node,[
          {transform:translate(x,y)+' perspective(950px) rotateZ(27deg) rotateY(180deg) scale(.6)',visibility:'hidden'},
          {transform:translate(x*.82,y*.58)+' perspective(950px) rotateZ(16deg) rotateY(158deg) scale(.86)',visibility:'visible',offset:.18},
          {transform:translate(x*.33,y*.12-36)+' perspective(950px) rotateZ(-6deg) rotateY(76deg) scale(1.09)',offset:.5},
          {transform:translate(0,-7)+' perspective(950px) rotateZ('+(i-2)*3+'deg) rotateY(-5deg) scale(1.04)',offset:.8},
          {transform:angle}],690,i*98);
        back.remove();
        node.classList.remove('dealing');
      }));
      return;
    }
    if (!previous || !$('.mat')) return;
    // Here rather than in duelFX.resolve, so a table shared with a friend shows it too.
    const used=(match.events||[]).filter(e=>['event_activated','trigger_activated','counter_used'].includes(e.kind));
    if(used.length) duelFX.reveal(used);
    // Announce on the new divider so the previous text never shows through.
    const turn=match.events?.find(e=>e.kind==='turn_started');
    if(turn && !match.view.result){
      banner(turn.seat===match.view.seat?'Your turn':playerName(false)+'’s turn');
      cue('turn');
    }
    let dealt=0, played=0, drawn=0;
    const jobs=[];
    for (const node of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.mat [data-card]'))){
      // The tray opens once the table has settled, so its cards don't fly.
      if(node.closest('.tray')) continue;
      const id=+node.dataset.card, dest=rect(node);
      const start=origin?.play===id?origin.box:positions.get(id);
      if(start){
        const [x,y]=distance(start,dest);
        // The swell moves a moored card a few pixels: that is no flight.
        if(Math.abs(x)+Math.abs(y)<9 && Math.abs(start.width-dest.width)<4) continue;
        const landed=inHand.has(id) && !node.closest('.hand');
        jobs.push(animate(node,[{transform:translate(x,y)+' scale('+start.width/dest.width+') rotate(-5deg)'},
          {transform:'translateY(-5px) scale(1.05)',offset:.73},{transform:'none'}],390).then(()=>{
          if(!landed) return;
          duelFX.arrival(node);
          if(!played++) cue('play');
        }));
      } else {
        const side=node.closest('.opponent')?'opponent':'you';
        if(node.closest('.hand') && !drawn++) cue('draw');
        const [x,y]=distance(rect($('.'+side+' .stats')),dest);
        jobs.push(animate(node,[{opacity:0,transform:translate(x,y)+' rotateY(90deg) scale(.6)'},
          {opacity:1,transform:'translateY(-10px) scale(1.12)',offset:.7},{transform:'none'}],430,55*dealt++).then(()=>{
            if(previous.ask.kind!=='mulligan' && node.closest('.board') && match.events?.some(e=>e.kind==='card_played' && e.card.id===id)){
              duelFX.arrival(node);
              if(!played++)cue('play');
            }
          }));
      }
    }
    const gifts=new Map();
    for(const e of match.events || []) if(e.kind==='don_given') gifts.set(e.card,e);
    for(const e of gifts.values()) jobs.push(attach(e,e.seat===match.view.seat && origin?.don?origin.box:null));
    if(match.view.result) jobs.push(animate($('.actions'),[{opacity:0,transform:'scale(.8)'},{opacity:1,transform:'none'}],520));
    await Promise.all(jobs);
  }

  let drag, armed=false, swallow=false;
  let selected=null;
  function targets(node) {
    const legal=new Map(), id=+node.dataset.card;
    for(const m of match.ask.choices||[]){
      if(node.id==='don') {
        if(m.do==='give_don') legal.set(element(m.card),m);
      } else if(m.card===id) {
        if(m.do==='play_card') legal.set($('.you .board'),m);
        if(m.do==='attack' || m.do==='counter') legal.set(element(m.target) || $('.you .board'),m);
        if(m.do==='block') legal.set(element(match.ask.attacker),m);
      }
    }
    // A card asked for from the hand goes onto your side or your Trash; the card that asks can be drawn to the one it is meant for.
    const only=node.closest('.hand') && chooser.only(id);
    if(only) for(const to of [$('.you .board'),$('.you [data-trash]')]) legal.set(to,only);
    if(node.closest('.board') && match.ask.source?.id===id) for(const [aim,m] of chooser.aims()) if(aim!==id) legal.set(element(aim),m);
    legal.delete(null);
    return legal;
  }
  function reset(){
    document.querySelectorAll('.aim,.over,.lifted').forEach(n=>{n.classList.remove('aim','over','lifted');});
    $('#don')?.setAttribute('aria-pressed','false');
    armed=false;
    selected?.classList.remove('selected');
    selected=null;
    $('.aimHint')?.remove();
    $('.battleArrow.live')?.remove();
  }
  function targetAt(x,y){
    let node=document.elementFromPoint(x,y);
    while(node && !drag.legal.has(node)) node=node.parentElement;
    return node;
  }
  function end(commit=false){
    if(!drag) return;
    const {ghost,node,over,legal,r}=drag;
    drag=null;
    if(!ghost) return;
    reset();
    if(commit && !legal.size) refuse(stuck(node));
    const box=rect(ghost);
    if(commit && over){
      const move=legal.get(over);
      ghost.remove();
      update({op:'move',choice:move.n},{box,don:node.id==='don',play:move.do==='play_card'?move.card:null});
    } else {
      const [x,y]=distance(r,box);
      animate(ghost,[{transform:ghost.style.transform},{transform:translate(x,y)+ ' '+ghost.style.transform,opacity:0}],190)
        .then(()=>ghost.remove());
    }
  }
  // Every card of yours can be picked up. One without a move goes back where it was and says why.
  function stuck(node){
    const {ask}=match, why=match.unable?.[node.dataset.card];
    return why || (node.id==='don'?'No active DON!! to give now.':ask.lesson?'This lesson waits for the marked move.':ask.kind==='counter'?'This card cannot counter here.':
      ask.kind==='block'?'Choose a Blocker, or let the attack through.':ask.kind==='main'?'This card has no move right now.':'Answer the question on the table first.');
  }
  function refuse(words){
    $('.refused')?.remove();
    const line=document.createElement('p');
    line.className='aimHint refused';
    line.setAttribute('role','status');
    line.textContent=words;
    document.body.append(line);
    setTimeout(()=>line.remove(),3200);
  }
  // Shows a move once: a copy of the card glides from where it is to where it goes. It plays nothing.
  async function show(id,target){
    const from=element(id), to=target==null?$('.you .board'):element(target);
    if(!from || !to || !speed() || drag || dialog.open) return;
    const start=rect(from), [x,y]=distance(rect(to),start), copy=floating(from,start);
    copy.classList.add('shown');
    const gone=()=>copy.remove();
    document.addEventListener('pointerdown',gone,{once:true,capture:true});
    await animate(copy,[{transform:'none',opacity:0},{transform:'translateY(-10px) scale(1.06)',opacity:.95,offset:.2},
      {transform:translate(x*.92,y*.92)+' scale(1)',opacity:.95,offset:.75},{transform:translate(x*.92,y*.92)+' scale(.96)',opacity:0}],1700,250,'ease-in-out');
    document.removeEventListener('pointerdown',gone,{capture:true});
    gone();
  }
  document.addEventListener('pointerdown',e=>{
    if(busy || !match || !e.isPrimary || e.button!==0 || dialog.open) return;
    swallow=false;
    // The Choose label lies over the middle of a card that is asked for: pulling there pulls the card.
    const at=/** @type {Element} */(e.target), node=at.closest('.hand .card,.you .board .card,#don')||at.closest('.hand .pick')?.querySelector('.card');
    if(!node || selected || (armed && node.id!=='don')) return;
    const legal=targets(node);
    // A finger on a card without a move scrolls the hand instead.
    if(legal.size || e.pointerType!=='touch' && match.ask && !match.view.result && !match.replay) drag={node,legal,r:rect(node),x:e.clientX,y:e.clientY,pointer:e.pointerId};
  });
  document.addEventListener('pointermove',e=>{
    if(!drag || drag.pointer!==e.pointerId) return;
    const {node,legal,r}=drag;
    const dx=e.clientX-drag.x,dy=e.clientY-drag.y;
    if(!drag.ghost){
      if(Math.hypot(dx,dy)<7) return;
      reset();
      node.setPointerCapture(e.pointerId);
      drag.ghost=floating(node,r);
      if(node.id==='don'){
        const img=document.createElement('img');
        img.src='/thumb/DON';
        drag.ghost.replaceChildren(img);
        drag.ghost.style.height=r.width*1.35+'px';
      }
      node.classList.add('lifted');
      for(const t of legal.keys()) t.classList.add('aim');
      swallow=true;
    }
    drag.ghost.style.transform=translate(dx,dy)+' rotate('+Math.max(-9,Math.min(9,dx*.06))+'deg) scale(1.12)';
    drag.over?.classList.remove('over');
    drag.over=targetAt(e.clientX,e.clientY);
    drag.over?.classList.add('over');
    if([...legal.values()].some(m=>m.do==='attack')){
      // The arrow says where the attack goes, so the carried card fades and leaves the target readable.
      drag.ghost.classList.add('aiming');
      drag.ghost.classList.toggle('snapped',!!drag.over);
      const mat=rect($('.mat'));
      arrow('outgoing live',edge(node,true),drag.over?edge(drag.over,false):[e.clientX-mat.x,e.clientY-mat.y],slight(node)?11:18);
    }
  });
  document.addEventListener('pointerup',e=>{
    if(drag?.pointer===e.pointerId){
      drag.over=targetAt(e.clientX,e.clientY);
      end(true);
    }
  });
  for(const event of ['blur','pointercancel','resize']) window.addEventListener(event,()=>{end();reset();});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){end();reset();}});
  document.addEventListener('click',e=>{
    if(swallow && e.detail){swallow=false;e.stopImmediatePropagation();return;}
    if(busy || !match) return;
    const start=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('[data-aim]'));
    if(start){
      dialog.close();
      selected=element(+start.dataset.aim);
      selected.classList.add('selected');
      for(const node of targets(selected).keys()) node.classList.add('aim');
      const hint=document.createElement('button');
      hint.className='aimHint';
      hint.textContent='Choose an attack target   ×';
      document.body.append(hint);
      return;
    }
    if(dialog.open) return;
    if(selected){
      const action=targets(selected).get(/** @type {Element} */(e.target).closest('.card'));
      reset();
      e.stopImmediatePropagation();
      if(action) update({op:'move',choice:action.n});
      return;
    }
    const don=$('#don');
    if(don && don.contains(e.target)){
      armed=!armed;
      if(!armed) return reset();
      don.setAttribute('aria-pressed','true');
      for(const node of targets(don).keys()) node.classList.add('aim');
    } else if(armed){
      const move=don && targets(don).get(/** @type {Element} */(e.target).closest('.card'));
      reset();
      if(move){e.stopImmediatePropagation();update({op:'move',choice:move.n});}
    }
  },true);
  return {snapshot,combat,settle,clear,battle,pause:delay,active:()=>speed()>0,pace:speed};
})();
window.motion=motion;
