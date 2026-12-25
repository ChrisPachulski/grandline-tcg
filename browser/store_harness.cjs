// Shared by the test_store_*.cjs files: the store, Berries, set packs opened face down, starter decks, the binder,
// owned cards in the deck builder, sleeves and playmats. Each scenario starts its own host in a temporary folder and
// removes it after.
const {chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const {once}=require('node:events');
const {cpSync,mkdtempSync,readFileSync,rmSync,writeFileSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized}=require('./settle.cjs');

async function serve(args,home,extra={}){
  const server=spawn('python3',['-Bu',...args],{env:{...process.env,HOME:home,...extra}});
  server.stderr.pipe(process.stderr);
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0].replace(/\/$/,'');
  return {server,url};
}

// A native dialog shows nothing in the Mac app; every question is asked in the page.
function watch(page,errors){
  page.setDefaultTimeout(10000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
}

async function reply(page,yes){
  const box=page.locator('dialog#question[open]');
  await box.waitFor();
  const text=await box.locator('p').textContent();
  await box.locator(yes?'[value=yes]':'[value=no]').click();
  await box.waitFor({state:'detached'});
  return text;
}

// Berries written beside the running host, as the Python tests do; a change made after it shows them.
function give(home,amount){
  const done=spawnSync('python3',['-B','-c','import sys\nsys.path.insert(0, sys.argv[1])\nfrom pathlib import Path\nfrom test_store import give_berries\n'+
    'give_berries(Path(sys.argv[2]), int(sys.argv[3]))',__dirname,home,String(amount)],{env:{...process.env,HOME:home},cwd:__dirname,encoding:'utf8'});
  assert.equal(done.status,0,done.stderr);
}

// Nothing on the opening screen leaves the window: no page scroll, every card inside it.
async function fits(page,label){
  const m=await page.evaluate(()=>{
    const last=[...document.querySelectorAll('.pullCell')].map(c=>c.getBoundingClientRect());
    return {scroll:document.documentElement.scrollHeight,wide:document.documentElement.scrollWidth,h:innerHeight,w:innerWidth,
      bottom:Math.max(...last.map(r=>r.bottom)),right:Math.max(...last.map(r=>r.right)),top:Math.min(...last.map(r=>r.top))};
  });
  assert(m.scroll<=m.h&&m.wide<=m.w,label+': page scrolls '+JSON.stringify(m));
  assert(m.bottom<=m.h+.5&&m.right<=m.w+.5&&m.top>=0,label+': a card is cut off '+JSON.stringify(m));
}

// The shop window's controls: the free pack on its own line, Buy 1, 5 and 10 on one line, each label whole and 44px tall.
async function controls(page,label){
  const m=await page.evaluate(()=>{
    const box=b=>{const r=b.getBoundingClientRect();return {top:Math.round(r.top),bottom:r.bottom,h:r.height,whole:b.scrollWidth<=b.clientWidth+1,right:r.right};};
    return {free:[...document.querySelectorAll('.windowBuy [data-free]')].map(box),counts:[...document.querySelectorAll('.windowBuy [data-count]')].map(box),
      bar:document.querySelector('.windowInfo progress').getBoundingClientRect().width,meter:document.querySelector('.windowInfo .setMeter').getBoundingClientRect().width,
      window:document.querySelector('#shopWindow').getBoundingClientRect().right};
  });
  assert.equal(new Set(m.counts.map(c=>c.top)).size,1,label+': Buy 1, 5 and 10 are not on one line '+JSON.stringify(m.counts));
  assert(m.counts.every(c=>c.whole&&c.h>=44&&c.right<=m.window),label+': a count button is cut, short or outside the window '+JSON.stringify(m.counts));
  if(m.free.length) assert(m.free[0].bottom<=m.counts[0].top,label+': the free pack shares a line with the counts');
  assert(m.bar>=Math.min(m.meter,320)-1&&m.bar>100,label+': the progress bar is '+m.bar+'px in a '+m.meter+'px label');
  return m;
}

// Names from joint boosters and a name written in store.json, whole on the shelf and in the window.
const JOINT={"OP-14":"The Azure Sea’s Seven","OP-15":"Adventure on Kami's Island","EB-04":"Egghead Crisis"};
async function storeNames(page,label){
  for(const [code,name] of Object.entries(JOINT)){
    const tile=await page.$eval('.packTile[data-window="'+code+'"] .setName',n=>[n.textContent,n.scrollHeight<=n.clientHeight+1&&n.scrollWidth<=n.clientWidth+1]);
    assert.deepEqual(tile,[name,true],label+': shelf name of '+code);
    await page.click('.packTile[data-window="'+code+'"]');
    const shown=await page.evaluate(()=>{const n=document.querySelector('#windowName'),r=n.getBoundingClientRect(),w=document.querySelector('#shopWindow').getBoundingClientRect();
      return [n.textContent,n.scrollWidth<=n.clientWidth+1&&r.left>=w.left&&r.right<=w.right];});
    assert.deepEqual(shown,[name,true],label+': window name of '+code);
  }
}

// The fanned cards of a starter deck keep at least 10px from its text.
async function fanGap(page,label){
  const gap=await page.evaluate(()=>Math.min(...[...document.querySelectorAll('.starterBox')].map(b=>{
    const text=b.querySelector('.starterText').getBoundingClientRect().left;
    return text-Math.max(...[...b.querySelectorAll('.deckFan img')].map(i=>i.getBoundingClientRect().right));
  })));
  assert(gap>=10,label+': fanned cards '+gap.toFixed(1)+'px from the text');
  return gap;
}

// The menu bar from 1211px up: every label on one line whatever the balance, nothing overlapping, nothing smaller than at 1210px.
async function menu(browser,errors,widths=[1211,1220,1230,1240,1250,1260,1280,1440,1441],check=true){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-menu-'));
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],home);
  const found=[];
  try{
    for(const berries of [0,340,2740,12740]){
      const page=await browser.newPage({viewport:{width:1280,height:800}});
      watch(page,errors);
      await page.goto(url+'/#profile');
      await page.click('#hostSync');await page.click('#enableHost');
      await page.waitForSelector('#hostSync:text("Synced")');
      if(berries>340) give(home,berries-340);
      if(berries) await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
      assert.equal(await page.evaluate(()=>harbor.profile.captain.berries||0),berries);
      for(const route of ['#store','#collection']){
        await page.goto(url+'/'+route);
        await page.waitForSelector(route==='#store'?'#shopWindow':'.setShelf');
        for(const w of [1210,...widths]){
          await page.setViewportSize({width:w,height:800});
          const m=await page.evaluate(()=>{
            const box=e=>e?e.getBoundingClientRect():null;
            const labels=[...document.querySelectorAll('.mast .sections a span')].filter(s=>getComputedStyle(s).display!=='none');
            const parts=[['brand',box(document.querySelector('.mast .brand'))],...[...document.querySelectorAll('.mast .sections a')].map(a=>[a.getAttribute('href'),box(a)]),
              ['portrait',box(document.querySelector('.mast .identityLink'))],['play',box([...document.querySelectorAll('.mast button,.mast a.gold')].pop())]];
            const overlaps=[];
            for(let i=0;i<parts.length;i++)for(let j=i+1;j<parts.length;j++){const [a,r]=parts[i],[b,q]=parts[j];
              if(r&&q&&r.width&&q.width&&r.left<q.right-.5&&q.left<r.right-.5&&r.top<q.bottom-.5&&q.top<r.bottom-.5)overlaps.push(a+'/'+b);}
            const lines=s=>{const r=document.createRange();r.selectNodeContents(s);return new Set([...r.getClientRects()].map(q=>Math.round(q.top))).size;};
            return {lines:Math.max(...labels.map(lines)),font:Math.min(...labels.map(s=>parseFloat(getComputedStyle(s).fontSize))),
              overlaps,wide:document.documentElement.scrollWidth-innerWidth,active:!!document.querySelector('.sections a[aria-current][href="#store"]')};
          });
          found.push({w,berries,route,...m});
        }
      }
      await page.close();
    }
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
  if(!check) return found;
  const small=Math.min(...found.filter(m=>m.w===1210).map(m=>m.font));
  const bad=found.filter(m=>m.w>1210&&(m.lines>1||m.overlaps.length||m.wide>0||m.font<small));
  assert.deepEqual(bad,[],'menu bar faults from 1211px: '+JSON.stringify(bad.slice(0,6)));
  return found;
}

// A captain with 1,340 Berries and a free pack: the shop window, the odds, the shelf, wrapper crops, buying with a
// question first, face-down opening at four sizes, a reload, the free pack, five packs with a summary, reduced motion.
async function buying(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-'));
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],home);
  try{
    const catalog=await (await fetch(url+'/catalog')).json();
    const context=await browser.newContext({viewport:{width:1280,height:800}});
    const page=await context.newPage();
    watch(page,errors);
    await page.goto(url+'/#profile');
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    give(home,1000);
    await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
    const balance=()=>page.evaluate(()=>harbor.profile.captain.berries||0);
    const start=await balance();
    assert.equal(start,1340);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    assert.equal(await page.textContent('.purse strong'),start.toLocaleString('en-US'));
    assert.match(await page.textContent('.sections a[href="#store"]'),new RegExp('Store\\s*'+start.toLocaleString('en-US')));
    assert.match(await page.textContent('.storeNote'),/^Berries are earned by playing/);
    // With payments off the store shows Berries prices only.
    assert.doesNotMatch(await page.textContent('#pageBody'),/money|cash|card payment|\$|USD|€/i);
    // The odds fold behind one line in the shop window, written out for someone who has never played.
    assert.equal(await page.textContent('#shopWindow .odds summary'),'What’s in a pack');
    assert(!await page.isVisible('.oddsBody'));
    await page.click('.odds summary');
    const odds=await page.$$eval('.oddsBody tr',r=>r.map(e=>[...e.cells].map(c=>c.textContent).join(' ')));
    assert.deepEqual(odds.slice(0,6),['Cards Rarity','6 Common','3 Uncommon','1 Leader 50%, Common 50%','1 Rare','1 Rare 70%, Super Rare 25%, Secret Rare 5%']);
    assert(odds.includes('Secret Rare 80 Berries'));
    assert.match(await page.textContent('.oddsBody p'),/favor ones you don’t have yet/);
    assert.equal(await page.textContent('.oddsBody .slots caption'),'12 different cards from one set');
    await page.click('.odds summary');
    // The window leads with the newest set; at 1280x800 it shows whole, with the top of the shelf under it.
    const first=catalog.shop.packs[0];
    assert.equal(await page.textContent('#windowName'),catalog.shop.names[first]);
    const shown=await page.evaluate(()=>({window:document.querySelector('#shopWindow').getBoundingClientRect().toJSON(),
      tile:document.querySelector('.packTile').getBoundingClientRect().top}));
    assert(shown.window.top>=0&&shown.window.bottom<=800&&shown.tile<780,'window or shelf below the fold: '+JSON.stringify(shown));
    assert.equal(await page.locator('#shopWindow .windowCards img').count(),3);
    // Buying controls: the free pack first and gold, then 1, 5 and 10 at the same price each, the total on the button.
    assert.deepEqual(await page.$$eval('.windowBuy button',b=>b.map(e=>e.textContent)),['Open free pack','Buy 1 · 100','Buy 5 · 500','Buy 10 · 1,000']);
    assert.deepEqual(await page.$$eval('#pageBody .gold',b=>b.map(e=>e.textContent)),['Open free pack'],'one gold button');
    assert.deepEqual(await page.$$eval('.windowBuy [data-count]',b=>b.map(e=>e.disabled)),[100,500,1000].map(p=>p>start));
    await controls(page,'1280x800 with a free pack');
    assert((await page.$eval('#shopWindow',e=>e.getBoundingClientRect().bottom))<=800,'the window ends below the fold at 1280x800');
    // The shelf: one button a set, no buying controls, the chosen one pressed.
    assert.equal(await page.locator('.packTile').count(),catalog.shop.packs.length+1);
    assert.equal(await page.locator('.packShelf [data-buy]').count(),0);
    assert.equal(await page.textContent('.packTile .setName'),catalog.shop.names[first]);
    assert.equal(await page.textContent('.packTile .wrapper b'),first);
    assert.deepEqual(await page.$$eval('.packTile[aria-pressed=true]',t=>t.map(e=>e.dataset.window)),[first]);
    // Wrapper art is a card's illustration only: the crop stays clear of cost, power, name and rules text.
    const crops=await page.$$eval('.wrapArt',w=>w.map(e=>{
      const box=e.getBoundingClientRect(), img=e.querySelector('img').getBoundingClientRect();
      return {tight:e.parentElement.classList.contains('tight'),src:e.querySelector('img').getAttribute('src'),
        x0:(box.left-img.left)/img.width,x1:(box.right-img.left)/img.width,y0:(box.top-img.top)/img.height,y1:(box.bottom-img.top)/img.height};
    }));
    for(const c of crops){
      const card=catalog.cards[c.src.split('/').pop()];
      assert(c.x0>=.17&&c.x1<=.83&&c.y0>=.1&&c.y1<=(c.tight?.49:.58),'wrapper crop shows more than art: '+JSON.stringify(c));
      assert(c.tight||(!card.effect&&!card.trigger),'a card with rules text needs the tight crop: '+c.src);
    }
    // A tile puts its set in the window and keeps the focus.
    const third=catalog.shop.packs[2];
    await page.focus('.packTile[data-window="'+third+'"]');
    await page.keyboard.press('Enter');
    assert.equal(await page.textContent('#windowName'),catalog.shop.names[third]);
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.window),third);
    assert.deepEqual(await page.$$eval('.packTile[aria-pressed=true]',t=>t.map(e=>e.dataset.window)),[third]);
    await page.click('.packTile[data-window="'+first+'"]');
    await page.evaluate(()=>scrollTo(0,0));
    // Buying asks first; Cancel spends nothing.
    await page.click('.windowBuy [data-count="1"]');
    assert.equal(await reply(page,false),'Buy one '+first+' pack for 100 Berries?');
    assert.equal(await balance(),start);
    await page.click('.windowBuy [data-count="1"]');
    await reply(page,true);
    await page.waitForSelector('.pullGrid');
    assert.equal(await balance(),start-100);
    assert.equal(await page.locator('.pull').count(),12);
    assert.equal(await page.locator('.pull.turned').count(),0);
    assert.equal(await page.locator('[data-foil]').count(),0,'face-down cards never reveal their rarity');
    // Face down until turned: a card can be read up close only once it shows.
    assert.equal(await page.locator('.pull[data-inspect]').count(),0);
    await page.click('.pull >> nth=0');
    assert.equal(await page.locator('.pull.turned').count(),1);
    assert.equal(await page.evaluate(()=>document.activeElement.dataset.pull),'1');
    await page.keyboard.press('Enter');
    await page.keyboard.press('Space');
    assert.equal(await page.locator('.pull.turned').count(),3);
    const picks=await page.evaluate(()=>harbor.profile.captain.last.picks);
    assert.deepEqual(await page.$$eval('.pull.turned',b=>b.map(e=>e.dataset.inspect)),picks.slice(0,3));
    // A deterministic private preview covers the two rarest finishes without depending on a lucky purchase.
    // Mutate only a disposable page's in-memory last pack. Reload must still restore the real purchase.
    const preview=await context.newPage();
    watch(preview,errors);
    await preview.goto(url+'/#opening');
    await preview.waitForSelector('.pullGrid');
    const rare=['SR','SEC'].map(r=>Object.keys(catalog.cards).find(n=>catalog.cards[n].rarity===r));
    assert(rare.every(Boolean));
    await preview.evaluate(picks=>{
      harbor.profile.captain.last={set:'OP-01',picks};
      shop.opening();
    },rare);
    assert.equal(await preview.locator('[data-foil]').count(),0);
    await preview.click('[data-pull="0"]');
    assert.match(await preview.getAttribute('[data-foil=SR]','aria-label'),/Super Rare/);
    assert.equal(await preview.locator('[data-foil=SEC]').count(),0);
    await preview.click('#showAll');
    assert.match(await preview.getAttribute('[data-foil=SEC]','aria-label'),/Secret Rare/);
    await preview.emulateMedia({reducedMotion:'reduce'});
    await preview.evaluate(()=>shop.opening());
    assert.equal(await preview.locator('.still [data-foil]').count(),2);
    assert.equal(await preview.locator('[data-foil=SEC] .front').evaluate(el=>getComputedStyle(el,'::after').animationName),'none');
    await preview.close();
    // A reload keeps what was bought.
    await page.reload();
    await page.waitForSelector('.pullGrid');
    assert.deepEqual(await page.$$eval('.openTools .gold',g=>g.map(e=>e.id)),['showAll'],'gold is the next useful step');
    await page.click('#showAll');
    assert.equal(await page.locator('.pull.turned').count(),12);
    assert.deepEqual(await page.$$eval('.openTools .gold',g=>g.map(e=>e.id)),['doneOpening']);
    assert.equal(await page.$eval('#doneOpening',e=>getComputedStyle(e).color),'rgb(40, 25, 8)','dark ink on the gold Done');
    assert.deepEqual(await page.$$eval('.pull',b=>b.map(e=>e.dataset.inspect)),picks);
    assert.match(await page.textContent('#openTotal'),/^12 new cards$/);
    assert.deepEqual(await page.$$eval('.pull',nodes=>nodes.map(n=>n.dataset.foil||null)),
      picks.map(n=>['SR','SEC'].includes(catalog.cards[n].rarity)?catalog.cards[n].rarity:null));
    assert.equal(await page.locator('.pull').last().evaluate(e=>e.style.getPropertyValue('--deal')),'11');
    assert.equal(await page.locator('.pullCell .new').count(),12);
    for(const [w,h] of [[1280,800],[844,390],[750,292],[390,844]]){
      await resized(page,w,h);
      await fits(page,'opening '+w+'x'+h);
    }
    await page.setViewportSize({width:1280,height:800});
    await page.click('.unpack a[href="#store"]');
    await page.waitForSelector('#shopWindow');
    // The old pack opens any set for free; then it is gone, and Buy 1 leads.
    await page.click('.packTile[data-window="'+third+'"]');
    await page.click('.shopWindow [data-free]');
    assert.equal(await reply(page,true),'Open one '+third+' pack with a free pack?');
    await page.waitForSelector('.pullGrid');
    assert.equal(await page.evaluate(()=>harbor.profile.captain.packs),0);
    assert.equal(await page.evaluate(()=>harbor.profile.captain.last.set),third);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    assert.equal(await page.locator('[data-free]').count(),0);
    assert.deepEqual(await page.$$eval('#pageBody .gold',b=>b.map(e=>e.textContent)),['Buy 1 · 100']);
    // Five packs in one purchase, opened one after another; a reload comes back to the same pack; then all at once.
    const before=await balance();
    await page.click('.windowBuy [data-count="5"]');
    assert.equal(await reply(page,true),'Buy 5 '+third+' packs for 500 Berries?','the window keeps the set last chosen');
    await page.waitForSelector('.pullGrid');
    const bought=await page.evaluate(()=>harbor.profile.captain.last);
    assert.equal(bought.packs.length,5);
    assert.equal(await balance(),before-500+bought.packs.flatMap(p=>p.berries).reduce((a,b)=>a+b,0));
    assert.equal(await page.textContent('#openTotal'),'Pack 1 of 5 · 12 cards');
    assert.equal(await page.textContent('#nextPack'),'Next pack');
    await page.click('#showAll');
    assert.deepEqual(await page.$$eval('.openTools .gold',g=>g.map(e=>e.id)),['nextPack']);
    await page.click('#nextPack');
    assert.equal(await page.textContent('#openTotal'),'Pack 2 of 5 · 12 cards');
    assert.equal(await page.locator('.pull').count(),12);
    await page.reload();
    await page.waitForSelector('.pullGrid');
    assert.equal(await page.textContent('#openTotal'),'Pack 2 of 5 · 12 cards');
    await fits(page,'second of five packs 1280x800');
    await page.click('#allPacks');
    await page.waitForSelector('.summaryGrid');
    assert.equal(await page.locator('.sumCell').count(),60);
    const fresh=bought.packs.flatMap(p=>p.fresh).filter(Boolean).length, made=bought.packs.flatMap(p=>p.berries).reduce((a,b)=>a+b,0);
    assert.equal(await page.textContent('#openTotal'),fresh+' new cards'+(made?' · +'+made.toLocaleString('en-US')+' Berries from extra copies':''));
    assert.equal(await page.locator('.sumCell .new').count(),fresh);
    // Card tops line up in every row, tagged or not.
    for(const [w,h] of [[1280,800],[390,844],[844,390]]){
      await page.setViewportSize({width:w,height:h});
      const rows=await page.evaluate(()=>{const by={};for(const c of document.querySelectorAll('.sumCell')){
        const row=Math.round(c.getBoundingClientRect().top), top=Math.round(c.querySelector('img').getBoundingClientRect().top);
        (by[row]??=[]).push([top,c.querySelector('b').textContent?1:0]);}return Object.values(by);});
      assert(rows.flat().some(([,tag])=>!tag),'no untagged card to compare at '+w);
      for(const row of rows) assert.equal(new Set(row.map(([top])=>top)).size,1,'summary card tops differ at '+w+'x'+h+': '+JSON.stringify(row));
    }
    await page.setViewportSize({width:1280,height:800});
    assert.deepEqual(await page.$$eval('.openTools .gold',g=>g.map(e=>e.id)),['doneOpening']);
    assert(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight),'the summary scrolls inside itself');
    await page.reload();
    await page.waitForSelector('.summaryGrid');
    await page.click('#doneOpening');
    await page.waitForSelector('#shopWindow');
    await page.setViewportSize({width:1280,height:800});
    // With reduced motion every card shows at once.
    const still=await browser.newContext({viewport:{width:390,height:844},reducedMotion:'reduce',hasTouch:true,isMobile:true});
    const phone=await still.newPage();
    watch(phone,errors);
    await phone.goto(url+'/#profile');
    await phone.click('#hostSync');
    await phone.fill('#pairInput',await page.evaluate(async()=>(await fetch('/profile',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({op:'pair',device:localStorage.getItem('grandline.private.link.v1')})})).json()).then(r=>r.code));
    await phone.click('#pairDevice button');
    await phone.waitForSelector('#hostSync:text("Synced")');
    await phone.goto(url+'/#opening');
    await phone.waitForSelector('.pullGrid');
    assert.equal(await phone.locator('.pull.turned').count(),12);
    await fits(phone,'reduced motion 390x844');
    await still.close();
    await context.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}


// The same captain once its free pack is spent, as when every pack had been opened in one file: starter decks and
// their lists, sleeves and playmats, and every tab at eight sizes.
async function shelves(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-'));
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],home);
  try{
    const catalog=await (await fetch(url+'/catalog')).json();
    const context=await browser.newContext({viewport:{width:1280,height:800}});
    const page=await context.newPage();
    watch(page,errors);
    await page.goto(url+'/#profile');
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    give(home,1000);
    await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
    const balance=()=>page.evaluate(()=>harbor.profile.captain.berries||0);
    const start=await balance();
    assert.equal(start,1340);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    const third=catalog.shop.packs[2];
    await page.evaluate(async set=>{await harbor.change('buy',{item:'pack:'+set,free:true});},third);
    assert.equal(await page.evaluate(()=>harbor.profile.captain.packs),0);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    // Starter decks as products: decks for sale first, owned ones after, quieter.
    await page.click('[data-section=starters]');
    assert.equal(await page.locator('.starterBox').count(),catalog.shop.starters.length);
    assert.match(await page.textContent('.starterBox:has-text("ST-01")'),/You have 51 of 51[\s\S]*Owned/);
    assert.deepEqual(await page.$$eval('.starterBox',b=>b.slice(-2).map(e=>e.classList.contains('mine'))),[true,true]);
    assert.match(await page.textContent('.starterBox:has-text("ST-03")'),/Blue[\s\S]*You have 0 of 51/);
    const affordable=await balance()>=300;
    assert.equal(await page.isDisabled('.starterShelf [data-buy="starter:ST-03"]'),!affordable);
    // Pressing a deck shows its whole list, with the same buy button.
    await page.click('[data-starter="ST-03"]');
    await page.waitForSelector('dialog[open] .starterSheet');
    const deck=catalog.formats.decks.find(d=>d.id==='ST-03');
    assert.equal(await page.locator('.deckFaces li').count(),1+deck.cards.length);
    assert.deepEqual(await page.$$eval('.deckFaces b',b=>b.map(e=>e.textContent)),['×1',...deck.cards.map(r=>'×'+r[1])]);
    assert.equal(await page.isDisabled('.starterSheet [data-buy="starter:ST-03"]'),!affordable);
    await page.keyboard.press('Escape');
    await page.waitForSelector('dialog[open] .starterSheet',{state:'detached'}).catch(()=>{});
    assert(!await page.isVisible('.starterSheet'));
    // Sleeves at card proportions, playmats wide, each shown larger when pressed.
    await page.click('[data-section=table]');
    const looks=await page.evaluate(()=>[...document.querySelectorAll('.styleShop .sample')].map(e=>{const r=e.getBoundingClientRect();return [e.className,r.width,r.height];}));
    assert.equal(looks.length,12);
    for(const [name,w,h] of looks){
      if(name.includes('sleeve')) assert(Math.abs(w/h-63/88)<.03&&w>=100,'sleeve '+name+' '+w+'x'+h);
      else assert(Math.abs(w/h-16/9)<.03&&w>=200,'mat '+name+' '+w+'x'+h);
    }
    assert.equal(await page.locator('.sleeveShop .wear').count(),3);
    await page.click('[data-look="sleeve:3"]');
    await page.waitForSelector('dialog[open] .lookSheet');
    assert((await page.$eval('.lookBig .sample',e=>e.getBoundingClientRect().width))>=200);
    assert.equal(await page.locator('.lookSheet [data-buy="sleeve:3"]').count(),1);
    await page.keyboard.press('Escape');
    // Every tab at the four sizes: nothing wider than the window, and on a phone the window's buying controls on the first screen.
    for(const [w,h] of [[1280,800],[1440,900],[1728,1084],[1024,768],[768,1024],[390,844],[360,740],[844,390]]){
      await page.setViewportSize({width:w,height:h});
      for(const s of ['packs','starters','table']){
        await page.click('[data-section='+s+']');
        assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),s+' overflows at '+w+'x'+h);
        if(s==='starters') await fanGap(page,w+'x'+h);
      }
      await page.click('[data-section=packs]');
      await page.evaluate(()=>scrollTo(0,0));
      await controls(page,w+'x'+h);
      if(w===1280||w===390){await storeNames(page,w+'x'+h);await page.click('.packTile[data-window="'+catalog.shop.packs[0]+'"]');await page.evaluate(()=>scrollTo(0,0));}
      if(w===390) assert((await page.$eval('.windowBuy',e=>e.getBoundingClientRect().bottom))<=h,'buying controls below the fold at 390x844');
    }
    await context.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}


// A set that is not in today's list, made in a temp folder exactly as a reviewed roster would bring it.
async function collected(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-new-'));
  const made=spawnSync('python3',['-B','-c','import sys\nsys.path.insert(0, sys.argv[1])\nfrom pathlib import Path\n'+
    'from test_store import invented_roster, select_roster\nprint(select_roster(Path(sys.argv[2]), invented_roster(Path(sys.argv[2]))))',__dirname,home],
    {env:{...process.env,HOME:home},cwd:__dirname,encoding:'utf8'});
  assert.equal(made.status,0,made.stderr);
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],home);
  try{
    const catalog=await (await fetch(url+'/catalog')).json();
    assert.deepEqual(Object.keys(catalog.collect).sort(),['OP-99','ST-99']);
    const page=await browser.newPage({viewport:{width:1280,height:800}});
    watch(page,errors);
    await page.goto(url+'/#profile');
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    const balance=()=>page.evaluate(()=>harbor.profile.captain.berries||0);
    // The window opens on the set still being collected. With no Berries, the buttons say why they are off.
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    assert.match(await page.textContent('#shopWindow .windowInfo small'),/^OP-99 · Collect until /);
    assert.equal(await page.textContent('#shopWindow .storeShort'),'100 Berries short of one pack. A finished match pays 100 Berries.');
    assert.deepEqual(await page.$$eval('.windowBuy [data-count]',b=>b.map(e=>e.disabled)),[true,true,true]);
    assert.deepEqual(await page.$$eval('#pageBody .gold',b=>b.map(e=>e.textContent)),['Open free pack']);
    for(const [w,h] of [[1280,800],[1440,900],[1728,1084],[1024,768],[768,1024],[390,844],[360,740],[844,390]]){
      await page.setViewportSize({width:w,height:h});
      await page.evaluate(()=>scrollTo(0,0));
      await controls(page,w+'x'+h+' with a free pack');
      if(w===1280) assert((await page.$eval('#shopWindow',e=>e.getBoundingClientRect().bottom))<=800,'the window ends below the fold at 1280x800');
      if(w===390) assert((await page.$eval('.windowBuy',e=>e.getBoundingClientRect().bottom))<=h,'buying controls below the fold at 390x844');
    }
    await page.setViewportSize({width:1280,height:800});
    // The binder opens on every set, newest first, with what is left to collect.
    await page.goto(url+'/#collection');
    await page.waitForSelector('.setShelf');
    const shelf=await page.$$eval('.setShelf [data-set]',b=>b.map(e=>e.dataset.set));
    for(const [w,h] of [[1280,800],[390,844]]){
      await page.setViewportSize({width:w,height:h});
      for(const [code,name] of Object.entries(JOINT)){
        const binder=await page.$eval('.setShelf [data-set="'+code+'"] .setName',n=>[n.textContent,n.scrollHeight<=n.clientHeight+1&&n.scrollWidth<=n.clientWidth+1]);
        assert.deepEqual(binder,[name,true],w+'x'+h+': binder name of '+code);
      }
    }
    await page.setViewportSize({width:1280,height:800});
    assert.deepEqual(shelf.slice(0,2).sort(),['OP-99','ST-99']);
    assert.equal(shelf.length,new Set(Object.values(catalog.cards).map(c=>c.set)).size);
    assert.match(await page.textContent('.setShelf [data-set="OP-99"]'),/Collect until .*2027|Collect until/);
    assert.match(await page.textContent('.setShelf [data-set="OP-01"]'),/^OP-01\s*Romance Dawn\s*0 \/ 121[\s\S]*Reward: 1,210 Berries$/);
    // A finished set pays once, from its own page.
    await page.click('.setShelf .setComplete [data-set="ST-01"]');
    await page.waitForSelector('.setHead [data-finish="ST-01"]');
    const before=await balance(), size=Object.values(catalog.cards).filter(c=>c.set==='ST-01').length;
    await page.click('[data-finish="ST-01"]');
    await page.waitForSelector('.setHead:has-text("Reward claimed")');
    assert.equal(await page.textContent('#setStatus'),'ST-01 complete · +'+(10*size).toLocaleString()+' Berries');
    assert.equal(await balance(),before+10*size);
    // Missing cards are dimmed, and nothing sits on a card's printed cost or power.
    await page.click('.setHead [data-set=""]');
    await page.click('.setShelf [data-set="OP-99"]');
    await page.waitForSelector('.setHead a[href="#store"]');
    assert.equal(await page.locator('#binder article').count(),23);
    assert.equal(await page.locator('#binder article.missing').count(),23);
    const clear=await page.$$eval('#binder article',a=>a.every(e=>{
      const face=e.querySelector('img').getBoundingClientRect(), star=e.querySelector('.star').getBoundingClientRect();
      return star.top>=face.bottom-.5;
    }));
    assert(clear,'a favorite star covers a card face');
    // Search and filters still reach every card.
    await page.fill('[data-filter=search]','OP99-001');
    await page.waitForFunction(()=>document.querySelectorAll('#binder [data-inspect]').length===1);
    // The deck builder marks what is still to collect and leads to the store.
    await page.goto(url+'/#decks');
    await page.fill('#crewQuery','Invented');
    await page.click('[data-build="ST-99"]');
    await page.waitForSelector('#validation a[href="#store"]');
    assert.match(await page.textContent('#validation'),/^Collect 51 more copies in the Store/);
    assert.equal(await page.textContent('#saveDeck'),'Save draft');
    assert(await page.isDisabled('#playDeck'));
    assert.equal(await page.locator('#lineup .owns.lacking').count(),13);
    assert.equal(await page.locator('#lineup [data-row^="ST01"]').count(),0);
    // Bought whole, the same deck is ready.
    await page.evaluate(async()=>{for(const s of ['ST-02'])await harbor.change('claim',{claim:'set:'+s});});
    if(await balance()<300) throw Error('not enough Berries for the starter: '+await balance());
    await page.evaluate(()=>harbor.change('buy',{item:'starter:ST-99'}));
    await page.reload();
    await page.fill('#crewQuery','Invented');
    await page.click('[data-build="ST-99"]');
    await page.waitForSelector('#playDeck:enabled');
    assert.equal(await page.locator('#lineup .owns.lacking').count(),0);
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

// Today's code in the test's own folder with a test catalog: the shipped one has no direct money price for a starter deck,
// and the order path must keep working the day one is set again.
function catalogBuild(home,change){
  const root=path.dirname(__dirname), build=path.join(home,'build');
  cpSync(path.join(root,'engine'),path.join(build,'engine'),{recursive:true,filter:f=>!/__pycache__|\.hypothesis/.test(f)});
  cpSync(__dirname,path.join(build,'browser'),{recursive:true,filter:f=>!/__pycache__/.test(f)});
  const file=path.join(build,'browser','web','store.json'), store=JSON.parse(readFileSync(file,'utf8'));
  writeFileSync(file,JSON.stringify(change(store),null,1));
  return path.join(build,'browser');
}

// Money appears only when the host is set to test or live, and a payment goes through the practice desk in the same tab.
async function paying(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-pay-'));
  const state=path.join(home,'state');
  const code=catalogBuild(home,s=>({...s,cash:{...s.cash,starter:499,style:199}}));
  const {server,url}=await serve([path.join(code,'host.py'),'run','--port','0','--state',state],home,{GRANDLINE_PAYMENTS_POLL:'0.5'});
  try{
    const page=await browser.newPage({viewport:{width:1280,height:800}});
    watch(page,errors);
    await page.goto(url+'/#profile');
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
    await page.goto(url+'/#store');
    await page.click('[data-section=starters]');
    assert.equal(await page.locator('.cash').count(),0,'payments are off: Berries prices only');
    assert.equal(await page.locator('[data-section=orders]').count(),0);
    const set=spawnSync('python3',['-B',path.join(__dirname,'host.py'),'payments','--state',state,'--mode','test'],{env:{...process.env,HOME:home},encoding:'utf8'});
    assert.equal(set.status,0,set.stderr);
    await page.reload();
    await page.waitForSelector('.testPay');
    await page.click('[data-section=starters]');
    assert(await page.locator('.cash').count()>30);
    await page.click('[data-pay="starter:ST-03"]');
    assert.match(await reply(page,true),/^Buy the ST-03 starter deck for \$4\.99\? The payment page opens here\. Test payments: no real card is charged\.$/);
    await page.waitForURL(/\/practice\/pr_/);
    await page.click('button[value=pay]');
    await page.waitForSelector('text=Paid.');
    await page.click('a[href="/#orders"]');
    await page.waitForSelector('.orderState[data-state=delivered]',{timeout:20000});
    assert.match(await page.textContent('.orderList'),/ST-03 The Seven Warlords of the Sea[\s\S]*\$4\.99[\s\S]*Delivered/);
    await page.waitForFunction(()=>harbor.profile.captain.bought?.['ST-03']);
    await page.click('[data-section=starters]');
    assert.match(await page.textContent('.starterBox:has-text("ST-03")'),/Owned/);
    await page.setViewportSize({width:390,height:844});
    for(const s of ['starters','table','orders']){
      await page.click('[data-section='+s+']');
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),s+' overflows at 390x844');
    }
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

async function browserOnly(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-local-'));
  const {server,url}=await serve([path.join(__dirname,'gui.py'),'--port','0'],home);
  try{
    const page=await browser.newPage({viewport:{width:844,height:390}});
    watch(page,errors);
    await page.goto(url+'/#packs');
    await page.waitForSelector('#packs');
    assert.equal(await page.evaluate(()=>location.hash),'#store');
    assert.match(await page.textContent('.packIntro'),/No store in this browser: every card is open to play/);
    assert.equal(await page.locator('.packShelf').count(),0);
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

// One browser for the given scenarios, no page error or native dialog in any of them, then the file's summary line.
async function suite(steps,summary){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const errors=[];
  try{
    for(const step of steps) await step(browser,errors);
    assert.deepEqual(errors,[]);
    console.log(summary);
  }finally{await browser.close();}
}

module.exports={menu,buying,shelves,collected,paying,browserOnly,suite};
