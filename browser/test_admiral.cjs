// The level Admiral in the page: chosen in Play, a whole match with a Rust server that dies on the way, the table open
// to look around while it thinks, a rematch, and a server without the level. GL_ADMIRAL_SHOTS=folder keeps pictures.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path'),os=require('node:os'),fs=require('node:fs');
const assert=require('node:assert/strict');
const {resized,kept}=require('./settle.cjs');

const built=process.env.GRANDLINE_ADMIRAL||path.join(__dirname,'..','engine-rs','target','release','grandline-engine');
const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-admiral-'));
const down=path.join(home,'down'), engine=path.join(home,'grandline-engine');

function start(admiral){
  return spawn('python3',['-B',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home,GRANDLINE_ADMIRAL:admiral},stdio:['ignore','pipe','inherit']});
}
async function stop(server){
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
}
const address=async server=>String((await once(server.stdout,'data'))[0]).match(/http:\/\/127\.0\.0\.1:\d+/)[0];

async function run(){
  if(!fs.existsSync(built)){
    if(process.env.GRANDLINE_NEED_ADMIRAL==='1')throw Error('the Rust server is not built');
    console.log('Skipped: build the Rust server first (cargo build --release in engine-rs).');return;
  }
  // The real server behind a switch: while the file named down exists it ends at once, as one that cannot run does.
  fs.writeFileSync(engine,'#!/bin/sh\n[ -e "'+down+'" ] && exit 1\nexec "'+built+'" "$@"\n',{mode:0o755});
  let server=start(engine),browser;
  try{
    const url=await address(server);
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const p=await browser.newPage({viewport:{width:1280,height:800}});
    // The header's status and the list say who is thinking: both are read here, as the flat view draws them.
    await kept(p,{view:'flat',moves:'beside'});
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.setDefaultTimeout(15000);
    const shot=async key=>{if(process.env.GL_ADMIRAL_SHOTS)await p.screenshot({path:path.join(process.env.GL_ADMIRAL_SHOTS,key+'.png')});};
    const op=(r,name)=>r.url()===url+'/table'&&r.request().postDataJSON()?.op===name;

    // Chosen among the levels at every size, never with a rival.
    await p.goto(url+'/#play');
    for(const [width,height] of [[844,390],[390,844],[667,320],[1280,800]]){
      await resized(p,width,height);
      await p.waitForSelector('[name=level][value=admiral]+span');
      for(const selector of ['#startDuel','[name=level][value=rookie]+span','[name=level][value=admiral]+span','[name=first][value=ai]+span']){
        const box=await p.locator(selector).boundingBox();
        assert(await p.locator(selector).evaluate(el=>el.scrollWidth<=el.clientWidth+1),selector+' spills at '+width);
        assert(box&&box.x>=0&&box.x+box.width<=width+1&&box.y>=0&&box.y+box.height<=height+1,selector+' clipped at '+width);
      }
      await p.check('[name=level][value=admiral]');
      await shot('play-'+width);
      await p.click('#rivalButton');
      assert.equal(await p.getAttribute('[data-skill=admiral]','aria-pressed'),'true');
      assert.match(await p.textContent('.rivalHint'),/Classic AI/);
      await p.click('[data-rival=guard]');
      assert.notEqual(await p.getAttribute('[data-skill=admiral]','aria-pressed'),'true');
      await p.click('[data-skill=admiral]');
      assert(await p.locator('#acceptRival').isDisabled(),'no rival plays as Admiral');
      const box=await p.locator('#plainAI').boundingBox();
      assert(box.y+box.height<=height,'Classic AI clipped at '+width);
      await shot('rivals-'+width);
      await p.click('#plainAI');
      assert.equal(await p.inputValue('[name=level]:checked'),'admiral');
    }
    await p.goto(url+'/#preferences');
    if(await p.locator('.preferences [name=level]').count())assert.equal(await p.locator('.preferences [value=admiral]').count(),1);
    await p.goto(url+'/#play');
    await p.waitForSelector('[name=level][value=admiral]+span');
    await p.check('[name=level][value=admiral]');

    await p.emulateMedia({reducedMotion:'reduce'});
    await p.fill('[name=seed]','5');
    await p.click('#startDuel');
    await p.waitForSelector('.fan');
    assert.equal(await p.evaluate(()=>match.settings.level),'admiral');

    let slow=0, looked=false, died=false, longest=0, asked=0;
    await p.route('**/table',async route=>{
      if(slow&&route.request().postDataJSON()?.op==='advance'){slow--;await new Promise(r=>setTimeout(r,1500));}
      await route.continue();
    });
    p.on('response',async r=>{if(op(r,'advance')){asked++;await r.finished();longest=Math.max(longest,r.request().timing().responseEnd);}});
    const over=()=>p.locator('.finish').count();
    // Ending a turn without a move asks once: the test means it.
    const endTurn=async()=>{
      await p.locator('main [data-move]',{hasText:'End'}).first().click();
      await p.waitForSelector('#question .gold',{timeout:1500}).then(button=>button.click(),()=>{});
    };
    for(let i=0;i<400;i++){
      await p.waitForSelector('.finish,main:not([inert]) [data-move="0"]',{timeout:40000});
      if(await over())break;
      const turn=await p.evaluate(()=>match.view.turn), main=await p.evaluate(()=>match.ask.kind==='main');
      if(!looked&&turn>=3&&main){
        // A slow answer: the table says who is thinking, and a card can be read meanwhile.
        slow=1;
        await endTurn();
        await p.waitForFunction(()=>pondering);
        assert.match(await p.textContent('.actions h2'),/Admiral is thinking/);
        assert.match(await p.textContent('#status'),/Admiral is thinking/);
        await shot('thinking');
        await p.locator('.mat [data-card]').first().click();
        await p.waitForSelector('dialog[open] .inspect');
        assert(await p.evaluate(()=>pondering),'read while it thinks');
        await shot('thinking-inspect');
        await p.keyboard.press('Escape');
        looked=true;continue;
      }
      if(looked&&!died&&turn>=5&&main){
        // The Rust server dies and does not come back: a plain message, the match as it was, then on once it is back.
        fs.writeFileSync(down,'');
        const kids=spawn('pkill',['-9','-P',String(server.pid),'-f',path.basename(built)+' serve']);await once(kids,'exit');
        await endTurn();
        await p.waitForSelector('#notice:has-text("The Admiral did not answer")',{timeout:20000});
        assert.match(await p.textContent('#notice'),/Your match is safe/);
        const before=await p.evaluate(()=>JSON.stringify(match.view));
        assert.doesNotMatch(await p.textContent('#status'),/thinking/);
        await shot('server-down');
        await p.click('#reload');
        await p.waitForSelector('#notice:has-text("The Admiral did not answer")',{timeout:20000});
        assert.equal(await p.evaluate(()=>JSON.stringify(match.view)),before,'nothing is lost');
        fs.rmSync(down);
        await p.click('#reload');
        await p.waitForSelector('#notice',{state:'hidden'});
        died=true;continue;
      }
      const moved=p.waitForResponse(r=>op(r,'move'));
      await p.locator('main [data-move="0"]').first().click();
      assert((await moved).ok());
    }
    assert(await over(),'the match ends');
    assert(looked&&died,'the match was long enough for both checks');
    await shot('finish');
    const settings=await p.evaluate(()=>match.settings), token=await p.evaluate(()=>match.token);
    assert.equal(settings.level,'admiral');
    await p.click('#rematch');
    await p.waitForFunction(old=>match.token!==old,token);
    await p.waitForSelector('.fan');
    assert.equal(await p.evaluate(()=>match.settings.level),'admiral');
    await p.goto(url+'/#history');await p.reload();await p.waitForSelector('.record');
    assert.deepEqual(errors,[]);
    console.log('A whole match at Admiral, seed 5: turn',await p.evaluate(()=>document.querySelector('.record').textContent.trim().slice(0,60)),
      '·',asked,'computer decisions, longest answer',Math.round(longest),'ms with the planned 1,500 ms wait');
    await stop(server);

    // The same page without the Rust server: no such level anywhere, and an old choice of it falls back.
    server=start('');
    const plain=await address(server);
    const q=await browser.newPage({viewport:{width:1280,height:800}});
    await q.addInitScript(()=>localStorage.setItem('grandline.defaults',JSON.stringify({first:'you',level:'admiral'})));
    await q.goto(plain+'/#play');
    await q.waitForSelector('#startDuel');
    assert.equal(await q.locator('[value=admiral]').count(),0);
    assert.equal(await q.inputValue('[name=level]:checked'),'full');
    await q.click('#rivalButton');
    assert.equal(await q.locator('[data-skill]').count(),3);
    await q.keyboard.press('Escape');
    await q.check('[name=level][value=fast]');
    await q.click('#startDuel');
    await q.waitForSelector('.fan');
    console.log('Without the Rust server the level is not offered and other matches start.');
  }finally{
    await browser?.close();
    await stop(server);
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
