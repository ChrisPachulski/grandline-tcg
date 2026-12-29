// A player's choice stays theirs. No advice before they decide, no play before they commit, no career writes.
// Keep a hard decision from a real solo tape and practice it again without copying or modifying the tape.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),{once}=require('node:events');
const path=require('node:path'),fs=require('node:fs'),os=require('node:os'),assert=require('node:assert/strict');
const {GPU,settled,resized}=require('./settle.cjs');
async function run(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-training-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let browser;
 try{
  const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  browser=await chromium.launch({args:GPU});
  const p=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce',hasTouch:true});
  p.setDefaultTimeout(35000);
  const errors=[],actions=[],hints=[];
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)});
  p.on('request',r=>{
   if(r.url()===base+'table')actions.push(r.postDataJSON().op);
   if(r.url()===base+'replay'&&r.postDataJSON().op==='hint')hints.push(r.postDataJSON());
  });
  const tap=s=>p.locator(s).first().tap();
  const shot=async id=>{await settled(p);if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,id+'.jpg'),quality:93})};
  const ready=()=>p.waitForFunction(()=>match?.practice&&!busy&&match.ask.yours);
  const history=()=>p.evaluate(()=>['matches','current','replays','captain.v1','voyage.v1'].map(k=>localStorage.getItem('grandline.'+k)));
  await p.goto(base);await p.waitForSelector('.landing');const fresh=await history();
  await tap('#openArena');await p.waitForSelector('#arenaLaunch');assert.equal(await p.locator('#openTraining').count(),1);
  await tap('#openTraining');await p.waitForSelector('#startDrill');
  assert.equal(await p.locator('[data-drill]').count(),12);
  assert.equal(await p.locator('#planDeck').count(),1,'save the chosen deck with the date');
  const planning=await p.evaluate(()=>{
   const date='2027-01-15',day=Date.parse(date+'T00:00:00Z')/86400000;
   const items=[{id:'one'},{id:'two'},{id:'three'},{id:'four',token:'kept'}];
   const state={date,scores:{one:{day:day-4,due:day-1,grade:'best'},three:{day:day-2,due:day-1,grade:'again'}}};
   const tasks=[-3,-1,0,1].map(d=>training.plan(items,state,day+d).target);
   const order=training.plan(items,state,day-1).waiting.map(t=>t.id);
   const library={formats:{decks:['A','A','B','C','D'].map((leader,i)=>({leader,id:'list'+i,event:true}))}};
   const match=(opponent,settings={},takebacks=0)=>({settings:{mode:'bot',...settings},takebacks,result:{winner:2},opponent,seat:1});
   const games=[match('A'),match('C'),match('C'),match('B',{mode:'guided'}),match('B',{},1)];
   const personal=[{...match('B'),you:'self'},{...match('A'),you:'unrelated'},{...match('A'),you:'unrelated'}];
   return {tasks,order,foes:training.opponents(games,library),own:training.opponents(personal,library,'self',day)};
  });
  assert.deepEqual(planning.tasks,[3,2,1,3]);
  assert.deepEqual(planning.order,['three','four','one','two']);
  assert.deepEqual(planning.foes.map(f=>[f.leader,f.losses]),[['C',2],['A',1],['B',0]]);
  assert.equal(planning.own[0].leader,'B');assert.equal(planning.own.reduce((n,d)=>n+d.losses,0),1);
  assert.equal(new Set(planning.own.map(d=>d.leader)).size,3);
  await p.selectOption('#planDeck','event_OP13-004');
  const date=new Date(Date.now()+7*86400000).toISOString().slice(0,10);
  await p.fill('#eventDate',date);await p.reload();await p.waitForSelector('#startDrill');
  assert.equal(await p.inputValue('#eventDate'),date);
  assert.equal(await p.inputValue('#planDeck'),'event_OP13-004');
  await tap('#practiceWeek summary');await shot('week');
  assert((await p.locator('[data-plan-day]').count())>=7);
  assert.match(await p.innerText('#practiceWeek'),/Event day/);
  const schedule=await p.locator('[data-plan-day]').evaluateAll(rows=>rows.map(row=>Number(row.dataset.planDay)));
  assert(schedule.every((day,i)=>!i||day===schedule[i-1]+1),'every day through the event is accounted for');
  await p.locator('#practiceWeek li').filter({hasText:'Timed cup'}).first().locator('button').tap();
  await p.waitForSelector('#cupBegin');
  assert.equal(await p.inputValue('#cupMinutes'),'25');assert(!await p.isChecked('#cupAssist'));
  assert.match(await p.innerText('.cupFace'),/OP13-004/);
  await p.goto(base+'#training');await p.waitForSelector('#startDrill');
  const matchups=await p.locator('.goals [data-opponent]').evaluateAll(els=>els.map(el=>el.dataset.opponent));
  await tap('#planCup');await p.waitForSelector('#cupBegin');
  assert.match(await p.innerText('.cupFace'),/OP13-004/);
  assert.deepEqual(await p.evaluate(()=>[0,1,2].map(i=>document.querySelector('#cupRival'+i).value)),matchups);
  assert(await p.isChecked('#cupAssist'));
  assert.equal(await p.inputValue('#cupMinutes'),'0');
  assert.deepEqual(actions,[]);
  await p.goto(base+'#training');await p.waitForSelector('#startDrill');
  for(const [w,h] of [[1440,900],[844,390],[667,375],[390,844],[320,568],[1280,800]]){
   await resized(p,w,h);await shot('plan-'+w);
   assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1&&
    [...document.querySelectorAll('#practicePlan button,#practicePlan input')].every(b=>b.getBoundingClientRect().right<=innerWidth+1)),'plan width '+w);
  }
  await tap('[data-drill=search]');await ready();await shot('board');
  assert.equal(await p.locator('#liveTip,.plannedAttack').count(),0);assert(await p.isHidden('#moveGuide'));
  assert.deepEqual(hints,[]);
  await tap('#quizMoves');await p.waitForSelector('#myAnswer');assert(await p.isDisabled('#sendAnswer'));
  await p.selectOption('#myAnswer','0');await tap('#sendAnswer');await p.waitForSelector('#tryAnswer');
  assert.equal(await p.evaluate(()=>match.practice.count),0);assert.equal(hints.length,1);
  if(process.env.GRANDLINE_NEED_ADMIRAL==='1')assert.match(await p.innerText('#answerPanel'),/40/);
  assert.match(await p.innerText('#answerPanel'),/Nami/);await shot('feedback');
  if(process.env.GRANDLINE_NEED_ADMIRAL==='1'){
   assert.match(await p.innerText('#answerPanel'),/OP01-016/);
   assert.match(await p.innerText('#answerPanel'),/End your turn/);
  }
  await tap('#tryAnswer');await p.waitForSelector('.tray');await ready();
  assert.equal(await p.evaluate(()=>match.practice.count),1);
  assert.equal(await p.locator('.trayCards .card').count(),5);
  await tap('#studyReturn');await p.waitForSelector('#startDrill');await shot('progress');
  assert.match(await p.innerText('[data-drill=search]'),/Today|Practiced/);
  assert.deepEqual(actions,[]);assert.deepEqual(await history(),fresh);
  await p.goto(base+'#table');await p.waitForSelector('.fan');await p.waitForFunction(()=>!busy);
  await tap('.openingActions .gold');await p.waitForFunction(()=>!busy&&match.ask.yours);
  await tap('#concede');await tap('#question [value=yes]');
  await p.waitForFunction(()=>!!Object.keys(JSON.parse(localStorage.getItem('grandline.replays')||'{}')).length&&!busy);
  const recorded=await history();actions.length=0;
  await p.goto(base+'#history');await tap('[data-watch]');await p.waitForSelector('.watch');await tap('#studyReview');
  await tap('#studyPin');await p.waitForSelector('#studyPin[aria-pressed=true]');
  const at=Number(await p.inputValue('#studyPick'));await p.keyboard.press('Escape');
  await tap('[data-tape=close]');await p.waitForSelector('#pageBody .record');
  await p.goto(base+'#training');await p.waitForSelector('[data-personal]');await shot('saved');
  await tap('[data-personal]');await ready();assert.equal(await p.evaluate(()=>match.practice.step),at);
  assert.equal(await p.locator('#liveTip').count(),0);assert.equal(await p.evaluate(()=>match.view.opponent.hand),null);
  await tap('.openingActions .gold');await p.waitForSelector('#tryAnswer');await tap('#answerDone');
  await p.waitForSelector('#startDrill');assert.deepEqual(await history(),recorded);
  // Removing a shortcut does not delete the match. Old shortcuts remain manageable after the
  // original recording leaves the device's rolling history, even if every pinned slot is full.
  const before=await p.evaluate(()=>localStorage.getItem(harbor.trainingKey));
  assert.equal(await p.locator('#manageDrills').count(),1);
  await tap('#manageDrills summary');await tap('#removeDrill');await tap('#question [value=no]');
  assert.equal(await p.evaluate(()=>localStorage.getItem(harbor.trainingKey)),before);
  await tap('#removeDrill');await tap('#question [value=yes]');
  await p.waitForSelector('#manageDrills',{state:'detached'});
  assert.deepEqual(await history(),recorded);
  await p.evaluate(()=>{
   const k=harbor.trainingKey,v=JSON.parse(localStorage.getItem(k));
   v.pins=Array.from({length:30},(_,i)=>({token:'past-'+i,step:0}));
   localStorage.setItem(k,JSON.stringify(v));
  });
  await p.reload();await p.waitForSelector('#manageDrills');
  await tap('#manageDrills summary');assert.equal(await p.locator('#savedDrill option').count(),30);
  await tap('#removeDrill');await tap('#question [value=yes]');
  await p.waitForFunction(()=>document.querySelectorAll('#savedDrill option').length===29);
  assert.deepEqual(await history(),recorded);
  assert.deepEqual(actions,[]);assert.deepEqual(errors,[]);
  console.log('Six training layouts, event date, blind decisions, explicit commitment, repeatable saved match position, no score or history changes.');
 }finally{
  await browser?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
