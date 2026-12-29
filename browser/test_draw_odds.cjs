// Compare deck-builder draw odds with actual enumeration of every possible hand in small lists.
const {chromium}=require('playwright'),{spawn}=require('node:child_process'),{once}=require('node:events');
const path=require('node:path'),fs=require('node:fs'),os=require('node:os'),assert=require('node:assert/strict');
const {GPU,resized,settled}=require('./settle.cjs');

function enumerate(){
 const tests=[];
 for(const deck of ['ABCD','ABBCDE','ABBBCCDE','ABCDDEF','AAAABBBD','ABCDEFGA','ACCCDDDD']){
  const combos={};
  for(let mask=0;mask<2**deck.length;mask++){
   const sample=[...deck].filter((_,i)=>mask&(1<<i));
   const group=combos[sample.length]??={any:0,two:0,each:0,total:0};
   const hits=sample.filter(k=>'ABC'.includes(k));
   if(hits.length)group.any++;
   if(hits.length>=2)group.two++;
   if(new Set(hits).size===3)group.each++;
   group.total++;
  }
  for(const [k,counts] of Object.entries(combos))for(const goal of ['any','each','two']){
   const groups=[...'ABC'].map(n=>[...deck].filter(c=>c===n).length);
   tests.push([deck.length,groups,Number(k),goal,counts[goal]/counts.total]);
  }
 }
 return tests;
}
async function run(){
 const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-odds-'));
 const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
 server.stderr.pipe(process.stderr);let b;
 try{
  const base=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
  b=await chromium.launch({args:GPU});
  const p=await b.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce',hasTouch:true});
  p.setDefaultTimeout(30000);
  const errors=[],actions=[];
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.stack)});
  p.on('request',r=>{if(r.method()==='POST'&&['table','replay','profile'].includes(new URL(r.url()).pathname.slice(1)))actions.push(r.postDataJSON().op)});
  await p.goto(base+'#decks');await p.click('[data-build="ST-01"]');await p.waitForSelector('#playDeck:enabled');
  const saved=()=>p.evaluate(()=>[localStorage.getItem('grandline.decks.v1'),document.querySelector('#total').textContent,document.querySelector('#deckName').value]);
  const original=await saved();actions.length=0;
  await p.click('[data-view=hand]');assert.equal(await p.locator('[data-odds]:visible').count(),1);
  await p.tap('[data-odds]:visible');await p.waitForSelector('#drawOdds');
  const cases=enumerate();
  const result=await p.evaluate(tests=>tests.map(([n,copies,d,goal])=>drawOdds.chance(n,copies,d,goal)),cases);
  result.forEach((value,i)=>assert(Math.abs(value-cases[i][4])<1e-10,cases[i]+' got '+value));
  await p.click('#oddsClear');
  const target='[data-odds-card][data-copies="4"]';
  assert(await p.locator(target).count()>=2);
  await p.locator(target).nth(0).tap();
  const a=1-46*45*44*43*42/(50*49*48*47*46);
  const pct=n=>(n*100).toFixed(1)+'%';
  assert.equal(await p.innerText('#openingChance'),pct(a));
  assert.equal(await p.innerText('#redrawChance'),pct(a+(1-a)*a));
  assert.equal(await p.locator('#copyExample li').count(),4);
  await p.locator(target).nth(1).tap();await p.selectOption('#drawGoal','each');
  const both=1-2*(1-a)+42*41*40*39*38/(50*49*48*47*46);
  assert.equal(await p.innerText('#openingChance'),pct(both));
  for(const [w,h] of [[1440,900],[844,390],[667,375],[390,844],[320,568],[1280,800]]){
   await resized(p,w,h);await settled(p);
   assert(await p.evaluate(()=>{
    const edge=document.querySelector('#print [data-back]').getBoundingClientRect();
    return document.querySelector('#drawOdds').scrollWidth<=document.querySelector('#drawOdds').clientWidth+1&&
     [...document.querySelectorAll('#drawOdds button,#drawOdds select')].every(b=>{
      const r=b.getBoundingClientRect();
      return r.right<=innerWidth+1&&(r.right<=edge.x||r.y>=edge.bottom||r.bottom<=edge.y);
     });
   }),w+' fits');
   if(process.env.GL_SHOTS_DIR)await p.screenshot({path:path.join(process.env.GL_SHOTS_DIR,'odds-'+w+'.jpg'),quality:92});
  }
  await p.selectOption('#drawGroup','early');
  assert(await p.locator('[data-odds-card][aria-pressed=true]').count()>=1);
  await p.keyboard.press('Escape');await p.waitForSelector('#print',{state:'hidden'});
  assert(await p.isVisible('#hand'));await p.click('[data-view=breakdown]');await p.tap('[data-odds]:visible');
  await p.waitForSelector('#drawOdds');await p.click('#print [data-back]');
  assert.deepEqual(await saved(),original);assert.deepEqual(actions,[]);assert.deepEqual(errors,[]);
  console.log(cases.length,'exact probabilities match direct enumeration. Single printing, two together, mulligan, six layouts and no writes.');
 }finally{
  await b?.close();
  if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
  fs.rmSync(home,{recursive:true,force:true});
 }
}
run().catch(e=>{console.error(e);process.exitCode=1});
