'use strict';
// The store. Berries are earned by playing; they buy set packs, starter decks, sleeves and playmats for a captain
// kept on the Mac. Pearls are bought with money and buy the same things; they show only while the host sells them
// or the captain holds some. A captain who lives in one browser has no store: every card is open, as before.
const shop=(()=>{
  let catalog=/** @type {any} */(null), section='packs', recent=/** @type {any} */(null);
  let newlyBought=false, cratesSeen=false;
  let history=/** @type {any[]|null} */(null), watching=0;
  const rules=()=>catalog.store;
  const captain=()=>harbor.profile?.captain;
  const balance=()=>captain()?.berries||0;
  const pearls=()=>captain()?.pearls||0;
  const amount=n=>n.toLocaleString()+' Berries';
  const pearlName=()=>rules().pearls.name;
  const inPearls=n=>n.toLocaleString()+' '+pearlName();
  // Money appears only when the host is set to test or live payments.
  const paying=()=>harbor.payments==='test'||harbor.payments==='live';
  // Pearls show while they can be bought or while the captain holds some, or owes some after a refund; otherwise nowhere.
  const pearling=()=>paying()||pearls()!==0;
  const money=cents=>new Intl.NumberFormat(undefined,{style:'currency',currency:rules().cash.currency.toUpperCase()}).format(cents/100);
  // What Pearls are worth in money, said beside every Pearl price.
  const worth=n=>money(Math.round(n*rules().pearls.worth.amount/rules().pearls.worth.pearls));
  const cashPrice=item=>{const kind=item.split(':')[0];return kind==='starter'?rules().cash.starter:kind==='bundle'?
    rules().cash.bundles.find(b=>'bundle:'+b.id===item)?.amount:rules().cash.style;};
  const cash=item=>paying()&&cashPrice(item)!=null?'<button class="cash" data-pay="'+esc(item)+'">'+icon('chest')+money(cashPrice(item))+'</button>':'';
  // A price in Pearls, or null when the item is not sold for Pearls. One switch takes every pack off sale for Pearls.
  const pearlPrice=(kind,key)=>{const p=rules().pearls;return kind==='pack'?(p.packs?p[key==='promo'?'promo':'pack']:null):kind==='starter'?p.starter:p.style;};
  // Two marks that differ in shape and colour: a gold ringed coin for Berries, a solid frost pearl for Pearls.
  const word=currency=>currency==='pearls'?pearlName():'Berries';
  const coin=currency=>icon(currency==='pearls'?'pearl':'coin').replace('<svg ','<svg class="'+(currency==='pearls'?'pearlMark':'berryMark')+'" ');
  const named=currency=>'<span class="unseen"> '+word(currency)+'</span>';
  // While two currencies show, a price button says its currency in words beside its mark.
  const priced=(n,currency)=>coin(currency)+n.toLocaleString()+' '+word(currency);
  const has=currency=>currency==='pearls'?pearls():balance();
  // A Berries button: "Buy · 300" while Pearls are hidden, as it always was; its mark, price and word once two currencies show.
  const berryButton=(item,price)=>'<button data-buy="'+esc(item)+'" '+(balance()<price?'disabled':'')+
    (pearling()?' aria-label="Buy for '+price.toLocaleString()+' Berries">'+priced(price,'berries'):'>Buy · '+price.toLocaleString())+'</button>';
  // A Pearl price beside a Berries one, for a starter deck or a style, when Pearls show.
  const pearlButton=item=>{
    const [kind,key]=item.split(':'), price=pearlPrice(kind,key);
    return pearling()&&price!=null?'<button class="pearlBuy" data-buy="'+esc(item)+'" data-currency="pearls"'+(pearls()<price?' disabled':'')+
      ' aria-label="Buy for '+price.toLocaleString()+' '+esc(pearlName())+'">'+priced(price,'pearls')+'</button>':'';
  };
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
  // For Pearls only how many are missing; while a refund is owed, that instead.
  const owed=()=>'<p class="storeShort pearlDebt">'+inPearls(-pearls())+' owed for a refunded purchase. '+pearlName()+' can’t be spent until it is made good.</p>';
  // While a debt is owed the line under the title says so, once; the buttons are off.
  const pearlShort=(price,what)=>!pearling()||price==null||pearls()<0?'':price>pearls()?
    '<p class="storeShort">'+inPearls(price-pearls())+' short of '+what+'.</p>':'';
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
    const w=rules().posters;
    return '<details class="odds"><summary>What’s in a pack</summary><div class="oddsBody">'+
      rows(['Cards','Rarity'],p.slots.map(s=>[s.count,part(s.odds)]),'slots',p.size+' different cards from one set')+
      rows(['An extra copy of a','turns into'],Object.entries(rules().convert).map(([r,b])=>[rarityName[r],amount(b)]),'extras','Copies past what a deck holds')+
      rows(['Wanted poster','Chance in a set pack'],Object.entries(w.pack).map(([r,n])=>[rarityName[r],'1 in '+n]),'posterOdds','A poster beside the cards')+
      '<p>'+names(p.missingFirst)+' cards favor ones you don’t have yet. A set without a rarity uses the next lower one. '+
      'A deck holds 4 copies of most cards and 1 of a Leader; a copy past that turns into Berries'+(pearling()?', or into '+pearlName()+' for a pack bought with them':'')+
      '. The promo pack holds '+rules().promo.size+' cards that no set pack or starter deck sells.</p>'+
      '<p>A set pack may hold one Wanted poster beside its '+p.size+' cards. Every '+w.every+' set packs you open, free ones too, give '+
      posterList(w.give)+' poster; every '+ordinal(w.upgrade.every)+' time the '+rarityName[w.upgrade.from]+' is a '+rarityName[w.upgrade.to]+
      '. A poster turns into any card of its rarity you choose, from the card’s close-up in your collection; Leaders and promo cards take a Rare poster. '+
      'Promo packs and starter decks bring no posters.</p></div></details>';
  }
  const ordinal=n=>['first','second','third','fourth','fifth','sixth','seventh','eighth','ninth','tenth'][n-1]||n+'th';
  const article=r=>(/^[AEIOU]/.test(rarityName[r])?'an ':'a ')+rarityName[r];
  const posterList=list=>list.map(article).join(', ').replace(/, ([^,]*)$/,' and $1');
  // The lines under the buying controls travel together, so a phone's grid places them as one.
  const notes=html=>html?'<div class="windowNotes">'+html+'</div>':'';
  // Wanted posters held, and how far the counter is: one small line in the shop window.
  function posterLine(){
    const w=rules().posters, held=captain()?.posters||{}, have=w.rarities.filter(r=>held[r]>0);
    const toward=(captain()?.packsOpened||0)%w.every;
    return '<p class="posterLine">'+icon('poster')+'<span>'+(have.length?'Wanted posters: '+have.map(r=>held[r]+' '+rarityName[r]).join(', '):'No Wanted posters yet')+
      ' · '+toward+' of '+w.every+' packs to the next posters</span></p>';
  }
  const setName=code=>catalog.shop.names?.[code]||'';
  let current='';
  const chosen=()=>packs().includes(current)?current:packs()[0];
  // The shop window: one set, large, with its best cards and everything needed to buy it.
  function shopWindow(code){
    const promo=code==='promo', [have,total]=progress(code), until=catalog.collect?.[code], price=packPrice(code), free=captain()?.packs||0;
    const pearlEach=pearling()?pearlPrice('pack',code):null;
    // The free pack has a line of its own; Buy 1, 5 and 10 share the next, and Pearls have a line of their own below.
    // With two currencies each line starts with its icon, and every button names its currency for screen readers.
    const row=(currency,each)=>'<div class="countRow'+(currency==='pearls'?' pearlRow':'')+'"'+(pearling()?' role="group" aria-label="'+esc(word(currency))+'">'+
      '<span class="rowCoin '+currency+'">'+coin(currency)+'<b aria-hidden="true">'+esc(word(currency))+'</b></span>':'>')+counts().map(n=>
      '<button data-buy="pack:'+code+'" data-count="'+n+'"'+(currency==='pearls'?' data-currency="pearls"':'')+
      (currency==='berries'&&n===1&&!free&&balance()>=price?' class="gold"':'')+(has(currency)<each*n?' disabled':'')+
      '>Buy '+n+' · '+(each*n).toLocaleString()+(pearling()?named(currency):'')+'</button>').join('')+'</div>';
    const buttons=(free?'<button class="gold" data-buy="pack:'+code+'" data-free>Open free pack</button>':'')+row('berries',price)+
      (pearlEach!=null?row('pearls',pearlEach):'');
    return '<section class="shopWindow box" id="shopWindow" aria-labelledby="windowName"><div class="windowPack">'+wrapper(code)+'</div>'+
      '<div class="windowCards">'+best(code).map(n=>'<button data-inspect="'+n+'" aria-label="'+esc(catalog.cards[n].name)+', '+
        (rarityName[catalog.cards[n].rarity]||esc(catalog.cards[n].rarity))+'"><img src="/art/'+n+'" alt=""></button>').join('')+'</div>'+
      '<div class="windowInfo"><small>'+(promo?'Promo pack':esc(code))+(until?' · Collect until '+day(until):'')+'</small>'+
      '<h2 id="windowName">'+(promo?'Promos and extras':esc(setName(code)||code))+'</h2>'+
      '<label class="setMeter">'+have.toLocaleString()+' / '+total.toLocaleString()+' collected<progress value="'+have+'" max="'+total+'"></progress></label>'+
      '<div class="windowBuy">'+buttons+'</div>'+notes(short(price,'one pack')+pearlShort(pearlEach,'one pack')+(promo?'':posterLine()))+'</div>'+odds()+'</section>';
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
    return starterOwned(d)?'<b class="owned">'+icon('check')+'Owned</b>':'<span class="buyRow">'+berryButton('starter:'+d.id,rules().starter.price)+pearlButton('starter:'+d.id)+cash('starter:'+d.id)+'</span>';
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
      (starterOwned(d)?'':short(rules().starter.price,'this deck')+pearlShort(pearlPrice('starter',d.id),'this deck'))+'</div><ul class="deckFaces">'+rows.map(([n,q])=>
        '<li data-preview><img loading="lazy" src="/thumb/'+n+'" alt="'+esc(catalog.cards[n]?.name||n)+'"><b>×'+q+'</b>'+
        (owned(n)?'<small>You have '+Math.min(owned(n),q)+'</small>':'')+'</li>').join('')+'</ul></section>');
  }
  function table(){
    const s=rules().styles, mine=captain()?.styles||[];
    return '<div class="styleShop">'+['sleeve','mat'].map(kind=>'<section class="box '+kind+'Shop"><h2>'+(kind==='sleeve'?'Card sleeves':'Playmats')+
      '</h2>'+(kind==='mat'?crew.matNote:'')+'<div class="styleGrid">'+s[kind].map((name,i)=>{
        const item=kind+':'+i, free=i<s.free, have=free||mine.includes(item);
        return '<article class="styleItem"><button class="styleLook" data-look="'+item+'" aria-haspopup="dialog" aria-label="Show the '+esc(name)+
          (kind==='sleeve'?' sleeve':' playmat')+' larger">'+sample(kind,i)+'</button><span>'+esc(name)+'<small>'+(free?'Included':have?'Yours':'&nbsp;')+'</small></span>'+
          styleBuy(item,have)+'</article>';
      }).join('')+'</div></section>').join('')+'</div>';
  }
  const sample=(kind,i)=>'<i class="sample '+kind+i+'">'+(kind==='sleeve'?icon(['helm','sail','star','wave','lamp','rose'][i]):seas.view(crew.sky(),i))+'</i>';
  const styleBuy=(item,have)=>have?'<a class="wear" href="#style">Wear</a>':'<span class="buyRow">'+berryButton(item,rules().styles.price)+pearlButton(item)+cash(item)+'</span>';
  function lookSheet(item){
    const [kind,key]=item.split(':'), i=Number(key), s=rules().styles, name=s[kind][i];
    const have=i<s.free||(captain()?.styles||[]).includes(item);
    sheet('<section class="storeSheet lookSheet"><small>'+(kind==='sleeve'?'Card sleeve':'Playmat')+'</small><h2 id="title">'+esc(name)+'</h2>'+
      '<div class="lookBig '+kind+'">'+sample(kind,i)+'</div>'+(kind==='mat'?crew.matNote:'')+styleBuy(item,have)+(have?'':short(s.price,'this '+(kind==='sleeve'?'sleeve':'playmat'))+
      pearlShort(pearlPrice(kind,key),'this '+(kind==='sleeve'?'sleeve':'playmat')))+'</section>');
    seas.hang(dialog);
  }
  // Sheets use the app's dialog; their buttons act like the page's.
  function sheet(html){
    show(html);
    const box=/** @type {HTMLElement} */($('#modal .storeSheet'));
    box.onclick=e=>act(e);
  }
  function heading(){
    const free=captain()?.packs||0;
    // Both balances, each with its icon; Pearls only while they show at all.
    const pearl=pearling()?'<span class="pearlPurse">'+coin('pearls')+'<strong>'+pearls().toLocaleString()+'</strong><span>'+esc(pearlName())+'</span></span>':'';
    return '<div class="pageTitle storeHead"><h1>Store</h1><div class="purse'+(pearl?' two':'')+'" aria-live="polite">'+
      (pearl?coin('berries'):'')+'<strong>'+balance().toLocaleString()+
      '</strong><span>Berries'+(free?' · '+free+' free pack'+(free===1?'':'s'):'')+'</span>'+pearl+'</div></div>'+
      '<p class="storeNote">'+(catalog.trial?'A win pays '+(rules().match.completed+rules().match.win)+' Berries, a loss '+rules().match.completed/2+'. A rival you have beaten before pays half.':'Berries are earned by playing: '+rules().match.completed+' for a finished match, '+rules().match.win+
      ' more for a win, and bounties.')+(captain()?.last?.picks?.length||captain()?.last?.packs?.length?' <a href="#opening">Your last '+(captain()?.last?.packs?.length?'packs':'pack')+' →</a>':'')+'</p>'+
      (pearls()<0?owed():'')+
      (harbor.payments==='test'?'<p class="testPay">'+icon('chest')+'Test payments: prices in money are for trying the store. No real card is charged.</p>':'');
  }
  // Pearls sold for money, each bundle with its price as the button, and what Pearls are worth. Only while the host sells them.
  function bundles(){
    const list=rules().cash.bundles||[], w=rules().pearls.worth;
    return '<p class="pearlRate">'+coin('pearls')+inPearls(w.pearls)+' cost about '+money(w.amount)+'.</p><div class="bundleList">'+list.map(b=>
      '<article class="box bundleRow"><h3>'+coin('pearls')+inPearls(b.pearls)+'</h3><span class="buyRow">'+cash('bundle:'+b.id)+'</span></article>').join('')+'</div>';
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
      const before=JSON.stringify(history), revision=harbor.profile?.revision;
      history=reply.orders;
      // A delivery or refund changes the balances, so the page is drawn again once the captain is read in.
      if(history.some(o=>o.state==='delivered'||o.state==='refunded')) await harbor.refresh();
      if(mine!==watching) return;
      if(location.hash==='#store'&&(before!==JSON.stringify(history)||harbor.profile?.revision!==revision)) render();
      if(history.some(o=>o.state==='waiting'||o.state==='created')&&location.hash==='#store') setTimeout(()=>{if(mine===watching)follow();},3000);
    }catch{}
  }
  function page(open){
    if(open) section=open;
    if(harbor.profile) follow();
    render();
  }
  // A crate holds six cards of one crew's colour that work with its Leader (trial.py). Only the early test sells them.
  function crates(){
    const leads=[...new Set([...decks.saved().map(d=>d.deck.leader),...Object.keys(harbor.profile?.mastery||{}),...catalog.trial.decks.map(id=>catalog.formats.decks.find(d=>d.id===id).leader)])];
    return '<p class="cratesNote">Six cards that suit one Leader, the last one Rare or better, new ones first. A set pack is cheaper and wider: every colour, and posters now and then.</p><div class="crates">'+leads.map(n=>
      '<article class="box">'+thumb(n)+'<div><h3>'+esc(catalog.cards[n].name).replace(/(\.|&quot;|&#34;|&#39;)/g,'$1<wbr>')+'</h3><small>'+decks.colors(catalog.cards[n])+esc(catalog.cards[n].colors.join(' / '))+'</small>'+berryButton('crate:'+n,catalog.trial.crate)+'</div></article>').join('')+'</div>';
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
    if(section==='pearls'&&!paying()) section='packs';
    if(catalog.trial&&!cratesSeen){cratesSeen=true;section='crates';}
    root.innerHTML=heading()+'<div class="crewTabs storeTabs" role="group" aria-label="Store sections">'+
      [...(catalog.trial?[['crates','Crew crates']]:[]),['packs','Packs'],['starters','Starter decks'],['table','Table'],...(paying()?[['pearls',pearlName()]]:[]),...(paying()||history?.length?[['orders','Orders']]:[])].map(([id,label])=>
        '<button data-section="'+id+'" aria-pressed="'+(section===id)+'">'+label+'</button>').join('')+'</div>'+
      '<div id="storeBody">'+(section==='packs'?shopWindow(chosen())+'<div class="packShelf" role="group" aria-label="Packs">'+packs().map(tile).join('')+'</div>':
        section==='crates'?crates():section==='starters'?starters():section==='orders'?orders():section==='pearls'&&paying()?bundles():table())+'</div><p class="storeStatus" role="status"></p>';
    root.onclick=act;
    seas.hang(root);
    // The tab bar scrolls inside itself on a narrow screen; the chosen tab stays in view.
    const bar=$('.storeTabs'), on=/** @type {HTMLElement|null} */(document.querySelector('.storeTabs [aria-pressed=true]'));
    if(bar&&on&&(on.offsetLeft+on.offsetWidth>bar.scrollLeft+bar.clientWidth||on.offsetLeft<bar.scrollLeft)) bar.scrollLeft=on.offsetLeft-8;
  }
  async function act(e){
    const b=/** @type {HTMLButtonElement|null} */(/** @type {Element} */(e.target).closest('button'));
    if(!b) return;
    const d=b.dataset;
    if(d.section){section=d.section;page();return;}
    if(d.window){choose(d.window);return;}
    if(d.starter){starterSheet(d.starter);return;}
    if(d.look){lookSheet(d.look);return;}
    if(d.buy) await buy(d.buy,d.free!==undefined,b,Number(d.count||1),d.currency==='pearls'?'pearls':'berries');
    if(d.pay) await pay(d.pay,b);
    if(d.continue) await reopen(history?.find(o=>o.id===d.continue));
  }
  const status=text=>{const line=$('.storeStatus');if(line)line.textContent=text;};
  async function buy(item,free,button,count,currency){
    const [kind,key]=item.split(':');
    const packName=key==='promo'?'promo':key;
    const label=kind==='crate'?'a crate for '+catalog.cards[key].name:kind==='pack'?(count>1?count+' '+packName+' packs':key==='promo'?'a promo pack':'one '+key+' pack'):kind==='starter'?'the '+key+' starter deck':
      'the '+rules().styles[kind][Number(key)]+(kind==='sleeve'?' sleeve':' playmat');
    const pearl=currency==='pearls';
    const each=pearl?pearlPrice(kind,key):kind==='crate'?catalog.trial.crate:kind==='pack'?packPrice(key):kind==='starter'?rules().starter.price:rules().styles.price;
    const price=free?0:each*(kind==='pack'?count:1);
    // A Pearl price is always said with what it is worth in money.
    const cost=pearl?inPearls(price)+', about '+worth(price):amount(price);
    if(!await question(free?'Open '+label+' with a free pack?':'Buy '+label+' for '+cost+'?',free?'Open':'Buy')) return;
    if(!button.isConnected) return;
    button.disabled=true;
    try{
      // A Berries purchase sends no currency, as pages did before Pearls.
      const reply=await harbor.change('buy',{item,...(kind==='pack'&&!free?{count}:{free}),...(pearl?{currency:'pearls'}:{})});
      if(dialog.open) dialog.close();
      if(reply.opened){recent=reply.opened;newlyBought=true;location.hash='opening';return;}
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
    const bundle=rules().cash.bundles.find(b=>b.id===key);
    const label=kind==='starter'?'the '+key+' starter deck':kind==='bundle'?inPearls(bundle?.pearls||0):'the '+rules().styles[kind][Number(key)]+(kind==='sleeve'?' sleeve':' playmat');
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
    if(pack.event){pack.event.seen(at);return;}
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
    showPack(pack,list,Math.max(0,Math.min(resume(pack),list.length)),newlyBought);
    newlyBought=false;
  }
  function title(pack,several){
    // A pack opened before the store has a name and no set.
    const named=pack.set&&setName(pack.set)?' · '+setName(pack.set):'';
    if(pack.name==='Crew crate') return 'Crew crate · '+(catalog.cards[pack.set]?.name||pack.set);
    if(pack.kind==='starter') return pack.set+' starter deck'+named;
    if(pack.set==='promo') return several?several+' promo packs':'Promo pack';
    return (several?several+' '+pack.set+' packs':(pack.set||pack.name||'Last')+' pack')+named;
  }
  const fit=()=>document.documentElement.style.setProperty('--below',($('.mast')?.getBoundingClientRect().bottom||0)+'px');
  // Extra copies pay in the currency the pack was bought with.
  const note=(one,at)=>one.fresh?.[at]?'<b class="new">New</b>':one.berries?.[at]?'<b class="paid">+'+amount(one.berries[at])+'</b>':
    one.pearls?.[at]?'<b class="paid">+'+inPearls(one.pearls[at])+'</b>':'<b></b>';
  const tally=list=>{
    const sum=key=>list.flatMap(p=>p[key]||[]).reduce((a,b)=>a+b,0), fresh=list.flatMap(p=>p.fresh||[]).filter(Boolean).length;
    const made=sum('berries'), paid=sum('pearls');
    return fresh+' new card'+(fresh===1?'':'s')+(made?' · +'+amount(made)+' from extra copies':'')+(paid?' · +'+inPearls(paid)+' from extra copies':'');
  };
  // Posters a purchase brought, named below the cards: those found in packs, and those the counter gave.
  // "Wanted posters found: 2 Common, Super Rare · For every 6 packs: Uncommon, Rare. Use them from a card’s close-up."
  function posterNews(list){
    const found=list.flatMap(p=>p.found||[]), given=list.flatMap(p=>p.earned||[]), every=rules().posters.every;
    const told=all=>rules().posters.rarities.filter(r=>all.includes(r)).map(r=>{const n=all.filter(x=>x===r).length;return (n>1?n+' ':'')+rarityName[r];}).join(', ');
    const parts=[...(found.length?['Wanted poster'+(found.length>1?'s':'')+' found: '+told(found)]:[]),
      ...(given.length?[(found.length?'For every ':'Wanted posters for every ')+every+' packs: '+told(given)]:[])];
    return parts.length?'<p class="posterNews">'+icon('poster')+'<span>'+parts.join(' · ')+'. Use '+(found.length+given.length>1?'them':'it')+
      ' from a card’s close-up.</span></p>':'';
  }
  // One pack face down, turned one card at a time. Several packs go one after another, then a summary.
  // The purchase is already settled. This sequence only handles the printed backs and wrapper.
  function unwrap(grid,pack){
    if(pack.kind==='starter'||!pack.set)return;
    const quick=document.body.dataset.motion==='quick';
    const packet=document.createElement('div');
    packet.className='sealedPack';
    packet.setAttribute('aria-hidden','true');
    packet.innerHTML='<div>'+wrapper(pack.set,true)+'</div><div>'+wrapper(pack.set,true)+'</div>';
    grid.append(packet);
    const origin=packet.getBoundingClientRect();
    const flights=[...grid.querySelectorAll('.pull')].map(card=>[card,card.getBoundingClientRect()]);
    const anim=[];
    for(const [i,[card,box]] of flights.entries()){
      const x=origin.left+origin.width/2-box.left-box.width/2,y=origin.top+origin.height/2-box.top-box.height/2;
      anim.push(card.querySelector('.back').animate([
        {transform:'translate('+x+'px,'+y+'px) scale(.6) rotate(-9deg)',opacity:0},
        {opacity:1,offset:.24},
        {transform:'translateY(-4px) rotate(1deg)',offset:.83},
        {transform:'none',opacity:1}
      ],{duration:quick?185:370,delay:(quick ? .5 : 1)*(310+i*28),fill:'backwards',easing:'cubic-bezier(.22,.72,.24,1)'}));
    }
    audioDeck.cue('unwrap');
    const root=grid.closest('.unpack');
    function clear(){
      for(const a of anim)a.cancel();
      packet.remove();
      for(const e of ['pointerdown','keydown','focusin'])root.removeEventListener(e,clear,true);
      window.removeEventListener('resize',clear);
    }
    // No reveal waits on the animation. Keyboard, touch and pointer can interrupt the deal.
    for(const e of ['pointerdown','keydown','focusin'])root.addEventListener(e,clear,true);
    window.addEventListener('resize',clear);
    Promise.allSettled(anim.map(a=>a.finished)).then(clear);
  }
  // One copy per number in the gallery. Keep the underlying purchase and its order untouched.
  function showcase(list,event=null){
    const hits=[...new Set(list.flatMap(p=>p.picks))].map(n=>catalog.cards[n]).filter(Boolean).sort(rank);
    if(!hits.length)return;
    let current=0;
    show('<section class="showcase"><div id="showPrint"></div><div class="showInfo"><small>Pack highlights</small>'+
      '<h2 id="title"></h2><p id="showRarity"></p><p id="showOwned"></p><div class="showSelect">'+
      '<button id="showPrev" aria-label="Previous pull">‹</button><output id="showIndex"></output><button id="showNext" aria-label="Next pull">›</button></div>'+
      '<a id="inBinder" href="#collection">View last pull →</a></div></section>');
    function paint(){
      const c=hits[current];
      $('#showPrint').innerHTML='<img alt="" src="/art/'+esc(c.number)+'">';
      $('#showPrint').dataset.rarity=c.rarity;
      $('#title').textContent=c.name;
      $('#showRarity').textContent=(rarityName[c.rarity]||c.rarity)+' · '+c.number;
      const fresh=list.some(p=>p.picks.some((n,i)=>n===c.number&&p.fresh?.[i]));
      const pulled=list.flatMap(p=>p.picks).filter(n=>n===c.number).length;
      $('#showOwned').textContent=event?(pulled===1?'1 copy':pulled+' copies')+' in these packs':(fresh?'New to your collection · ':'')+crew.count(c.number)+' owned';
      $('#showIndex').textContent=(current+1)+' / '+hits.length;
    }
    const art=$('#showPrint');
    art.onpointermove=e=>{
      if(e.pointerType==='touch'||!motion.active())return;
      const r=art.getBoundingClientRect();
      const x=(e.clientX-r.left)/r.width,y=(e.clientY-r.top)/r.height;
      art.style.setProperty('--shine',Math.round(x*100)+'%');
      art.style.transform='perspective(900px) rotateY('+((x-.5)*14)+'deg) rotateX('+((.5-y)*10)+'deg)';
    };
    art.onpointerleave=()=>{art.style.transform='';art.style.removeProperty('--shine');};
    const step=delta=>{current=(current+delta+hits.length)%hits.length;paint();};
    let startX=null;
    art.onpointerdown=e=>{if(e.isPrimary){startX=e.clientX;art.setPointerCapture(e.pointerId);}};
    art.onpointerup=e=>{
      if(e.isPrimary&&startX!==null&&Math.abs(e.clientX-startX)>42)step(e.clientX<startX?1:-1);
      startX=null;
    };
    art.onpointercancel=()=>{startX=null;};
    $('#showPrev').onclick=()=>step(-1);
    $('#showNext').onclick=()=>step(1);
    $('#inBinder').hidden=!!event;
    $('#inBinder').onclick=()=>{dialog.close();hub.lastPull();};
    $('.showcase').onkeydown=e=>{
      if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();step(e.key==='ArrowRight'?1:-1);}
    };
    paint();$('#showNext').focus();
  }
  function showPack(pack,list,at,deal=false){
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
      }).join('')+'</div>'+posterNews([one])+'</div>';
    fit();
    window.addEventListener('resize',fit);
    const turn=(b,individual=false)=>{
      if(b.classList.contains('turned')) return;
      b.classList.add('turned');
      // Only a turned card can be read up close; before that its face stays hidden.
      b.dataset.inspect=shown[Number(b.dataset.pull)];
      // Do not signal rarity while a card is face down, even to a screen reader.
      const rarity=catalog.cards[b.dataset.inspect]?.rarity;
      if(rarity)b.dataset.rarity=rarity;
      const foil=rarity==='SR'||rarity==='SEC';
      if(individual&&!foil)audioDeck.cue('flip');
      if(foil){
        b.dataset.foil=rarity;
        if(individual)audioDeck.cue('foil');
      }
      b.setAttribute('aria-label',[(b.querySelector('.sr')?.textContent||''),rarityName[rarity],
        b.nextElementSibling?.textContent||(pack.event?'':'already in your collection')].filter(Boolean).join(' · '));
      const left=[...document.querySelectorAll('.pull:not(.turned)')];
      if(!left.length) done();
      return left[0];
    };
    // Gold moves to the next useful step: every card is face up, so the next pack, or Done.
    function done(){
      $('#openTotal').textContent=pack.event?count:(several?'Pack '+(at+1)+' of '+list.length+' · ':'')+tally([one]);
      document.querySelector('.posterNews')?.classList.add('shown');
      $('#showAll').hidden=true;
      if(pack.kind!=='starter'){
        $('#showAll').insertAdjacentHTML('afterend','<button id="highlights">Highlights</button>');
        $('#highlights').onclick=()=>showcase([one],pack.event);
      }
      $('#showAll').classList.remove('gold');
      $(several?'#nextPack':'#doneOpening').classList.add('gold');
    }
    const grid=$('.pullGrid');
    grid.onclick=e=>{
      const b=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest('.pull'));
      if(!b) return;
      if(b.classList.contains('turned')) return;
      e.stopPropagation();
      const next=/** @type {HTMLElement|undefined} */(turn(b,true));
      if(next&&document.activeElement===b) next.focus();
    };
    $('#showAll').onclick=()=>{
      const rest=/** @type {HTMLElement[]} */([...grid.querySelectorAll('.pull:not(.turned)')]);
      for(const [i,b] of rest.entries()){
        if(!still)b.style.setProperty('--deal',String(i));
        turn(b);
      }
      if(!still&&rest.some(b=>b.dataset.foil))audioDeck.cue('foil');
      /** @type {HTMLElement} */($('.openTools .gold')).focus();
    };
    if(several){
      $('#nextPack').onclick=()=>{showPack(pack,list,at+1,true);focusFirst();};
      $('#allPacks').onclick=()=>{summary(pack,list);$('#doneOpening').focus();};
    }
    if(still) $('#showAll').click();
    else {
      grid.querySelector('.pull').focus({preventScroll:true});
      if(deal)unwrap(grid,pack);
    }
  }
  const focusFirst=()=>/** @type {HTMLElement|null} */(document.querySelector('.pull:not(.turned)')||document.querySelector('.openTools .gold'))?.focus();
  // Every pack of the purchase at once: what is new, and the Berries extra copies paid.
  function summary(pack,list){
    remember(pack,list.length);
    $('#pageBody').innerHTML='<div class="unpack summary"><div class="openHead"><h1>'+esc(title(pack,list.length))+'</h1>'+
      '<p id="openTotal" role="status">'+(pack.event?list.flatMap(p=>p.picks).length+' cards':tally(list))+'</p><div class="openTools"><button id="highlights">Highlights</button>'+
      (pack.event?'<button id="doneOpening" class="gold">'+esc(pack.event.next)+'</button>':'<a id="doneOpening" class="button gold" href="#store">Done</a>')+'</div></div>'+
      '<div class="summaryGrid">'+list.map((one,p)=>one.picks.map((n,i)=>'<div class="sumCell"><button data-inspect="'+n+'" aria-label="'+
        esc((catalog.cards[n]?.name||n)+', pack '+(p+1))+'">'+thumb(n)+'</button>'+note(one,i)+'</div>').join('')).join('')+'</div>'+
      posterNews(list).replace('class="posterNews"','class="posterNews shown"')+'</div>';
    $('#highlights').onclick=()=>showcase(list,pack.event);
    if(pack.event)$('#doneOpening').onclick=pack.event.done;
    fit();
    window.addEventListener('resize',fit);
  }
  // The poster rarity that turns into a card, as the host decides it: its own, or Rare for a Leader or a promo card.
  function posterRarity(c){
    const w=rules().posters, own=c.category==='leader'?'L':c.rarity, r=w.for[own]||own;
    return w.rarities.includes(r)?r:null;
  }
  // One line and one button in a card's close-up, only while a poster can turn into it.
  function posterOffer(n){
    const c=catalog?.cards[n];
    if(!harbor.profile||!c) return '';
    const r=posterRarity(c), held=r?captain()?.posters?.[r]||0:0, most=c.category==='leader'?1:c.copy_limit??50;
    if(!held||owned(n)>=most) return '';
    return '<p class="posterUse">'+icon('poster')+'<span>A Wanted poster can become this card · you have '+held+' '+rarityName[r]+'</span></p>'+
      '<button data-poster="'+esc(n)+'">Use a '+rarityName[r]+' poster</button>';
  }
  async function usePoster(n){
    const c=catalog.cards[n], r=posterRarity(c);
    if(!r||!await question('Use a '+rarityName[r]+' poster for '+c.name+'? It becomes one copy of this card.','Use')) return false;
    await harbor.change('poster',{card:n});
    return true;
  }
  function init(data){catalog=data;}
  const link=()=>harbor.profile?'<a class="packLink" href="#store">'+icon('chest')+' Store <b>'+balance().toLocaleString()+'</b></a>':
    '<a class="packLink" href="#store">'+icon('stack')+' Packs <b>'+crew.packs()+'</b></a>';
  function forSet(code){
    if(packs().includes(code)){current=code;section='packs';}
  }
  // An event's packs, opened like bought ones: event.seen hears which pack is showing, event.done ends the summary. Nothing is added
  // to the collection, so nothing is said about it.
  const unpack=(pack,list,at)=>{showPack(pack,list,at,true);};
  return {init,page,opening,unpack,showcase,link,balance,forSet,posterOffer,usePoster,pearling:()=>!!catalog&&!!harbor.profile&&pearling(),pearls,
    rules:()=>catalog?.store,show:s=>{section=s;}};
})();
window.shop=shop;
