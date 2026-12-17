// The store: Berries, set packs opened face down, starter decks, the binder, owned cards in the deck builder,
// sleeves and playmats. A host for a captain kept on the Mac, and a browser-only table for everyone else.
const {chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');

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

async function hosted(browser,errors){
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
    await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
    const balance=()=>page.evaluate(()=>harbor.profile.captain.berries||0);
    const start=await balance();
    await page.goto(url+'/#store');
    await page.waitForSelector('.packShelf');
    assert.equal(await page.textContent('.purse strong'),String(start));
    assert.match(await page.textContent('.sections a[href="#store"]'),new RegExp('Store\\s*'+start));
    assert.match(await page.textContent('.storeNote'),/^Berries are earned by playing/);
    // With payments off the store shows Berries prices only.
    assert.doesNotMatch(await page.textContent('#pageBody'),/money|cash|card payment|\$|USD|€/i);
    // The odds fold behind one line, written out for someone who has never played.
    assert.equal(await page.textContent('.odds summary'),'What’s in a pack');
    assert(!await page.isVisible('.oddsBody'));
    await page.click('.odds summary');
    const odds=await page.$$eval('.oddsBody tr',r=>r.map(e=>[...e.cells].map(c=>c.textContent).join(' ')));
    assert.deepEqual(odds.slice(0,6),['Cards Rarity','6 Common','3 Uncommon','1 Leader 50%, Common 50%','1 Rare','1 Rare 70%, Super Rare 25%, Secret Rare 5%']);
    assert(odds.includes('Secret Rare 80 Berries'));
    assert.match(await page.textContent('.oddsBody p'),/favor ones you don’t have yet/);
    assert.equal(await page.textContent('.oddsBody .slots caption'),'12 different cards from one set');
    await page.click('.odds summary');
    // At 1280x800 a whole row of packs, buttons included, shows without scrolling.
    const row=await page.$$eval('.packTile',t=>t.map(e=>e.querySelector('.buyRow').getBoundingClientRect()).filter((r,i,all)=>r.top===all[0].top).map(r=>r.bottom));
    assert(row.length>=5&&Math.max(...row)<=800,'first row of packs below the fold: '+row);
    assert.equal(await page.textContent('.packTile .setName'),catalog.shop.names[catalog.shop.packs[0]]);
    assert.equal(await page.locator('.packTile').count(),catalog.shop.packs.length+1);
    assert.equal(await page.textContent('.packTile .foil b'),catalog.shop.packs[0]);
    // Buying asks first; Cancel spends nothing.
    await page.click('.packTile:first-child [data-buy]:not([data-free])');
    assert.equal(await reply(page,false),'Buy one '+catalog.shop.packs[0]+' pack for 100 Berries?');
    assert.equal(await balance(),start);
    await page.click('.packTile:first-child [data-buy]:not([data-free])');
    await reply(page,true);
    await page.waitForSelector('.pullGrid');
    assert.equal(await balance(),start-100);
    assert.equal(await page.locator('.pull').count(),12);
    assert.equal(await page.locator('.pull.turned').count(),0);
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
    assert.equal(await page.locator('.pullCell .new').count(),12);
    for(const [w,h] of [[1280,800],[844,390],[750,292],[390,844]]){
      await page.setViewportSize({width:w,height:h});
      await page.waitForTimeout(100);
      await fits(page,'opening '+w+'x'+h);
    }
    await page.setViewportSize({width:1280,height:800});
    await page.click('.unpack a[href="#store"]');
    await page.waitForSelector('.packShelf');
    // The old pack opens any set for free; then it is gone.
    await page.click('.packTile:nth-child(3) [data-free]');
    assert.match(await reply(page,true),/with a free pack\?$/);
    await page.waitForSelector('.pullGrid');
    assert.equal(await page.evaluate(()=>harbor.profile.captain.packs),0);
    assert.equal(await balance(),start-100);
    await page.goto(url+'/#store');
    await page.waitForSelector('.packShelf');
    assert.equal(await page.locator('[data-free]').count(),0);
    // Starter decks: owned ones say so, the rest cost 300.
    await page.click('[data-section=starters]');
    assert.equal(await page.locator('.starterRow').count(),catalog.shop.starters.length);
    assert.match(await page.textContent('.starterRow:has-text("ST-01")'),/Owned/);
    const affordable=start-100>=300;
    assert.equal(await page.isDisabled('[data-buy="starter:ST-03"]'),!affordable);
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
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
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
    // The binder opens on every set, newest first, with what is left to collect.
    await page.goto(url+'/#collection');
    await page.waitForSelector('.setShelf');
    const shelf=await page.$$eval('.setShelf [data-set]',b=>b.map(e=>e.dataset.set));
    assert.deepEqual(shelf.slice(0,2).sort(),['OP-99','ST-99']);
    assert.equal(shelf.length,new Set(Object.values(catalog.cards).map(c=>c.set)).size);
    assert.match(await page.textContent('.setShelf [data-set="OP-99"]'),/Collect until .*2027|Collect until/);
    assert.match(await page.textContent('.setShelf [data-set="OP-01"]'),/^OP-01\s*Romance Dawn\s*0 \/ 121[\s\S]*Reward: 1,210 Berries$/);
    // A finished set pays once, from its own page.
    await page.click('.setShelf [data-set="ST-01"]');
    await page.waitForSelector('.setHead [data-finish="ST-01"]');
    const before=await balance(), size=Object.values(catalog.cards).filter(c=>c.set==='ST-01').length;
    await page.click('[data-finish="ST-01"]');
    await page.waitForSelector('.setHead:has-text("Reward claimed")');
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
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
}

// Money appears only when the host is set to test or live, and a payment goes through the practice desk in the same tab.
async function paying(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-store-pay-'));
  const state=path.join(home,'state');
  const {server,url}=await serve([path.join(__dirname,'host.py'),'run','--port','0','--state',state],home,{GRANDLINE_PAYMENTS_POLL:'0.5'});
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
    assert.match(await page.textContent('.starterRow:has-text("ST-03")'),/Owned/);
    await page.setViewportSize({width:390,height:844});
    for(const s of ['starters','table','orders']){
      await page.click('[data-section='+s+']');
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),s+' overflows at 390x844');
    }
    await page.close();
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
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
  }finally{server.kill('SIGINT');rmSync(home,{recursive:true,force:true});}
}

async function run(){
  const browser=await chromium.launch();
  const errors=[];
  try{
    await hosted(browser,errors);
    await collected(browser,errors);
    await paying(browser,errors);
    await browserOnly(browser,errors);
    assert.deepEqual(errors,[]);
    console.log('Store, Berries, face-down opening at 4 sizes, reload, free pack, starters, binder sets and claims, owned cards in the builder, payments off and in test, and the browser-only store passed.');
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
