// The Course page: every step of the way with what is done, each opening the right screen with its choices made, the line on the main menu
// for a new captain, and progress kept through a reload in a browser and on the Mac.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs'),net=require('node:net'),os=require('node:os'),path=require('node:path');
const assert=require('node:assert/strict');
const {resized,settled}=require('./settle.cjs');
const {texts,games}=require('./web/course.json');

const SIZES=[[1512,982],[844,390],[390,844]];
const STEPS=[...texts.map(t=>'text:'+t),'game:first',...games.map(g=>'game:'+g.id),
  ...['rookie','fast','full'].flatMap(level=>['pressure','control','guard'].map(style=>'rival:'+style+':'+level)),'ranked'];
const shot=(page,name)=>process.env.GL_SHOTS_DIR&&page.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.png'),fullPage:true});
const free=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});

async function serve(file,env={}){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-course-'));
  const mac=file==='desktop.py';
  const server=spawn('python3',['-Bu',path.join(__dirname,file),...(mac?[]:['--port','0'])],{env:{...process.env,HOME:home,...env}});
  server.stderr.on('data',()=>{});
  const said=String((await once(server.stdout,'data'))[0]);
  return {url:mac?'http://127.0.0.1:'+said.trim()+'/':said.match(/http:\/\/\S+/)[0],async close(){
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');if(mac)server.stdin.end();else server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }};
}

// Runs in the page: nothing of the course runs out of its box or the window, and one button is gold.
function fits(){
  const problems=[];
  if(document.documentElement.scrollWidth>innerWidth)problems.push('page '+document.documentElement.scrollWidth+' wide');
  for(const n of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('.courseNow,.courseStage,.courseStage button,.coursePointer,.coursePointer button,#lessonList button,.lessonName'))){
    const r=n.getBoundingClientRect();
    if(!r.width)continue;
    if(r.left<0||r.right>innerWidth+.5)problems.push(n.textContent.slice(0,30)+' leaves the window');
    if(n.scrollWidth>n.clientWidth+1&&!n.closest('.coursePointer'))problems.push(n.textContent.slice(0,30)+' is cut');
  }
  const gold=[...document.querySelectorAll('#pageBody .gold,#pageBody .setSail')].filter(b=>b.getClientRects().length).length;
  if(document.querySelector('.courseNow')&&gold!==1)problems.push(gold+' gold buttons');
  return problems;
}
const state=page=>page.locator('.courseStage [data-course]').evaluateAll(all=>all.map(b=>({key:/** @type {HTMLElement} */(b).dataset.course,done:b.classList.contains('done'),next:b.getAttribute('aria-current')==='step'})));
const done=async page=>(await state(page)).filter(s=>s.done).map(s=>s.key);
const next=async page=>(await state(page)).filter(s=>s.next).map(s=>s.key);
const at=async(page,hash,ready)=>{await page.evaluate(h=>{location.hash=h;},hash);await page.waitForSelector(ready);};

// Follows the marked moves of the lesson on the table to its end.
async function finish(page){
  await page.waitForSelector('.opening,.mat');
  for(;;){
    await page.waitForFunction(()=>!busy&&(match.ask.kind!=='waiting'||match.view.result),null,{timeout:20000});
    if(await page.evaluate(()=>!!match.view.result))return;
    await page.evaluate(()=>update({op:'move',choice:match.ask.choices[0].n}));
  }
}

// The way through the page, the same for a captain in the browser and one on the Mac.
async function voyage(page,url,where){
  await page.goto(url);
  await page.waitForSelector('.coursePointer');
  assert.equal(await page.textContent('.coursePointer [data-course]'),'Course Next: read “Build your crew”');
  // The line opens the first text; reading on leaves each one done.
  await page.click('.coursePointer [data-course]');
  await page.waitForSelector('.reader');
  for(let i=1;i<3;i++)await page.click('.reader section [data-lesson]');
  await page.click('.crewTabs a[href="#course"]');
  await page.waitForSelector('.courseStage');
  assert.deepEqual((await state(page)).map(s=>s.key),STEPS,'the whole path in order');
  await page.waitForFunction(()=>document.querySelectorAll('.courseStage .done').length===3);
  assert.deepEqual([await done(page),await next(page)],[STEPS.slice(0,3),[STEPS[3]]]);
  assert.match(await page.textContent('.courseNow label'),/^3 of 24 steps/);
  await page.reload();
  await page.waitForSelector('.courseStage');
  assert.deepEqual([await done(page),await next(page)],[STEPS.slice(0,3),[STEPS[3]]],where+': kept through a reload');
  // The last text leads back here.
  await page.click('.courseStage [data-course="text:multiplayer"]');
  await page.click('.reader a[href="#course"].setSail');
  await page.waitForSelector('.courseStage');
  // A guided game: the right one is chosen, only its start is left to press, and its end leads on.
  await page.click('.courseStage [data-course="game:rested"]');
  await page.waitForSelector('#startDuel');
  assert.equal(await page.getAttribute('[data-mode=guided]','aria-pressed'),'true');
  assert.equal(await page.getAttribute('[data-game=rested]','aria-pressed'),'true');
  assert.match(await page.textContent('.lessonName'),/^Rested and active/);
  await page.click('#startDuel');
  await finish(page);
  assert.equal(await page.textContent('.verdict h2'),'Lesson complete');
  assert.equal(await page.textContent('.lessonEnd'),games.find(g=>g.id==='rested').end);
  await page.click('.actions .gold[data-course="game:first"]');
  await page.waitForSelector('#startDuel');
  assert.match(await page.textContent('.lessonName'),/^Guided First Game/,where+': the next guided game');
  await at(page,'course','.courseStage');
  assert((await done(page)).includes('game:rested'),where+': the finished game is done');
  // Another reload, and nothing was paid or listed.
  await page.reload();
  await page.waitForSelector('.courseStage');
  assert((await done(page)).includes('game:rested'));
  assert.deepEqual(await page.evaluate(()=>(harbor.profile?harbor.profile.results:JSON.parse(localStorage.getItem('grandline.matches')||'[]')).length),0);
  // A rival at a level, and Ranked.
  await page.click('[data-course="rival:control:fast"]');
  await page.waitForSelector('#rivalButton');
  assert.match(await page.textContent('#rivalButton'),/Mako/);
  assert(await page.isChecked('[name=level][value=fast]'));
  await page.click('#backPlay');
  await page.waitForSelector('.courseStage');
  await page.click('[data-course=ranked]');
  await page.waitForSelector('#startDuel');
  assert.equal(await page.getAttribute('[data-mode=standard_ranked]','aria-pressed'),'true');
  assert.match(await page.textContent('#startDuel'),/Play AI/);
  // Taken off the main menu it stays off, and the page brings it back.
  await at(page,'home','.coursePointer');
  await page.focus('[data-course-menu=hide]');
  await page.keyboard.press('Enter');
  await page.waitForSelector('.coursePointer',{state:'detached'});
  await page.waitForFunction(()=>crew.course().hidden);
  await page.reload();
  await page.waitForSelector('.destinations');
  assert.equal(await page.locator('.coursePointer').count(),0,where+': dismissed for good');
  await at(page,'course','.courseStage');
  await page.click('[data-course-menu=show]');
  await page.waitForSelector('[data-course-menu=hide]');
  await at(page,'home','.coursePointer');
}

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU}), errors=[], open=[];
  const visit=async(options={},storage=null)=>{
    const context=await browser.newContext({viewport:{width:1512,height:982},reducedMotion:'reduce',...options});
    if(storage)await context.addInitScript(all=>{
      if(sessionStorage.getItem('seeded'))return;
      sessionStorage.setItem('seeded','1');
      for(const [k,v] of Object.entries(all))localStorage.setItem(k,JSON.stringify(v));
    },storage);
    const page=await context.newPage();
    page.setDefaultTimeout(20000);
    page.on('pageerror',e=>errors.push(e.message));
    return page;
  };
  try{
    const table=await serve('gui.py');open.push(table);
    {
      const page=await visit();
      await voyage(page,table.url,'browser');
      console.log('Browser: '+STEPS.length+' steps in order, each opening its own screen; progress and the main menu line kept.');
      // Three sizes, the page, the main menu and the choice of a lesson, in both views (the views only change the table, so the page is one).
      for(const [w,h] of SIZES){
        await resized(page,w,h);
        for(const [hash,ready] of [['home','.coursePointer'],['course','.courseStage'],['guide','.reader']]){
          await at(page,hash,ready);await settled(page);
          assert.deepEqual(await page.evaluate(fits),[],hash+' at '+w+'x'+h);
          if(hash==='home')assert(await page.evaluate(()=>{const r=$('.coursePointer').getBoundingClientRect();return r.bottom<=innerHeight&&r.top>=$('.destinations').getBoundingClientRect().bottom-1;}),'the line at '+w+'x'+h);
          await shot(page,'page-'+hash+'-'+w+'x'+h);
        }
        await page.evaluate(()=>selection.begin({course:{mode:'guided',lesson:'defend'}}));
        await page.waitForSelector('.lessonName');await settled(page);
        assert.deepEqual(await page.evaluate(fits),[],'choice of a lesson at '+w+'x'+h);
        assert.match(await page.textContent('.lessonName'),/^Take it, block it, counter it/);
        await shot(page,'page-play-'+w+'x'+h);
        await at(page,'home','.coursePointer');
      }
      await page.context().close();
      console.log('Main menu, Course, texts and lesson choice fit at '+SIZES.length+' sizes.');
    }
    // By touch, from the line on the main menu to the step it names.
    {
      const page=await visit({viewport:{width:390,height:844},hasTouch:true,isMobile:true});
      await page.goto(table.url+'#course');
      await page.waitForSelector('.courseStage');
      await page.tap('[data-course="game:life"]');
      await page.waitForSelector('.lessonName');
      assert.match(await page.textContent('.lessonName'),/^When a hit helps/);
      // And the whole lesson with a finger.
      await page.tap('#startDuel');
      const {length}=games.find(g=>g.id==='life').line.filter(s=>typeof s==='object');
      for(let i=1;i<=length;i++){
        await page.waitForFunction(n=>!busy&&match?.course?.step===n&&match.ask.kind!=='waiting',i);
        await page.tap('#game [data-move="'+await page.evaluate(()=>match.ask.choices[0].n)+'"]');
      }
      await page.waitForSelector('.lessonEnd');
      await page.tap('.actions .gold[data-course]');
      await page.waitForSelector('.lessonName');
      console.log('Touch: a lesson opened, played in '+length+' taps and left for the next one.');
      await page.context().close();
    }
    // A captain from before the course: the first game, a star and a ranked match count, and with three matches played the menu stays as it was.
    {
      const receipt=(mode,extra={})=>({mode,won:true,kind:null,after:0,before:0,you:'ST01-001',turn:9,completed:1797450589380,draw:false,conceded:false,...extra});
      const page=await visit({},{'grandline.voyage.v1':{receipts:{a:receipt('guided'),b:receipt('bot',{style:'guard',level:'rookie'}),c:receipt('extra_ranked',{kind:'deck'}),d:receipt('bot')}}});
      await page.goto(table.url);
      await page.waitForSelector('.destinations');
      assert.equal(await page.locator('.coursePointer').count(),0,'no line for a captain who has played');
      await at(page,'course','.courseStage');
      assert.deepEqual(await done(page),['game:first','rival:guard:rookie','ranked']);
      // With everything done the line is gone and the page says so.
      await page.evaluate(steps=>{for(const s of steps)crew.learn(s,true);},STEPS.filter(s=>/^(text|game):/.test(s)));
      await page.evaluate(()=>{const v=JSON.parse(localStorage.getItem('grandline.voyage.v1'));let i=0;
        for(const style of ['pressure','control','guard'])for(const level of ['rookie','fast','full'])v.receipts['x'+i++]={...v.receipts.b,style,level};
        localStorage.setItem('grandline.voyage.v1',JSON.stringify(v));});
      await page.reload();
      await page.waitForSelector('.courseStage');
      assert.equal((await done(page)).length,STEPS.length);
      assert.match(await page.textContent('.courseNow'),/whole course/);
      await at(page,'home','.destinations');
      assert.equal(await page.locator('.coursePointer').count(),0,'a finished course says nothing more');
      await page.context().close();
      console.log('A captain with matches sees what they already did, and no line on the main menu; nor does one who is through.');
    }
    // The Mac keeps it with the captain.
    {
      const mac=await serve('desktop.py',{GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await free()),GRANDLINE_SHARE_ADDRESS:'127.0.0.1',GRANDLINE_SHARE_NAME:'LocalHost'});
      open.push(mac);
      const page=await visit();
      await page.goto(mac.url);
      await page.waitForFunction(()=>harbor.profile);
      assert.equal(await page.evaluate(()=>harbor.profile.captain.course),undefined);
      await voyage(page,mac.url,'Mac');
      assert.deepEqual(await page.evaluate(()=>Object.keys(harbor.profile.captain.course).sort()),['game:rested','text:attack','text:don','text:multiplayer','text:play']);
      await page.context().close();
      console.log('Mac: the same, kept with the captain.');
    }
    assert.deepEqual(errors,[]);
    console.log('The Course page passed.');
  }finally{
    await browser.close();
    for(const server of open)await server.close();
  }
}
run().catch(e=>{console.error(e);process.exitCode=1;});
