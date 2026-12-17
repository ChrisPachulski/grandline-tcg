'use strict';
// The store. Berries are earned by playing; they buy set packs, starter decks, sleeves and playmats for a captain
// kept on the Mac. A captain who lives in one browser has no store: every card is open, as before.
const shop=(()=>{
  let catalog=/** @type {any} */(null), section='packs', recent=/** @type {any} */(null);
  let history=/** @type {any[]|null} */(null), watching=0;
  const rules=()=>catalog.store;
  const captain=()=>harbor.profile?.captain;
  const balance=()=>captain()?.berries||0;
  const amount=n=>n.toLocaleString()+' Berries';
  // Money appears only when the host is set to test or live payments.
  const paying=()=>harbor.payments==='test'||harbor.payments==='live';
  const money=cents=>new Intl.NumberFormat(undefined,{style:'currency',currency:rules().cash.currency.toUpperCase()}).format(cents/100);
  const cashPrice=item=>{const kind=item.split(':')[0];return kind==='starter'?rules().cash.starter:kind==='bundle'?
    rules().cash.bundles.find(b=>'bundle:'+b.id===item)?.amount:rules().cash.style;};
  const cash=item=>paying()&&cashPrice(item)!=null?'<button class="cash" data-pay="'+esc(item)+'">'+icon('chest')+money(cashPrice(item))+'</button>':'';
  const stateName={created:'Opening the payment page',waiting:'Waiting for payment',delivered:'Delivered',expired:'Expired',
    refunded:'Refunded',disputed:'Disputed',review:'Held for review',unclaimed:'Held for review'};
  const owned=n=>captain()?.owned[n]||0;
  const cards=code=>Object.values(catalog.cards).filter(c=>c.set===code);
  const day=iso=>new Date(iso+'T12:00:00').toLocaleDateString(undefined,{year:'numeric',month:'short',day:'numeric'});
  const thumb=n=>'<img loading="lazy" src="/thumb/'+n+'" alt="">';
  const rarityName={C:'Common',UC:'Uncommon',R:'Rare',SR:'Super Rare',SEC:'Secret Rare',L:'Leader',P:'Promo'};
  function progress(code){
    const all=code==='promo'?catalog.shop.promo.map(n=>catalog.cards[n]):cards(code);
    return [all.filter(c=>owned(c.number)).length,all.length];
  }
  // Newest first: a set still being collected by its first day here, then the order the store lists.
  function packs(){
    const collect=catalog.collect||{};
    const fresh=catalog.shop.packs.filter(s=>collect[s]).sort((a,b)=>collect[b].localeCompare(collect[a]));
    return [...fresh,...catalog.shop.packs.filter(s=>!collect[s]),'promo'];
  }
  function face(code){
    const pool=code==='promo'?catalog.shop.promo.map(n=>catalog.cards[n]):cards(code);
    const order=['SEC','SR','L','R','P','UC','C'];
    return pool.slice().sort((a,b)=>order.indexOf(a.rarity)-order.indexOf(b.rarity)||a.number.localeCompare(b.number))[0]?.number;
  }
  function starterOwned(d){
    if(captain()?.bought?.[d.id]) return true;
    return owned(d.leader)>=1 && d.cards.every(([n,q])=>owned(n)>=q);
  }
  // Folded behind one line, so the packs and their buttons are the first thing on the page. Rarities are written out.
  function odds(){
    const p=rules().pack, part=o=>Object.entries(o).map(([r,x])=>rarityName[r]+(Object.keys(o).length>1?' '+Math.round(x*100)+'%':'')).join(', ');
    const rows=(head,list,cls,caption)=>'<table class="'+cls+'">'+(caption?'<caption>'+caption+'</caption>':'')+
      '<thead><tr><th>'+head[0]+'</th><th>'+head[1]+'</th></tr></thead><tbody>'+
      list.map(([a,b])=>'<tr><td>'+a+'</td><td>'+b+'</td></tr>').join('')+'</tbody></table>';
    const names=list=>list.map(r=>rarityName[r]).join(', ').replace(/, ([^,]*)$/,' and $1');
    return '<details class="odds"><summary>What’s in a pack</summary><div class="oddsBody">'+
      rows(['Cards','Rarity'],p.slots.map(s=>[s.count,part(s.odds)]),'slots',p.size+' different cards from one set')+
      rows(['An extra copy of a','turns into'],Object.entries(rules().convert).map(([r,b])=>[rarityName[r],amount(b)]),'extras','Copies past what a deck holds')+
      '<p>'+names(p.missingFirst)+' cards favor ones you don’t have yet. A set without a rarity uses the next lower one. '+
      'A deck holds 4 copies of most cards and 1 of a Leader; a copy past that turns into Berries. The promo pack holds '+rules().promo.size+
      ' cards that no set pack or starter deck sells.</p></div></details>';
  }
  const setName=code=>catalog.shop.names?.[code]||'';
  function tile(code){
    const promo=code==='promo', [have,total]=progress(code), until=catalog.collect?.[code];
    const price=promo?rules().promo.price:rules().pack.price, free=captain()?.packs||0;
    return '<article class="packTile"><span class="foil">'+(face(code)?thumb(face(code)):'')+'<b>'+(promo?'Promo':esc(code))+'</b></span>'+
      '<div><strong class="setName">'+(promo?'Promos and extras':esc(setName(code))||'&nbsp;')+'</strong>'+(Object.keys(catalog.collect||{}).length?'<small>'+(until?'Collect until '+day(until):'&nbsp;')+'</small>':'')+
      '<label class="setMeter">'+have.toLocaleString()+' / '+total.toLocaleString()+' collected<progress value="'+have+'" max="'+total+'"></progress></label>'+
      '<div class="buyRow"><button data-buy="pack:'+code+'" '+(balance()<price?'disabled':'')+'>Buy · '+price.toLocaleString()+'</button>'+
      (free?'<button data-buy="pack:'+code+'" data-free>Free pack</button>':'')+'</div></div></article>';
  }
  function starters(){
    return '<div class="starterList'+(paying()?' paying':'')+'">'+catalog.formats.decks.filter(d=>catalog.shop.starters.includes(d.id)).map(d=>{
      const mine=starterOwned(d), until=catalog.collect?.[d.id];
      return '<article class="box starterRow">'+thumb(d.leader)+'<div><small>'+esc(d.id)+(until?' · Collect until '+day(until):'')+
        '</small><h3>'+esc(d.name)+'</h3><span>'+(1+d.cards.reduce((n,r)=>n+r[1],0))+' cards</span></div>'+
        (mine?'<b class="owned">'+icon('check')+'Owned</b>':'<span class="buyRow"><button data-buy="starter:'+esc(d.id)+'" '+
          (balance()<rules().starter.price?'disabled':'')+'>Buy · '+rules().starter.price.toLocaleString()+'</button>'+cash('starter:'+d.id)+'</span>')+'</article>';
    }).join('')+'</div>';
  }
  function table(){
    const s=rules().styles, mine=captain()?.styles||[];
    return '<div class="styleShop">'+['sleeve','mat'].map(kind=>'<section class="box"><h2>'+(kind==='sleeve'?'Card sleeves':'Playmats')+
      '</h2>'+s[kind].map((name,i)=>{
        const item=kind+':'+i, free=i<s.free, have=free||mine.includes(item);
        return '<div class="styleRow"><i class="sample '+kind+i+'">'+(kind==='sleeve'?icon(['helm','sail','star','wave','lamp','rose'][i]):'')+'</i>'+
          '<span>'+esc(name)+'<small>'+(free?'Included':have?'Yours':'')+'</small></span>'+
          (have?'<a href="#style">Wear</a>':'<span class="buyRow"><button data-buy="'+item+'" '+(balance()<s.price?'disabled':'')+'>Buy · '+s.price.toLocaleString()+
            '</button>'+cash(item)+'</span>')+'</div>';
      }).join('')+'</section>').join('')+'</div>';
  }
  function heading(){
    const free=captain()?.packs||0;
    return '<div class="pageTitle storeHead"><h1>Store</h1><div class="purse" aria-live="polite"><strong>'+balance().toLocaleString()+
      '</strong><span>Berries'+(free?' · '+free+' free pack'+(free===1?'':'s'):'')+'</span></div></div>'+
      '<p class="storeNote">Berries are earned by playing: '+rules().match.completed+' for a finished match, '+rules().match.win+
      ' more for a win, and bounties.'+(captain()?.last?.picks?.length?' <a href="#opening">Your last pack →</a>':'')+'</p>'+
      (harbor.payments==='test'?'<p class="testPay">'+icon('chest')+'Test payments: prices in money are for trying the store. No real card is charged.</p>':'');
  }
  // Berries bundles sold for money, when the catalog lists any. None is listed today.
  function bundles(){
    const list=paying()?rules().cash.bundles||[]:[];
    return list.length?'<div class="starterList">'+list.map(b=>'<article class="box starterRow"><div><small>Berries</small><h3>'+
      b.berries.toLocaleString()+' Berries</h3></div><span class="buyRow">'+cash('bundle:'+b.id)+'</span></article>').join('')+'</div>':'';
  }
  // Each cash order and where it stands. A page that can still be paid has a way back to it.
  function orders(){
    if(!history) return '<p class="subtle">Loading your orders…</p>';
    if(!history.length) return '<p class="subtle">No orders yet.</p>';
    return '<ol class="orderList">'+history.map(o=>'<li class="box"><div><small>'+new Date(o.created*1000).toLocaleDateString()+
      (o.mode==='test'?' · Test payment':'')+'</small><h3>'+esc(o.name)+'</h3><span>'+money(o.amount)+'</span>'+
      (o.note?'<p>'+esc(o.note)+'</p>':'')+'</div><b class="orderState" data-state="'+esc(o.state)+'">'+(stateName[o.state]||esc(o.state))+'</b>'+
      (o.url?'<button data-continue="'+esc(o.id)+'">Continue to payment</button>':'')+'</li>').join('')+'</ol>';
  }
  // Orders change on the host while a payment page is open elsewhere; read them again until none is waiting.
  async function follow(){
    const mine=++watching;
    try{
      const reply=await harbor.orders();
      if(mine!==watching) return;
      const before=JSON.stringify(history);
      history=reply.orders;
      if(history.some(o=>o.state==='delivered'||o.state==='refunded')) harbor.refresh();
      if(location.hash==='#store'&&before!==JSON.stringify(history)) render();
      if(history.some(o=>o.state==='waiting'||o.state==='created')&&location.hash==='#store') setTimeout(()=>{if(mine===watching)follow();},3000);
    }catch{}
  }
  function page(open){
    if(open) section=open;
    if(harbor.profile) follow();
    render();
  }
  function render(){
    const root=$('#pageBody');
    if(!harbor.profile){
      // A browser-only captain keeps the free color packs from every match and plays every card.
      crew.page('packs');
      $('.crewHeading h1').textContent='Store';
      // One line, so the free packs still fit a short landscape phone.
      $('.packIntro span').textContent=catalog.privateHost?
        'The Store needs a captain kept on this Mac: open Captain sync on your profile. Until then, five cards per pack.':
        'No store in this browser: every card is open to play. One five-card pack per completed match.';
      return;
    }
    root.innerHTML=heading()+'<div class="crewTabs storeTabs" role="group" aria-label="Store sections">'+
      [['packs','Packs'],['starters','Starter decks'],['table','Table'],...(paying()||history?.length?[['orders','Orders']]:[])].map(([id,label])=>
        '<button data-section="'+id+'" aria-pressed="'+(section===id)+'">'+label+'</button>').join('')+'</div>'+
      '<div id="storeBody">'+(section==='packs'?odds()+bundles()+'<div class="packShelf">'+packs().map(tile).join('')+'</div>':
        section==='starters'?starters():section==='orders'?orders():table())+'</div><p class="storeStatus" role="status"></p>';
    root.onclick=async e=>{
      const b=/** @type {HTMLButtonElement|null} */(/** @type {Element} */(e.target).closest('button'));
      if(!b) return;
      if(b.dataset.section){section=b.dataset.section;page();return;}
      if(b.dataset.buy) await buy(b.dataset.buy,b.dataset.free!==undefined,b);
      if(b.dataset.pay) await pay(b.dataset.pay,b);
      if(b.dataset.continue) await reopen(history?.find(o=>o.id===b.dataset.continue));
    };
  }
  async function buy(item,free,button){
    const [kind,key]=item.split(':');
    const label=kind==='pack'?(key==='promo'?'a promo pack':'one '+key+' pack'):kind==='starter'?'the '+key+' starter deck':
      'the '+rules().styles[kind][Number(key)]+(kind==='sleeve'?' sleeve':' playmat');
    const price=free?0:kind==='pack'?(key==='promo'?rules().promo.price:rules().pack.price):kind==='starter'?rules().starter.price:rules().styles.price;
    if(!await question(free?'Open '+label+' with a free pack?':'Buy '+label+' for '+amount(price)+'?',free?'Open':'Buy')) return;
    if(!button.isConnected) return;
    button.disabled=true;
    try{
      const reply=await harbor.change('buy',{item,free});
      if(reply.opened){recent=reply.opened;location.hash='opening';return;}
      if(location.hash==='#store'){page();const status=$('.storeStatus');if(status)status.textContent='Added to your table. Choose it in Customize.';}
    }catch(error){
      if(location.hash==='#store'){page();const status=$('.storeStatus');if(status)status.textContent=error.message;}
    }
  }
  // The provider's page: in the Mac window the host opens it in the Mac's browser; elsewhere it opens in this tab.
  async function reopen(order){
    if(!order?.url) return;
    if(!catalog.desktop){location.href=order.url;return;}
    const reply=await fetch('/desktop/pay',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({order:order.id})});
    const status=$('.storeStatus');
    if(status) status.textContent=reply.ok?'The payment page is open in your browser. This list updates when the payment arrives.':
      (await reply.json().catch(()=>({}))).error||'The payment page could not be opened.';
  }
  async function pay(item,button){
    const [kind,key]=item.split(':');
    const label=kind==='starter'?'the '+key+' starter deck':kind==='bundle'?'Berries':'the '+rules().styles[kind][Number(key)]+(kind==='sleeve'?' sleeve':' playmat');
    const where=catalog.desktop?'Your browser opens the payment page.':'The payment page opens here.';
    const test=harbor.payments==='test'?' Test payments: no real card is charged.':'';
    if(!await question('Buy '+label+' for '+money(cashPrice(item))+'? '+where+test,'Continue')) return;
    if(!button.isConnected) return;
    button.disabled=true;
    try{
      const reply=await harbor.change('order',{item});
      section='orders';
      history=null;
      page();
      if(reply.paymentError){const status=$('.storeStatus');if(status)status.textContent=reply.paymentError+' Try again from your orders.';return;}
      await reopen(reply.order);
    }catch(error){
      if(location.hash==='#store'){render();const status=$('.storeStatus');if(status)status.textContent=error.message;}
    }
  }
  // The pack just bought, or after a reload the last one the host kept. Face down, turned one at a time.
  function opening(){
    const pack=recent||captain()?.last;
    const root=$('#pageBody');
    if(!pack?.picks?.length){root.innerHTML='<div class="quiet"><h2>No pack to open</h2><a href="#store">Back to the store</a></div>';return;}
    const still=matchMedia('(prefers-reduced-motion: reduce)').matches||document.body.dataset.motion==='off';
    const sleeve=['sleeve0','sleeve1','sleeve2','sleeve3','sleeve4','sleeve5'][captain()?.sleeve||0];
    // A pack opened before the store has a name and no set.
    const named=pack.set&&setName(pack.set)?' · '+setName(pack.set):'';
    const title=pack.kind==='starter'?pack.set+' starter deck'+named:pack.set==='promo'?'Promo pack':(pack.set||pack.name||'Last')+' pack'+named;
    const shown=pack.kind==='starter'?[...new Set(pack.picks)]:pack.picks;
    root.innerHTML='<div class="unpack'+(still?' still':'')+'"><div class="openHead"><h1>'+esc(title)+'</h1>'+
      '<p id="openTotal" role="status">'+pack.picks.length+' cards</p>'+
      '<div class="openTools"><button id="showAll" class="gold">Show all</button><a id="doneOpening" class="button" href="#store">Done</a></div></div>'+
      '<div class="pullGrid'+(shown.length>12?' many':'')+'">'+shown.map((n,i)=>{
        const at=pack.picks.indexOf(n), card=catalog.cards[n];
        // The note sits under the card, never on its printed name or numbers.
        const note=pack.fresh?.[at]?'<b class="new">New</b>':pack.berries?.[at]?'<b class="paid">+'+amount(pack.berries[at])+'</b>':'<b></b>';
        return '<div class="pullCell"><button class="pull" data-pull="'+i+'" aria-label="Turn card '+(i+1)+' of '+shown.length+'">'+
          '<span class="back '+sleeve+'">'+icon('helm')+'</span><span class="front">'+thumb(n)+'</span>'+
          '<span class="sr" hidden>'+esc(card?.name||n)+'</span></button>'+note+'</div>';
      }).join('')+'</div></div>';
    const fit=()=>document.documentElement.style.setProperty('--below',($('.mast')?.getBoundingClientRect().bottom||0)+'px');
    fit();
    window.addEventListener('resize',fit);
    const turn=b=>{
      if(b.classList.contains('turned')) return;
      b.classList.add('turned');
      // Only a turned card can be read up close; before that its face stays hidden.
      b.dataset.inspect=shown[Number(b.dataset.pull)];
      b.setAttribute('aria-label',(b.querySelector('.sr')?.textContent||'')+' · '+(b.nextElementSibling?.textContent||'already in your collection'));
      const left=[...document.querySelectorAll('.pull:not(.turned)')];
      if(!left.length) done();
      return left[0];
    };
    function done(){
      const made=(pack.berries||[]).reduce((a,b)=>a+b,0), fresh=(pack.fresh||[]).filter(Boolean).length;
      $('#openTotal').textContent=fresh+' new card'+(fresh===1?'':'s')+(made?' · +'+amount(made)+' from extra copies':'');
      // Gold moves to the next useful step: every card is face up, so Done.
      $('#showAll').hidden=true;
      $('#showAll').classList.remove('gold');
      $('#doneOpening').classList.add('gold');
    }
    const grid=$('.pullGrid');
    grid.onclick=e=>{
      const b=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('.pull'));
      if(!b) return;
      if(b.classList.contains('turned')) return;
      e.stopPropagation();
      const next=/** @type {HTMLElement|undefined} */(turn(b));
      if(next&&document.activeElement===b) next.focus();
    };
    $('#showAll').onclick=()=>{for(const b of document.querySelectorAll('.pull'))turn(b);$('.openTools a').focus();};
    if(still) $('#showAll').click();
    else /** @type {HTMLElement} */(grid.querySelector('.pull')).focus();
  }
  function init(data){catalog=data;}
  const link=()=>harbor.profile?'<a class="packLink" href="#store">'+icon('chest')+' Store <b>'+balance().toLocaleString()+'</b></a>':
    '<a class="packLink" href="#store">'+icon('stack')+' Packs <b>'+crew.packs()+'</b></a>';
  return {init,page,opening,link,balance,rules:()=>catalog?.store,show:s=>{section=s;}};
})();
window.shop=shop;
