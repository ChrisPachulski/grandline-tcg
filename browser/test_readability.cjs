// What the engine sends is on the table: keywords, live cost and power, face-up Life, the attack being decided,
// the counter still needed and the card that was just used. The first half plays a real seeded match; what that match
// does not reach (changed cost, face-up Life, the rarer keywords, null cards) is drawn from an edited view in the page.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const {resized,kept}=require('./settle.cjs');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');

const SIZES=[[1440,900],[844,390],[390,844]];

// Runs in the page: tags that touch each other on a board card, and anything pushing the page sideways.
function crowded(){
  const problems=[];
  // The stamp is tilted: measure its own height, not the taller box around the tilt.
  const box=el=>{
    const r=el.getBoundingClientRect(), tilt=el.classList.contains('rest')?(r.height-el.offsetHeight)/2:0;
    return {left:r.left,right:r.right,top:r.top+tilt,bottom:r.bottom-tilt};
  };
  const meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  for(const card of document.querySelectorAll('.board .card')){
    const tags=[...card.querySelectorAll('.identity,.power,.given,.keywords,.cost,.rest')];
    tags.forEach((a,i)=>tags.slice(i+1).forEach(b=>{
      if(meet(box(a),box(b)))problems.push(card.dataset.card+': '+a.className+' touches '+b.className);
    }));
  }
  if(document.documentElement.scrollWidth>innerWidth)problems.push('page wider than '+innerWidth);
  const tag=document.querySelector('.duelScore em');
  if(tag){
    const line=box(document.querySelector('.divide')),t=box(tag);
    if(t.left<line.left||t.right>line.right+1||t.top<line.top-3||t.bottom>line.bottom+3)problems.push('tag outside the centre line');
    if(meet(t,box(document.querySelector('.defenseValue'))))problems.push('tag covers a total');
  }
  return problems;
}
// Runs in the page: move buttons whose text runs out of them, and buttons on top of each other.
function spilled(){
  const problems=[],moves=[...document.querySelectorAll('.moves .move')].map(b=>[b,b.getBoundingClientRect()]);
  if(!moves.some(([b])=>b.dataset.action==='attack'))problems.push('no attack to measure');
  moves.forEach(([b,r],i)=>{
    const range=document.createRange();range.selectNodeContents(b);
    // An ability's text ends after two lines: what is laid out below its box is not drawn.
    const cut=b.querySelector('.ability')?.getBoundingClientRect().bottom??Infinity;
    if([...range.getClientRects()].some(t=>t.width>1&&t.top<cut-.5&&(t.left<r.left-.5||t.right>r.right+.5||t.top<r.top-.5||t.bottom>r.bottom+.5)))
      problems.push('text leaves '+b.textContent);
    for(const [other,q] of moves.slice(i+1))
      if(r.left<q.right-.5&&q.left<r.right-.5&&r.top<q.bottom-.5&&q.top<r.bottom-.5)problems.push(b.textContent+' overlaps '+other.textContent);
  });
  return problems;
}
// Runs in the page: how far the arrow's tip is from the card it should point at, sideways and to its near edge.
function aim(){
  const svg=document.querySelector('.battleArrow:not(.live)');
  if(!svg)return null;
  const {attacker,target}=match.view.battle, tip=svg.querySelector('.head').getAttribute('d').match(/-?[\d.]+/g).map(Number);
  const mat=document.querySelector('.mat').getBoundingClientRect();
  const to=document.querySelector('.board [data-card="'+target+'"]').getBoundingClientRect();
  const incoming=svg.classList.contains('incoming');
  return {incoming,attacker,target,across:Math.abs(mat.x+tip[0]-to.x-to.width*(innerWidth<innerHeight?.86:.5)),
    gap:incoming?to.top-mat.y-tip[1]:mat.y+tip[1]-to.bottom,events:getComputedStyle(svg).pointerEvents};
}

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-readability-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    // These answers are pressed in the list, so it stands beside the table.
    await kept(page,{moves:'beside'});
    page.setDefaultTimeout(10000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    // The new size's styles arrive with the next frames, so measuring straight away would read a half-changed page.
    const resize=(width,height)=>resized(page,width,height);
    const shots=process.env.GL_READ_SHOTS;
    const shot=async label=>{
      if(!shots)return;
      for(const [width,height] of [[1512,982],[844,390],[390,844]]){
        await page.setViewportSize({width,height});
        await page.waitForTimeout(400);
        await page.screenshot({path:path.join(shots,label+'-'+width+'x'+height+'.png')});
      }
      await page.setViewportSize({width:1440,height:900});
    };
    await page.goto(url);await page.waitForSelector('.destinations');
    await page.evaluate(async()=>{
      const post=async data=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})).json();
      const s=await post({op:'state'});
      const start=await post({op:'new',token:s.token,decision:s.ask.decision,first:'you',level:'fast',deck:'ST-01',opponent:'ST-02',seed:11});
      if(!start.ask)throw Error(start.error);
    });
    await page.goto(url+'#table');
    await page.waitForSelector('[data-action=keep_hand]');
    const state=()=>page.evaluate(()=>({view:match.view,ask:match.ask,events:match.events}));
    // Click a choice, then wait for the reply that hands the decision back.
    const choose=async choice=>{
      const before=(await state()).view.decision;
      const asks=choice.do==='end_turn'&&await page.evaluate(()=>!!(match.untouched||match.ask.choices.some(m=>m.do==='activate_effect'&&!idleGift(m))));
      await page.locator('main [data-move="'+choice.n+'"]').first().click();
      if(asks)await page.click('#question [value=yes]');
      await page.waitForFunction(d=>match.view.decision!==d&&match.ask.kind!=='waiting'&&!busy,before,{timeout:20000});
      return state();
    };
    const powers=s=>{
      const all=[s.view.you,s.view.opponent].flatMap(p=>[p.leader,...p.character_area]);
      return [s.view.battle.attacker,s.view.battle.target].map(id=>all.find(c=>c.id===id).power);
    };
    const expected=s=>{const [a,b]=powers(s);return a>=b?'Need +'+(a-b+1000):'Holding';};
    const tag=()=>page.textContent('.duelScore em');
    const untilBlock=async s=>{
      for(let i=0;i<30&&s.ask.kind!=='block';i++){
        const c=s.ask.choices, first=kind=>c.find(m=>m.do===kind);
        s=await choose(first('keep_hand')||first('play_card')||first('no_counter')||first('end_turn')||c[0]);
      }
      assert.equal(s.ask.kind,'block');
      return s;
    };

    // A real attack on the player, turn 4 of seed 11.
    let s=await untilBlock(await state());
    const onBoard=s.view.you.character_area.concat(s.view.opponent.character_area);
    assert(onBoard.some(c=>c.keywords.includes('Blocker')),'the seeded match has a Blocker on the board');
    for(const c of onBoard)
      assert.deepEqual(await page.locator('.board [data-card="'+c.id+'"] .keywords i').evaluateAll(n=>n.map(i=>i.getAttribute('aria-label'))),c.keywords);
    assert.equal(await page.locator('.hand .keywords,.hand .cost').count(),0);
    assert.equal(await tag(),expected(s));
    assert.match(await tag(),/^Need \+\d+$/);
    for(const [width,height] of SIZES){
      await resize(width,height);
      const seen=await page.evaluate(aim);
      assert(seen&&seen.incoming&&seen.across<1&&seen.gap>0&&seen.gap<20&&seen.events==='none','arrow at '+width+': '+JSON.stringify(seen));
      assert.equal(seen.target,s.view.battle.target);
      assert.deepEqual(await page.evaluate(crowded),[],width+'x'+height);
    }
    await resize(1440,900);
    await shot('attack');

    // One counter card: its face shows on the player's half, and the tag follows the new total.
    s=await choose(s.ask.choices.find(m=>m.do==='no_block'));
    assert.equal(s.ask.kind,'counter');
    const before=await tag(), counter=s.ask.choices.find(m=>m.do==='counter'&&m.counter&&m.target===s.view.battle.target);
    const [face]=await Promise.all([
      // Seen and measured in one step in the page: the used card leaves after 0.9 s, sooner than a second question
      // from here can arrive on a busy machine.
      page.waitForFunction(()=>{
        if(!$('.resolved:not(.fromRival) img')?.getClientRects().length)return null;
        const node=$('.resolved'),r=node.getBoundingClientRect();
        return {src:node.querySelector('img').getAttribute('src'),above:r.bottom<=$('.hand').getBoundingClientRect().top,
          below:r.top>=$('.divide').getBoundingClientRect().top,events:getComputedStyle(node).pointerEvents};
      }).then(found=>found.jsonValue()),
      choose(counter).then(next=>{s=next;})]);
    assert.deepEqual(face,{src:'/art/'+counter.number,above:true,below:true,events:'none'});
    assert.equal(await tag(),expected(s));
    assert.notEqual(await tag(),before);
    assert(await page.evaluate(aim),'the arrow stays during the counter step');
    await page.waitForSelector('.resolved',{state:'detached'});

    // Next attacks: let them through until a Blocker can step in, and the arrow moves to it.
    s=await choose(s.ask.choices.find(m=>m.do==='no_counter'));
    if(!s.view.battle)assert.equal(await page.locator('.battleArrow,.duelScore em').count(),0);
    s=await untilBlock(s);
    const block=s.ask.choices.find(m=>m.do==='block'), aimed=s.view.battle.target;
    s=await choose(block);
    assert(s.view.battle,'the block leaves a counter decision');
    assert.notEqual(s.view.battle.target,aimed);
    const moved=await page.evaluate(aim);
    assert(moved.target===block.card&&moved.across<1,'the arrow points at the Blocker');
    assert.equal(await tag(),expected(s));
    await shot('blocked');
    for(let i=0;i<30&&s.ask.kind!=='main';i++)s=await choose(s.ask.choices.find(m=>['no_block','no_counter'].includes(m.do))||s.ask.choices[0]);
    assert.equal(s.view.battle,null);
    assert.equal(await page.locator('.battleArrow,.duelScore em').count(),0,'nothing points once the battle is over');

    // Every move keeps its whole label, attacker and target included, inside its button.
    for(const [width,height] of [[390,844],[360,780],[844,390]]){
      await resize(width,height);
      assert.deepEqual(await page.evaluate(spilled),[],'move buttons at '+width);
      assert.match(await page.locator('.moves [data-action=attack] .short').first().innerText(),/Attack\s+\S.* #\d+\s*→ \S[^]* #\d+/);
    }
    await resize(1440,900);

    // Dragging an attacker draws a live arrow that snaps to a legal target; Escape takes it away.
    const attack=s.ask.choices.find(m=>m.do==='attack');
    assert(attack);
    await page.waitForSelector('main:not([inert])');
    const middle=async id=>{const b=await page.locator('.board [data-card="'+id+'"]').boundingBox();return [b.x+b.width/2,b.y+b.height/2];};
    const from=await middle(attack.card),to=await middle(attack.target);
    await page.mouse.move(...from);await page.mouse.down();
    await page.mouse.move(from[0]+40,from[1]-90,{steps:4});
    const tip=()=>page.evaluate(()=>{
      const p=$('.battleArrow.live .head').getAttribute('d').match(/-?[\d.]+/g).map(Number),m=$('.mat').getBoundingClientRect();
      return [m.x+p[0],m.y+p[1]];
    });
    const loose=await tip();
    assert(Math.abs(loose[0]-from[0]-40)<1&&Math.abs(loose[1]-from[1]+90)<1,'the tip follows the pointer');
    if(shots)await page.screenshot({path:path.join(shots,'drag-loose.png')});
    await page.mouse.move(to[0]+9,to[1]+6,{steps:4});
    const snapped=await tip();
    assert(Math.abs(snapped[0]-to[0])<1&&snapped[1]>to[1],'the tip snaps to the target');
    if(shots)await page.screenshot({path:path.join(shots,'drag-snapped.png')});
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.battleArrow').count(),0);
    await page.mouse.up();
    await page.mouse.move(3,3);

    // From here the view is edited in the page: this match has no such cards at this point.
    await page.evaluate(()=>{
      const {you,opponent}=match.view, chars=[...you.character_area,...opponent.character_area];
      const pick=[...chars].slice(0,1)[0];
      const filler=(side,id,extra)=>({...pick,id,rested:false,don:[],power:match.cards[pick.number].power,cost:match.cards[pick.number].cost,...extra});
      you.character_area=[filler('you',901,{keywords:['Blocker','Rush'],power:match.cards[pick.number].power+2000,don:[1,2]}),
        filler('you',902,{keywords:['Banish','Double Attack','Unblockable'],cost:match.cards[pick.number].cost+2,don:[3,4]}),
        filler('you',903,{keywords:['Rush: Character'],rested:true,cost:0}),filler('you',904,{keywords:['Somethingnew']}),filler('you',905,{keywords:[]})];
      opponent.character_area=[filler('opponent',911,{keywords:['Blocker'],power:0,cost:10,rested:true}),filler('opponent',912,{keywords:['Double Attack'],cost:9})];
      opponent.life=[{face_up:false,id:920,number:opponent.leader.number},{face_up:true,id:921,number:pick.number},{face_up:false},{face_up:true,id:922,number:opponent.leader.number}];
      opponent.life_count=4;
      you.life=[{face_up:true,id:931,number:pick.number},{face_up:false}];you.life_count=2;
      match.view.battle=null;
      render();
    });
    const read=(id,part)=>page.locator('.board [data-card="'+id+'"] '+part);
    assert.equal(await read(901,'.power.raised').count(),1);
    assert.equal(await read(911,'.power.lowered').count(),1);
    assert.equal(await read(905,'.raised').count()+await read(905,'.lowered').count(),0);
    assert.equal(await read(901,'.cost').count(),0,'printed cost needs no tag');
    assert.deepEqual([await read(903,'.cost').textContent(),await read(911,'.cost').textContent()],['0','10']);
    assert.deepEqual(await read(902,'.keywords i').evaluateAll(n=>n.map(i=>i.title)),['Banish','Double Attack','Unblockable']);
    assert.equal(await read(904,'.keywords').textContent(),'Somethi');
    assert.equal(await read(905,'.keywords').count(),0);
    // A three-figure copy tag already met the stamp on small cards; every pair with a new tag counts.
    // Measured with the cards moored, as the table moors them itself when frames run late: a card riding the swell is
    // tilted by a fraction of a degree, which widens the boxes of its tags by a fraction of a pixel.
    await page.evaluate(()=>document.body.classList.add('moored'));
    for(const [width,height] of [...SIZES,[667,320],[1512,982]]){
      await resize(width,height);
      assert.deepEqual((await page.evaluate(crowded)).filter(p=>!/identity touches (power|rest)|rest touches/.test(p)),[],'edited view at '+width+'x'+height);
      // A card with given DON!! wears its live cost over the printed one, exactly like a card without any.
      assert(await page.evaluate(()=>{
        const [given,plain]=[902,912].map(id=>{const c=$('.board [data-card="'+id+'"]');return [c.querySelector('.cost'),c].map(e=>e.getBoundingClientRect());});
        return Math.abs(given[0].top-given[1].top-plain[0].top+plain[1].top)<.5&&given[0].top-given[1].top<=3.5&&$('.board [data-card="902"] .given');
      }),'the cost tag covers the printed cost at '+width);
    }
    await resize(1440,900);
    // Face-up Life in pile order; the face-down cards give nothing away, not even one that carries a number.
    const faces=side=>page.locator('.'+side+' .lifeFaces [data-card]').evaluateAll(n=>n.map(b=>[+b.dataset.card,b.querySelector('img').getAttribute('src').split('/').pop()]));
    const [pick,rival]=await page.evaluate(()=>[match.view.you.life[0].number,match.view.opponent.leader.number]);
    assert.deepEqual(await faces('opponent'),[[921,pick],[922,rival]]);
    assert.deepEqual(await faces('you'),[[931,pick]]);
    assert.equal(await page.locator('.mat [data-card="920"]').count(),0);
    assert.deepEqual(await page.locator('.opponent .lifeTrack i:not(.spent)').evaluateAll(n=>n.map(i=>i.classList.contains('shown'))),[false,true,false,true]);
    await shot('tags-life');
    await page.locator('.opponent .lifeFace').first().hover();
    await page.waitForSelector('#closeup:not([hidden])');
    assert.equal(await page.textContent('#closeup h3'),await page.evaluate(n=>match.cards[n].name,pick));
    await page.locator('.opponent .lifeFace').first().click();
    await page.waitForSelector('dialog[open] .inspect');
    await page.keyboard.press('Escape');
    await page.mouse.move(3,3);

    // A whole pile turned up overlaps its faces inside the column instead of spilling over the Leader.
    await page.evaluate(n=>{for(const [key,id] of [['you',960],['opponent',970]]){
      match.view[key].life=Array.from({length:5},(_,i)=>({face_up:true,id:id+i,number:n}));match.view[key].life_count=5;}render();},pick);
    for(const [width,height] of [...SIZES,[667,320]]){
      await resize(width,height);
      assert.deepEqual(await page.evaluate(()=>[...document.querySelectorAll('.lifeFaces')].map(row=>{
        const s=row.closest('.stats').getBoundingClientRect(),r=[...row.querySelectorAll('.card')].map(c=>c.getBoundingClientRect());
        return r.length===5&&r.every((c,i)=>c.left>=s.left-1&&c.right<=s.right+1&&(!i||c.left-r[i-1].left>5));
      })),[true,true],'five face-up Life cards at '+width);
    }
    if(shots)await page.screenshot({path:path.join(shots,'life-five-667x320.png')});
    await resize(1440,900);
    if(shots)await page.screenshot({path:path.join(shots,'life-five-1440x900.png')});

    // The player's own attack: an outgoing arrow, and the centre line as it always was.
    await page.evaluate(()=>{match.view.battle={attacker:901,target:911,step:'block'};render();});
    assert.equal((await page.evaluate(aim)).incoming,false);
    assert.equal(await page.locator('.duelScore em').count(),0);
    await shot('own-attack');
    // A long diagonal on the player, already held.
    await page.evaluate(()=>{const v=match.view;v.battle={attacker:v.opponent.leader.id,target:905,step:'counter'};v.you.character_area[4].power=v.opponent.leader.power+1000;render();});
    assert.equal(await tag(),'Holding');
    for(const [width,height] of [...SIZES,[667,320]]){
      await resize(width,height);
      assert.deepEqual((await page.evaluate(crowded)).filter(p=>!/identity touches (power|rest)|rest touches/.test(p)),[],'held at '+width);
    }
    await resize(1440,900);
    await shot('holding');
    // Once damage is being dealt there is no decision left to point at.
    await page.evaluate(()=>{match.view.battle.step='damage';render();});
    assert.equal(await page.locator('.battleArrow,.duelScore em').count(),0);

    // Used cards: a hidden one shows nothing, the rival's shows on the rival's half.
    await page.evaluate(()=>{match.view.battle=null;render();duelFX.reveal([{kind:'counter_used',seat:2,card:null}]);});
    await page.waitForTimeout(150);
    assert.equal(await page.locator('.resolved').count(),0);
    for(const [width,height] of shots?[[1512,982],[844,390],[390,844]]:SIZES){
      await resize(width,height);
      await page.evaluate(n=>{duelFX.reveal([{kind:'event_activated',seat:2,card:{id:950,number:n}},{kind:'trigger_activated',seat:1,card:{id:951,number:n}}]);},pick);
      await page.waitForFunction(()=>document.querySelectorAll('.resolved').length===2);
      await page.waitForTimeout(200);
      assert(await page.evaluate(()=>{
        const line=$('.divide').getBoundingClientRect(),hand=$('.hand').getBoundingClientRect();
        const rival=$('.resolved.fromRival').getBoundingClientRect(),own=$('.resolved:not(.fromRival)').getBoundingClientRect();
        return rival.bottom<=line.top+1&&rival.top>=0&&own.top>=line.bottom-1&&own.bottom<=hand.top+1&&own.right<=innerWidth&&own.height>75;
      }),'used cards sit on their halves at '+width);
      if(shots)await page.screenshot({path:path.join(shots,'used-'+width+'x'+height+'.png')});
      await page.waitForSelector('.resolved',{state:'detached'});
    }
    // One used card or two, on either half, stay whole inside the window.
    for(const [width,height,count] of [[390,844,1],[390,844,2],[360,780,2],[844,390,2],[1440,900,2]]){
      await resize(width,height);
      await page.evaluate(([n,count])=>{duelFX.reveal([1,2].flatMap(seat=>Array.from({length:count},(_,i)=>(
        {kind:'counter_used',seat,card:{id:950+10*seat+i,number:n}}))));},[pick,count]);
      await page.waitForFunction(()=>document.querySelectorAll('.resolved').length===2);
      await page.waitForTimeout(200);
      const boxes=await page.locator('.resolved').evaluateAll(all=>all.map(n=>{
        const r=n.getBoundingClientRect();return {cards:n.children.length,inside:r.left>=2&&r.right<=innerWidth-2&&r.top>=0&&r.bottom<=innerHeight,height:r.height>60};}));
      assert.deepEqual(boxes,Array(2).fill({cards:count,inside:true,height:true}),count+' used at '+width);
      if(shots&&count===2)await page.screenshot({path:path.join(shots,'used-two-'+width+'x'+height+'.png')});
      await page.waitForSelector('.resolved',{state:'detached'});
    }

    // Motion off or reduced keeps the arrow and drops everything that only moves.
    const quiet=async()=>{
      await page.evaluate(n=>{const v=match.view;v.battle={attacker:v.opponent.leader.id,target:v.you.leader.id,step:'block'};render();
        duelFX.reveal([{kind:'event_activated',seat:1,card:{id:950,number:n}}]);},pick);
      await page.waitForTimeout(120);
      return page.evaluate(()=>[!!$('.battleArrow.incoming'),document.querySelectorAll('.resolved').length,
        document.getAnimations().filter(a=>a.effect.target.closest?.('.battleArrow')).length]);
    };
    await page.evaluate(()=>{document.body.dataset.motion='off';});
    assert.deepEqual(await quiet(),[true,0,0]);
    await page.evaluate(()=>{document.body.dataset.motion='cinematic';match.view.battle=null;render();});
    await page.emulateMedia({reducedMotion:'reduce'});
    assert.deepEqual(await quiet(),[true,0,0]);
    assert.deepEqual(errors,[]);
    console.log('Keywords, cost and power, face-up Life, battle and drag arrows, Need and Holding, used cards and motion off passed.');
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
