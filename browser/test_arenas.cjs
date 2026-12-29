// The Arena route, camera, live coach and isolated practice exercise all use the same real table.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process'),{once}=require('node:events');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os'),assert=require('node:assert/strict');
const {settled,resized,GPU}=require('./settle.cjs');
const shot=async (p,title)=>{if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,title+'.jpg'),quality:93})};
async function run(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-islands-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let b;
 try{
  const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  b=await chromium.launch({args:GPU});
  const p=await b.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce',hasTouch:true});
  const errors=[],posts=[];
  p.setDefaultTimeout(35000);
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)});
  p.on('console',m=>{if(m.type()==='error')console.error(m.text())});
  p.on('request',r=>{if(r.url()===base+'table')posts.push(r.postDataJSON().op)});
  await p.goto(base);await p.waitForSelector('.landing');await settled(p);await shot(p,'01-home');
  assert.equal(await p.locator('#openArena').count(),1,'go straight to the arena from home');
  assert.equal(await p.locator('#homeTraining').count(),1,'training is one action from the menu');
  await p.tap('#openArena');await p.waitForSelector('#arenaLaunch');await p.waitForSelector('#arenaWater[data-ready]');
  assert.equal(await p.getAttribute('#arenaWater','data-ready'),'3d');
  const count=await p.locator('[data-port]').count();assert(count>=10);
  const names=new Set(),scenes=new Set();
  for(let i=0;i<count;i++){
   await p.locator('[data-port]').nth(i).tap();await settled(p);await shot(p,'port-'+i);
   names.add(await p.innerText('#portName'));
   const jpg=await p.screenshot({clip:{x:0,y:150,width:470,height:420}});
   scenes.add(jpg.toString('base64'));
  }
  assert.equal(names.size,count);assert.equal(scenes.size,count);
  await p.locator('[data-port]').first().tap();await settled(p);await shot(p,'02-lobby');
  assert.equal(await p.locator('#exploreArena').count(),1);
  await p.tap('#exploreArena');await p.waitForSelector('#orbitPad');
  const scene=async()=>p.screenshot({clip:{x:490,y:230,width:530,height:480}});
  const original=await scene();
  await p.mouse.move(530,420);await p.mouse.down();await p.mouse.move(907,528,{steps:6});await p.mouse.up();
  await p.tap('#closer');await settled(p);
  assert(!original.equals(await scene()),'dragging and zooming move the camera');
  await shot(p,'02-orbit');
  await p.tap('#centerPort');await settled(p);
  assert(original.equals(await scene()),'reset restores the exact reduced-motion view');
  await p.tap('#showStage');await settled(p);assert(!original.equals(await scene()),'the empty table appears in this port');
  await p.keyboard.press('Escape');await p.waitForSelector('#arenaLaunch');
  assert(await p.isHidden('#orbitPad'));
  assert.equal(await p.locator('[data-lens]').count(),4);
  await p.tap('#arenaLaunch');
  await p.waitForFunction(()=>match?.practice&&!busy&&match.ask.yours&&match.view.turn===9);
  await p.waitForSelector('#liveTip[data-ready]');await settled(p);await shot(p,'03-table');
  assert.equal(await p.evaluate(()=>match.view.opponent.hand),null);
  assert.equal(await p.getAttribute('#arenaWater','data-ready'),'3d');
  if(await p.getAttribute('#liveTip','data-ready')==='model'){
   assert(await p.locator('#game [data-advised]').count());
   await p.tap('#liveTip');await p.waitForSelector('.forecastRow');await settled(p);await shot(p,'04-coach');
   assert((await p.locator('.forecastRow').count())>=2);
   assert.match(await p.innerText('#modal'),/40/);
   await p.locator('.forecastRow').nth(1).click();
   assert.equal(await p.evaluate(()=>match.practice.count),0);
   await p.keyboard.press('Escape');
  }
  await p.tap('#preferences');
  const hand=await p.locator('.hand .card').first().boundingBox();
  for(const lens of ['map','near','wide','harbor']){
   await p.selectOption('#arenaLens',lens);await p.tap('#closeDialog');await settled(p);
   await shot(p,'view-'+lens);
   const label={map:'Overhead',near:'Ringside',wide:'Wide',harbor:'Harbor'}[lens];
   assert.equal(await p.innerText('#cameraCycle span'),label);
   assert((await p.getAttribute('#cameraCycle','aria-label')).includes(label));
   assert.equal(await p.evaluate(()=>match.view.turn),9);
   if(lens==='wide'){
    const width=(await p.locator('.hand .card').first().boundingBox()).width;
    assert(Math.abs(width-hand.width)<=1,'a wider harbor must keep hand cards at full size');
    assert(await p.evaluate(()=>[...document.querySelectorAll('.side .board .card')].every(c=>{
     const r=c.getBoundingClientRect();return r.width>=96&&c.contains(document.elementFromPoint(r.x+r.width*.5,r.y+r.height*.30));
    })),'board cards remain legible and reachable');
   }
   await p.tap('#preferences');
  }
  await p.tap('#closeDialog');
  for(const [w,h] of [[1440,900],[1024,768],[844,390],[667,375],[390,844],[1280,800]]){
   await resized(p,w,h);await shot(p,'game-'+w);
   const issues=await p.evaluate(()=>{
    const found=[];
    for(const node of document.querySelectorAll('body>header button,.dock .gold,.dock .plannedAttack,#liveTip')){
     const r=node.getBoundingClientRect();
     if(!r.width)continue;
     if(r.left<-.5||r.right>innerWidth+.5||r.y<-.5||r.bottom>innerHeight+.5&&!node.closest('aside'))found.push(node.id||node.className);
     if(!node.disabled&&r.bottom<=innerHeight&&!node.contains(document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)))found.push('covered '+node.id);
    }
    if(document.documentElement.scrollWidth>innerWidth)found.push('page width');
    if(innerWidth===667||innerWidth===844){
     for(const card of document.querySelectorAll('.mat .hand .card')){
      const r=card.getBoundingClientRect();
      if(r.width<50||!card.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)))found.push('hand card under a control');
     }
    }
    return found;
   });
   assert.deepEqual(issues,[],w+'x'+h);
   if(w===844||w===667){
    const held=await p.locator('.mat .hand .card').all();
    assert.equal(held.length,5);
    for(const card of held){
     const r=await card.boundingBox();
     await p.touchscreen.tap(r.x+r.width/2,r.y+r.height/2);
     await p.waitForSelector('dialog[open] .inspect');
     assert.equal(await p.getAttribute('.inspect>img','src'),await card.locator('img').first().getAttribute('src'));
     await p.tap('#closeDialog');
    }
    assert.equal(await p.evaluate(()=>match.practice.count),0);
   }
  }
  await p.tap('.dock .plannedAttack');await p.waitForFunction(()=>match.practice?.count===1&&!busy&&match.ask.yours);
  await p.waitForSelector('#liveTip[data-ready]');assert.equal(await p.getAttribute('#liveTip','data-step'),String(await p.evaluate(()=>match.ask.decision)));
  await p.keyboard.press('z');await p.waitForFunction(()=>match.practice.count===0&&!busy);
  await p.tap('#studyReturn');await p.waitForSelector('.watch');assert.equal(await p.locator('#liveTip').count(),0);
  await p.tap('[data-tape=close]');await p.waitForSelector('#arenaLaunch');
  // Disabling WebGL never disables actually playing the exercise.
  await p.addInitScript(()=>{
   const get=HTMLCanvasElement.prototype.getContext;
   HTMLCanvasElement.prototype.getContext=function(type,...args){
    return type==='webgl2'&&this.id==='arenaWater'?null:get.call(this,type,...args);
   };
  });
  await p.reload();await p.waitForSelector('#arenaWater[data-ready=fallback]',{state:'attached'});
  assert.match(await p.innerText('#portSubtitle'),/unavailable/);
  await p.uncheck('#arenaLive');await p.selectOption('#arenaDrill','search');await p.tap('#arenaLaunch');
  await p.waitForFunction(()=>match?.practice&&!busy&&match.view.turn===1);
  assert(!await p.evaluate(()=>document.body.classList.contains('hasArena')));
  assert.equal(await p.locator('#liveTip').count(),0);
  assert.deepEqual(posts,[]);assert.deepEqual(errors,[]);
  console.log(count,'different island settings, four play cameras, gallery orbit, legal coaching, touch play in six layouts and fallback. Original saved game left alone.');
 }finally{
  await b?.close();
  if(server.exitCode===null&&server.signalCode===null){const end=once(server,'exit');server.kill('SIGINT');await end}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
