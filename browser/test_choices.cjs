// Answers given on the cards themselves, on real decisions: Choose on the board, in the hand and in the side panel's gallery,
// picks of several with a count and Confirm, and the tray for cards that are not on the table. Whatever is pressed, the engine gets one of its own choices.
const {chromium}=require('playwright');
const {winningLine}=require('./gui_harness.cjs');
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
  // The last decision of a won and of a lost match.
  won:{starter:'ST-01',seed:11,line:winningLine.slice(0,-1)},
  lost:{starter:'ST-01',seed:1,line:[0,2,8,3,0,0,10,3,3,4,16,5]},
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
      const use=page.locator('.tray').getByRole('button',{name:'Use the Trigger of Guard Point',exact:true});
      assert.equal(await use.textContent(),'Use');
      assert.equal(await page.locator('aside .choose').textContent(),'Use','the panel says the same');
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
    // Five looked-at cards in the tray. It has the focus, hides and returns, and one press takes the engine's choice.
    {
      const {page,ask}=await reach('looked');
      const ids=ask.options.map(c=>c.id), offered=ask.choices.filter(c=>c.cards.length).map(c=>c.cards[0]);
      assert.deepEqual(await page.locator('.tray .pick').evaluateAll(n=>n.map(e=>+e.dataset.pick)),ids);
      assert.deepEqual(await page.locator('.tray .choose:enabled').evaluateAll(n=>n.map(e=>+e.dataset.choose)),offered);
      assert.equal(await page.textContent('.tray h2'),'Choose cards');
      assert(ask.text.length&&(await page.textContent('.tray header p')).startsWith(ask.text),'the rule text stands above the cards');
      assert(await page.evaluate(()=>document.activeElement.matches('.tray')),'the tray takes the focus');
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'looked-at cards at '+width+'x'+height,trayed);
      }
      await resize(page,1512,982);
      assert.deepEqual(await page.locator('.mat>:is(.side,.divide,.hand)').evaluateAll(n=>n.map(e=>e.inert)),[true,true,true,false],'only what it covers is out of reach');
      // The page is not trapped: Tab walks through the tray and on into the side panel.
      let left=false;
      for(let i=0;i<20&&!left;i++){
        await page.keyboard.press('Tab');
        left=await page.evaluate(()=>!!document.activeElement.closest('aside'));
      }
      assert(left,'Tab leaves the tray');
      await page.click('[data-tray=hide]');
      assert.equal(await page.locator('.tray').count(),0);
      assert.equal(await page.evaluate(()=>document.activeElement.textContent),'Show cards');
      assert.equal(await page.locator('.mat>[inert]').count(),0);
      await page.locator('.board .leader').first().click({position:{x:20,y:30}});
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
      await page.click('[data-tray=show]');
      await page.keyboard.press('Escape');
      assert.equal(await page.locator('.tray').count(),0,'Escape hides it as well');
      await page.keyboard.press('Enter');
      assert(await page.evaluate(()=>document.activeElement.matches('.tray')));
      await page.locator('.tray .card').first().click({position:{x:30,y:60}});
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
      assert.equal(await page.locator('.tray').count(),1,'closing a card leaves the tray');
      const reply=await sent(page,()=>page.click('.tray [data-choose="'+offered[1]+'"]'));
      assert.deepEqual([reply.ok,ask.choices.find(c=>c.n===reply.choice).cards],[true,[offered[1]]]);
      assert(reply.body.view.you.hand.some(c=>c.id===offered[1]));
      // What is left of the five goes to the bottom in an order: the next decision opens its own tray.
      if(reply.body.ask.kind==='order'){
        await ready(page);
        assert.equal(await page.textContent('.tray h2'),'Choose order');
        assert(await page.evaluate(()=>document.activeElement.matches('.tray')));
      }
      await leave(page);
    }
    // Opened at a size, the faces are as large as after a resize to it.
    for(const name of ['looked','split'])for(const [width,height] of SIZES){
      const {page}=await reach(name,{viewport:{width,height}});
      const face=()=>page.locator('.tray .pick>.card').first().evaluate(n=>n.offsetWidth);
      await tidy(page,name+' opened at '+width+'x'+height,trayed);
      await page.waitForTimeout(100);
      const opened=await face();
      await resize(page,width-60,height-20);
      await resize(page,width,height);
      await page.waitForTimeout(150);
      assert.equal(opened,await face(),name+' opened at '+width+'x'+height);
      await leave(page);
    }
    // An order beyond the engine's 24 examples, numbered in the tray.
    {
      const {page,ask}=await reach('bottom');
      const order=ask.cards.map(c=>c.id).reverse(), control=id=>page.locator('.tray [data-choose="'+id+'"]');
      assert(ask.kind==='order'&&!ask.choices.some(c=>c.order.every((id,i)=>id===order[i])));
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'order at '+width+'x'+height,trayed);
      }
      await resize(page,1512,982);
      await control(order[1]).click();
      await page.click('.tray [data-picks=reset]');
      assert.equal(await count(page),'0 of 5');
      for(const id of order)await control(id).click();
      await control(order[0]).click();
      assert.deepEqual(await page.locator('.tray .rank').evaluateAll(n=>n.map(e=>e.hidden?'':e.textContent)),['4','3','2','1',''],'taking one back renumbers the rest');
      assert(await confirm(page).isDisabled(),'every card needs its place');
      await page.click('.tray [data-picks=reset]');
      for(const id of order)await control(id).click();
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,reply.choice,reply.answer],[true,undefined,{do:'order',order}]);
      assert.equal(reply.body.ask.decision,ask.decision+1);
      await leave(page);
    }
    // An order the engine does list goes back as that choice.
    {
      const {page,ask}=await reach('three');
      const [a,b,c]=ask.cards.map(card=>card.id), order=[c,a,b];
      for(const id of order)await page.click('.tray [data-choose="'+id+'"]');
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,ask.choices.find(m=>m.n===reply.choice)?.order],[true,order]);
      await leave(page);
    }
    // Top or bottom: two lanes, in the order pressed, which the engine lists only for cards left in their own order.
    {
      const {page,ask}=await reach('split');
      assert(ask.kind==='top_or_bottom'&&ask.cards.length===5);
      const ids=ask.cards.map(c=>c.id), send=(id,end)=>page.click('.tray [data-choose="'+id+'"][data-end='+end+']');
      const lane=end=>page.locator('[data-lane='+end+'] img').evaluateAll(n=>n.map(e=>e.getAttribute('src').split('/').pop()));
      const numbers=list=>list.map(id=>ask.cards.find(c=>c.id===id).number);
      await send(ids[0],'top');await send(ids[0],'bottom');
      assert.deepEqual([await lane('top'),await lane('bottom')],[[],numbers([ids[0]])],'a card is in one lane at a time');
      await send(ids[0],'bottom');
      assert.equal(await count(page),'0 of 5');
      const top=[ids[3],ids[1]], bottom=[ids[4],ids[0],ids[2]];
      for(const id of top)await send(id,'top');
      for(const id of bottom)await send(id,'bottom');
      assert.deepEqual([await lane('top'),await lane('bottom')],[numbers(top),numbers(bottom)]);
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'lanes at '+width+'x'+height,trayed);
      }
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,reply.choice,reply.answer],[true,undefined,{do:'top_or_bottom',top,bottom}]);
      await leave(page);
    }
    // One end for all: the first card settles the end. No seed reaches one, so the rule is set on a real decision.
    {
      const {page,ask}=await reach('split');
      await page.evaluate(()=>{match.ask.one_end_for_all=true;render();});
      const ids=ask.cards.map(c=>c.id), end=(id,which)=>page.locator('.tray [data-choose="'+id+'"][data-end='+which+']');
      await end(ids[0],'bottom').click();
      assert.deepEqual([await end(ids[1],'top').isDisabled(),await end(ids[1],'bottom').isDisabled(),await end(ids[0],'top').isDisabled()],[true,false,false]);
      for(const id of ids.slice(1))await end(id,'bottom').click();
      const reply=await sent(page,()=>confirm(page).click());
      assert.deepEqual([reply.ok,ask.choices.find(c=>c.n===reply.choice)?.bottom],[true,ids]);
      await leave(page);
    }
    // Cards this seat may not see are sleeves with no face and no number anywhere.
    for(const name of ['life','hidden']){
      const {page,ask}=await reach(name);
      assert(ask.options.every(c=>c.number===null));
      assert.equal(await page.locator('.tray .sleeved .cardBack').count(),ask.options.length);
      assert.equal(await page.locator('.tray img,.tray [data-card]').count(),0);
      const labels=await page.locator('.tray .choose').evaluateAll(n=>n.map(e=>e.getAttribute('aria-label')));
      assert.deepEqual(labels.slice(0,2),name==='life'?['Choose Top Life card','Choose Bottom Life card']:['Choose face-down card 1','Choose face-down card 2']);
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,name+' at '+width+'x'+height,trayed);
      }
      await resize(page,1512,982);
      const take=ask.options.slice(-ask.max).map(c=>c.id), press=id=>page.click('.tray [data-choose="'+id+'"]');
      for(const id of take.slice(1))await press(id);
      const reply=await sent(page,async()=>{await press(take[0]);if(ask.max>1)await confirm(page).click();});
      assert(reply.ok&&same(ask.choices.find(c=>c.n===reply.choice).cards,take));
      await leave(page);
    }
    // DON!! cards say where they are, because they all look alike.
    {
      const {page,ask}=await reach('don');
      const rested=new Map((await page.evaluate(()=>match.view.you.cost_area)).map(d=>[d.id,d.rested]));
      assert.deepEqual(await page.locator('.tray .note').allTextContents(),ask.options.map(c=>rested.get(c.id)?'Rested':'Active'));
      await leave(page);
    }
    // Many cards scroll inside the tray, and simultaneous effects are ordered by their own numbers. Both views are edited.
    {
      const {page,view}=await reach('looked');
      await page.evaluate(()=>{
        const one=match.ask.options[0];
        match.ask.options=Array.from({length:40},(_,i)=>({...one,id:900+i}));
        match.ask.choices=match.ask.options.map((c,n)=>({n,do:'pick_cards',cards:[c.id],label:'Pick'}));
        render();
      });
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'forty cards at '+width+'x'+height,trayed);
        assert(await page.evaluate(()=>{const a=$('.trayCards');a.scrollTop=1e5;const last=a.lastElementChild.getBoundingClientRect();
          return last.bottom<=a.getBoundingClientRect().bottom+1&&a.scrollTop>0;}),'the last of forty is reached at '+width);
      }
      await resize(page,1512,982);
      await page.evaluate(leader=>{
        const card={id:leader.id,number:leader.number,seat:1,zone:'leader_area'};
        match.ask={...match.ask,kind:'order',decision:match.ask.decision+1,options:undefined,effects:[{effect:7,ability:'a#1',text:'Draw 1 card.',card},{effect:9,ability:'b#1',text:'Trash 1 card.',card}],
          choices:[{n:0,do:'order',order:[7,9],label:'7, 9'},{n:1,do:'order',order:[9,7],label:'9, 7'}]};
        render();
      },view.you.leader);
      assert.deepEqual(await page.locator('.tray .note').allTextContents(),['Draw 1 card.','Trash 1 card.']);
      await page.click('.tray [data-choose="9"]');await page.click('.tray [data-choose="7"]');
      const [request]=await Promise.all([page.waitForRequest(r=>r.postDataJSON?.()?.op==='move'),confirm(page).click()]);
      assert.equal(request.postDataJSON().choice,1);
      await page.close();
    }
    // "You may" about one card: Choose on that card says yes. No seed reaches one, so the decision is edited in the page.
    {
      const {page,view}=await reach('leader');
      await page.evaluate(leader=>{
        match.ask={...match.ask,kind:'yes_no',options:undefined,target:{id:leader.id,number:leader.number,seat:1,zone:'leader_area'},
          choices:[{n:0,do:'yes',label:'Yes'},{n:1,do:'no',label:'No'}]};
        render();
      },view.you.leader);
      assert.equal(await page.locator('.tray').count(),0,'its card is on the table');
      assert.equal(await page.textContent('.pickBar'),'No');
      const [request]=await Promise.all([page.waitForRequest(r=>r.postDataJSON?.()?.op==='move'),page.click('.board [data-choose="'+view.you.leader.id+'"]')]);
      assert.equal(request.postDataJSON().choice,0);
      await page.waitForFunction(()=>!busy);
      await leave(page);
    }
    // With motion on the tray waits for the cards in flight, and a card taken from it lands in the hand.
    {
      const {page,ask}=await reach('looked',{reducedMotion:'no-preference'});
      const reply=await sent(page,()=>page.click('.tray .choose:enabled'));
      assert(reply.ok);
      await page.waitForFunction(d=>match.view.decision>d&&$('#game').inert,ask.decision);
      assert(await page.evaluate(()=>!$('.tray')||+getComputedStyle($('.tray')).opacity<1),'not over cards in flight');
      await leave(page);
    }
    // More DON!! for the card that just got one, first with the pointer's drag, then All, one reply at a time.
    {
      const {page,view}=await reach('main',{reducedMotion:'no-preference'});
      const [first,second]=view.you.character_area, more=page.locator('.moreDon'), card=c=>page.locator('.you .board [data-card="'+c.id+'"]');
      const attached=(state,c)=>state.view.you.character_area.find(o=>o.id===c.id).don.length;
      const offered=(ask,c)=>ask.choices.find(m=>m.do==='give_don'&&m.card===c.id).n;
      assert.equal(view.you.don_active,5);
      assert.equal(await more.count(),0,'nothing before the first gift');
      const from=await page.locator('#don').boundingBox(), to=await card(first).boundingBox();
      let reply=await sent(page,async()=>{
        await page.mouse.move(from.x+20,from.y+15);await page.mouse.down();
        await page.mouse.move(to.x+40,to.y+60,{steps:6});await page.mouse.up();
      });
      assert(reply.ok);
      await ready(page);
      assert.equal(await page.locator('.gifted .moreDon').evaluate(n=>+n.parentElement.firstElementChild.dataset.card),first.id);
      assert.equal(await more.locator('[data-give=one]').getAttribute('aria-label'),'+1 DON!! to '+await page.evaluate(id=>info(lookup(id)).name,first.id));
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        await tidy(page,'+1 DON!! at '+width+'x'+height,()=>{
          const node=$('.moreDon'),r=node.getBoundingClientRect(),mat=$('.mat').getBoundingClientRect(),problems=[];
          if(r.left<mat.left||r.right>mat.right)problems.push('leaves the mat');
          if(r.top<node.parentElement.querySelector('.power').getBoundingClientRect().bottom)problems.push('covers the power');
          if(r.bottom>$('.hand').getBoundingClientRect().top+1)problems.push('covers the hand');
          for(const other of document.querySelectorAll('.you .resources>*')){
            const o=other.getBoundingClientRect();
            if(o.width&&r.left<o.right-1&&o.left<r.right-1&&r.top<o.bottom-1&&o.top<r.bottom-1)problems.push('covers '+other.tagName+' '+other.className);
          }
          for(const b of node.children)if(b.getBoundingClientRect().height<28)problems.push('too small to press');
          if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
          return problems;
        });
      }
      await resize(page,1512,982);
      const wanted=offered(reply.body.ask,first);
      reply=await sent(page,()=>more.locator('[data-give=one]').click());
      assert.deepEqual([reply.ok,reply.choice,attached(reply.body,first)],[true,wanted,2],'the engine counts two');
      await ready(page);
      assert(await page.evaluate(()=>document.activeElement.matches('[data-give=one]')),'the control keeps the focus');
      // Anything else ends the offer: here, opening another card.
      await card(second).click({position:{x:20,y:40}});
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
      assert.equal(await more.count(),0);
      // Tap the stack, then the other card; All gives it the rest without two requests at once.
      await page.click('#don');
      reply=await sent(page,()=>card(second).click({position:{x:20,y:40}}));
      await ready(page);
      assert.deepEqual([attached(reply.body,second),reply.body.view.you.don_active],[1,2]);
      let flying=0,most=0,moves=0;
      page.on('request',r=>{if(r.url()===url+'table'){flying++;moves++;most=Math.max(most,flying);}});
      page.on('requestfinished',r=>{if(r.url()===url+'table')flying--;});
      await page.evaluate(()=>{
        window.flights=[];
        const animate=Element.prototype.animate;
        Element.prototype.animate=function(frames,options){if(this.matches('.floating'))flights.push(options.duration);return animate.call(this,frames,options);};
      });
      await more.locator('[data-give=all]').click();
      await page.waitForFunction(()=>match.view.you.don_active===0&&!busy&&!$('#game').inert);
      const end=await page.evaluate(()=>match.view);
      assert.deepEqual([moves,most,attached({view:end},second),attached({view:end},first)],[2,1,3,2],'two more gifts, one at a time');
      assert.deepEqual(await page.evaluate(()=>flights),[195,195],'each gift is drawn, at Quick speed');
      assert.equal(await more.count(),0,'nothing left to give');
      await leave(page);
    }
    // All stops as soon as the engine offers the gift no longer. The second reply is changed on its way to the page.
    {
      const {page,view}=await reach('main');
      const leader=page.locator('.you .board .leader');
      await page.click('#don');
      await sent(page,()=>leader.click({position:{x:20,y:40}}));
      await ready(page);
      let moves=0;
      await page.route('**/table',async route=>{
        if(route.request().postDataJSON().op!=='move')return route.continue();
        const response=await route.fetch(), body=await response.json();
        if(++moves===2)body.ask.choices=body.ask.choices.filter(c=>c.do!=='give_don'||c.card!==view.you.leader.id);
        return route.fulfill({response,json:body});
      });
      await page.click('[data-give=all]');
      await page.waitForFunction(()=>!busy&&!$('.moreDon'));
      await page.waitForTimeout(300);
      assert.deepEqual([moves,await page.evaluate(()=>[match.view.you.leader.don.length,match.view.you.don_active])],[2,[3,2]]);
      await leave(page);
    }
    // The match ends on the centre line, once, with one sound; not with motion off or reduced.
    for(const [name,last,word,tone,motion] of [['won',winningLine.at(-1),'Victory','rgb(243, 204, 134)','cinematic'],['lost',6,'Defeat','rgb(239, 244, 237)','cinematic'],
      ['lost',6,null,null,'off'],['lost',6,null,null,'reduced']]){
      const {page}=await reach(name,motion==='reduced'?{}:{reducedMotion:'no-preference'});
      await page.evaluate(motion=>{
        if(motion==='off')document.body.dataset.motion='off';
        window.seen=[];window.heard=[];
        new MutationObserver(all=>{for(const n of all.flatMap(m=>[...m.addedNodes]))if(n.classList?.contains('turnBanner')){
          const s=getComputedStyle(n);
          seen.push({text:n.textContent,color:s.color,events:s.pointerEvents,font:s.fontFamily,lasts:n.getAnimations()[0]?.effect.getTiming().duration});
        }}).observe(document.body,{childList:true});
        const {cue,events}=audioDeck;
        audioDeck.cue=kind=>{heard.push(kind);cue(kind);};
        audioDeck.events=state=>{if(state.view.result&&state.earned)heard.push('earned');events(state);};
      },motion);
      await page.click('main [data-move="'+last+'"]');
      await page.waitForFunction(()=>match.view.result&&!busy,null,{timeout:20000});
      await page.waitForFunction(()=>!$('.turnBanner'));
      await page.waitForFunction(()=>getComputedStyle($('.divide')).opacity==='1');
      const result=await page.evaluate(()=>{render();return {seen:seen.filter(b=>!/turn/.test(b.text)),sounds:heard.filter(k=>['victory','defeat','earned'].includes(k)),
        line:$('.divide').textContent.trim(),opacity:getComputedStyle($('.divide')).opacity,panel:$('.actions h2').textContent};});
      assert.deepEqual([result.line,result.opacity,result.panel],['Match complete','1',name==='won'?'Victory':'Defeat']);
      assert.equal(result.sounds.length,1,'one sound for the result: '+result.sounds);
      if(!word)assert.deepEqual(result.seen,[],'no banner with motion '+motion);
      else{
        assert.equal(result.seen.length,1,'the result is announced once');
        const [shown]=result.seen;
        assert.deepEqual([shown.text,shown.color,shown.events],[word,tone,'none']);
        assert.match(shown.font,/Georgia/);
        assert.equal(shown.lasts,1600);
      }
      if(name==='won'){
        // A draw is announced in the same place. No seed reaches one here, so the result is edited in the page.
        await page.evaluate(()=>{
          const before={...match,view:{...match.view,result:null}};
          match={...match,view:{...match.view,result:{winner:0,draw:true,reason:'both_lost'}}};
          render();motion.settle(new Map(),before);
        });
        assert.equal(await page.textContent('.turnBanner'),'Draw');
        assert.equal(await page.locator('.turnBanner').evaluate(n=>getComputedStyle(n).color),'rgb(239, 244, 237)');
      }
      await page.close();
    }
    assert.deepEqual(errors,[]);
    console.log('Choose on the board, in the hand and in the gallery, by mouse, key and touch: one pick, toggled pairs, composed sets, the tray with orders, lanes and sleeves, more DON!! for one card and the result on the centre line.');
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
