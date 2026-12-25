// Records: the figures against a history worked out by hand, then the page over the same history kept in a browser and on the
// Mac: filters, a row followed to its matches, the keyboard and three window sizes. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const net=require('node:net');
const os=require('node:os');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const {resized,settled}=require('./settle.cjs');

const shots=process.env.GL_SHOTS_DIR;
const DAY=86400000, SIZES=[[1512,982],[844,390],[390,844]];
const LUFFY='ST01-001', KID='ST02-001', ZORO='OP01-001';

// ---- The history. Newest first, as a browser keeps it: days ago, settings, you, opponent, result, turns, and the rest. ----
const WON={winner:1,draw:false,reason:'life'}, LOST={winner:2,draw:false,reason:'life'};
const made=(now,rows)=>rows.map(([token,days,settings,you,opponent,result,turn,more={}])=>
  ({token,settings:{seed:1,...settings},seat:1,turn,you,opponent,result,finished:Math.round(now-days*DAY),...more}));
const history=now=>made(now,[
  ['m1',0.1,{mode:'bot',level:'fast',style:'pressure',first:'roll'},LUFFY,KID,WON,8,{first:true}],
  ['m2',1,{mode:'bot',level:'fast',style:'pressure',first:'roll'},LUFFY,KID,WON,10,{first:false}],
  ['m3',2,{mode:'bot',level:'full',style:'pressure',first:'roll'},LUFFY,KID,LOST,12,{first:true}],
  ['m4',3,{mode:'standard_ranked',level:'fast',first:'roll'},LUFFY,ZORO,WON,9],
  ['lesson',3.5,{mode:'guided',level:'fast',first:'you'},LUFFY,KID,WON,13],
  ['m5',4,{mode:'standard_ranked',level:'human'},LUFFY,ZORO,{winner:2,draw:false,reason:'concession'},5,{seat:2,first:true}],
  ['m6',5,{mode:'bot',level:'full',first:'ai'},LUFFY,ZORO,{winner:2,draw:false,reason:'concession'},3],
  ['m7',6,{mode:'draft',level:'fast',first:'roll'},ZORO,KID,{winner:0,draw:true,reason:'draw'},20,{first:false}],
  ['m8',7,{mode:'pool',level:'fast',first:'roll'},ZORO,LUFFY,WON,7,{first:true}],
  ['m9',8,{level:'human'},KID,LUFFY,LOST,11,{first:false}],
  ['m10',40,{mode:'bot',level:'rookie',style:'control',first:'you'},ZORO,KID,WON,6],
  ['m11',41,{mode:'extra',level:'fast',first:'roll'},ZORO,KID,WON,6,{first:false}],
  ['m12',42,{mode:'bot',level:'admiral',first:'roll'},KID,LUFFY,LOST,14,{first:false}]
]);

// ---- The figures ----
function figures(){
  const source=fs.readFileSync(path.join(__dirname,'web/records.js'),'utf8');
  // Arrays of the other context have a prototype of their own: they are compared as plain data.
  const plain=x=>JSON.parse(JSON.stringify(x));
  const tallies=vm.runInNewContext(source+';tallies',{});
  const now=1797450667645, rows=history(now);
  const tally=(filter,list=rows)=>tallies.tally(list,filter,now);
  const lines=list=>plain(list.map(r=>[r.id,r.matches.length,r.won,r.lost,r.drawn]));
  const tokens=list=>plain(list.map(m=>m.token));

  const all=tally();
  assert.deepEqual([all.counted,all.matches.length,all.won,all.lost,all.drawn],[12,12,7,4,1],'the lesson counts in nothing');
  assert.deepEqual([tokens(all.gaveUp),tokens(all.handed)],[['m6'],['m5']],'a concession is a loss for the side that gave up');
  assert.deepEqual(tokens(all.streak),['m1','m2'],'of three runs of two wins the latest; a draw and a loss end a run');
  assert.equal(all.turns.won.toFixed(3),(51/7).toFixed(3));
  assert.equal(all.turns.lost,10);
  assert.deepEqual(lines(all.yours),[[LUFFY,6,4,2,0],[ZORO,4,3,0,1],[KID,2,0,2,0]]);
  assert.deepEqual(lines(all.theirs),[[KID,6,4,1,1],[ZORO,3,2,1,0],[LUFFY,3,1,2,0]]);
  assert.deepEqual(lines(all.pairs),[[LUFFY+' '+KID,3,2,1,0],[LUFFY+' '+ZORO,3,2,1,0],[ZORO+' '+KID,3,2,0,1]]);
  assert.equal(all.fewer,2,'one match with Zoro against Luffy and two with Kid against Luffy are too few');
  assert.deepEqual(lines(all.rivals).sort(),[['classic admiral',1,0,1,0],['classic full',1,0,1,0],['control rookie',1,1,0,0],['pressure fast',2,2,0,0],['pressure full',1,0,1,0]]);
  assert.deepEqual(lines(all.kinds),[['bot',6,3,3,0],['ranked',2,2,0,0],['open',1,1,0,0],['draft',1,0,0,1],['pool',1,1,0,0],['friend',1,0,1,0]]);
  assert.deepEqual(lines(all.orders),[['first',5,4,1,0],['second',6,2,3,1],['',1,1,0,0]],'a roll that was never written down is said to be unknown');

  const month=tally({span:'month'});
  assert.deepEqual([month.matches.length,month.won,month.lost,month.drawn],[9,5,3,1]);
  assert.deepEqual([tokens(tally({format:'standard'}).matches),tokens(tally({format:'friend'}).matches)],[['m4','m5'],['m9']]);
  assert.equal(tally({format:'extra',span:'month'}).matches.length,0);
  // Twenty are taken after the format is chosen, from the newest, whatever the order they are given in.
  const more=[...rows,...made(now,Array.from({length:25},(_,i)=>['x'+i,50+i,{mode:'extra',level:'fast'},KID,ZORO,WON,4]))].reverse();
  assert.deepEqual([tally({span:'recent'},more).matches.length,tokens(tally({span:'recent'},more).matches).slice(0,2)],[20,['m1','m2']]);
  assert.equal(tokens(tally({format:'extra',span:'recent'},more).matches).at(-1),'x18');

  const none=tally({},[]);
  assert.deepEqual([none.counted,none.turns.won,tokens(none.streak),lines(none.yours)],[0,null,[],[]]);
  // An older record of the Mac without a level: the rival is unknown when it was brought in, Classic AI when it was played there.
  const old=(token,more)=>({token,seat:1,turn:4,you:KID,opponent:LUFFY,result:WON,finished:1,settings:{mode:'bot'},...more});
  assert.deepEqual(lines(tally({},[old('a',{brought:true}),old('b',{})]).rivals),[['unknown ',1,1,0,0],['classic ',1,1,0,0]]);
  console.log('Records: every figure of the hand-made history is right.');
}

// ---- The page ----
// Text and boxes that leave the window or their own box, and text without 9px at least.
function cut(){
  const wide=document.documentElement.scrollWidth>innerWidth?['the page is '+document.documentElement.scrollWidth+'px wide']:[];
  return wide.concat([...document.querySelectorAll('#pageBody :is(button,a,select,h1,h2,th,td,b,small,span,p,strong)')].filter(n=>n.checkVisibility()).flatMap(n=>{
    const r=n.getBoundingClientRect(), what=n.tagName+' "'+n.textContent.trim().slice(0,40)+'"';
    return [...(r.left<0||r.right>innerWidth+.5?[what+' leaves the window']:[]),
      ...(getComputedStyle(n).display!=='inline'&&n.scrollWidth>n.clientWidth+1&&n.tagName!=='SELECT'?[what+' is wider than its box']:[]),
      ...(n.matches('.standing *')&&r.right>n.closest('.standing').getBoundingClientRect().right-10?[what+' leaves its panel']:[]),
      ...(parseFloat(getComputedStyle(n).fontSize)<9?[what+' is too small']:[])];
  }));
}
async function watched(browser,url,storage,options={}){
  const context=await browser.newContext({viewport:{width:1512,height:982},reducedMotion:'reduce',...options});
  await context.addInitScript(storage=>{
    if(sessionStorage.getItem('seeded'))return;
    sessionStorage.setItem('seeded','1');
    for(const [k,v] of Object.entries(storage))localStorage.setItem(k,v);
  },storage);
  const page=await context.newPage();
  page.setDefaultTimeout(20000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const go=async(hash,ready)=>{await page.goto(url+hash);await page.waitForSelector(ready);};
  const shot=async name=>{if(shots)await page.screenshot({path:path.join(shots,name+'.png'),fullPage:true});};
  const figure=id=>page.$eval('.figures [data-behind="'+id+'"] b',n=>n.textContent);
  const row=async key=>(await page.locator('[data-behind="'+key+'"]').locator('th,td').allInnerTexts()).map(t=>t.replace(/\s+/g,' ').trim());
  const sizes=async(name,looked)=>{
    for(const [width,height] of SIZES){
      await resized(page,width,height);
      assert.deepEqual(await page.evaluate(cut),[],name+' at '+width+'x'+height);
      await looked?.(width+'x'+height);
      await shot(name+'-'+width+'x'+height);
    }
    await resized(page,1512,982);
  };
  return {context,page,errors,go,shot,figure,row,sizes};
}
const listed=page=>page.locator('.record [data-revisit]').evaluateAll(nodes=>nodes.map(n=>n.dataset.revisit));

async function inBrowser(browser){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    // A new captain is told what the page is for, and can start from there.
    const fresh=await watched(browser,url,{});
    await fresh.go('#records','#standings .quiet');
    assert.match(await fresh.page.textContent('#standings'),/No matches to count yet/);
    assert(await fresh.page.isHidden('.recordFilters'));
    await fresh.sizes('records-new');
    // A match given up now is written down with who went first, and is the one match counted.
    await fresh.go('#table','main [data-move]');
    await fresh.page.evaluate(()=>{update({op:'new',deck:'ST-01',opponent:'ST-02',first:'ai',level:'fast',seed:11,mode:'bot'});});
    await fresh.page.waitForFunction(()=>match.settings.first==='ai'&&(!busy||match.ask.kind==='waiting'));
    await fresh.page.click('#concede');await fresh.page.click('#question [value=yes]');
    await fresh.page.waitForFunction(()=>match.view.result&&!busy);
    assert.deepEqual(await fresh.page.evaluate(()=>localRecords.read('grandline.matches',[]).map(r=>[r.first,r.result.reason])),[[false,'concession']]);
    await fresh.go('#records','.figures');
    assert.deepEqual([await fresh.figure('all'),await fresh.figure('lost'),await fresh.figure('gaveUp')],['1','1','1']);
    assert.deepEqual(await fresh.row('orders second'),['Going second','1','0','1','0%']);
    assert.deepEqual(fresh.errors,[]);
    await fresh.context.close();

    const seen=await watched(browser,url,{'grandline.matches':JSON.stringify(history(Date.now()))});
    const {page}=seen;
    await seen.go('#history','.record');
    assert.equal(await page.locator('.record').count(),13);
    await page.click('.crewTabs a[href="#records"]');
    await page.waitForSelector('.figures');
    assert.equal(await page.getAttribute('.sections a[href="#history"]','aria-current'),'page');
    const figures=[];
    for(const id of ['all','won','lost','drawn','gaveUp','handed','streak','turnsWon','turnsLost'])figures.push(await seen.figure(id));
    assert.deepEqual(figures,['12','7','4','1','1','1','2','7.3','10.0']);
    assert.match(await page.textContent('.figures [data-behind=won]'),/58% of 12 matches/);
    assert.deepEqual(await seen.row('yours '+LUFFY),['Monkey.D.Luffy '+LUFFY,'6','4','2','0','67%']);
    assert.deepEqual((await seen.row('pairs '+LUFFY+' '+ZORO)).slice(1),['3','2','1','0','67%']);
    assert.match(await page.textContent('.standing:has(#pairsTitle) p'),/^2 other pairs have fewer than 3 matches/);
    assert.deepEqual(await page.locator('.standing:has(#rivalsTitle) tbody th').allInnerTexts(),['Rin · Veteran','Rin · Captain','Mako · Rookie','Classic AI · Captain','Classic AI · Admiral']);
    assert.deepEqual(await seen.row('kinds friend'),['Friend challenge','1','0','1','0','0%']);
    await seen.sizes('records',async size=>{
      // Numbers of a column end on one line, under the end of their heading.
      const ends=await page.locator('.standing table').evaluateAll(tables=>tables.flatMap(t=>[...t.rows[0].cells].slice(1).map((_,i)=>
        new Set([...t.rows].map(r=>{const c=r.cells[i+1],range=document.createRange();range.selectNodeContents(c);return Math.round(range.getBoundingClientRect().right);})).size)));
      assert(ends.every(n=>n<=2),'numbers are right-aligned at '+size+': '+ends);
      const small=await page.locator('.standing tbody button').evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().height<40).length);
      assert.equal(small,0,'every row can be tapped at '+size);
    });

    // A row leads to its matches, a match to its details, and the way back to the row.
    await page.locator('[data-behind="pairs '+ZORO+' '+KID+'"]').locator('td').first().click();
    await page.waitForSelector('.behind');
    assert.deepEqual(await listed(page),['m7','m10','m11']);
    assert.match(await page.textContent('.behind strong'),/Zoro.* against .*Kid/);
    await page.click('[data-revisit=m7]');
    assert.match(await page.textContent('dialog'),/20 turns/);
    await page.click('#closeDialog');
    await seen.sizes('records-matches');
    await page.click('.behind a');
    await page.waitForSelector('.figures');
    assert.equal(await page.evaluate(()=>document.activeElement.closest('[data-behind]')?.getAttribute('data-behind')),'pairs '+ZORO+' '+KID);
    await page.click('.crewTabs a[href="#history"]');
    await page.waitForSelector('.record');
    assert.equal(await page.locator('.record').count(),13,'the tab shows the whole history again');

    // The keyboard alone: the filters, a figure, and back to every match.
    await page.click('.crewTabs a[href="#records"]');
    await page.waitForSelector('.figures');
    await page.focus('#recordFormat');
    await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(()=>document.activeElement.id),'recordSpan');
    for(let i=0;i<3;i++)await page.keyboard.press('Tab');
    assert.equal(await page.evaluate(()=>document.activeElement.getAttribute('data-behind')),'lost');
    await page.keyboard.press('Enter');
    await page.waitForSelector('.behind');
    assert.deepEqual(await listed(page),['m3','m6','m9','m12']);
    await page.click('[data-everything]');
    assert.equal(await page.locator('.record').count(),13);

    // Filters hold while the player looks at matches and comes back. One that fits nothing says so.
    await page.click('.crewTabs a[href="#records"]');
    await page.selectOption('#recordSpan','month');
    assert.deepEqual([await seen.figure('all'),await seen.figure('won')],['9','5']);
    await page.selectOption('#recordFormat','standard');
    assert.equal(await seen.figure('all'),'2');
    await page.click('.figures [data-behind=all]');
    await page.waitForSelector('.behind');
    assert.deepEqual(await listed(page),['m4','m5']);
    await page.click('.behind a');
    await page.waitForSelector('.figures');
    assert.equal(await page.inputValue('#recordFormat'),'standard');
    await page.selectOption('#recordFormat','extra');
    assert.match(await page.textContent('#standings'),/No matches fit this filter/);
    await seen.sizes('records-filter');
    await page.click('[data-unfiltered]');
    assert.equal(await seen.figure('all'),'12');
    assert.deepEqual(seen.errors,[]);
    await seen.context.close();
    console.log('Records in a browser: figures, filters, rows to matches, keyboard and three sizes passed.');
  }finally{server.kill('SIGINT');}
}

const port=()=>new Promise(resolve=>{const s=net.createServer().listen(0,'127.0.0.1',()=>{const {port}=s.address();s.close(()=>resolve(port));});});
async function onTheMac(browser){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-records-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'desktop.py')],{env:{...process.env,HOME:home,
    GRANDLINE_CARDS:path.join(__dirname,'../assets/cards'),GRANDLINE_PORT:String(await port())}});
  server.stderr.pipe(process.stderr);
  try{
    const url='http://127.0.0.1:'+String((await once(server.stdout,'data'))[0]).trim()+'/';
    // The Mac keeps every result, Match history lists the newest 100: a row must still show all of its own.
    const now=Date.now(), older=made(now,Array.from({length:110},(_,i)=>['x'+i,50+i,{mode:'extra',level:'fast'},KID,ZORO,WON,4]));
    const seen=await watched(browser,url,{'grandline.matches':JSON.stringify([...history(now),...older])});
    const {page}=seen;
    await seen.go('','.destinations');
    await page.waitForFunction(()=>harbor.profile);
    // What a browser wrote down moves with the match: who went first, the rival and the level. Where it did not, nothing is made up.
    assert.deepEqual(await page.evaluate(()=>['m1','m4','m5','m6','m9','m10','m12'].map(t=>{const r=harbor.profile.results.find(r=>r.token===t);return [r.first??null,r.style??null,r.level??null];})),
      [[true,'pressure','fast'],[null,null,null],[true,null,null],[false,null,'full'],[false,null,null],[true,'control','rookie'],[false,null,'admiral']]);
    // A mark nobody can read is left out, and the match is kept.
    const odd=await page.evaluate(async()=>{
      const row=(token,settings,more)=>({token,settings:{mode:'bot',...settings},seat:1,turn:3,you:'ST01-001',opponent:'ST02-001',finished:1,result:{winner:1,draw:false,reason:'life'},...more});
      const matches=[row('o1',{level:'best',style:'pressure'},{first:'yes'}),row('o2',{level:'fast',style:'nobody',first:'ai'})];
      const reply=await (await fetch('/profile',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'enable',device:'7'.repeat(64),library:{matches}})})).json();
      return reply.profile.results.map(r=>[r.token,r.first??null,r.style??null,r.level??null]);
    });
    assert.deepEqual(odd,[['o1',null,null,null],['o2',false,null,'fast']]);
    await seen.go('#records','.figures');
    assert.match(await page.textContent('#pageBody .subtle'),/this Mac keeps/);
    assert.deepEqual([await seen.figure('all'),await seen.figure('won'),await seen.figure('streak')],['122','117','110']);
    assert.deepEqual(await seen.row('rivals pressure fast'),['Rin · Veteran','2','2','0','100%']);
    assert.deepEqual((await seen.row('orders first')).slice(1),['5','4','1','0','80%']);
    await page.selectOption('#recordSpan','month');
    assert.deepEqual([await seen.figure('all'),await seen.figure('lost'),await seen.figure('gaveUp')],['9','3','1']);
    await settled(page);
    await seen.shot('records-mac');
    await page.selectOption('#recordSpan','');
    await page.click('[data-behind="pairs '+KID+' '+ZORO+'"] button');
    await page.waitForSelector('.behind');
    assert.equal(await page.locator('.record').count(),110);
    assert.equal((await listed(page)).at(-1),'x109');
    await page.click('[data-revisit=x109]');
    assert.match(await page.textContent('dialog'),/4 turns/);
    await page.click('#closeDialog');
    await page.click('[data-everything]');
    assert.equal(await page.locator('.record').count(),100);
    assert.deepEqual(seen.errors,[]);
    console.log('Records on the Mac: 122 results counted, and a row shows matches Match history no longer lists.');
  }finally{
    server.stdin.end();
    if(server.exitCode===null&&server.signalCode===null)await once(server,'exit');
    fs.rmSync(home,{recursive:true,force:true});
  }
}

async function run(){
  figures();
  if(shots)fs.mkdirSync(shots,{recursive:true});
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  try{
    await inBrowser(browser);
    await onTheMac(browser);
  }finally{await browser.close();}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
