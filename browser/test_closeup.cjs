// Every small card can be read by pointing at it: the close-up shows the whole card and its rules text, inside the
// window and off the card it describes, and it never gets in the way of a click, a drag or a tap.
const {chromium,webkit}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');

const SIZES=[[1440,900],[1512,982],[960,600]];

// Runs in the page: what the close-up shows, measured in CSS pixels.
function measure(){
  const panel=document.querySelector('#closeup');
  if(!panel || panel.hidden) return null;
  const box=el=>{const r=el.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom,height:r.height};};
  return {box:box(panel),picture:box(panel.querySelector('img')),name:panel.querySelector('h3').textContent,
    text:[...panel.querySelectorAll('p')].map(p=>p.textContent).join('\n'),
    type:Math.min(...[...panel.querySelectorAll('p')].map(p=>parseFloat(getComputedStyle(p).fontSize)))};
}

async function run(engine){
  const server=spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const [ready]=await once(server.stdout,'data');
    const url=String(ready).match(/http:\/\/\S+/)[0];
    browser=await engine.launch();
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    page.setDefaultTimeout(8000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const click=selector=>page.locator(selector).first().click();
    const rest=()=>page.mouse.move(3,3);
    // Point at a card, then check the close-up against the card and the window.
    async function read(card,where,apart=true){
      await rest();
      await page.waitForSelector('#closeup',{state:'hidden'});
      await page.waitForSelector('main:not([inert])',{state:'attached'});
      await card.scrollIntoViewIfNeeded();
      const spot=await card.boundingBox();
      await page.mouse.move(spot.x+spot.width/2,spot.y+spot.height/2,{steps:2});
      await page.waitForSelector('#closeup:not([hidden])');
      await page.waitForTimeout(240);
      const seen=await page.evaluate(measure), {width,height}=page.viewportSize();
      const small=await card.evaluate(el=>{const r=el.getBoundingClientRect();return {left:r.left,top:r.top,right:r.right,bottom:r.bottom};});
      assert(seen.box.left>=0 && seen.box.top>=0 && seen.box.right<=width && seen.box.bottom<=height,where+': outside the window '+JSON.stringify(seen.box));
      assert(seen.type>=16,where+': rules text is '+seen.type+'px');
      if(apart) assert(seen.box.right<=small.left || seen.box.left>=small.right || seen.box.bottom<=small.top || seen.box.top>=small.bottom,where+': covers its own card');
      return seen;
    }
    await page.addInitScript(()=>{localStorage.setItem('grandline.preferences','{"still":true,"motion":"quick"}');});
    await page.goto(url+'#table');
    await page.waitForSelector('main .fan, main .hand, .intro');
    await click('#new');
    await click('.seatCard[data-side=you]');
    await click('[data-pick="ST-04"]');
    await page.fill('[name=seed]','7');
    await click('form button');
    await page.waitForSelector('[data-action="keep_hand"]');
    const opening=await read(page.locator('.fan .card').nth(2),'opening hand');
    assert(opening.name);
    await click('[data-action="keep_hand"]');
    await page.waitForSelector('.hand .card');
    await page.waitForSelector('main:not([inert])');
    const records=await page.evaluate(()=>match.cards);
    for(const [width,height] of SIZES){
      await page.setViewportSize({width,height});
      const cards=page.locator('.hand .card');
      for(let i=0;i<await cards.count();i++){
        const card=cards.nth(i), where='hand card '+i+' at '+width+'x'+height;
        const seen=await read(card,where);
        const record=records[await card.evaluate(el=>match.view.you.hand.find(c=>c.id===Number(el.dataset.card)).number)];
        assert.equal(seen.name,record.name,where);
        for(const part of [record.effect,record.trigger]) if(part) assert(seen.text.includes(part),where+': text is missing');
        assert(seen.picture.height>=(height<700?240:400),where+': picture is '+seen.picture.height+'px tall');
        // The pointed-at card stays whole inside the strip.
        const cut=await card.evaluate(el=>{const a=el.getBoundingClientRect(),b=el.parentElement.getBoundingClientRect();return Math.max(b.top-a.top,a.bottom-b.bottom);});
        assert(cut<=0,where+': cut off by '+cut+'px');
        // The copy tag leaves the printed name, the bottom sixth, free.
        const tag=await card.evaluate(el=>{const t=el.querySelector('.identity')?.getBoundingClientRect(),r=el.getBoundingClientRect();return t?(t.bottom-r.top)/r.height:0;});
        assert(tag<.5,where+': its tag covers the name');
      }
      await read(page.locator('.you .leader').first(),'Leader at '+width+'x'+height,height>700);
      await read(page.locator('.opponent .leader').first(),'rival Leader at '+width+'x'+height,height>700);
    }
    console.log('Opening hand, hand and both Leaders are readable at '+SIZES.map(s=>s.join('x')).join(', ')+'.');

    // Clicking, dragging and leaving all put it away.
    await page.setViewportSize({width:1440,height:900});
    const first=page.locator('.hand .card').first();
    await read(first,'before a click');
    await first.click();
    await page.waitForSelector('dialog[open] .inspect');
    assert.equal(await page.evaluate(measure),null);
    await click('#closeDialog');
    await read(first,'before a drag');
    await page.mouse.down();
    await page.mouse.move(700,420,{steps:6});
    await page.waitForTimeout(250);
    assert.equal(await page.evaluate(measure),null);
    await page.keyboard.press('Escape');
    await page.mouse.up();
    await read(first,'before leaving');
    await rest();
    await page.waitForSelector('#closeup',{state:'hidden'});

    // The deck builder is a dialog: the close-up has to open above it.
    await click('#decks');
    await page.waitForSelector('#collection .art');
    const picked=await read(page.locator('#collection .art').nth(3),'deck builder');
    assert(await page.evaluate(()=>!!document.querySelector('dialog[open] #closeup')),'the close-up is behind the deck builder');
    assert(picked.name);
    await rest();
    await page.setViewportSize({width:960,height:600});
    await page.uncheck('#fit');
    await page.fill('#search','OP05-096');
    await page.waitForFunction(()=>document.querySelectorAll('#collection .art').length===1);
    await read(page.locator('#collection .art').first(),'longest text at 960x600',false);
    await page.setViewportSize({width:1440,height:900});
    await rest();
    await page.keyboard.press('Escape');

    await page.goto(url+'#collection');
    await page.click('.setShelf [data-set="OP-01"]');
    await page.waitForSelector('#binder [data-inspect] img');
    await read(page.locator('#binder [data-inspect]').nth(4),'card collection');
    await page.goto(url+'#home');
    await page.waitForSelector('.orbit img');
    const large=await page.locator('.orbit button').nth(1).boundingBox();
    await page.mouse.move(large.x+large.width/2,large.y+large.height/2,{steps:2});
    await page.waitForTimeout(300);
    assert.equal(await page.evaluate(measure),null,'the main menu picture should not open a close-up');
    assert.deepEqual(errors,[]);

    // A tap opens the inspection dialog instead.
    const phone=await browser.newContext({viewport:{width:844,height:390},hasTouch:true});
    const hand=await phone.newPage();
    await hand.goto(url+'#table');
    await hand.waitForSelector('.hand .card');
    await hand.locator('.hand .card').first().tap();
    await hand.waitForSelector('dialog[open] .inspect');
    await hand.waitForTimeout(250);
    assert.equal(await hand.evaluate(measure),null);
    console.log(engine.name()+': click, drag, leaving, deck builder, collection, longest text and touch passed.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');
  }
}
// The Mac app draws with WebKit: run with --webkit where that browser is installed.
run(process.argv.includes('--webkit')?webkit:chromium).catch(e=>{console.error(e);process.exitCode=1;});
