// What the screen says before a card or a turn is lost: which counters help the card under attack,
// a question before a turn ends with nothing done in it, and why a card has no move.
// GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');
const {resized,kept}=require('./settle.cjs');

const shots=process.env.GL_SHOTS_DIR;

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await (await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})).newPage();
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    page.setDefaultTimeout(20000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    const shot=async name=>{if(shots)await page.screenshot({path:path.join(shots,'clarity-'+name+'.png')});};
    const state=()=>page.evaluate(()=>({token:match.token,view:match.view,ask:match.ask,history:match.history}));
    // The player's next decision, on the table and open to input.
    const ready=before=>page.waitForFunction(old=>match.token+match.view.decision!==old&&match.ask.kind!=='waiting'&&!busy,before.token+before.view.decision);
    const begin=async settings=>{
      const before=await state();
      // Not awaited in the page: update() returns only once the computer has played its turn.
      await page.evaluate(s=>{update({op:'new',deck:'ST-01',opponent:'ST-02',first:'you',level:'fast',seed:11,mode:'bot',...s});},settings||{});
      await ready(before);
      return state();
    };
    // Give an answer without the page's buttons, to get to the moment under test.
    const send=async(before,choice)=>{
      await page.evaluate(n=>{update({op:'move',choice:n});},choice.n);
      await ready(before);
      return state();
    };
    const press=async(before,choice)=>{
      await page.locator('main [data-move="'+choice.n+'"]').first().click();
      await ready(before);
      return state();
    };
    const until=async(s,kind,good=()=>true)=>{
      for(let i=0;i<60&&!(s.ask.kind===kind&&good(s));i++){
        const first=(...kinds)=>kinds.map(k=>s.ask.choices.find(m=>m.do===k)).find(Boolean);
        s=await send(s,first('keep_hand','play_card','no_block','no_counter','end_turn')||s.ask.choices[0]);
      }
      assert.equal(s.ask.kind,kind);
      return s;
    };
    await page.goto(url+'#table');
    await page.waitForSelector('main [data-move]');

    // The counter step: the counters for the card under attack are the main ones, the others say that they do not help.
    const counters=s=>s.ask.choices.filter(m=>m.do==='counter'&&m.target);
    let s=await until(await begin(),'counter',s=>counters(s).some(m=>m.target===s.ask.target)&&counters(s).some(m=>m.target!==s.ask.target));
    const aim=s.ask.target;
    assert.equal(aim,s.view.battle.target);
    const rows=()=>page.locator('.moves [data-action=counter]').evaluateAll(all=>all.map(b=>({n:Number(b.dataset.move),
      help:b.classList.contains('helps'),says:/** @type {HTMLElement} */(b).innerText.includes('Does not help in this battle'),
      fill:getComputedStyle(b).backgroundImage!=='none',edge:getComputedStyle(b).borderColor,off:b.disabled})));
    const checked=async(s,name)=>{
      const seen=await rows(), aims=new Map(counters(s).map(m=>[m.n,m.target===aim]));
      assert.equal(seen.length,s.ask.choices.filter(m=>m.do==='counter').length,name+': every legal counter is listed');
      const aimed=seen.filter(r=>aims.has(r.n));
      for(const r of aimed)assert.deepEqual([r.help,r.says,r.off],[aims.get(r.n),!aims.get(r.n),false],name+' '+r.n);
      assert.deepEqual(aimed.map(r=>aims.get(r.n)),aimed.map(r=>aims.get(r.n)).sort((a,b)=>Number(b)-Number(a)),name+': the ones that help stand first');
      const [good,other]=[true,false].map(help=>aimed.find(r=>r.help===help));
      assert.notEqual(good.edge,other.edge,name);
      assert.deepEqual([good.fill,other.fill],[true,false],name);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name);
    };
    for(const [width,height] of [[1440,900],[844,390],[390,844]]){
      await resized(page,width,height);
      await checked(s,width+'x'+height);
      await shot('counter-'+width);
    }
    await resized(page,1440,900);
    // The dialog of the counter card says the same.
    const card=counters(s).find(m=>m.target===aim).card;
    await page.click('.hand [data-card="'+card+'"]');
    const listed=await page.locator('dialog .inspect .move').evaluateAll(all=>all.map(b=>[b.classList.contains('helps'),b.textContent.includes('Does not help in this battle')]));
    assert(listed.length>1);
    assert.deepEqual(listed,listed.map((_,i)=>i?[false,true]:[true,false]));
    await shot('counter-dialog');
    await page.click('#closeDialog');
    // A counter elsewhere is still a legal move, and the log says who got the power.
    const names=await page.evaluate(()=>Object.fromEntries(field(match.view.you).map(c=>[c.id,info(c).name])));
    const spare=counters(s).find(m=>m.target!==aim);
    const lines=s.history.length;
    s=await press(s,spare);
    const said=s.history.slice(lines).find(l=>l.startsWith('You counter with '));
    assert.match(said,/ \(\+\d+\) on .+\.$/);
    assert(said.includes(' on '+names[spare.target]),said);
    assert.equal(await page.textContent('.history li'),s.history.at(-1));
    console.log('Counter step: the counters that help stand first, the others say so. '+said);

    // Ending a turn: asked once while nothing was done in it, never after a move.
    const asking=()=>page.locator('#question').count();
    s=await until(await begin(),'main');
    const end=s=>s.ask.choices.find(m=>m.do==='end_turn');
    assert(s.ask.choices.length>1);
    await page.click('main [data-action=end_turn]');
    assert.equal(await page.textContent('#questionText'),'End your turn? You have not made a move this turn.');
    await shot('end-turn');
    await page.click('#question [value=no]');
    await page.evaluate(()=>update({op:'state'}));
    assert.deepEqual(await state(),s,'Cancel changes nothing, on the page and on the server');
    // The server remembers, so a reload does not lose the question.
    await page.reload();
    await page.waitForSelector('main [data-action=end_turn]');
    await page.click('main [data-action=end_turn]');
    await page.click('#question [value=yes]');
    await ready(s);
    s=await until(await state(),'main');
    assert.equal(s.view.turn,3,'yes ended the turn');
    // A question left open over a match that was replaced ends nothing.
    await page.click('main [data-action=end_turn]');
    s=await begin({seed:12});
    await page.click('#question [value=yes]');
    assert.deepEqual(await state(),s);
    // One DON!! given is a move, and the Leader's ability can still be used: that is asked about once in the turn, by name.
    const able=s=>s.ask.choices.filter(m=>m.do==='activate_effect');
    // Luffy gives a rested DON!!: while none is rested there is nothing to use, and nothing to ask.
    s=await until(s,'main',s=>able(s).length>0&&!s.view.you.don_rested);
    s=await send(s,s.ask.choices.find(m=>m.do==='give_don'));
    s=await until(s,'main');
    assert.equal(await page.evaluate(()=>leftBehind()),'');
    s=await until(s,'main',s=>able(s).length>0&&s.view.you.don_rested>0&&s.ask.choices.some(m=>m.do==='give_don'));
    s=await send(s,s.ask.choices.find(m=>m.do==='give_don'));
    s=await until(s,'main');
    assert.equal(await page.evaluate(()=>match.untouched),undefined);
    assert.equal(able(s).length,1);
    await page.click('main [data-action=end_turn]');
    assert.equal(await page.textContent('#questionText'),'End your turn? You can still use Monkey.D.Luffy’s ability.');
    await shot('end-turn-ability');
    await page.click('#question [value=no]');
    await page.evaluate(()=>update({op:'state'}));
    assert.deepEqual(await state(),s,'Cancel leaves the turn open');
    await page.click('main [data-action=end_turn]');
    assert.equal(await asking(),0,'a turn asks once');
    await ready(s);
    // The ability used, with DON!! or attackers left over: the turn ends at once.
    s=await until(await state(),'main',s=>able(s).length>0);
    const turn=s.view.turn;
    for(let i=0;i<12&&(s.ask.kind!=='main'||able(s).length);i++)s=await send(s,able(s)[0]||s.ask.choices[0]);
    assert.equal(s.view.turn,turn);
    assert(s.ask.choices.length>1&&!able(s).length);
    await page.click('main [data-action=end_turn]');
    assert.equal(await asking(),0);
    await ready(s);
    // Cards seen on their way into the rival's hand: named beside its count, listed with their rules, absent when none is known.
    assert.equal(await page.locator('[data-seen]').count(),0);
    const seen=await page.evaluate(()=>{const two=Object.values(match.cards).filter(c=>c.category==='character').slice(0,2);
      match.seen_hand=two.map(c=>c.number);render();return two.map(c=>c.name);});
    assert.match(await page.getAttribute('[data-seen]','aria-label'),/^Hand \d+, 2 seen\. /);
    assert.equal(await page.locator('.side.you [data-seen]').count(),0);
    await page.click('[data-seen]');
    assert.deepEqual(await page.locator('.seenList h3').allTextContents(),seen);
    await page.click('#closeDialog');
    await page.evaluate(()=>{delete match.seen_hand;render();});
    // The guided game marks its own moves and never asks.
    s=await begin({mode:'guided'});
    let ended=0;
    for(let i=0;i<30&&ended<2;i++){
      assert.equal(await page.evaluate(()=>match.untouched),undefined);
      ended+=Number(!!end(s));
      s=await press(s,s.ask.choices[0]);
      assert.equal(await asking(),0);
    }
    assert.equal(ended,2);
    console.log('End your turn: asked while nothing was done or an ability is left, once, and not in the guided game.');

    // Why a card has no move: in the close-up and in the dialog, for the cards the server is sure of and no others.
    const line=async(id,where)=>{
      // The pointer comes from outside, so the close-up opens anew.
      await page.mouse.move(2,2);
      await page.waitForSelector('#closeup',{state:'hidden'});
      const face=page.locator(where+' .card[data-card="'+id+'"]');
      await face.hover();
      await page.waitForSelector('#closeup:not([hidden])');
      const near=await page.locator('#closeup .unable').allTextContents();
      await face.click();
      await page.waitForSelector('dialog .inspect');
      const large=await page.locator('dialog .inspect .unable').allTextContents();
      assert.deepEqual(near,large,'both say the same of #'+id);
      return large;
    };
    s=await until(await begin(),'main');
    const dear=s.view.you.hand.find(c=>c.cost>s.view.you.don_active&&c.category==='character');
    if(dear){
      assert.deepEqual(await line(dear.id,'.hand'),['Costs '+dear.cost+' DON!!. You have '+s.view.you.don_active+' active.']);
      await page.click('#closeDialog');
    }
    const play=s.ask.choices.find(m=>m.do==='play_card'&&m.category==='character');
    assert.deepEqual(await line(play.card,'.hand'),[],'a card that can be played needs no reason');
    await page.click('#closeDialog');
    const known=s.view.you.character_area.map(c=>c.id);
    s=await until(await send(s,play),'main');
    const fresh=s.view.you.character_area.find(c=>!known.includes(c.id));
    assert.equal(fresh.played_turn,s.view.turn);
    assert.deepEqual(await line(fresh.id,'.you'),['Played this turn, so it cannot attack yet.']);
    await shot('unable-played');
    await page.click('#closeDialog');
    // Turn 3: the Leader has attacked and is rested, and a card in hand costs too much.
    s=await until(await send(s,end(s)),'main',s=>s.view.turn>=3&&s.ask.choices.some(m=>m.do==='attack'));
    const hit=s.ask.choices.find(m=>m.do==='attack'&&m.card===s.view.you.leader.id);
    s=await until(await send(s,hit),'main');
    assert(s.view.you.leader.rested);
    assert(!s.ask.choices.some(m=>m.do==='activate_effect'&&m.card===s.view.you.leader.id)===!!(await line(s.view.you.leader.id,'.you')).length);
    await page.click('#closeDialog');
    const spent=s.view.you.hand.find(c=>c.cost>s.view.you.don_active&&c.category==='character');
    assert.deepEqual(await line(spent.id,'.hand'),['Costs '+spent.cost+' DON!!. You have '+s.view.you.don_active+' active.']);
    await page.click('#closeDialog');
    await page.mouse.move(2,2);
    await page.locator('.hand .card[data-card="'+spent.id+'"]').hover();
    await page.waitForSelector('#closeup:not([hidden]) .unable');
    await shot('unable-cost');
    // It can be picked up all the same: it goes back, says why, and plays nothing.
    const [from,sea]=await Promise.all(['.hand .card[data-card="'+spent.id+'"]','.you .board'].map(at=>page.locator(at).boundingBox()));
    const unmoved=await page.evaluate(()=>match.view.decision);
    await page.mouse.move(from.x+from.width/2,from.y+from.height/2);
    await page.mouse.down();
    await page.mouse.move(sea.x+sea.width/2,sea.y+sea.height/2,{steps:6});
    assert.equal(await page.locator('.floating').count(),1,'a card without a move is lifted too');
    await page.mouse.up();
    assert.equal(await page.locator('.refused').textContent(),'Costs '+spent.cost+' DON!!. You have '+s.view.you.don_active+' active.');
    assert.equal(await page.evaluate(()=>match.view.decision),unmoved);
    assert.equal(await page.locator('dialog[open]').count(),0,'a drag is no click');
    // The opponent's cards never carry a reason.
    assert.deepEqual(await line(s.view.opponent.leader.id,'.opponent'),[]);
    await page.click('#closeDialog');
    console.log('Why a card has no move: played this turn, rested and too dear are named; nothing is said of the rest.');

    assert.deepEqual(errors,[]);
  }finally{await browser?.close();server.kill('SIGINT');}
}
run().catch(e=>{console.error(e);process.exitCode=1;});
