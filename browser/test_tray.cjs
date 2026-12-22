// Cards that are not on the table, laid out in the tray on real decisions: looked-at cards, orders, top or bottom, sleeves and
// DON!!, with Show table, the keyboard and every size.
const assert=require('node:assert/strict');
const {run,SIZES,trayed}=require('./choices_harness.cjs');

run(async ({reach,ready,leave,sent,resize,tidy,count,confirm,same})=>{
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
    // The faces settle over a few frames, which a busy machine draws late: wait for the size itself. A tray that settles on
    // another size still fails here.
    await page.waitForFunction(was=>document.querySelector('.tray .pick>.card').offsetWidth===was,opened,{timeout:5000}).catch(()=>{});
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
    assert.match(await page.textContent('.tray header b'),/^Send each card to the top or the bottom\./);
    await page.evaluate(()=>{match.ask.one_end_for_all=true;render();});
    assert.equal(await page.textContent('.tray header b'),'All the cards go to one end, the top or the bottom. 1 is nearest the top.');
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
    // A DON!! card has no number of its own to show.
    await page.locator('.tray .card').first().click({position:{x:30,y:60}});
    assert.equal(await page.textContent('dialog[open] .inspect small'),'#'+ask.options[0].id+' · DON!!');
    await page.keyboard.press('Escape');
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
  // With motion on the tray waits for the cards in flight, and a card taken from it lands in the hand.
  {
    const {page,ask}=await reach('looked',{reducedMotion:'no-preference'});
    const reply=await sent(page,()=>page.click('.tray .choose:enabled'));
    assert(reply.ok);
    await page.waitForFunction(d=>match.view.decision>d&&$('#game').inert,ask.decision);
    assert(await page.evaluate(()=>!$('.tray')||+getComputedStyle($('.tray')).opacity<1),'not over cards in flight');
    await leave(page);
  }
},'The tray with looked-at cards, orders, lanes, sleeves and DON!! at four sizes, hidden and shown again.').catch(error=>{console.error(error);process.exitCode=1;});
