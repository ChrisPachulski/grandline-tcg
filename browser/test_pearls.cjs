// Pearls and Wanted posters in the store. With payments off and no Pearls held, Pearls appear nowhere; on the practice
// desk a captain buys Pearls, spends them, sees a refund leave a debt, and turns a poster into a card.
const {chromium}=require('playwright');
const {spawn,spawnSync}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,mkdirSync,rmSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const shots=process.env.GL_SHOTS_DIR||'';

async function serve(home){
  const server=spawn('python3',['-Bu',path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],
    {env:{...process.env,HOME:home,GRANDLINE_PAYMENTS_POLL:'0.4'}});
  server.stderr.pipe(process.stderr);
  const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0].replace(/\/$/,'');
  return {server,url};
}

function watch(page,errors){
  page.setDefaultTimeout(15000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
}

// The in-page question: its text, answered yes or no.
async function reply(page,yes){
  const box=page.locator('dialog#question[open]');
  await box.waitFor();
  const text=await box.locator('p').textContent();
  await box.locator(yes?'[value=yes]':'[value=no]').click();
  await box.waitFor({state:'detached'});
  return text;
}

function python(home,script,...args){
  const done=spawnSync('python3',['-B','-c','import sys\nsys.path.insert(0, sys.argv[1])\nfrom pathlib import Path\n'+script,__dirname,home,...args],
    {env:{...process.env,HOME:home},cwd:__dirname,encoding:'utf8'});
  assert.equal(done.status,0,done.stderr);
  return done.stdout;
}
const give=(home,amount)=>python(home,'from test_store import give_berries\ngive_berries(Path(sys.argv[2]), int(sys.argv[3]))',String(amount));
const mode=(home,m)=>{const done=spawnSync('python3',['-B',path.join(__dirname,'host.py'),'payments','--state',path.join(home,'state'),'--mode',m],
  {env:{...process.env,HOME:home},encoding:'utf8'});assert.equal(done.status,0,done.stderr);};

async function linked(browser,url,errors,size={width:1280,height:800}){
  const page=await browser.newPage({viewport:size});
  watch(page,errors);
  await page.goto(url+'/#profile');
  await page.click('#hostSync');await page.click('#enableHost');
  await page.waitForSelector('#hostSync:text("Synced")');
  await page.evaluate(async()=>{for(const s of ['ST-01','ST-02'])await harbor.change('claim',{claim:'set:'+s});});
  return page;
}

// Every picture in the window has loaded before a capture: a lazy image still on its way would show as a blank frame.
async function shoot(page,name){
  if(!shots) return;
  mkdirSync(shots,{recursive:true});
  await page.waitForFunction(()=>[...document.images].filter(i=>{const r=i.getBoundingClientRect();
    return r.width>0&&r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;}).every(i=>i.complete&&i.naturalWidth>0),null,{timeout:20000});
  await page.waitForTimeout(400);
  await page.screenshot({path:path.join(shots,name+'.png')});
}

// Lines of text in an element: one for a label that does not wrap.
const lines=(page,selector)=>page.$$eval(selector,els=>els.map(e=>{const r=document.createRange();r.selectNodeContents(e);
  return new Set([...r.getClientRects()].filter(q=>q.width>0).map(q=>Math.round(q.top))).size;}));

// The two currencies told apart at a glance: each line of counts and each two-price button says its currency in words,
// and the two marks differ in shape and colour.
async function apart(page,label){
  const m=await page.evaluate(()=>{
    const seen=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden';};
    const mark=svg=>({shape:svg.querySelector('use').getAttribute('href'),color:getComputedStyle(svg).color});
    return {rows:[...document.querySelectorAll('.windowBuy .rowCoin')].map(r=>({text:r.textContent,seen:seen(r.querySelector('b')),mark:mark(r.querySelector('svg'))}))};
  });
  assert.deepEqual(m.rows.map(r=>[r.text,r.seen]),[['Berries',true],['Pearls',true]],label+': '+JSON.stringify(m));
  assert.notEqual(m.rows[0].mark.shape,m.rows[1].mark.shape,label);
  assert.notEqual(m.rows[0].mark.color,m.rows[1].mark.color,label);
}

const words=page=>page.evaluate(()=>document.body.innerText+' '+[...document.querySelectorAll('[aria-label],[title]')].map(e=>e.getAttribute('aria-label')+' '+e.getAttribute('title')).join(' '));

// Payments off and no Pearls: no price, tab, word or question about them, on any store tab, the collection or the profile.
async function nowhere(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-pearls-off-'));
  const {server,url}=await serve(home);
  try{
    const page=await linked(browser,url,errors);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    await page.click('.odds summary');
    const seen=[];
    for(const tab of ['packs','starters','table']){
      await page.click('[data-section='+tab+']');
      seen.push(await words(page));
    }
    assert.equal(await page.locator('[data-section=pearls],[data-currency],.pearlRow,.pearlBuy,.pearlPurse,.rowCoin,.berryMark,.pearlMark').count(),0);
    await page.click('[data-section=packs]');
    assert.deepEqual(await page.$$eval('.windowBuy [data-count]',b=>b.map(e=>e.innerHTML)),['Buy 1 · 100','Buy 5 · 500','Buy 10 · 1,000'],'unchanged with payments off');
    await page.click('[data-section=starters]');
    assert.equal(await page.innerHTML('.starterBox:not(.mine) .buyRow button'),'Buy · 300');
    await page.click('[data-section=packs]');
    await page.click('[data-buy="pack:'+(await page.getAttribute('#shopWindow [data-count="1"]','data-buy')).split(':')[1]+'"][data-count="1"]');
    seen.push(await reply(page,false));
    await page.click('[data-section=starters]');
    await page.click('.starterBox:not(.mine) [data-buy^="starter:"]');
    seen.push(await reply(page,false));
    await page.goto(url+'/#collection');
    await page.click('.setShelf [data-set="ST-01"]');
    await page.waitForSelector('#binder [data-inspect]');
    await page.click('#binder [data-inspect]');
    await page.waitForSelector('#modal .inspect');
    seen.push(await words(page));
    await page.keyboard.press('Escape');
    await page.goto(url+'/#profile');
    await page.click('#hostSync');
    await page.click('summary:has-text("Manage devices")');
    await page.click('#deleteProfile');
    seen.push(await reply(page,false));
    for(const text of seen) assert.doesNotMatch(text,/pearl/i,'Pearls showed with payments off: '+text.slice(0,200));
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

// Every size: the whole window above the fold at 1280x800, the buying controls on the first screen at 390x844,
// one line of counts for each currency, and nothing wider than the window.
async function sizes(page,url,label){
  for(const [w,h] of [[1280,800],[1440,900],[1728,1084],[390,844],[844,390],[360,740]]){
    await page.setViewportSize({width:w,height:h});
    await page.goto(url+'/#store');
    await page.click('[data-section=packs]');
    // Every tab on one line; on a narrow screen the bar scrolls inside itself, never the page.
    const tabs=await lines(page,'.storeTabs button');
    assert(tabs.length===5&&tabs.every(n=>n===1),label+' '+w+'x'+h+' tabs wrap: '+JSON.stringify(tabs));
    await page.waitForSelector('#shopWindow .pearlRow');
    const m=await page.evaluate(()=>{
      const rows=[...document.querySelectorAll('.windowBuy .countRow')].map(r=>{
        const b=[...r.querySelectorAll('button')].map(x=>x.getBoundingClientRect());
        return {tops:new Set(b.map(x=>Math.round(x.top))).size,right:Math.max(...b.map(x=>x.right)),bottom:Math.max(...b.map(x=>x.bottom))};
      });
      return {rows,window:document.querySelector('#shopWindow').getBoundingClientRect().toJSON(),wide:document.documentElement.scrollWidth-innerWidth,h:innerHeight};
    });
    const where=label+' '+w+'x'+h+': '+JSON.stringify(m);
    assert.equal(m.rows.length,2,where);
    assert(m.rows.every(r=>r.tops===1&&r.right<=m.window.right+.5),where);
    assert(m.wide<=0,where);
    if(w===1280) assert(m.window.bottom<=h,where);
    if(w===390) assert(m.rows.every(r=>r.bottom<=h),where);
    if(w===1280||w===390) await apart(page,label+' '+w+'x'+h);
    await shoot(page,label+'-'+w+'x'+h);
  }
  await page.setViewportSize({width:1280,height:800});
}

// The practice desk: Pearls bought, spent on a pack, refunded into a debt; posters earned and one turned into a card.
async function practice(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-pearls-'));
  const {server,url}=await serve(home);
  try{
    mode(home,'test');
    const page=await linked(browser,url,errors);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    assert.match(await page.textContent('.storeHead .purse'),/340\s*Berries · 1 free pack\s*0\s*Pearls/);
    await page.click('[data-section=pearls]');
    assert.match(await page.textContent('.pearlRate'),/^100 Pearls cost about \$1\.00\.$/);
    assert.deepEqual(await page.locator('.bundleRow').allTextContents(),['500 Pearls$4.99','1,000 Pearls$9.99','2,000 Pearls$19.99','5,000 Pearls$49.99']);
    assert.doesNotMatch(await page.textContent('#storeBody'),/popular|deal|bonus|save|best/i);
    await shoot(page,'pearls-tab-1280x800');
    await page.click('[data-pay="bundle:pearls-500"]');
    assert.match(await reply(page,true),/^Buy 500 Pearls for \$4\.99\? The payment page opens here\. Test payments: no real card is charged\.$/);
    await page.waitForURL(/\/practice\/pr_/);
    const desk=page.url();
    await page.click('button[value=pay]');
    await page.waitForSelector('text=Paid.');
    await page.goto(url+'/#store');
    await page.waitForFunction(()=>harbor.profile?.captain?.pearls===500,null,{timeout:20000});
    await page.click('[data-section=packs]');
    await page.waitForSelector('.pearlRow');
    await shoot(page,'pearls-held-1280x800');
    // Each price button carries its currency's icon and, for screen readers, its name.
    assert.equal(await page.locator('.pearlRow [data-count="1"] .unseen').textContent(),' Pearls');
    assert.equal(await page.locator('.windowBuy .countRow:not(.pearlRow) [data-count="1"] .unseen').textContent(),' Berries');
    const code=(await page.getAttribute('.pearlRow [data-count="1"]','data-buy')).split(':')[1];
    await page.click('.pearlRow [data-count="1"]');
    assert.equal(await reply(page,true),'Buy one '+code+' pack for 100 Pearls, about $1.00?');
    await page.waitForSelector('.unpack');
    await page.click('#showAll');
    await page.click('#doneOpening');
    await page.waitForSelector('#shopWindow');
    await page.waitForFunction(()=>harbor.profile.captain.pearls<=400);
    const left=await page.evaluate(()=>harbor.profile.captain.pearls);
    await page.click('[data-section=starters]');
    assert(await page.locator('.starterBox .pearlBuy').count()>10,'starter decks show a Pearls button');
    const priced=async(scope,label)=>{
      const texts=await page.$$eval(scope+' .buyRow',rows=>rows.slice(0,3).map(r=>[...r.querySelectorAll('button')].map(b=>b.innerText.trim())));
      assert(texts.length&&texts.every(([berries,pearls])=>/^\d[\d,]* Berries$/.test(berries)&&/^\d[\d,]* Pearls$/.test(pearls)),label+': '+JSON.stringify(texts));
    };
    for(const [w,h] of [[390,844],[1280,800]]){
      await page.setViewportSize({width:w,height:h});
      await priced('.starterBox:not(.mine)','starters '+w);
      await page.click('[data-section=table]');
      await priced('.styleItem','styles '+w);
      await page.click('[data-section=starters]');
    }
    await shoot(page,'pearls-starters-1280x800');
    await page.click('[data-section=table]');
    assert(await page.locator('.styleItem .pearlBuy').count()>3,'sleeves and playmats show a Pearls button');
    await shoot(page,'pearls-table-1280x800');
    await sizes(page,url,'pearls');
    // Deleting the captain names the Pearls that go with it.
    await page.goto(url+'/#profile');
    await page.click('#hostSync');
    await page.click('summary:has-text("Manage devices")');
    await page.click('#deleteProfile');
    assert.match(await reply(page,false),new RegExp('Its '+left+' Pearls are lost too, and are not refunded\\.'));
    // A refund takes back all 500: the balance owes what was spent, and only Pearls stop.
    await page.goto(desk);
    await page.click('button[value=refund]');
    await page.waitForSelector('text=Refunded.');
    // The host takes it back within a poll; the page reads it on its next load.
    const reload=async()=>{await page.goto(url+'/#store');await page.reload();await page.waitForSelector('#shopWindow');};
    await reload();
    for(let i=0;i<40&&await page.evaluate(()=>harbor.profile?.captain?.pearls)!==left-500;i++){
      await page.waitForTimeout(500);
      await reload();
    }
    assert.equal(await page.evaluate(()=>harbor.profile.captain.pearls),left-500);
    assert.equal(await page.textContent('.storeNote+.pearlDebt'),(500-left)+' Pearls owed for a refunded purchase. Pearls can’t be spent until it is made good.');
    assert.equal(await page.locator('.pearlRow button:not([disabled])').count(),0);
    assert.equal(await page.locator('.windowBuy .countRow:not(.pearlRow) [data-count="1"]:not([disabled])').count(),1,'Berries still buy');
    await shoot(page,'pearls-debt-1280x800');
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

// Six set packs give an Uncommon and a Rare poster; the Rare one becomes a card from its close-up in the collection.
async function posters(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-posters-'));
  const {server,url}=await serve(home);
  try{
    const page=await linked(browser,url,errors);
    give(home,600);
    await page.goto(url+'/#store');
    await page.waitForSelector('#shopWindow');
    assert.match(await page.textContent('.posterLine'),/No Wanted posters yet · 0 of 6 packs to the next posters/);
    await page.click('.odds summary');
    assert.match(await page.textContent('.posterOdds'),/Common1 in 3[\s\S]*Secret Rare1 in 60/);
    await page.click('[data-free]');
    await reply(page,true);
    await page.waitForSelector('.unpack');
    await page.click('#showAll');
    await page.click('#doneOpening');
    await page.waitForSelector('#shopWindow');
    await page.click('#shopWindow [data-count="5"]');
    await reply(page,true);
    await page.waitForSelector('.unpack');
    await page.click('#allPacks');
    assert.match(await page.textContent('.posterNews'),/^(Wanted posters? found: [^·]+ · For every 6 packs|Wanted posters for every 6 packs): Uncommon, Rare\. Use them from a card’s close-up\.$/);
    await shoot(page,'posters-summary-1280x800');
    await page.click('#doneOpening');
    await page.waitForSelector('.posterLine');
    assert.match(await page.textContent('.posterLine'),/^Wanted posters: (\d+ Common, )?\d+ Uncommon, \d+ Rare.* · 0 of 6 packs to the next posters$/);
    assert.equal(await page.locator('.posterLine').count(),1);
    const held=await page.evaluate(()=>harbor.profile.captain.posters.R);
    await page.goto(url+'/#collection');
    await page.waitForSelector('.setShelf');
    for(const [key,value] of [['set','OP-01'],['rarity','R'],['owned','missing']]) await page.selectOption('[data-filter='+key+']',value);
    await page.waitForFunction(()=>document.querySelectorAll('#binder [data-inspect]').length>0);
    const card=await page.getAttribute('#binder [data-inspect]','data-inspect');
    await page.click('#binder [data-inspect="'+card+'"]');
    await page.waitForSelector('#modal .posterUse');
    assert.equal(await page.textContent('#modal .posterUse'),'A Wanted poster can become this card · you have '+held+' Rare');
    await shoot(page,'posters-closeup-1280x800');
    await page.click('[data-poster="'+card+'"]');
    assert.match(await reply(page,true),/^Use a Rare poster for .+\? It becomes one copy of this card\.$/);
    await page.waitForFunction(n=>harbor.profile.captain.owned[n]===1,card);
    await page.waitForFunction(()=>document.querySelector('#modal .printed b')?.textContent==='1');
    assert.equal(await page.evaluate(()=>harbor.profile.captain.posters.R),held-1);
    if(held===1) assert.equal(await page.locator('#modal .posterUse').count(),0,'no poster left, no offer');
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

// A captain arriving with half of one set and all of another: the binder shows the reward the host would pay.
async function rewards(browser,errors){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-arrived-'));
  const {server,url}=await serve(home);
  try{
    const page=await browser.newPage({viewport:{width:1280,height:800}});
    watch(page,errors);
    await page.goto(url+'/#profile');
    await page.waitForSelector('#hostSync');
    const sizes=await page.evaluate(async()=>{
      const cards=(await (await fetch('/catalog')).json()).cards, of=code=>Object.keys(cards).filter(n=>cards[n].set===code).sort();
      const half=of('ST-03').slice(0,Math.floor(of('ST-03').length/2)), whole=of('ST-04');
      const saved=JSON.parse(localStorage.getItem('grandline.captain.v1')||'{}');
      saved.owned={...saved.owned,...Object.fromEntries([...half,...whole].map(n=>[n,1]))};
      localStorage.setItem('grandline.captain.v1',JSON.stringify(saved));
      return {set:of('ST-03').length,half:half.length};
    });
    await page.reload();
    await page.click('#hostSync');await page.click('#enableHost');
    await page.waitForSelector('#hostSync:text("Synced")');
    assert.equal(await page.evaluate(()=>harbor.profile.captain.arrived.filter(n=>n.startsWith('ST03-')).length),sizes.half);
    await page.goto(url+'/#collection');
    await page.waitForSelector('.setShelf');
    assert.equal(await page.textContent('[data-set="ST-03"] .setPrize'),'Reward: '+((sizes.set-sizes.half)*10)+' Berries');
    assert.equal(await page.textContent('[data-set="ST-04"] .setPrize'),'No reward: these cards came with you');
    assert.equal(await page.textContent('[data-set="ST-01"] .setPrize'),'Reward ready: 170 Berries','the starter collection is gained here');
    await page.click('[data-set="ST-04"]');
    assert.match(await page.textContent('.setHead'),/No reward: these cards came with you. The reward is for cards gained here./);
    assert.equal(await page.locator('[data-finish]').count(),0);
    await shoot(page,'arrived-set-1280x800');
    await page.close();
  }finally{await new Promise(done=>{if(server.exitCode!==null||server.signalCode!==null)return done();server.once('exit',done);server.kill('SIGINT');setTimeout(done,5000);});rmSync(home,{recursive:true,force:true});}
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  const errors=[];
  try{
    await nowhere(browser,errors);
    await practice(browser,errors);
    await posters(browser,errors);
    await rewards(browser,errors);
    assert.deepEqual(errors,[]);
    console.log('No Pearl anywhere with payments off; Pearls bought on the practice desk, a pack bought with them, a refund leaving a debt that stops only Pearls, Pearl prices at 4 sizes, a Wanted poster earned and turned into a card, and set rewards for a captain that arrived with cards passed.');
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
