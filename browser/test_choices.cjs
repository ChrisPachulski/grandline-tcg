// Answers given on the cards themselves, on real decisions: Choose on the board, in the hand and in the side panel's gallery,
// picks of several with a count and Confirm, and more DON!! for one card. Whatever is pressed, the engine gets one of its own
// choices, or a set put together by ID when it cut its list short.
const assert=require('node:assert/strict');
const {run,SIZES,crowded}=require('./choices_harness.cjs');

run(async ({reach,ready,leave,sent,resize,tidy,count,confirm,same,url})=>{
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
  // Up to three of twelve, none required: the engine's 256 largest sets leave no room for the empty one. The options are
  // added in the page to a real "up to 2", so the engine judges the answer that none are taken.
  {
    const {page}=await reach('rivals');
    const cut=()=>page.evaluate(()=>{
      const real=match.ask.options;
      match.ask.options=[...real,...Array.from({length:12-real.length},(_,i)=>({...real[0],id:900+i}))];
      const ids=match.ask.options.map(c=>c.id), sets=[];
      for(let size=3;size>=0;size--)(function pick(from,taken){
        if(taken.length===size)return sets.push(taken);
        for(let i=from;i<ids.length;i++)pick(i+1,[...taken,ids[i]]);
      })(0,[]);
      match.ask.max=3;
      match.ask.choices=sets.slice(0,256).map((cards,n)=>({n,do:'pick_cards',cards,label:'Pick'}));
      render();
      return match.ask.choices.some(c=>!c.cards.length);
    });
    assert.equal(await cut(),false,'the empty set fell off the list');
    const none=page.locator('.tray footer button',{hasText:'Choose none'});
    assert.equal(await none.count(),1);
    assert(await confirm(page).isDisabled(),'Confirm still needs a card');
    await page.evaluate(()=>{match.ask.lesson=1;render();});
    assert.equal(await none.count(),0,'a lesson allows only its marked choice');
    await page.evaluate(()=>{delete match.ask.lesson;render();});
    const reply=await sent(page,()=>none.click());
    assert.deepEqual([reply.ok,reply.choice,reply.answer],[true,undefined,{do:'pick_cards',cards:[]}]);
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
  // More DON!! for the card that just got one, first with the pointer's drag, then All, one reply at a time.
  // Motion is on here, so on the night sea the board cards ride the swell: a press on one is made where it is (force),
  // since it never comes to rest. The +1 DON!! control itself lies still and is pressed as any button.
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
    await card(second).click({position:{x:20,y:40},force:true});
    await page.waitForSelector('dialog[open] .inspect');
    await page.keyboard.press('Escape');
    assert.equal(await more.count(),0);
    // Tap the stack, then the other card; All gives it the rest without two requests at once.
    await page.click('#don');
    reply=await sent(page,()=>card(second).click({position:{x:20,y:40},force:true}));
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
    await sent(page,()=>leader.click({position:{x:20,y:40},force:true}));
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
},'Choose on the board, in the hand and in the gallery, by mouse, key and touch: one pick, toggled pairs, composed and empty sets, and more DON!! for one card.').catch(error=>{console.error(error);process.exitCode=1;});
