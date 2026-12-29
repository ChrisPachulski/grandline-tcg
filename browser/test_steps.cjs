// The computer's turn one decision per request: the panel names the latest action, leaving the table stops the
// loop, reloading and reopening it resumes the turn, and a Rush attack is drawn on the board it happened on.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const path=require('node:path');
const assert=require('node:assert/strict');
const {kept}=require('./settle.cjs');

// Four [Rush] Zoro (OP01-025) and Red characters too dear to play early. Against ST-01, seed 21 plays Zoro on
// turn 3 and attacks with it before the player has anything to decide, which used to arrive as one reply.
const rush={leader:'ST01-001',cards:[['OP01-025',4],['EB02-004',4],['EB04-003',4],['OP02-004',4],['OP04-014',4],
  ['OP06-007',4],['OP07-015',4],['OP08-118',4],['OP09-004',4],['OP12-005',4],['OP14-009',4],['OP15-008',4],['OP16-003',2]]};
const pass=['end_turn','no_block','no_counter','keep_hand'];

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const errors=[];
    // A fresh browser profile on a new match against the computer, which moves first.
    async function open(deck,seed){
      const page=await browser.newPage({viewport:{width:1280,height:800}});
      // These answers are pressed in the list, so it stands beside the table.
      await kept(page,{moves:'beside'});
      page.setDefaultTimeout(15000);
      page.on('pageerror',e=>errors.push(e.message));
      // Note, for every attack the table animates, whether the attacking card is on the page at that moment.
      await page.addInitScript(()=>{
        window.attacks=[];
        let motion;
        Object.defineProperty(window,'motion',{configurable:true,get:()=>motion,set(value){
          const combat=value.combat;
          value.combat=events=>{
            for(const e of events)if(e.kind==='attack_declared')
              window.attacks.push({attacker:e.attacker,seat:e.seat,shown:!!document.querySelector('.mat [data-card="'+e.attacker+'"]')});
            return combat(events);
          };
          motion=value;
        }});
      });
      const t={page,replies:[],played:new Map(),advances:0,hold:false,held:[]};
      page.on('request',r=>{if(r.url()===url+'table'&&r.postDataJSON()?.op==='advance')t.advances++;});
      page.on('response',async r=>{
        if(r.url()!==url+'table')return;
        const body=await r.json().catch(()=>({}));
        if(!body.view)return;
        const sent=r.request().postDataJSON();
        t.replies.push({op:sent.op,sent:sent.decision,body});
        for(const e of body.events||[])
          if(e.kind==='card_played'&&e.seat===2)t.played.set(e.card.id,body.view.turn);
      });
      // Advance requests wait here while the test holds them.
      await page.route(url+'table',async route=>{
        if(t.hold&&route.request().postDataJSON()?.op==='advance')await new Promise(resolve=>t.held.push(resolve));
        await route.continue();
      });
      const settled=async r=>r.url()===url+'table'&&(await r.json().catch(()=>({}))).ask?.kind!=='waiting';
      t.table=async action=>{
        const [reply]=await Promise.all([page.waitForResponse(settled),action()]);
        const state=await reply.json();
        assert(reply.ok(),state.error);
        await page.waitForSelector('main:not([inert])');
        return state;
      };
      // Ending a turn with nothing done in it is asked about first.
      t.press=async(state,choice)=>{
        await page.click('main [data-move="'+choice.n+'"]');
        if(choice.do==='end_turn'&&(state.untouched||state.ask.choices.some(c=>c.do==='activate_effect'&&(state.view.you.don_rested||!/ rested DON!! card/.test(c.text)))))await page.click('#question [value=yes]');
      };
      t.pass=state=>t.table(()=>t.press(state,state.ask.choices.find(c=>pass.includes(c.do))||state.ask.choices[0]));
      t.steps=from=>{
        const steps=t.replies.slice(from).filter(r=>r.op==='advance');
        for(const r of steps)assert.equal(r.body.view.decision,r.sent+1,'one decision per advance');
        return steps.length;
      };
      await page.goto(url);
      await page.waitForSelector('.destinations');
      await page.evaluate(async settings=>{
        const post=async data=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})).json();
        const s=await post({op:'state'});
        const next=await post({op:'new',token:s.token,decision:s.ask.decision,first:'ai',level:'fast',...settings});
        if(next.ask.kind!=='waiting')throw Error('The computer should open the match');
      },{deck,opponent:rush,seed});
      t.state=await t.table(()=>page.goto(url+'#table'));
      assert(t.steps(0)>0);
      return t;
    }

    const a=await open('ST-02',8);
    const {page}=a;
    let state=a.state;
    for(let i=0;i<20&&!(state.view.turn===2&&state.ask.kind==='main');i++)state=await a.pass(state);
    assert.equal(state.view.active_seat,1);
    // End turn 2 and hold the computer's first step of turn 3.
    a.hold=true;
    const [ended]=await Promise.all([
      page.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='move'),
      a.press(state,state.ask.choices.find(c=>c.do==='end_turn'))]);
    const waiting=await ended.json();
    assert.equal(waiting.ask.kind,'waiting');
    await page.waitForSelector('.actions p[role=status]');
    assert.equal(await page.textContent('.actions p[role=status]'),waiting.history.at(-1));
    for(let i=0;i<50&&!a.held.length;i++)await page.waitForTimeout(100);
    assert.equal(a.held.length,1,'the loop asked for the next computer step');
    const before=a.advances;
    // Leave while that step is in flight. Its reply still arrives, but no further step is asked for.
    await page.evaluate(()=>{location.hash='home';});
    await page.waitForSelector('.destinations');
    const [first]=await Promise.all([page.waitForResponse(r=>r.url()===url+'table'&&r.request().postDataJSON().op==='advance'),
      (async()=>{a.hold=false;a.held.splice(0).forEach(go=>go());})()]);
    const step=await first.json();
    await page.waitForTimeout(1500);
    assert.equal(a.advances,before,'leaving the table stops the loop');
    const now=await page.evaluate(async()=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({op:'state'})})).json());
    assert.equal(now.ask.kind,'waiting','the computer is still in its turn');
    assert.equal(now.view.decision,step.view.decision);
    assert.equal(a.advances,before);
    // Reloading and reopening the table resumes the computer's turn where it stopped.
    await page.reload();
    await page.waitForSelector('.continue');
    const from=a.replies.length;
    state=await a.table(()=>page.click('.continue'));
    assert(a.steps(from)>0,'the loop resumed after reopening');
    assert.equal(state.view.turn,3);
    console.log('Latest action shown, leaving stops the loop, reload and reopen resume it; computer steps after reopening:',a.steps(from));
    await page.close();

    const b=await open('ST-01',21);
    state=b.state;
    let rushed=[];
    for(let i=0;i<40&&!rushed.length&&!state.view.result;i++){
      state=await b.pass(state);
      rushed=(await b.page.evaluate(()=>window.attacks)).filter(x=>x.seat===2&&b.played.get(x.attacker)===3);
    }
    // Checked in Node: the page only knows which attacks it drew.
    rushed=(await b.page.evaluate(()=>window.attacks)).filter(x=>x.seat===2&&b.played.get(x.attacker)===3);
    assert(rushed.length,'the computer played a Rush card and attacked with it in the same turn');
    const at=kind=>b.replies.findIndex(r=>(r.body.events||[]).some(e=>e.kind===kind&&(e.attacker??e.card?.id)===rushed[0].attacker));
    assert(rushed.every(x=>x.shown),'the attacking card was on the table when its attack was drawn');
    assert(at('card_played')<at('attack_declared'),'played and attacked in separate steps');
    assert(b.replies.slice(at('card_played'),at('attack_declared')+1).every(r=>r.op==='advance'),'no player decision in between');
    b.steps(0);
    assert.deepEqual(errors,[]);
    console.log('Rush attack by #'+rushed[0].attacker+' drawn on the table it was played to; every step was one decision.');
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
