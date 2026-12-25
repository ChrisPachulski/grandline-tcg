// Two isolated browser profiles, one shared captain and one opponent. Localhost only.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const {mkdtempSync,rmSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');
async function run(){
  const root=mkdtempSync(path.join(os.tmpdir(),'grandline-host-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'host.py'),'run','--port','0','--state',root],
    {env:{...process.env,HOME:root}});
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const errors=[];
    async function page(width,height,name){
      const p=await browser.newPage({viewport:{width,height},reducedMotion:'reduce',hasTouch:height<500});
      // These answers are pressed in the list, so it stands beside the table.
      await kept(p,{moves:'beside'});
      p.setDefaultTimeout(7000);p.on('pageerror',e=>errors.push(e.message));
      // A native dialog shows nothing in the Mac app; the page must ask in its own question instead.
      p.on('dialog',d=>{errors.push('native '+d.type()+': '+d.message());d.dismiss().catch(()=>{});});
      await p.goto(url+'#profile');await p.fill('#nickname',name);await p.click('#rename button');
      await p.click('#hostSync');return p;
    }
    async function shot(p,name){
      if(!process.env.GL_SHOTS_DIR)return;
      await p.waitForTimeout(250);
      await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.jpg'),quality:94});
    }
    const mac=await page(1160,740,'Sundown');
    await mac.click('#enableHost');await mac.waitForSelector('#hostSync:text("Synced")');
    await mac.goto(url+'#decks');
    await mac.click('[data-build="ST-01"]');await mac.fill('#deckName','East Blue');
    await mac.click('#saveDeck:enabled');await mac.waitForSelector('#saveDeck:text("Saved")');
    await mac.keyboard.press('Escape');await mac.goto(url+'#profile');
    await mac.click('#hostSync');await mac.click('#linkCode');
    await mac.waitForSelector('#pairCode:not(:empty)');
    const phone=await page(750,292,'Drift');
    await phone.fill('#pairInput',await mac.textContent('#pairCode'));
    await phone.click('#pairDevice button');await phone.waitForSelector('#hostSync:text("Synced")');
    assert.equal(await phone.inputValue('#nickname'),'Sundown');
    await phone.click('#hostSync');await shot(phone,'linked');await phone.keyboard.press('Escape');
    await mac.keyboard.press('Escape');
    for(const p of [phone,mac]){
      await p.goto(url+'#decks');
      await p.click('.savedDecks [data-build]');
      await p.waitForSelector('#saveDeck:enabled');
      assert.equal(await p.inputValue('#deckName'),'East Blue');
    }
    for(const [p,name] of [[phone,'East Blue mobile'],[mac,'East Blue Mac']]){
      await p.fill('#deckName',name);await p.click('#saveDeck:enabled');
      await p.waitForSelector('#saveDeck:text("Saved")');
      await p.keyboard.press('Escape');
    }
    await phone.reload();await phone.waitForSelector('.savedDecks .box:nth-child(2)');
    assert.match(await phone.innerText('.savedDecks'),/conflict/);
    // The pack saved before the store opens one set pack for free, once for the captain on every device.
    await phone.goto(url+'#store');await phone.click('.shopWindow [data-free]');
    await phone.click('dialog#question[open] [value=yes]');await phone.waitForSelector('.pullGrid');
    await mac.goto(url+'#store');await mac.waitForSelector('.storeHead .purse');
    assert.equal(await mac.innerText('.storeHead .purse span'),'Berries');
    assert.equal(await mac.locator('[data-free]').count(),0);
    const rival=await page(844,390,'Dawn');
    await rival.click('#enableHost');await rival.waitForSelector('#hostSync:text("Synced")');
    for(const p of [mac,rival]){
      await p.goto(url+'#play');await p.click('[data-group="ranked"]');await p.click('#findMatch');
    }
    await mac.waitForSelector('main .opening,main [data-move]');
    await phone.goto(url+'#profile');await phone.click('#hostSync');
    await phone.click('#resumeHost');
    await phone.waitForSelector('main .opening,main [data-move]');
    await rival.click('header .brand');await rival.click('#leaveRoom');await rival.click('dialog#question[open] [value=yes]');
    await phone.waitForSelector('.finish');await mac.waitForSelector('.finish');
    for(const p of [phone,mac]){
      await p.goto(url+'#profile');await p.waitForSelector('.rankBar');
      assert.equal(await p.textContent('.rankBar span'),'150 XP');
      await p.goto(url+'#history');await p.waitForSelector('.record');
      assert.equal(await p.locator('.record').count(),1);
    }
    await phone.goto(url+'#health');await phone.waitForSelector('.hostStats');await shot(phone,'service');
    const command=async(p,op,selector)=>{
      // The computer answers one decision per request: wait for the reply that hands the turn back.
      const settled=async r=>r.url()===url+'table'&&(r.request().postDataJSON().op===op||op!=='draft'&&r.request().postDataJSON().op==='advance')&&
        (await r.json().catch(()=>({}))).ask?.kind!=='waiting';
      const [res]=await Promise.all([p.waitForResponse(settled),
        p.locator(selector).first().click()]);
      const state=await res.json();assert(res.ok(),state.error);
      if(op!=='draft')await p.waitForSelector('#game:not([inert])');return state;
    };
    await mac.goto(url+'#play');
    await mac.click('[data-group=events]');await mac.click('[data-event="OP-01"]');
    for(let i=0;i<72;i++){
      const p=i<12?mac:phone;
      if(i===12){
        await p.goto(url+'#play');await p.click('[data-group=events]');await p.click('[data-event="OP-01"]');
        await p.waitForSelector('[data-auto]');await shot(p,'draft-resume');
      }
      await p.waitForSelector('[data-auto]');
      const state=await command(p,'draft','[data-auto]');
      assert.equal(state.pool.length,i+1);
    }
    await command(phone,'draft','[data-fill]');
    let state=await command(phone,'new','#startDuel');
    assert.equal(state.settings.mode,'draft');
    for(let i=0;i<350&&!state.view.result;i++){
      if(i===5){
        await mac.goto(url+'#home');
        await mac.click('.continue');await mac.waitForSelector('main [data-move]');
      }
      state=await command(i<5?phone:mac,'move','main [data-move]');
    }
    assert(state.view.result);
    await phone.goto(url+'#history');
    await phone.waitForSelector('.record:nth-of-type(2)');
    assert.equal(await phone.locator('.record').count(),2);
    await phone.goto(url+'#play');await phone.click('[data-group=events]');
    assert.match(await phone.innerText('[data-event="OP-01"]'),/1 win\b|1 loss\b/i);
    console.log('72 picks moved to phone after 12, draft duel resumed on desktop and result synced back.');
    assert.deepEqual(errors,[]);
    console.log('Linked profiles, concurrent deck copies, shared pack, seat handoff, ranked settlement and history passed.');
  }finally{
    await browser?.close();
    server.kill('SIGINT');if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    rmSync(root,{recursive:true,force:true});
  }
}
run().catch(e=>{console.error(e);process.exitCode=1});
