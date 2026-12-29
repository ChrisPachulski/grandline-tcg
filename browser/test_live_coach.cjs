// Tapping a recommendation opens a comparison. Only a separate, explicit play can change the real table.
// A slow answer must never follow the player across decisions, changes of view or closing a panel.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),{once}=require('node:events');
const path=require('node:path'),fs=require('node:fs'),os=require('node:os'),assert=require('node:assert/strict');
const {GPU,settled,resized}=require('./settle.cjs');
const {deck,opponent}=require('./web/study-example.json').record.settings;
async function run(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-coach-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let browser;
 try{
  const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:GPU});
  const p=await browser.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce',hasTouch:true});
  p.setDefaultTimeout(30000);
  const errors=[],sent=[],hints=[];
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)});
  p.on('request',r=>{
   if(r.url()===base+'table')sent.push(r.postDataJSON().op);
   if(r.url()===base+'replay'&&r.postDataJSON().forecast)hints.push(r.postDataJSON());
  });
  const wait=()=>p.waitForFunction(()=>match?.ask.yours&&!busy);
  const tap=s=>p.locator(s).first().tap();
  const shot=async id=>{await settled(p);if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,id+'.jpg'),quality:94})};
  const start=async(mode='bot')=>{
   await p.evaluate(async options=>{await update({op:'new',level:'fast',first:'you',seed:4,...options})},{mode,deck,opponent});
   await p.waitForSelector('.fan');await wait();
  };
  const model=async()=>{
   await p.waitForSelector('#liveTip[data-ready]');
   assert.equal(await p.getAttribute('#liveTip','data-step'),String(await p.evaluate(()=>match.ask.decision)));
   return await p.getAttribute('#liveTip','data-ready')==='model';
  };
  await p.goto(base+'#table');await p.waitForSelector('.fan');await wait();await start();
  assert.equal(await p.locator('#liveTip').count(),0);
  await tap('#moveGuide');await p.waitForSelector('[data-guide-ready]');await p.check('#pinCoach');
  await tap('[data-guide-dismiss]');await p.waitForSelector('dialog[open]',{state:'detached'});await model();
  for(const [w,h] of [[1512,982],[844,390],[667,375],[390,844],[320,568],[1280,800]]){
   await resized(p,w,h);await shot('opening-'+w);
   const blocked=await p.evaluate(()=>{
    const b=document.querySelector('#liveTip').getBoundingClientRect();
    return [...document.querySelectorAll('.openingActions button')].some(el=>{
     const r=el.getBoundingClientRect();
     return !r.width||r.bottom>innerHeight+1||b.bottom>innerHeight+1||
      b.bottom>r.top+.5&&b.top<r.bottom-.5&&b.right>r.left&&b.left<r.right;
    });
   });
   assert(!blocked,'advice overlaps a move at '+w+' × '+h);
  }
  await tap('.openingActions .gold');await p.waitForSelector('.mat .hand');await wait();sent.length=0;
  const estimated=await model();
  if(process.env.GRANDLINE_NEED_ADMIRAL)assert(estimated,'Admiral forecast required');
  if(estimated){
   await shot('first');await tap('#liveTip');await p.waitForSelector('.forecastRow');await shot('comparison');
   assert.match(await p.innerText('#coachReason'),/OP01-016/);
   assert.match(await p.innerText('#coachReason'),/Look at 5 cards/);
   assert.doesNotMatch(await p.innerText('#coachReason'),/Draw 2 cards/);
   // Rotating a device reflows the same decision between the dock and the list. Keep the open selector alive.
   await resized(p,390,844);
   const alternate=await p.locator('.forecastRow').nth(1).getAttribute('data-option');
   await p.locator('.forecastRow').nth(1).tap();
   assert.equal(await p.inputValue('#probeMove'),alternate,'selection remains available after rotation');
   assert.deepEqual(sent,[]);
   await tap('#coachList');await resized(p,1280,800);
   assert.equal(await p.inputValue('#probeMove'),alternate);
   await p.selectOption('#probeMove','0');
   assert.equal(await p.locator('.forecastRow[aria-pressed=true]').getAttribute('data-option'),'0');
   await tap('#commitCoach');
  }else{
   await tap('#liveTip');await p.selectOption('#guideChoice','0');await tap('#guideUse');
  }
  await p.waitForSelector('.tray');await wait();await model();await shot('tray');
  const number=hints.length;
  assert.deepEqual(sent,['move']);
  await tap('[data-tray=hide]');await p.waitForSelector('[data-tray=show]');
  assert.equal(await p.locator('#liveTip').count(),1,'the suggestion should move to the board');
  await model();await tap('[data-tray=show]');await p.waitForSelector('.tray');
  assert.equal(await p.locator('.tray #liveTip').count(),1,'reopening a search restores its advice');
  await model();assert.equal(hints.length,number,'redrawing the same position needs no new forecast');
  assert.equal(await p.locator('.trayCards .miss [data-advised]').count(),0);
  await start('extra_ranked');assert.equal(await p.locator('#liveTip').count(),0);
  assert(await p.isHidden('#moveGuide'));assert.equal(hints.length,number);
  await p.goto(base+'#arenas');await p.waitForSelector('#arenaLaunch');
  await tap('#arenaLaunch');await p.waitForFunction(()=>match?.practice&&!busy&&match.ask.yours);
  if(estimated&&await model()){
   await tap('#liveTip');await p.waitForSelector('.forecastRow');
   const other=await p.evaluate(()=>match.ask.choices.find(c=>c.do==='play_card'&&!document.querySelector('[data-option="'+c.n+'"]'))?.n);
   assert(Number.isInteger(other));
   const request=p.waitForResponse(r=>r.url()===base+'replay'&&r.request().postDataJSON().focus===other);
   await p.selectOption('#probeMove',String(other));
   const answer=await (await request).json();
   assert(answer.forecast?.rows.some(r=>r.choice===other));
   await p.waitForSelector('.forecastRow[data-option="'+other+'"][aria-pressed=true]');
   assert.equal(await p.evaluate(()=>match.practice.count),0);
   await shot('extra');await tap('#closeCoach');
   // Hold the fully computed response. Undo while the recommendation is in transit.
   await p.evaluate(()=>{
    const hint=watcher.hint;
    const held=new Promise(ok=>{window.deliverHint=ok});
    watcher.hint=async(...args)=>{
     watcher.hint=hint;
     const report=await hint(...args);
     window.delayedStep=report.decision;
     await held;
     return report;
    };
   });
   try{
    await tap('.dock .plannedAttack');await p.waitForFunction(()=>match.practice?.count===1&&match.ask.yours&&!busy);
    await p.waitForFunction(()=>window.delayedStep===match.ask.decision);
    assert(!await p.locator('#liveTip[data-ready]').count());
    await tap('#studyUndo');await p.waitForFunction(()=>match.practice.count===0&&!busy);
    await model();
   }finally{await p.evaluate(()=>window.deliverHint());}
   await settled(p);assert.equal(await p.getAttribute('#liveTip','data-step'),'58');
   assert.equal(await p.evaluate(()=>match.practice.count),0);
   await tap('#liveTip');await tap('#disableCoach');assert.equal(await p.locator('#liveTip,[data-advised],.coachPin').count(),0);
  }
  assert.deepEqual(errors,[]);
  console.log('Admiral estimates:',estimated,'• consent, six openings, search and restore, no ranked hints, extra choice and delayed replies.');
 }finally{
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
