// A real temporary captain can enter, resume, review, complete and leave the same three-round practice run.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),{once}=require('node:events');
const path=require('node:path'),fs=require('node:fs'),os=require('node:os'),assert=require('node:assert/strict');
const {GPU,settled,resized}=require('./settle.cjs');

async function exercise(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-cup-'));
 const server=spawn('python3',['-Bu',path.resolve(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let b;
 try{
  const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  b=await chromium.launch({args:GPU});
  const p=await b.newPage({viewport:{width:1440,height:900},hasTouch:true,reducedMotion:'reduce'});p.setDefaultTimeout(45000);
  const errors=[],live=[];
  p.on('pageerror',e=>{errors.push(e.message);console.log(e.stack)});
  p.on('request',r=>{if(r.url()===base+'table')live.push(r.postDataJSON().op)});
  const shot=async id=>{await settled(p);if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,id+'.jpg'),quality:91})};
  const tap=sel=>p.locator(sel).first().tap();
  const ready=()=>p.waitForFunction(()=>!!match?.cup&&!busy&&match.ask.yours);
  const game=()=>p.evaluate(()=>[match.token,match.ask.decision,match.view.you.hand.map(c=>c.number)]);
  const progress=()=>p.evaluate(()=>['matches','current','replays','captain.v1','voyage.v1'].map(k=>localStorage.getItem('grandline.'+k)));
  await p.goto(base);await p.waitForSelector('.landing');await p.goto(base+'#table');await p.waitForSelector('.fan');await p.waitForFunction(()=>!busy);
  const original=await game(),saved=await progress();
  await p.goto(base+'#arenas');await p.waitForSelector('#arenaLaunch');
  assert.equal(await p.locator('#enterCup').count(),1);
  await tap('#enterCup');await p.waitForSelector('#cupBegin');
  assert((await p.locator('#cupRival0 option').count())>=3);
  await p.selectOption('#cupMinutes','10');
  const pair=await p.inputValue('#cupRival0');await p.selectOption('#cupRival1',pair);
  assert(await p.isDisabled('#cupBegin'));
  await tap('#cupShuffle');assert(await p.isEnabled('#cupBegin'));
  for(const [w,h] of [[1440,900],[844,390],[667,375],[390,844],[320,568],[1280,800]]){
   await resized(p,w,h);await shot('setup-'+w);
   if(w>=390)assert(await p.evaluate(()=>document.querySelector('#cupBegin').getBoundingClientRect().bottom<=innerHeight+1),'start visible at '+w);
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1&&
    [...document.querySelectorAll('.cupFrame button,.cupFrame select')].every(b=>b.getBoundingClientRect().right<=innerWidth+1)),'fits '+w);
  }
  live.length=0;
  await tap('#cupBegin');await ready();
  const first=await game();assert.notEqual(first[0],original[0]);
  assert(await p.isVisible('#cupTime'));assert(await p.isHidden('#moveGuide'));assert(await p.isHidden('#studyUndo'));
  await shot('opening');await p.reload();await p.waitForSelector('#cupContinue');
  await tap('#cupContinue');await ready();assert.deepEqual(await game(),first);
  await tap('main [data-move="0"]');await ready();
  if(await p.locator('.openingActions:visible').count()){await tap('main [data-move="0"]');await ready()}
  await shot('running');assert.equal(await p.evaluate(()=>match.view.opponent.hand),null);
  for(let round=1;round<=3;round++){
   assert.equal(await p.evaluate(()=>match.cup.round),round);
   await tap('#cupResign');await tap('#question [value=yes]');
   await p.waitForSelector('.finish [data-cup-standings]');await tap('[data-cup-standings]');
   await p.waitForSelector('#cupExit');assert.equal(await p.locator('[data-cup-replay]').count(),round);
   await shot('round-'+round);
   if(round===1){
    await tap('[data-cup-replay]');await p.waitForSelector('.watch');await tap('#studyTry');await p.waitForFunction(()=>match?.practice&&!match.cup&&!busy);
    await tap('#studyReturn');await tap('[data-tape=close]');await p.waitForSelector('#cupContinue');
   }
   if(round<3){await tap('#cupContinue');await ready();}
  }
  assert.equal(await p.locator('#cupContinue').count(),0);
  await tap('#cupExit');await tap('#question [value=yes]');await p.waitForSelector('#cupBegin');
  assert.deepEqual(live,[]);assert.deepEqual(await progress(),saved);
  await p.goto(base+'#table');await p.waitForSelector('.fan');await p.waitForFunction(()=>!busy);
  assert.deepEqual(await game(),original);assert.deepEqual(errors,[]);
  console.log('Three rounds, ten-minute clock, shuffled pairings, mobile layouts, reload, practice from history, no live writes, original hand unchanged.');
 }finally{
  await b?.close();
  if(server.exitCode===null&&server.signalCode===null){const end=once(server,'exit');server.kill('SIGINT');await end}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
exercise().catch(e=>{console.error(e);process.exitCode=1});
