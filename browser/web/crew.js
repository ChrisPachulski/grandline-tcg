'use strict';
const crew=(()=>{
  const key='grandline.captain.v1';
  const faces=['ST01-001','ST02-001','OP01-001','EB03-001','OP03-040','EB05-010','OP01-002','OP03-001','OP02-026','EB03-061'];
  const ranks=['Deckhand','Navigator','First mate','Captain','Commodore','Admiral'];
  const packs=[['Sunrise','EB02-061','Red','Yellow'],['Deep sea','EB03-062','Blue','Purple'],['Wild tide','OP01-001','Green','Black']];
  const styles={sky:['Tropical','Sunset','Moonlit'],mat:['Chart','Felt','Teak'],sleeve:['Compass','Regatta','Starlight']};
  const empty={name:'Captain',face:faces[0],xp:0,packs:1,owned:{},awards:{},sky:0,mat:0,sleeve:0};
  let catalog, state=read(), panel='profile';
  function read(){
    return {...empty,...localRecords.read(key,{})};
  }
  function save(){
    try{localRecords.write(key,state);}
    catch{const notice=$('#notice');notice.hidden=false;notice.textContent='Storage unavailable. Changes last for this tab.';}
  }
  function apply(){
    for(const k of Object.keys(styles)) document.body.dataset[k]=state[k];
    document.dispatchEvent(new Event('waterchange'));
  }
  apply();
  function reward(id,win){
    if(state.awards[id]) return 0;
    const xp=win?150:100;
    state.awards[id]=xp;
    state.xp+=xp;state.packs++;
    return xp;
  }
  function init(data){
    catalog=data;
    if(harbor.profile){state=structuredClone(harbor.profile.captain);apply();return;}
    if(state.started) return;
    for(const d of data.starters){
      state.owned[d.leader]=1;
      for(const [n,q] of d.cards) state.owned[n]=q;
    }
    // Never write a fresh captain over a damaged one. It plays from memory until the player decides.
    if(localRecords.broken(key)){state.started=true;return;}
    try{
      for(const r of JSON.parse(localStorage.getItem('grandline.matches')||'[]')) if(r.settings?.mode!=='guided') reward(r.token,r.result.winner===(r.seat||1));
    }catch{}
    state.started=true;save();
  }
  function claim(key){
    state.claimed??={};
    if(state.claimed[key])return;
    state.claimed[key]=true;
    state.packs++;
    save();
  }
  function finish(match){
    const xp=reward(match.token,match.view.result.winner===match.view.seat);
    if(xp){save();match.earned=xp;}
  }
  const count=n=>state.owned[n]||0;
  const level=()=>Math.floor(state.xp/250)+1;
  const rank=()=>ranks[Math.min(ranks.length-1,level()-1)];
  const avatar=n=>'<span class="headshot"><img src="/thumb/'+n+'" alt=""></span>';
  function badge(){
    return '<a href="#profile" class="identityLink" title="Captain profile">'+avatar(state.face)+'<span><b>'+esc(state.name)+'</b><small>Level '+level()+' · '+rank()+'</small></span></a>';
  }
  const packLink=()=>'<a class="packLink" href="#packs">'+icon('stack')+' Packs <b>'+state.packs+'</b></a>';
  function tabs(){
    return '<div class="crewTabs"><a href="#profile" '+(panel==='profile'?'aria-current="page"':'')+'>Profile</a>'+
      '<a href="#style" '+(panel==='style'?'aria-current="page"':'')+'>Customize</a>'+
      '<a href="#packs" '+(panel==='packs'?'aria-current="page"':'')+'>Packs · '+state.packs+'</a></div>';
  }
  document.addEventListener('captainsync',()=>{
    state=structuredClone(harbor.profile.captain);
    apply();
  });
  async function edit(changes){
    try{
      const {name,face,sky,mat,sleeve}=state;
      await harbor.change('style',{version:harbor.profile.appearance,captain:{name,face,sky,mat,sleeve,...changes}});
      if(location.hash==='#'+panel)page(panel);
      const badge=$('.mast .identityLink');
      if(badge)badge.innerHTML=avatar(state.face)+'<span><b>'+esc(state.name)+'</b><small>Level '+level()+'</small></span>';
    }catch{await harbor.refresh();}
  }
  function page(id){
    panel=id;
    const root=$('#pageBody');
    root.innerHTML='<div class="pageTitle crewHeading"><h1>'+({profile:'Captain profile',style:'Customize',packs:'Card packs'})[id]+'</h1>'+tabs()+'</div>';
    root.insertAdjacentHTML('beforeend',id==='profile'?profile():id==='style'?style():packRoom());
    if(id==='profile'){
      if($('#hostSync'))$('#hostSync').onclick=()=>harbor.open(state);
      if(harbor.profile)$('#transfer').hidden=true;
      $('#transfer').onclick=()=>transfer.open(state,catalog,()=>{
        state=read();apply();page('profile');
        $('.mast .identityLink').innerHTML=avatar(state.face)+'<span><b>'+esc(state.name)+'</b><small>Level '+level()+'</small></span>';
      });
      $('#rename').onsubmit=e=>{
        e.preventDefault();
        if(harbor.profile)return edit({name:$('#nickname').value.trim()||'Captain'});
        state.name=$('#nickname').value.trim()||'Captain';
        save();page('profile');
        $('#rename button').textContent='Saved';
      };
      $('#faces').onclick=e=>{
        const b=e.target.closest('[data-face]');
        if(!b)return;
        if(harbor.profile)return edit({face:b.dataset.face});
        state.face=b.dataset.face;save();
        $('.mast .identityLink').innerHTML=avatar(state.face)+'<span><b>'+esc(state.name)+'</b><small>Level '+level()+'</small></span>';
        $('#portrait').innerHTML=avatar(state.face);
        for(const choice of $('#faces').children) choice.setAttribute('aria-pressed',choice===b);
      };
    }
    if(id==='style') $('#variants').onclick=e=>{
      const b=e.target.closest('[data-variant]');
      if(!b)return;
      if(harbor.profile)return edit({[b.dataset.variant]:Number(b.dataset.index)});
      state[b.dataset.variant]=Number(b.dataset.index);
      save();apply();page(id);
    };
    if(id==='packs'){
      $('#packs').onclick=e=>{
        const b=e.target.closest('[data-pack]');
        if(b && state.packs) openPack(+b.dataset.pack);
      };
      $('#latest')?.addEventListener('click',()=>reveal(false));
    }
  }
  function profile(){
    const games=Object.values(state.awards),wins=games.filter(x=>x===150).length;
    const stats=[['Matches',games.length],['Wins',wins],['Collected',Object.keys(state.owned).length]];
    return '<div class="captainPage"><section class="passport"><div class="bio"><div id="portrait">'+avatar(state.face)+
      '</div><div><small>Level '+level()+' · '+rank()+'</small><form id="rename"><input id="nickname" maxlength="18" autocomplete="off" aria-label="Captain name" value="'+esc(state.name)+'"><button>Save</button></form></div></div>'+
      '<div class="rankBar"><span>'+state.xp+' XP</span><span>'+(250-state.xp%250)+' to level '+(level()+1)+'</span></div><progress max="250" value="'+state.xp%250+'"></progress>'+
      '<div class="totals">'+stats.map(([label,v])=>'<div><strong>'+v+'</strong><small>'+label+'</small></div>').join('')+'</div>'+
      '<div class="profileTools"><button id="transfer">Transfer library</button>'+
      (catalog.privateHost?'<button id="hostSync">'+(harbor.live?'Resume on host':harbor.profile?'Synced · Devices':'Captain sync')+'</button>':'')+'</div></section>'+
      '<section class="facePanel"><h3>Choose your portrait</h3><div id="faces">'+faces.map(n=>'<button data-face="'+n+'" aria-label="'+esc(catalog.cards[n].name)+'" aria-pressed="'+(state.face===n)+'">'+avatar(n)+'</button>').join('')+'</div>'+
      '<a class="friendShortcut" href="#friends">Friends &amp; challenges →</a>'+
      '<a class="packCTA" href="#packs">'+icon('stack')+'<span>'+state.packs+' pack'+(state.packs===1?'':'s')+' available</span> ›</a></section></div>';
  }
  function style(){
    return '<div id="variants">'+Object.entries(styles).map(([kind,choices])=>'<section><h3>'+({sky:'Environment',mat:'Playmat',sleeve:'Card sleeve'})[kind]+'</h3>'+
      choices.map((label,i)=>'<button data-variant="'+kind+'" data-index="'+i+'" aria-pressed="'+(state[kind]===i)+'"><i class="sample '+kind+i+'">'+
        (kind==='sleeve'?icon(['helm','sail','star'][i]):'')+'</i><span>'+label+'</span>'+(state[kind]===i?icon('check'):'')+'</button>').join('')+'</section>').join('')+'</div>';
  }
  function packRoom(){
    return '<div class="packIntro"><strong>'+state.packs+' available</strong><span>Five cards per pack. Earn one pack for every completed match.</span>'+
      (state.last?'<button id="latest">Last pull</button>':'')+'</div><div id="packs">'+packs.map(([name,n,a,b],i)=>
      '<button data-pack="'+i+'" '+(!state.packs?'disabled':'')+'><span class="foil"><img src="/thumb/'+n+'" alt=""><b>'+name+'</b></span>'+
      '<span>'+a+' & '+b+'</span><strong>'+(state.packs?'Open pack':'No packs left')+'</strong></button>').join('')+'</div>'+
      '<p class="packNote">All legal cards are playable. <a href="#collection">View collection →</a></p>';
  }
  async function openPack(index){
    if(harbor.profile){
      const buttons=/** @type {HTMLButtonElement[]} */(Array.from(document.querySelectorAll('#packs button')));
      buttons.forEach(b=>{b.disabled=true;});
      try{
        const {pull}=await harbor.change('pack',{index});
        if(location.hash==='#packs'){state.last=pull;page('packs');reveal(true);}
      }catch{if(location.hash==='#packs')page('packs');}
      return;
    }
    const [name,,a,b]=packs[index];
    const pool=Object.values(catalog.cards).filter(c=>!c.banned && c.colors.some(color=>color===a||color===b));
    const picks=[];
    for(let i=0;i<5;i++){
      const fresh=pool.filter(c=>!count(c.number));
      const choices=fresh.length?fresh:pool;
      const c=choices[Math.floor(Math.random()*choices.length)];
      pool.splice(pool.indexOf(c),1);
      picks.push(c.number);
      state.owned[c.number]=count(c.number)+1;
    }
    state.last={name,picks};state.packs--;save();
    page('packs');reveal(true);
  }
  function reveal(animate){
    const {name,picks}=state.last;
    show('<small>Added to collection</small><h2 id="title">'+name+'</h2><div class="pulls">'+picks.map((n,i)=>
      '<button data-inspect="'+n+'" style="--order:'+i+'"><img src="/thumb/'+n+'" alt="'+esc(catalog.cards[n].name)+'"><small>'+n+' · '+catalog.cards[n].rarity+'</small></button>').join('')+
      '</div><button class="gold" id="keepPack">Done</button>');
    dialog.className='packDialog'+(animate?' revealing':'');
    $('#keepPack').onclick=()=>dialog.close();
    if(animate) window.audioDeck?.cue('pack');
  }
  window.addEventListener('storage',e=>{if(e.key===key&&!harbor.profile){state=read();apply();}});
  return {init,badge,packLink,claim,claimed:key=>!!state.claimed?.[key],finish,page,count,identity:()=>({name:state.name,face:state.face}),back:()=>['helm','sail','star'][state.sleeve]};
})();
window.crew=crew;
