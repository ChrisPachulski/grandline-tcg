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
  const pool=code=>code==='promo'?catalog.shop.promo.map(n=>catalog.cards[n]).filter(Boolean):cards(code);
  function progress(code){
    const all=pool(code);
    return [all.filter(c=>owned(c.number)).length,all.length];
  }
  // Newest first: a set still being collected by its first day here, then the order the store lists.
  function packs(){
    const collect=catalog.collect||{};
    const fresh=catalog.shop.packs.filter(s=>collect[s]).sort((a,b)=>collect[b].localeCompare(collect[a]));
    return [...fresh,...catalog.shop.packs.filter(s=>!collect[s]),'promo'];
  }
  const order=['SEC','SR','L','R','P','UC','C'];
  const rank=(a,b)=>order.indexOf(a.rarity)-order.indexOf(b.rarity)||a.number.localeCompare(b.number);
  // The three rarest cards of a set, shown whole in the shop window.
  const best=code=>pool(code).slice().sort(rank).slice(0,3).map(c=>c.number);
  // The wrapper shows only a card's illustration: a card with no rules text, so nothing printed lies under the crop.
  function cover(code){
    const words=c=>((c.effect||'')+(c.trigger||'')).length;
    return pool(code).slice().sort((a,b)=>Math.sign(words(a))-Math.sign(words(b))||(a.category!=='character'?1:0)-(b.category!=='character'?1:0)||
      words(a)-words(b)||rank(a,b))[0];
  }
  function wrapper(code,large){
    const card=cover(code), tight=card&&(card.effect||card.trigger);
    return '<span class="wrapper'+(tight?' tight':'')+'" aria-hidden="true"><span class="wrapArt">'+
      (card?'<img loading="lazy" src="/'+(large?'art':'thumb')+'/'+card.number+'" alt="">':'')+'</span><b>'+(code==='promo'?'Promo':esc(code))+'</b></span>';
  }
  const packPrice=code=>code==='promo'?rules().promo.price:rules().pack.price;
  const counts=()=>rules().pack.counts||[1];
  // Why a button is off: how far the balance is from the price, and what one match pays.
  const short=(price,what)=>price>balance()?'<p class="storeShort">'+amount(price-balance())+' short of '+what+'. A finished match pays '+
    amount(rules().match.completed)+'.</p>':'';
  function starterOwned(d){
    if(captain()?.bought?.[d.id]) return true;
    return owned(d.leader)>=1 && d.cards.every(([n,q])=>owned(n)>=q);
  }
  const deckSize=d=>1+d.cards.reduce((n,r)=>n+r[1],0);
  const deckHave=d=>Math.min(owned(d.leader),1)+d.cards.reduce((n,[c,q])=>n+Math.min(owned(c),q),0);
  const colorNames=n=>{const c=catalog.cards[n];return c?decks.colors(c)+c.colors.map(x=>x[0].toUpperCase()+x.slice(1)).join(' · '):'';};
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
  let current='';
  const chosen=()=>packs().includes(current)?current:packs()[0];
  // The shop window: one set, large, with its best cards and everything needed to buy it.
  function shopWindow(code){
    const promo=code==='promo', [have,total]=progress(code), until=catalog.collect?.[code], price=packPrice(code), free=captain()?.packs||0;
    // The free pack has a line of its own; Buy 1, 5 and 10 share the next.
    const buttons=(free?'<button class="gold" data-buy="pack:'+code+'" data-free>Open free pack</button>':'')+'<div class="countRow">'+counts().map(n=>
      '<button data-buy="pack:'+code+'" data-count="'+n+'"'+(n===1&&!free&&balance()>=price?' class="gold"':'')+(balance()<price*n?' disabled':'')+
      '>Buy '+n+' · '+(price*n).toLocaleString()+'</button>').join('')+'</div>';
    return '<section class="shopWindow box" id="shopWindow" aria-labelledby="windowName"><div class="windowPack">'+wrapper(code)+'</div>'+
      '<div class="windowCards">'+best(code).map(n=>'<button data-inspect="'+n+'" aria-label="'+esc(catalog.cards[n].name)+', '+
        (rarityName[catalog.cards[n].rarity]||esc(catalog.cards[n].rarity))+'"><img src="/art/'+n+'" alt=""></button>').join('')+'</div>'+
      '<div class="windowInfo"><small>'+(promo?'Promo pack':esc(code))+(until?' · Collect until '+day(until):'')+'</small>'+
      '<h2 id="windowName">'+(promo?'Promos and extras':esc(setName(code)||code))+'</h2>'+
      '<label class="setMeter">'+have.toLocaleString()+' / '+total.toLocaleString()+' collected<progress value="'+have+'" max="'+total+'"></progress></label>'+
      '<div class="windowBuy">'+buttons+'</div>'+short(price,'one pack')+'</div>'+odds()+'</section>';
  }
  // A shelf tile is one button: it puts its set in the window.
  function tile(code){
    const promo=code==='promo', [have,total]=progress(code), name=promo?'Promos and extras':setName(code);
    return '<button class="packTile" data-window="'+code+'" aria-pressed="'+(code===chosen())+'" aria-label="'+esc((promo?'Promo':code)+
      (name?', '+name:'')+', '+have+' of '+total+' collected')+'">'+wrapper(code)+'<strong class="setName">'+(esc(name)||'&nbsp;')+'</strong>'+
      '<span class="tileCount">'+have.toLocaleString()+' / '+total.toLocaleString()+'</span></button>';
  }
  function choose(code){
    current=code;
    const box=$('#shopWindow');
    if(box) box.outerHTML=shopWindow(code);
    for(const t of document.querySelectorAll('.packTile')) t.setAttribute('aria-pressed',String(/** @type {HTMLElement} */(t).dataset.window===code));
    const shown=$('#shopWindow').getBoundingClientRect();
    if(shown.top<0||shown.bottom>innerHeight) $('#shopWindow').scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
  }
  const forSale=()=>catalog.formats.decks.filter(d=>catalog.shop.starters.includes(d.id));
  const deck=id=>forSale().find(d=>d.id===id);
  // The Leader large, three of its rarest cards fanned behind it.
  function fan(d){
    const behind=d.cards.map(r=>catalog.cards[r[0]]).filter(Boolean).sort(rank).slice(0,3);
    return '<span class="deckFan" aria-hidden="true">'+behind.map((c,i)=>'<img class="behind b'+i+'" loading="lazy" src="/thumb/'+c.number+'" alt="">').join('')+
      '<img class="lead" loading="lazy" src="/thumb/'+d.leader+'" alt=""></span>';
  }
  function deckBuy(d){
    return starterOwned(d)?'<b class="owned">'+icon('check')+'Owned</b>':'<span class="buyRow"><button data-buy="starter:'+esc(d.id)+'" '+
      (balance()<rules().starter.price?'disabled':'')+'>Buy · '+rules().starter.price.toLocaleString()+'</button>'+cash('starter:'+d.id)+'</span>';
  }
  // Each deck as a product; pressing it shows the whole list. Decks already owned follow the ones for sale, quieter.
  function starters(){
    const list=forSale(), mine=list.filter(starterOwned);
    return '<div class="starterShelf">'+[...list.filter(d=>!mine.includes(d)),...mine].map(d=>{
      const until=catalog.collect?.[d.id];
      return '<article class="starterBox'+(mine.includes(d)?' mine':'')+'"><button class="starterOpen" data-starter="'+esc(d.id)+'" aria-haspopup="dialog">'+
        fan(d)+'<span class="starterText"><small>'+esc(d.id)+(until?' · Collect until '+day(until):'')+'</small><strong>'+esc(d.name)+'</strong>'+
        '<span class="colors">'+colorNames(d.leader)+'</span><span>You have '+deckHave(d)+' of '+deckSize(d)+'</span></span></button>'+deckBuy(d)+'</article>';
    }).join('')+'</div>';
  }
  // The whole list before buying, with the same buttons.
  function starterSheet(id){
    const d=deck(id);
    if(!d) return;
    const rows=[[d.leader,1],...d.cards];
    sheet('<section class="storeSheet starterSheet"><div class="sheetHead"><small>'+esc(d.id)+' · Starter deck</small><h2 id="title">'+esc(d.name)+'</h2>'+
      '<p><span class="colors">'+colorNames(d.leader)+'</span> · You have '+deckHave(d)+' of '+deckSize(d)+'</p>'+deckBuy(d)+
      (starterOwned(d)?'':short(rules().starter.price,'this deck'))+'</div><ul class="deckFaces">'+rows.map(([n,q])=>
        '<li data-preview><img loading="lazy" src="/thumb/'+n+'" alt="'+esc(catalog.cards[n]?.name||n)+'"><b>×'+q+'</b>'+
        (owned(n)?'<small>You have '+Math.min(owned(n),q)+'</small>':'')+'</li>').join('')+'</ul></section>');
  }
  function table(){
    const s=rules().styles, mine=captain()?.styles||[];
    return '<div class="styleShop">'+['sleeve','mat'].map(kind=>'<section class="box '+kind+'Shop"><h2>'+(kind==='sleeve'?'Card sleeves':'Playmats')+
      '</h2><div class="styleGrid">'+s[kind].map((name,i)=>{
        const item=kind+':'+i, free=i<s.free, have=free||mine.includes(item);
        return '<article class="styleItem"><button class="styleLook" data-look="'+item+'" aria-haspopup="dialog" aria-label="Show the '+esc(name)+
          (kind==='sleeve'?' sleeve':' playmat')+' larger">'+sample(kind,i)+'</button><span>'+esc(name)+'<small>'+(free?'Included':have?'Yours':'&nbsp;')+'</small></span>'+
          styleBuy(item,have)+'</article>';
      }).join('')+'</div></section>').join('')+'</div>';
  }
  const sample=(kind,i)=>'<i class="sample '+kind+i+'">'+(kind==='sleeve'?icon(['helm','sail','star','wave','lamp','rose'][i]):'')+'</i>';
  const styleBuy=(item,have)=>have?'<a class="wear" href="#style">Wear</a>':'<span class="buyRow"><button data-buy="'+item+'" '+
    (balance()<rules().styles.price?'disabled':'')+'>Buy · '+rules().styles.price.toLocaleString()+'</button>'+cash(item)+'</span>';
  function lookSheet(item){
    const [kind,key]=item.split(':'), i=Number(key), s=rules().styles, name=s[kind][i];
    const have=i<s.free||(captain()?.styles||[]).includes(item);
    sheet('<section class="storeSheet lookSheet"><small>'+(kind==='sleeve'?'Card sleeve':'Playmat')+'</small><h2 id="title">'+esc(name)+'</h2>'+
      '<div class="lookBig '+kind+'">'+sample(kind,i)+'</div>'+styleBuy(item,have)+(have?'':short(s.price,'this '+(kind==='sleeve'?'sleeve':'playmat')))+'</section>');
  }
  // Sheets use the app's dialog; their buttons act like the page's.
  function sheet(html){
    show(html);
    const box=/** @type {HTMLElement} */($('#modal .storeSheet'));
    box.onclick=e=>act(e);
  }
  function heading(){
    const free=captain()?.packs||0;
    return '<div class="pageTitle storeHead"><h1>Store</h1><div class="purse" aria-live="polite"><strong>'+balance().toLocaleString()+
      '</strong><span>Berries'+(free?' · '+free+' free pack'+(free===1?'':'s'):'')+'</span></div></div>'+
      '<p class="storeNote">Berries are earned by playing: '+rules().match.completed+' for a finished match, '+rules().match.win+
      ' more for a win, and bounties.'+(captain()?.last?.picks?.length||captain()?.last?.packs?.length?' <a href="#opening">Your last '+(captain()?.last?.packs?.length?'packs':'pack')+' →</a>':'')+'</p>'+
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
      '<div id="storeBody">'+(section==='packs'?bundles()+shopWindow(chosen())+'<div class="packShelf" role="group" aria-label="Packs">'+packs().map(tile).join('')+'</div>':
        section==='starters'?starters():section==='orders'?orders():table())+'</div><p class="storeStatus" role="status"></p>';
    root.onclick=act;
  }
  async function act(e){
    const b=/** @type {HTMLButtonElement|null} */(/** @type {Element} */(e.target).closest('button'));
    if(!b) return;
    const d=b.dataset;
    if(d.section){section=d.section;page();return;}
    if(d.window){choose(d.window);return;}
    if(d.starter){starterSheet(d.starter);return;}
    if(d.look){lookSheet(d.look);return;}
    if(d.buy) await buy(d.buy,d.free!==undefined,b,Number(d.count||1));
    if(d.pay) await pay(d.pay,b);
    if(d.continue) await reopen(history?.find(o=>o.id===d.continue));
  }
  const status=text=>{const line=$('.storeStatus');if(line)line.textContent=text;};
  async function buy(item,free,button,count){
    const [kind,key]=item.split(':');
    const packName=key==='promo'?'promo':key;
    const label=kind==='pack'?(count>1?count+' '+packName+' packs':key==='promo'?'a promo pack':'one '+key+' pack'):kind==='starter'?'the '+key+' starter deck':
      'the '+rules().styles[kind][Number(key)]+(kind==='sleeve'?' sleeve':' playmat');
    const price=free?0:kind==='pack'?packPrice(key)*count:kind==='starter'?rules().starter.price:rules().styles.price;
    if(!await question(free?'Open '+label+' with a free pack?':'Buy '+label+' for '+amount(price)+'?',free?'Open':'Buy')) return;
    if(!button.isConnected) return;
    button.disabled=true;
    try{
      const reply=await harbor.change('buy',kind==='pack'&&!free?{item,count}:{item,free});
      if(dialog.open) dialog.close();
      if(reply.opened){recent=reply.opened;location.hash='opening';return;}
      if(location.hash==='#store'){page();status('Added to your table. Choose it in Customize.');}
    }catch(error){
      if(dialog.open) dialog.close();
      if(location.hash==='#store'){page();status(error.message);}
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
    if(dialog.open) dialog.close();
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
  // Which pack of a purchase is showing, so a reload comes back to it. Kept for this tab only.
  const place='grandline.opening.v1';
  function remember(pack,at){
    if(pack.id) try{sessionStorage.setItem(place,JSON.stringify({id:pack.id,at}));}catch{}
  }
  function resume(pack){
    try{const saved=JSON.parse(sessionStorage.getItem(place)||'null');return saved?.id===pack.id&&Number.isInteger(saved.at)?saved.at:0;}catch{return 0;}
  }
  // The packs just bought, or after a reload the last ones the host kept. One pack is the shape saved before several could be bought.
  function opening(){
    const pack=recent||captain()?.last;
    const list=pack?.packs?.length?pack.packs:pack?.picks?.length?[pack]:[];
    const root=$('#pageBody');
    if(!list.length){root.innerHTML='<div class="quiet"><h2>No pack to open</h2><a href="#store">Back to the store</a></div>';return;}
    showPack(pack,list,Math.min(resume(pack),list.length));
  }
  function title(pack,several){
    // A pack opened before the store has a name and no set.
    const named=pack.set&&setName(pack.set)?' · '+setName(pack.set):'';
    if(pack.kind==='starter') return pack.set+' starter deck'+named;
    if(pack.set==='promo') return several?several+' promo packs':'Promo pack';
    return (several?several+' '+pack.set+' packs':(pack.set||pack.name||'Last')+' pack')+named;
  }
  const fit=()=>document.documentElement.style.setProperty('--below',($('.mast')?.getBoundingClientRect().bottom||0)+'px');
  const note=(one,at)=>one.fresh?.[at]?'<b class="new">New</b>':one.berries?.[at]?'<b class="paid">+'+amount(one.berries[at])+'</b>':'<b></b>';
  const tally=list=>{
    const made=list.flatMap(p=>p.berries||[]).reduce((a,b)=>a+b,0), fresh=list.flatMap(p=>p.fresh||[]).filter(Boolean).length;
    return fresh+' new card'+(fresh===1?'':'s')+(made?' · +'+amount(made)+' from extra copies':'');
  };
  // One pack face down, turned one card at a time. Several packs go one after another, then a summary.
  function showPack(pack,list,at){
    if(at>=list.length) return summary(pack,list);
    remember(pack,at);
    const one=list[at], several=list.length>1;
    const root=$('#pageBody');
    const still=matchMedia('(prefers-reduced-motion: reduce)').matches||document.body.dataset.motion==='off';
    const sleeve=['sleeve0','sleeve1','sleeve2','sleeve3','sleeve4','sleeve5'][captain()?.sleeve||0];
    const shown=pack.kind==='starter'?[...new Set(one.picks)]:one.picks;
    const count=(several?'Pack '+(at+1)+' of '+list.length+' · ':'')+one.picks.length+' cards';
    root.innerHTML='<div class="unpack'+(still?' still':'')+'"><div class="openHead"><h1>'+esc(title(pack,0))+'</h1>'+
      '<p id="openTotal" role="status">'+count+'</p><div class="openTools"><button id="showAll" class="gold">Show all</button>'+
      (several?'<button id="nextPack">'+(at+1<list.length?'Next pack':'Summary')+'</button><button id="allPacks">All packs</button>':
        '<a id="doneOpening" class="button" href="#store">Done</a>')+'</div></div>'+
      '<div class="pullGrid'+(shown.length>12?' many':'')+'">'+shown.map((n,i)=>{
        const card=catalog.cards[n];
        // The note sits under the card, never on its printed name or numbers.
        return '<div class="pullCell"><button class="pull" data-pull="'+i+'" aria-label="Turn card '+(i+1)+' of '+shown.length+'">'+
          '<span class="back '+sleeve+'">'+icon('helm')+'</span><span class="front">'+thumb(n)+'</span>'+
          '<span class="sr" hidden>'+esc(card?.name||n)+'</span></button>'+note(one,one.picks.indexOf(n))+'</div>';
      }).join('')+'</div></div>';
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
    // Gold moves to the next useful step: every card is face up, so the next pack, or Done.
    function done(){
      $('#openTotal').textContent=(several?'Pack '+(at+1)+' of '+list.length+' · ':'')+tally([one]);
      $('#showAll').hidden=true;
      $('#showAll').classList.remove('gold');
      $(several?'#nextPack':'#doneOpening').classList.add('gold');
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
    $('#showAll').onclick=()=>{for(const b of document.querySelectorAll('.pull'))turn(b);/** @type {HTMLElement} */($('.openTools .gold')).focus();};
    if(several){
      $('#nextPack').onclick=()=>{showPack(pack,list,at+1);focusFirst();};
      $('#allPacks').onclick=()=>{summary(pack,list);$('#doneOpening').focus();};
    }
    if(still) $('#showAll').click();
    else /** @type {HTMLElement} */(grid.querySelector('.pull')).focus();
  }
  const focusFirst=()=>/** @type {HTMLElement|null} */(document.querySelector('.pull:not(.turned)')||document.querySelector('.openTools .gold'))?.focus();
  // Every pack of the purchase at once: what is new, and the Berries extra copies paid.
  function summary(pack,list){
    remember(pack,list.length);
    $('#pageBody').innerHTML='<div class="unpack summary"><div class="openHead"><h1>'+esc(title(pack,list.length))+'</h1>'+
      '<p id="openTotal" role="status">'+tally(list)+'</p><div class="openTools"><a id="doneOpening" class="button gold" href="#store">Done</a></div></div>'+
      '<div class="summaryGrid">'+list.map((one,p)=>one.picks.map((n,i)=>'<div class="sumCell"><button data-inspect="'+n+'" aria-label="'+
        esc((catalog.cards[n]?.name||n)+', pack '+(p+1))+'">'+thumb(n)+'</button>'+note(one,i)+'</div>').join('')).join('')+'</div></div>';
    fit();
    window.addEventListener('resize',fit);
  }
  function init(data){catalog=data;}
  const link=()=>harbor.profile?'<a class="packLink" href="#store">'+icon('chest')+' Store <b>'+balance().toLocaleString()+'</b></a>':
    '<a class="packLink" href="#store">'+icon('stack')+' Packs <b>'+crew.packs()+'</b></a>';
  return {init,page,opening,link,balance,rules:()=>catalog?.store,show:s=>{section=s;}};
})();
window.shop=shop;
