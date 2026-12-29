// Drive the real pointer handlers and deck editor against an isolated engine.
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
  try {
    const [ready]=await once(server.stdout,'data');
    const url=String(ready).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:1280,height:780}});
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    page.setDefaultTimeout(8000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    let moves=0;
    page.on('request',r=>{if(r.url()===url+'table' && r.postDataJSON().op==='move') moves++});
    // The computer answers one decision per request. Keep the events of every reply until the turn comes back.
    async function table(action){
      const events=[];
      const settled=async r=>{
        if(r.url()!==url+'table' || r.request().postDataJSON().op==='check') return false;
        const body=await r.json().catch(()=>({}));
        events.push(...(body.events||[]));
        return body.ask?.kind!=='waiting';
      };
      const [response]=await Promise.all([page.waitForResponse(settled),action()]);
      const state=await response.json();
      assert(response.ok(),state.error);
      await page.waitForSelector('main:not([inert])');
      return {...state,events};
    }
    const click=selector=>page.locator(selector).first().click();
    const choice=action=>table(()=>click('main [data-action="'+action+'"]'));
    // The Leader's ability is still there to use, so the page asks once.
    const endTurn=()=>table(async()=>{await click('main [data-action=end_turn]');await click('#question [value=yes]');});
    async function drag(source,destination,valid=true){
      const from=await page.locator(source).first().boundingBox();
      const to=await page.locator(destination).first().boundingBox();
      const before=moves;
      await page.mouse.move(from.x+from.width/2,from.y+from.height/2);
      await page.mouse.down();
      await page.mouse.move(to.x+to.width/2,to.y+to.height/2,{steps:8});
      await page.waitForSelector('.floating');
      if(!valid){
        await page.mouse.up();
        await page.waitForSelector('.floating',{state:'detached'});
        assert.equal(moves,before);
        return;
      }
      await page.waitForSelector('.over');
      const state=await table(()=>page.mouse.up());
      assert.equal(moves,before+1);
      return state;
    }
    await table(()=>page.goto(url+'#table'));
    await click('#help');
    for(let i=0;i<5;i++) {
      await click('[data-guide="'+i+'"]');
      assert(await page.locator('#lesson img').isVisible());
    }
    await click('#closeDialog');
    await click('#preferences');
    await page.check('#still');
    await page.selectOption('#pace','quick');
    await click('#closeDialog');
    await click('#new');
    await page.fill('[name=seed]','7');
    await table(()=>click('form button'));
    await choice('keep_hand');
    await drag('.hand [data-card="153"]','.opponent .leader',false);
    const played=await drag('.hand [data-card="153"]','.you .slot');
    assert.equal(played.view.you.character_area[0].id,153);
    await endTurn();
    const gift=await drag('#don','.you .leader');
    assert.equal(gift.view.you.leader.don.length,1);
    await click('#don');
    await page.waitForSelector('.you .leader.aim');
    const second=await table(()=>click('.you .leader'));
    assert.equal(second.view.you.leader.don.length,2);
    const attack=await drag('.you .leader','.opponent .leader');
    assert(attack.events.some(e=>e.kind==='attack_declared'));
    console.log('Drag play, cancel, drag and tap DON!!, attack, guide and preferences passed.');
    await click('#decks');
    await page.waitForSelector('#playDeck:enabled');
    await page.fill('#deckName','East Blue');
    await click('#lineup [data-minus="ST01-002"]');
    await page.waitForSelector('#saveDeck:enabled');
    assert(await page.isDisabled('#playDeck'));
    await click('#saveDeck');
    await page.fill('#search','ST01-011');
    await click('#collection [data-preview="ST01-011"]');
    await click('#print [data-plus="ST01-011"]');
    await click('[data-back]');
    await page.waitForSelector('#playDeck:enabled');
    await click('#saveDeck');
    const unchanged=await table(()=>page.reload());
    assert.equal(unchanged.ask.decision,attack.ask.decision);
    await click('#new');
    await click('.seatCard[data-side=you]');
    await page.locator('[data-pick]').filter({hasText:'East Blue'}).click();
    await click('.seatCard[data-side=ai]');
    await click('[data-pick="ST-02"]');
    await page.fill('[name=seed]','7');
    let state=await table(()=>click('form button'));
    assert.equal(new Map(state.settings.deck.cards).get('ST01-011'),3);
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.setViewportSize({width:844,height:390});
    for(let i=0;i<250 && !state.view.result;i++){
      state=await table(()=>click('main [data-move="0"]'));
    }
    assert(state.view.result);
    console.log('Saved edited deck finished on turn',state.view.turn,state.view.result);
    await click('#decks');
    await page.selectOption('#base','blank');
    await page.fill('#search','OP01-060');
    await click('#collection [data-plus="OP01-060"]');
    await page.fill('#search','OP01-075');
    await page.waitForSelector('#collection [data-plus="OP01-075"]:enabled');
    console.log('Empty deck, leader selection and color filter passed.');
    await click('#closeDialog');
    await click('#new');
    await click('.seatCard[data-side=you]');
    await click('[data-pick="ST-01"]');
    await click('.seatCard[data-side=ai]');
    await click('[data-pick="ST-02"]');
    await page.fill('[name=seed]','7');
    await table(()=>click('form button'));
    await choice('keep_hand');
    const touch=await page.context().newCDPSession(page);
    await touch.send('Emulation.setTouchEmulationEnabled',{enabled:true});
    async function swipe(source,destination){
      const from=await page.locator(source).first().boundingBox();
      const to=await page.locator(destination).first().boundingBox();
      for(let i=0;i<=10;i++){
        const x=(from.x+from.width/2)*(1-i/10)+(to.x+to.width/2)*i/10;
        const y=(from.y+from.height/2)*(1-i/10)+(to.y+to.height/2)*i/10;
        await touch.send('Input.dispatchTouchEvent',{type:i?'touchMove':'touchStart',touchPoints:[{x,y}]});
      }
      return table(()=>touch.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]}));
    }
    const mobilePlay=await swipe('.hand [data-card="153"]','.you .slot');
    assert.equal(mobilePlay.view.you.character_area[0].id,153);
    await endTurn();
    const mobileGift=await swipe('#don','.you .leader');
    assert.equal(mobileGift.view.you.leader.don.length,1);
    await click('.you .leader');
    await click('[data-aim]');
    await page.waitForSelector('.opponent .leader.aim');
    const targeted=await table(()=>click('.opponent .leader'));
    assert(targeted.events.some(e=>e.kind==='attack_declared'));
    assert.deepEqual(errors,[]);
    console.log('Touch drag and visual attack targeting passed.');
  } finally {
    await browser?.close();
    server.kill('SIGINT');
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
