// Full page, real worker and captain storage. No external opponent or live data.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path'),os=require('node:os'),fs=require('node:fs');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-rivals-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'host.py'),'run','--port','0','--state',path.join(home,'state')],{env:{...process.env,HOME:home}});
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/127\.0\.0\.1:\d+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const p=await browser.newPage({viewport:{width:1280,height:800}});
    // These answers are pressed in the list, so it stands beside the table.
    await kept(p,{moves:'beside'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.setDefaultTimeout(13000);
    async function shot(key){
      if(!process.env.GL_RIVAL_SHOTS)return;
      await p.screenshot({path:path.join(process.env.GL_RIVAL_SHOTS,key+'.png')});
    }
    const go=tab=>p.goto(url+'/#'+tab);
    await go('profile');
    await p.click('#hostSync');await p.click('#enableHost');await p.waitForSelector('#hostSync:text("Synced")');
    await go('store');
    await p.click('.windowBuy [data-free]');await p.click('dialog#question[open] [value=yes]');
    await p.waitForSelector('.pullGrid');
    await p.waitForSelector('.sealedPack',{state:'detached'});
    const picks=await p.evaluate(()=>harbor.profile.captain.last.picks);
    await p.click('#showAll');
    await p.waitForTimeout(750);
    await shot('pack');
    await p.click('#highlights');await p.waitForSelector('.showcase');
    await p.waitForTimeout(380);await shot('showcase');
    const name=await p.textContent('#showRarity');
    await p.keyboard.press('ArrowRight');assert.notEqual(await p.textContent('#showRarity'),name);
    await p.click('#inBinder');
    await p.waitForSelector('#binder [data-inspect]');
    assert.deepEqual((await p.locator('#binder [data-inspect]').evaluateAll(list=>list.map(el=>el.dataset.inspect))).sort(),[...picks].sort());
    assert.equal(await p.evaluate(()=>harbor.profile.captain.packs),0);
    await p.click('#clear');
    await p.click('#closeSets');
    assert.equal(await p.getAttribute('#closeSets','aria-pressed'),'true');
    await p.click('.setShelf [data-set="OP-01"]');
    await p.click('#findMissing');
    assert.equal(await p.inputValue('[data-filter=owned]'),'missing');
    assert.equal(await p.locator('#binder article:not(.missing)').count(),0);
    await p.click('#clear');
    await p.click('.setShelf [data-set="OP-01"]');
    await p.click('#setPacks');
    await p.waitForSelector('.packTile[data-window="OP-01"][aria-pressed=true]');
    assert.equal(await p.evaluate(()=>harbor.profile.captain.packs),0);
    await go('play');
    for(const [width,height] of [[1280,800],[844,390],[390,844],[667,320]]){
      await p.setViewportSize({width,height});
      await p.waitForSelector('#rivalButton');
      await shot('play-'+width);
      await p.click('#rivalButton');
      assert.equal(await p.locator('[data-rival]').count(),3);
      await p.click('[data-rival=pressure]');
      assert.equal(await p.getAttribute('[data-skill=rookie]','aria-pressed'),'true');
      const accept=await p.locator('#acceptRival').boundingBox();
      assert(accept.y+accept.height<=height && await p.locator('#acceptRival').evaluate(el=>{
        const r=el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x+r.width/2,r.bottom-2));
      }),'rival confirmation clipped at '+width);
      await shot('rivals-'+width);
      await p.click('#acceptRival');
      await p.waitForSelector('#startDuel');
      assert.equal(await p.inputValue('[name=level]:checked'),'rookie');
      for(const selector of ['#rivalButton','#startDuel','[name=level][value=full]+span']){
        const box=await p.locator(selector).boundingBox();
        assert(box && box.x>=0 && box.x+box.width<=width+1 && box.y>=0 && box.y+box.height<=height+1,selector+' clipped at '+width);
      }
    }
    await p.setViewportSize({width:1280,height:800});
    await p.emulateMedia({reducedMotion:'reduce'});
    await p.fill('[name=seed]','1');await p.click('#startDuel');
    await p.waitForSelector('.fan');
    assert.match(await p.textContent('.rivalLine'),/Rin · Rookie/);
    await p.reload();await p.waitForSelector('.fan');
    assert.equal(await p.evaluate(()=>match.settings.style),'pressure');
    for(let i=0;i<320;i++){
      await p.waitForSelector('.finish,main:not([inert]) [data-move="0"]');
      if(await p.locator('.finish').count())break;
      const moved=p.waitForResponse(r=>r.url()===url+'/table' && r.request().postDataJSON()?.op==='move');
      await p.locator('main [data-move="0"]').click();
      assert((await moved).ok());
    }
    await p.waitForSelector('.finish');
    const win=await p.textContent('.finish h2')==='Victory';
    assert(win,'seed 1 should earn the first star');
    assert.match(await p.textContent('.rivalMedal'),/Rookie cleared/);
    assert.equal(await p.textContent('#nextRival'),'Play Veteran');
    await shot('victory');
    await p.click('#nextRival');
    await p.waitForSelector('.fan');
    assert.equal(await p.evaluate(()=>match.settings.level),'fast');
    assert.equal(await p.evaluate(()=>match.settings.style),'pressure');
    await go('history');await p.reload();await p.waitForSelector('.record');
    assert.match(await p.textContent('.record small'),/Rin · Rookie/);
    await go('play');await p.click('#rivalButton');
    assert.equal(await p.locator('[data-rival=pressure] .cleared').count(),win?1:0);
    await p.click('[data-rival=pressure]');
    assert.equal(await p.getAttribute('[data-skill='+(win?'fast':'rookie')+']','aria-pressed'),'true');
    assert.deepEqual(errors,[]);
    console.log('Pack, highlights, last pull, four layouts, named rival, reload, completed bot game, history and medals passed. Win:',win);
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
