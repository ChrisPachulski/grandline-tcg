// Answers given on the cards themselves, on real decisions: Choose on the board, in the hand and in the side panel's gallery,
// and picks of several with a count and Confirm. Whatever is pressed, the engine gets one of its own choices.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');

const SIZES=[[1512,982],[1440,900],[844,390],[390,844]];
const BLUE={leader:'ST03-001',cards:[...['OP03-044','OP01-077','OP02-056','OP17-050','OP11-049','ST17-003','ST03-010','P-049','EB03-023',
  'OP02-057','OP08-049','P-068'].map(n=>[n,4]),['ST12-010',2]]};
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

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-choices-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    const {starters}=await (await fetch(url+'catalog')).json();
    browser=await chromium.launch();
    const errors=[];
    const post=async data=>{
      const reply=await fetch(url+'table',{method:'POST',headers:{'Content-Type':'application/json',Origin:url.slice(0,-1)},body:JSON.stringify(data)});
      const body=await reply.json();
      assert(reply.ok,body.error);
      return body;
    };
    // Reaches a decision through the server, then opens the table on it in a page of its own.
    const reach=async(name,options={})=>{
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
      await page.goto(url+'#table');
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
    const resize=async(page,width,height)=>{await page.setViewportSize({width,height});await page.waitForTimeout(220);};
    // A new size's styles arrive over the next frames: what counts is the page once they have.
    const tidy=async(page,label)=>{
      let problems=[];
      for(let tries=0;tries<15;tries++){
        problems=await page.evaluate(crowded);
        if(!problems.length)return;
        await page.waitForTimeout(150);
      }
      assert.deepEqual(problems,[],label);
    };
    const count=page=>page.textContent('main .count');
    const confirm=page=>page.locator('main [data-picks=confirm]');
    const same=(a,b)=>a.length===b.length&&a.every(i=>b.includes(i));

    // One pick: the control on the Leader sends the engine's choice for that Leader; the card around it still opens.
    {
      const {page,ask,view}=await reach('leader');
      const id=view.you.leader.id, wanted=ask.choices.find(c=>c.cards.length===1&&c.cards[0]===id);
      assert(ask.kind==='pick_cards'&&ask.max===1&&wanted);
      const control=page.locator('.board [data-choose="'+id+'"]');
      assert.equal(await control.getAttribute('aria-label'),'Choose Monkey.D.Luffy #'+id);
      assert.equal(await page.locator('.board .choose,.hand .choose').count(),ask.options.length,'only what is offered');
      assert.equal(await page.locator('.choices .choose').count(),ask.options.length,'the gallery has it too');
      assert.deepEqual(await page.locator('main [data-move]').evaluateAll(n=>n.map(b=>+b.dataset.move)),ask.choices.map(c=>c.n),'the list stays complete');
      await page.locator('.board [data-card="'+id+'"]').click({position:{x:20,y:30}});
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'Leader at '+width+'x'+height);
      }
      await resize(page,1512,982);
      assert((await control.boundingBox()).height>=28);
      assert.equal(await page.locator('main [data-answer]').textContent(),'Choose none');
      const reply=await sent(page,()=>control.click());
      assert.deepEqual([reply.choice,reply.answer,reply.ok],[wanted.n,undefined,true]);
      assert(reply.body.view.decision>ask.decision);
      await leave(page);
    }
    // The same decision by touch: a taller target, and "Choose none" is the engine's empty choice.
    {
      const {page,ask}=await reach('leader',{viewport:{width:390,height:844},hasTouch:true,isMobile:true});
      for(const selector of ['.board .choose','.choices .choose','.pickBar button'])
        assert((await page.locator(selector).first().boundingBox()).height>=40,selector+' by touch');
      const reply=await sent(page,()=>page.locator('.pickBar [data-answer]').tap());
      assert.deepEqual([reply.choice,reply.ok],[ask.choices.find(c=>!c.cards.length).n,true]);
      await leave(page);
    }
    // A Life Trigger is used, not chosen.
    {
      const {page,ask}=await reach('trigger');
      const use=page.getByRole('button',{name:'Use the Trigger of Guard Point',exact:true});
      assert.equal(await use.textContent(),'Use');
      const reply=await sent(page,()=>use.click());
      assert.deepEqual([reply.choice,reply.ok],[ask.choices.find(c=>c.do==='use_trigger').n,true]);
      await leave(page);
    }
    // Up to two rivals: toggles, a count and one Confirm, by keyboard as well.
    {
      const {page,ask}=await reach('rivals');
      const [one,two]=ask.options.map(c=>c.id);
      assert.equal(ask.max,2);
      assert.equal(await count(page),'0 of 2');
      assert(await confirm(page).isDisabled());
      const control=id=>page.locator('.board [data-choose="'+id+'"]');
      await control(one).focus();
      assert.notEqual(await control(one).evaluate(n=>getComputedStyle(n).outlineStyle),'none');
      await page.keyboard.press('Enter');
      assert.deepEqual([await count(page),await control(one).getAttribute('aria-pressed'),await page.evaluate(()=>document.activeElement.dataset.choose)],['1 of 2','true',String(one)]);
      const outline=()=>page.locator('.board [data-card="'+one+'"]').evaluate(n=>{const s=getComputedStyle(n);return s.outlineStyle+' '+s.outlineColor;});
      assert.equal(await outline(),'solid rgb(243, 204, 134)','a picked card has the gold outline');
      assert.equal(await page.locator('.choices .chosen').count(),1,'the gallery shows the same pick');
      await page.locator('.choices [data-choose="'+two+'"]').click();
      assert.equal(await count(page),'2 of 2');
      await control(one).click();
      assert.equal(await count(page),'1 of 2');
      assert.notEqual(await outline(),'solid rgb(243, 204, 134)');
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'rivals at '+width+'x'+height);
      }
      await resize(page,1512,982);
      assert.equal(await count(page),'1 of 2','a resize keeps the picks');
      await control(one).click();
      assert.equal(await page.locator('main .gold:visible').count(),1,'one gold button');
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,same(ask.choices.find(c=>c.n===reply.choice).cards,[one,two])],[true,true]);
      await leave(page);
    }
    // Exactly two from the hand. A list the engine cut short is answered by ID, and its refusal is shown, not hidden.
    {
      const {page,ask}=await reach('hand');
      assert.deepEqual([ask.min,ask.max],[2,2]);
      const ids=ask.options.map(c=>c.id), control=id=>page.locator('.hand [data-choose="'+id+'"]');
      assert.equal(await page.locator('main [data-answer]').count(),0,'nothing to decline');
      await control(ids[0]).click();
      assert(await confirm(page).isDisabled(),'one card is not an offered set');
      await control(ids[2]).click();
      assert(await control(ids[1]).isDisabled(),'no room for a third');
      assert(await confirm(page).isEnabled());
      // The same decision as a list cut at 256 that does not hold this pair.
      await page.evaluate(pair=>{
        const others=match.ask.choices.filter(c=>!pair.every(i=>c.cards.includes(i)));
        match.ask.choices=Array.from({length:256},(_,n)=>({...others[n%others.length],n}));
        match.ask.min=1;
        render();
      },[ids[0],ids[2]]);
      assert.equal(await count(page),'2 of 2','drawing the table again keeps the picks');
      await control(ids[2]).click();
      const refused=await sent(page,()=>confirm(page).click());
      assert.deepEqual([refused.ok,refused.answer],[false,{do:'pick_cards',cards:[ids[0]]}]);
      await page.waitForSelector('#notice #reload');
      await ready(page);
      assert.equal(await count(page),'1 of 2');
      await control(ids[2]).click();
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,reply.choice,reply.answer],[true,undefined,{do:'pick_cards',cards:[ids[0],ids[2]]}]);
      assert(reply.body.view.you.trash.some(c=>c.id===ids[0])&&reply.body.view.you.trash.some(c=>c.id===ids[2]));
      await leave(page);
    }
    // Every tag a card can wear at once keeps its place under the control. This view is edited in the page.
    {
      const {page}=await reach('rivals');
      await page.evaluate(()=>{
        const {you,opponent}=match.view, base=opponent.character_area[0], printed=match.cards[base.number];
        const worn=(id,extra)=>({...base,id,rested:false,don:[],keywords:[],power:printed.power,cost:printed.cost,...extra});
        you.character_area=[worn(901,{keywords:['Blocker','Rush'],don:[1,2]}),worn(902,{keywords:['Banish','Double Attack'],cost:9,don:[3]}),
          worn(903,{rested:true,cost:0}),worn(904,{keywords:['Rush: Character'],rested:true}),worn(905,{})];
        opponent.character_area=[worn(911,{keywords:['Blocker'],cost:10,rested:true}),worn(912,{keywords:['Double Attack']})];
        const ids=[...you.character_area,...opponent.character_area].map(c=>c.id);
        match.ask.options=ids.map(id=>({id,number:base.number,seat:1,zone:'character_area'}));
        match.ask.choices=[...ids.map((id,n)=>({n,do:'pick_cards',cards:[id],label:'Pick'})),{n:ids.length,do:'pick_cards',cards:[],label:'Pick: none'}];
        match.ask.max=1;
        render();
      });
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'every tag at '+width+'x'+height);
        // A legal option on a rested card looks exactly as legal as one on an active card.
        const looks=await page.evaluate(()=>[901,902,903,904,905,911,912].map(id=>{
          const label=$('.board [data-choose="'+id+'"] span'), s=getComputedStyle(label), over=[];
          for(let n=label;n&&!n.matches('.mat');n=n.parentElement)over.push(getComputedStyle(n).opacity,getComputedStyle(n).filter);
          return [s.color,s.backgroundColor,s.borderTopColor,s.visibility,...new Set(over)].join(' ');
        }));
        assert.deepEqual(new Set(looks),new Set([looks[4]]),'every legal control looks the same');
        assert.match(looks[4],/visible 1 none$/);
      }
      await leave(page);
    }
    assert.deepEqual(errors,[]);
    console.log('Choose on the board, in the hand and in the gallery, by mouse, key and touch: one pick, toggled pairs and composed sets.');
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
