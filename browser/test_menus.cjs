// Exercise the front door without disturbing a table already open in another browser.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

async function run(){
  const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const [ready]=await once(server.stdout,'data');
    const url=String(ready).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'});
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    const errors=[],commands=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('request',r=>{if(r.url()===url+'table')commands.push(r.postDataJSON().op)});
    const click=s=>page.locator(s).first().click();
    const close=()=>click('#closeDialog');
    const capture=async file=>{
      if(!process.env.GRANDLINE_CAPTURE) return;
      await page.waitForTimeout(300);
      await page.screenshot({path:path.join(__dirname,'../docs/'+file+'.jpg'),quality:91});
    };
    const change=async selector=>{
      // The computer answers one decision per request: wait for the reply that hands the turn back.
      const settled=async r=>r.url()===url+'table'&&['move','advance'].includes(r.request().postDataJSON().op)&&
        (await r.json().catch(()=>({}))).ask?.kind!=='waiting';
      const [res]=await Promise.all([page.waitForResponse(settled),click(selector)]);
      const result=await res.json();
      await page.waitForSelector('main:not([inert])');
      return result;
    };
    page.setDefaultTimeout(9000);
    await page.goto(url);
    await click('.caption [data-step="1"]');
    await click('.orbit [data-inspect]');
    await click('dialog [data-star]');
    await close();
    await click('a[href="#collection"]');
    await click('#stars');
    assert.equal(await page.locator('#binder article').count(),1);
    await capture('favorites');
    await click('#clear');
    await page.selectOption('[data-filter=type]','leader');
    await page.fill('[data-filter=search]','ST01-001');
    await click('#binder [data-inspect]');
    await click('[data-found]');
    await page.waitForSelector('#saveDeck:enabled');
    assert.equal(await page.textContent('#total'),'0 / 50');
    assert.match(await page.textContent('#captain'),/Luffy/);
    await page.fill('#deckName','Red deck draft');
    await click('#saveDeck');
    await close();
    await click('a[href="#decks"]');
    await click('[data-build="ST-02"]');
    await page.waitForSelector('#playDeck:enabled');
    await page.fill('#deckName','Supernovas');
    await click('#saveDeck');
    await close();
    await capture('saved');
    assert.equal(await page.locator('.savedDecks .box').count(),2);
    await page.fill('#crewQuery','ST-36');
    await click('[data-build="ST-36"]');
    await page.waitForSelector('#saveDeck:enabled');
    assert.equal(await page.textContent('#total'),'50 / 50');
    await close();
    await page.fill('#crewQuery','');
    await page.selectOption('#crewSource','deck_');
    await page.selectOption('#crewColor','Red');
    assert(await page.locator('[data-build="deck_001"]').count()>0);
    await click('a[href="#settings"]');
    for(const choice of ['motion=quick','motion=off','first=ai','first=roll','level=full','water=still']){
      const [key,val]=choice.split('=');
      await page.check('input[name='+key+'][value='+val+']');
    }
    await page.reload();
    await page.waitForSelector('.preferences');
    assert(await page.isChecked('[name=level][value=full]'));
    await capture('adjusted');
    await click('a[href="#guide"]');
    for(let i=0;i<7;i++){
      await click('[data-lesson="'+i+'"]');
      await capture('lesson-'+i);
    }
    assert(commands.every(op=>op==='check'),'browsing must not create a table');
    await click('[data-solo]');
    await page.waitForSelector('.matchform');
    assert.equal(await page.inputValue('[name=level]:checked'),'full');
    assert.equal(await page.inputValue('[name=first]:checked'),'roll');
    await click('.seatCard[data-side=ai]');
    await page.locator('[data-pick]').filter({hasText:'Supernovas'}).click();
    await capture('options');
    await page.check('[name=first][value=you]');
    await page.check('[name=level][value=fast]');
    await page.fill('[name=seed]','7');
    await click('.matchform button');
    await page.waitForSelector('.fan');
    let result=await change('[data-action=keep_hand]');
    await click('#preferences');
    await capture('motion-menu');
    await close();
    await click('#help');
    await capture('quick-help');
    await close();
    await click('header .brand');
    await page.waitForSelector('.continue');
    await capture('resume');
    await click('.continue');
    await page.waitForSelector('.mat');
    assert.equal(result.view.turn,1);
    for(let i=0;i<200&&!result.view.result;i++)result=await change('main [data-move="0"]');
    assert(result.view.result);
    await click('header .brand');
    await click('a[href="#history"]');
    await page.waitForSelector('.record');
    await capture('history-record');
    await click('[data-revisit]');
    await capture('record-details');
    await click('#replayMatch');
    await page.waitForSelector('.fan');
    assert.equal(await page.locator('.fan [data-card="153"]').count(),1);
    assert.deepEqual(errors,[]);
    console.log('Menu, starred cards, draft, legal deck, settings, guide, match, resume, history and replay passed.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');
  }
}
run().catch(e=>{console.error(e);process.exitCode=1});
