// Shared by test_choices.cjs, test_tray.cjs, test_result.cjs and test_tucked*.cjs: real decisions reached on a temporary local table (gui.py)
// from a seed and the choices that lead there, each opened in a page of its own.
const {chromium}=require('playwright');
const {winningLine}=require('./gui_harness.cjs');
const {resized,kept}=require('./settle.cjs');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');

const SIZES=[[1512,982],[1440,900],[844,390],[390,844]];
const BLUE={leader:'ST03-001',cards:[...['OP03-044','OP01-077','OP02-056','OP17-050','OP11-049','ST17-003','ST03-010','P-049','EB03-023',
  'OP02-057','OP08-049','P-068'].map(n=>[n,4]),['ST12-010',2]]};
const YELLOW={leader:'ST07-001',cards:[...['EB01-056','ST13-012','OP09-117','OP06-106','EB05-050','OP05-106','OP06-101','OP07-111',
  'OP10-103','OP14-103','OP09-110','OP13-113'].map(n=>[n,4]),['OP14-102',2]]};
const PURPLE={leader:'ST04-001',cards:[...['OP01-105','OP18-070','OP17-075','OP13-069','OP06-075','EB05-033','OP09-070','OP15-066',
  'OP06-063','OP17-071','ST10-008','OP08-074'].map(n=>[n,4]),['EB03-036',2]]};
const WARLORDS={leader:'ST03-001',cards:[...['ST03-007','ST03-012','ST03-011','ST03-008','ST03-006','ST03-010','ST03-002','ST03-013',
  'OP01-077','OP17-050','P-049','OP11-049'].map(n=>[n,4]),['ST17-003',2]]};
// Seeded matches and the choices that reach each decision. swap puts one card in place of another in a starter.
const DECISIONS={
  // Guard Point (ST01-014) as a Life Trigger: up to 1 of your Leader or Characters.
  leader:{starter:'ST-01',seed:1,line:[0,1,1,6,7,3,0]},
  // The same match one decision earlier: use Guard Point's Trigger or not.
  trigger:{starter:'ST-01',seed:1,line:[0,2,8,3]},
  // Outlook III (OP07-003): up to 2 of the opponent's Characters.
  rivals:{starter:'ST-01',swap:['ST01-002','OP07-003'],seed:8,line:[0,2,2,3,4,0,2,0,3,4,5,8]},
  // Kaya (OP03-044): trash 2 cards from your hand.
  hand:{deck:BLUE,seed:2,line:[0,3,4]},
  // Nami (OP01-016): one of five looked-at cards, and in another match all five in order to the bottom of the deck.
  looked:{starter:'ST-01',swap:['ST01-002','OP01-016'],seed:8,line:[0,0]},
  bottom:{starter:'ST-01',swap:['ST01-002','OP01-016'],seed:4,line:[0,1,2]},
  // The main phase in which Nami, choice 0, can be played: her cards open the tray.
  nami:{starter:'ST-01',swap:['ST01-002','OP01-016'],seed:8,line:[0]},
  // Perona (OP01-077): five cards to the top or the bottom.
  split:{deck:BLUE,seed:3,line:[0,0]},
  // Buggy (ST17-003): three cards back on top, in an order the engine lists.
  three:{deck:BLUE,seed:2,line:[0,0]},
  // Capone"Gang"Bege (OP10-103): the top or bottom Life card, both face down.
  life:{deck:YELLOW,seed:1,line:[0,0,0]},
  // Bao Huang (OP01-105): two cards of the opponent's hand, all face down.
  hidden:{deck:PURPLE,seed:4,line:[0,2,3]},
  // A main phase with five active DON!! and three Characters.
  main:{starter:'ST-01',seed:4,line:[0,0,2,3,0,4,1,4]},
  // The same recorded match at its first main phase and at the first attack a Blocker can stop.
  first:{starter:'ST-01',seed:11,line:[0]},
  block:{starter:'ST-01',seed:11,line:winningLine.slice(0,6)},
  // The last decision of a won and of a lost match.
  won:{starter:'ST-01',seed:11,line:winningLine.slice(0,-1)},
  lost:{starter:'ST-01',seed:1,line:[0,2,8,3,0,0,10,3,3,4,16,5]},
  // Sentomaru (ST03-007): a Pacifista from the player's own deck.
  search:{deck:WARLORDS,seed:10,line:[0,0,0,0,3,2,0,4,4,7,9]},
  // A sixth Character from the hand, and later a Life Trigger that would play one, with five on the field.
  sixth:{deck:WARLORDS,seed:6,line:[0,0,0,2,0,0,2,1,12,0,0,2,0]},
  crowded:{deck:WARLORDS,seed:6,line:[0,0,0,2,0,0,2,1,12,0,0,2,0,2,5,1,12]},
  // Brook (ST01-011): how many DON!! to give.
  number:{starter:'ST-01',seed:8,line:[0,2,0,0,7,1,5,9,0,9,4,9,15,20,0,1,11,3,3]},
  // Who's.Who (OP17-071): which DON!! to return.
  don:{deck:PURPLE,seed:3,line:[0,0,0,0,0,0,0,2,3,0]},
};

// Runs in the page: drawn controls that touch a tag of their card, leave the card, or run into each other.
function crowded(){
  const problems=[],meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  const marks=[...document.querySelectorAll('.mat .pick .choose:enabled>span')];
  if(!marks.length)problems.push('no control');
  for(const mark of marks){
    const card=mark.closest('.pick').firstElementChild,r=mark.getBoundingClientRect(),c=card.getBoundingClientRect();
    if(!card.closest('.tray')&&(r.left<c.left-1||r.right>c.right+1||r.bottom<c.top-3||r.bottom>c.bottom+1))problems.push(card.dataset.card+' leaves its card');
    for(const tag of card.querySelectorAll('.identity,.power,.cost,.keywords,.given,.rest'))
      if(meet(r,tag.getBoundingClientRect()))problems.push(card.dataset.card+' covers '+tag.className);
  }
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  return problems;
}

// Runs in the page: the tray stays over the mat, beside the panel, with every face at least as large as a card in the hand.
function trayed(){
  const problems=[],tray=$('.tray'),area=$('.trayCards');
  if(!tray)return ['no tray'];
  const r=tray.getBoundingClientRect(),mat=$('.mat').getBoundingClientRect(),panel=$('aside').getBoundingClientRect();
  if(r.left<mat.left-1||r.right>mat.right+1||r.top<mat.top-1||r.bottom>mat.bottom+1)problems.push('tray leaves the mat');
  if(r.left<panel.right-1&&panel.left<r.right-1&&r.top<panel.bottom-1&&panel.top<r.bottom-1)problems.push('tray covers the panel');
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  if(area.scrollWidth>area.clientWidth+1)problems.push('cards run out sideways');
  const like=$('.hand .card').offsetWidth;
  for(const face of area.querySelectorAll('.pick>.card'))if(face.offsetWidth<like-1)problems.push('a face of '+face.offsetWidth+' beside a hand of '+like);
  for(const label of area.querySelectorAll('.choose>span'))if(label.scrollWidth>label.clientWidth+1)problems.push('cut label '+label.textContent);
  for(const part of tray.querySelectorAll('header button,footer button')){
    const b=part.getBoundingClientRect();
    if(b.left<r.left||b.right>r.right||b.top<r.top||b.bottom>r.bottom)problems.push(part.textContent+' leaves the tray');
  }
  return problems;
}

// Runs in the page, with the move list tucked away and closed: the dock stands clear of the cards, the hand and the centre
// line, every card is whole inside its row, and nothing runs out of the dock or the window.
function docked(){
  const problems=[],box=n=>n.getBoundingClientRect(),dock=$('.dock'),all=s=>[...document.querySelectorAll(s)];
  if(!dock)return ['no dock'];
  const d=box(dock),meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  if(!$('aside').hidden||box($('aside')).width)problems.push('the list is open');
  for(const n of all('.mat .board>*,.mat .board .card b,.hand,.divide,.moreDon'))if(meet(d,box(n)))problems.push('dock covers '+n.className);
  for(const side of all('.mat .side')){
    const row=box(side),cards=[...side.querySelectorAll('.board>*')].map(box);
    if(cards.some(c=>c.top<row.top||c.bottom>row.bottom+.5))problems.push('a card leaves its row');
    if(cards.some((c,i)=>cards.slice(i+1).some(o=>meet(c,o))))problems.push('cards overlap');
    for(const part of side.querySelectorAll('.stats,.resources'))if(cards.some(c=>meet(c,box(part))))problems.push('a card covers '+part.className);
  }
  const hand=box($('.hand'));
  if(all('.hand .card').some(n=>box(n).top<hand.top||box(n).bottom>hand.bottom+.5)||hand.bottom>innerHeight+.5)problems.push('the hand is cut');
  if(dock.scrollHeight>dock.clientHeight+1)problems.push('dock overflows '+dock.scrollHeight+' > '+dock.clientHeight);
  for(const n of dock.querySelectorAll('button,h2,p')){
    const r=box(n);
    if(!r.width)continue;
    if(r.left<d.left||r.right>d.right+.5||r.top<d.top||r.bottom>d.bottom+.5)problems.push(n.textContent+' leaves the dock');
    // Moves has a tap area wider than itself on a phone.
    if(n.matches('button:not([data-list])')&&n.scrollWidth>n.clientWidth+1)problems.push('cut label '+n.textContent);
  }
  if(all('.dock .gold,.tray .gold').length>1)problems.push('two gold buttons');
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  return problems;
}

// Tucks the move list away through the settings dialog.
async function tuck(page,where='tucked'){
  await page.click('#preferences');
  await page.selectOption('#moveListPlace',where);
  await page.click('#closeDialog');
}

// Runs one file's cases on a fresh table and says what passed, once in each view of the table: the night sea and the flat
// rows. "node test_x.cjs flat" runs one of them. The move list is beside the table unless a case says otherwise.
const VIEWS=['night','flat'];
async function run(cases,summary,views=VIEWS){
  const [only]=process.argv.slice(2);
  assert(!only||VIEWS.includes(only),'no such view of the table: '+only);
  for(const view of views)if(!only||only===view)await runIn(view,cases,summary);
}
async function runIn(view,cases,summary){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-choices-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    const {starters}=await (await fetch(url+'catalog')).json();
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const errors=[];
    const post=async data=>{
      const reply=await fetch(url+'table',{method:'POST',headers:{'Content-Type':'application/json',Origin:url.slice(0,-1)},body:JSON.stringify(data)});
      const body=await reply.json();
      assert(reply.ok,body.error);
      return body;
    };
    // Reaches a decision through the server, then opens the table on it in a page of its own.
    const reach=async(name,{prefs={view,moves:'beside'},...options}={})=>{
      const {starter,swap=[],deck,seed,line}=DECISIONS[name];
      const list=starters.find(s=>s.id===starter);
      let s=await post({op:'state'});
      const step=async data=>{
        s=await post({...data,token:s.token,decision:s.ask.decision});
        while(s.ask.kind==='waiting'&&!s.view.result)s=await post({op:'advance',token:s.token,decision:s.ask.decision});
      };
      await step({op:'new',deck:deck||{leader:list.leader,cards:list.cards.map(([n,q])=>[n===swap[0]?swap[1]:n,q])},first:'you',level:'fast',seed});
      for(const choice of line)await step({op:'move',choice});
      const page=await browser.newPage({viewport:{width:1512,height:982},reducedMotion:'reduce',...options});
      page.setDefaultTimeout(9000);
      page.on('pageerror',e=>errors.push(e.message));
      if(prefs)await kept(page,prefs);
      await page.goto(url+'#table');
      if(prefs)assert.equal(await page.evaluate(()=>document.body.dataset.view),view);
      await page.waitForSelector('.mat');
      await ready(page);
      return {page,ask:s.ask,view:s.view};
    };
    const ready=page=>page.waitForFunction(()=>!busy&&!$('#game').inert);
    // The page plays the computer's turn by itself: leave it only once nothing is on its way to the table.
    const leave=async page=>{
      await page.waitForFunction(()=>!busy&&(match.ask.kind!=='waiting'||match.view.result),null,{timeout:20000});
      await page.close();
    };
    // What a press sends, and the reply the engine gives to it.
    const sent=async(page,act)=>{
      const [reply]=await Promise.all([page.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='move'),act()]);
      const {choice,answer}=reply.request().postDataJSON();
      return {choice,answer,ok:reply.ok(),body:await reply.json()};
    };
    const resize=resized;
    // A new size's styles arrive over the next frames: what counts is the page once they have.
    const tidy=async(page,label,check=crowded)=>{
      let problems=[];
      for(let tries=0;tries<15;tries++){
        problems=await page.evaluate(check);
        if(!problems.length)return;
        await page.waitForTimeout(150);
      }
      assert.deepEqual(problems,[],label);
    };
    const count=page=>page.textContent('main .count');
    const confirm=page=>page.locator('main [data-picks=confirm]');
    const same=(a,b)=>a.length===b.length&&a.every(i=>b.includes(i));
    await cases({view,reach,ready,leave,sent,resize,tidy,count,confirm,same,url});
    assert.deepEqual(errors,[]);
    console.log((view==='flat'?'Flat view: ':'Night sea: ')+summary);
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
module.exports={run,SIZES,VIEWS,crowded,trayed,docked,tuck};
