// The move list tucked away: the setting, the size of the cards, the dock, the sheet behind Moves, the keyboard and the
// decisions that open the list by themselves. test_tucked_match.cjs plays a whole match this way.
const assert=require('node:assert/strict');
const {run,docked,tuck,trayed}=require('./choices_harness.cjs');
const {winningLine}=require('./gui_harness.cjs');

const BESIDE=[[1512,982],[1440,900],[1024,768],[844,390]];
// A new size's styles arrive over the next frames: the header's height tells when they have.
const styled=async(page,w,h)=>{
  await page.setViewportSize({width:w,height:h});
  await page.waitForFunction(top=>$('.mat').getBoundingClientRect().top===top,h<=620?39:w<=800?58:74);
  await page.waitForTimeout(200);
};
const width=page=>page.evaluate(()=>$('.you .board .card').getBoundingClientRect().width);
const focused=(page,selector)=>page.evaluate(s=>document.activeElement.matches(s),selector);
const listed=page=>page.locator('aside [data-move]').evaluateAll(n=>n.map(e=>+e.dataset.move).sort((a,b)=>a-b));

run(async ({reach,ready,leave,sent,resize,tidy})=>{
  // The same main phase with the setting off and on. The list stays complete, the cards grow, and the setting is kept.
  {
    const {page,ask}=await reach('main');
    const before={}, after={};
    for(const [w,h] of BESIDE){await styled(page,w,h);before[w]=await width(page);}
    assert.equal(await page.locator('.dock,.tucked,.closeList').count(),0,'nothing of it is there by default');
    await resize(page,1512,982);
    await tuck(page);
    assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('grandline.preferences')).moves),'tucked');
    for(const [w,h] of BESIDE){
      await styled(page,w,h);
      await tidy(page,'main phase at '+w+'x'+h,docked);
      after[w]=await width(page);
      assert(after[w]>before[w]*1.2,w+': '+before[w]+' to '+after[w]);
    }
    assert(after[1512]>=before[1512]*1.3,'1512: '+before[1512]+' to '+after[1512]);
    console.log('Board card widths, beside and tucked: '+BESIDE.map(([w,h])=>w+'x'+h+' '+before[w].toFixed(1)+' and '+after[w].toFixed(1)).join(', '));
    await resize(page,1512,982);
    await page.reload();
    await page.waitForSelector('.dock');
    await ready(page);
    assert.equal(await page.textContent('.dock h2'),'Main phase');
    assert.equal(await page.textContent('.dock header button'),'Moves '+ask.choices.length);
    assert.equal(await page.textContent('.dock .newest'),await page.evaluate(()=>match.history.at(-1)));
    assert.deepEqual(await page.locator('.dock .answers button').allTextContents(),['End your turn']);
    // The settings page keeps what it does not show.
    await page.evaluate(()=>{location.hash='settings';});
    await page.locator('.preferences [name=motion][value=quick]').check({force:true});
    assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('grandline.preferences'))),{motion:'quick',still:false,moves:'tucked'});
    await page.evaluate(()=>{location.hash='table';});
    await page.waitForSelector('.dock');
    await ready(page);
    // The keyboard: Moves, then the gold button. Enter opens the list and Escape gives the focus back.
    await page.focus('[data-list=show]');
    await page.keyboard.press('Tab');
    assert(await focused(page,'.dock [data-action=end_turn]'));
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter');
    assert(await focused(page,'#moveList')&&await page.isVisible('#moveList'));
    assert.equal(await page.getAttribute('[data-list=show]','aria-expanded'),'true');
    assert.deepEqual(await listed(page),ask.choices.map(c=>c.n),'the list is complete');
    assert(await page.isVisible('aside .history li'));
    assert(await page.evaluate(()=>$('.dock [data-action=end_turn]').inert&&!$('.you .leader').inert),'only what the list covers is out of reach');
    await page.keyboard.press('Tab');
    assert(await focused(page,'.closeList'));
    await page.keyboard.press('Tab');
    assert(await focused(page,'.moves .move'));
    await page.keyboard.press('Escape');
    assert(await focused(page,'[data-list=show]')&&await page.isHidden('#moveList'));
    await page.click('[data-list=show]');
    await page.click('.closeList');
    assert(await focused(page,'[data-list=show]'));
    // A card opened from the table over the list closes first.
    await page.click('[data-list=show]');
    await page.click('.you .leader');
    await page.keyboard.press('Escape');
    assert(await page.isVisible('#moveList')&&!await page.locator('dialog[open]').count());
    // An answer from the list puts it away, Moves has the focus, and the card offers more DON!! clear of everything.
    const gift=ask.choices.find(c=>c.do==='give_don');
    const reply=await sent(page,()=>page.click('#moveList [data-move="'+gift.n+'"]'));
    assert(reply.ok&&reply.choice===gift.n);
    await ready(page);
    assert(await focused(page,'[data-list=show]')&&await page.isHidden('#moveList'));
    // Dragging DON!! still works on the wide table.
    const at=async selector=>{const b=await page.locator(selector).first().boundingBox();return [b.x+b.width/2,b.y+b.height/2];};
    const [from,to]=[await at('#don'),await at('.you .leader')];
    const dragged=await sent(page,async()=>{await page.mouse.move(...from);await page.mouse.down();await page.mouse.move(...to,{steps:6});await page.mouse.up();});
    assert(dragged.ok);
    await ready(page);
    assert.equal(await page.locator('.moreDon').count(),1);
    for(const [w,h] of [...BESIDE,[667,375],[1280,720]]){
      await resize(page,w,h);
      await tidy(page,'more DON!! at '+w+'x'+h,docked);
    }
    await tuck(page,'beside');
    assert.equal(await page.locator('.dock,.tucked,.closeList').count(),0,'the panel is back at once');
    await leave(page);
  }
  // Decisions no engine seed is needed for: answers without a card stand in the dock while they fit, else the list opens.
  {
    const {page}=await reach('main');
    await tuck(page);
    const pose=(kind,labels)=>page.evaluate(([kind,labels])=>{
      const {leader}=match.view.you;
      match.ask={kind,decision:match.ask.decision+1,text:'[On Play] Choose.',source:{id:leader.id,number:leader.number},
        choices:labels.map((label,n)=>({n,do:kind,label}))};
      render();
    },[kind,labels]);
    const inDock=()=>page.locator('.dock [data-move]').allTextContents();
    await pose('yes_no',['Yes','No']);
    for(const [w,h] of [...BESIDE,[667,375]]){
      await resize(page,w,h);
      await tidy(page,'yes or no at '+w+'x'+h,docked);
      assert.deepEqual(await inDock(),['Yes','No']);
    }
    await resize(page,1512,982);
    await pose('pick_number',['0','1','2','3']);
    assert.deepEqual([await inDock(),await page.isHidden('#moveList')],[['0','1','2','3'],true]);
    // On a phone four are too many: the list opens by itself, and a larger window puts it away again.
    await resize(page,844,390);
    await page.waitForSelector('#moveList:not([hidden])');
    assert.deepEqual([await inDock(),await listed(page)],[[],[0,1,2,3]]);
    await resize(page,1512,982);
    await page.waitForSelector('#moveList',{state:'hidden'});
    await pose('pick_number',['0','1','2','3','4']);
    assert.deepEqual([await inDock(),await listed(page),await page.isVisible('#moveList')],[[],[0,1,2,3,4],true]);
    await page.keyboard.press('Escape');
    assert(await page.isHidden('#moveList'));
    await page.evaluate(()=>render());
    assert(await page.isHidden('#moveList'),'a list the player closed stays closed for that decision');
    await pose('a_new_kind',['An answer this client has never seen, with a label far too long to stand in the dock'.repeat(4)]);
    assert.deepEqual([await inDock(),await page.isVisible('#moveList')],[[],true]);
    // A choice about a card that is nowhere on the table has nothing to press but the dock.
    await page.evaluate(()=>{match.ask={kind:'main',decision:match.ask.decision+1,choices:[{n:0,do:'activate_effect',card:9999,label:'Use it'},{n:1,do:'end_turn',label:'End your turn'}]};render();});
    assert.deepEqual([await inDock(),await page.isVisible('#moveList')],[['Use it','End your turn'],false]);
    await page.close();
  }
  // A block and a pick on the cards.
  {
    const {page,ask}=await reach('block');
    assert.equal(ask.kind,'block');
    await tuck(page);
    for(const [w,h] of BESIDE){await resize(page,w,h);await tidy(page,'block at '+w+'x'+h,docked);}
    assert.deepEqual(await page.locator('.dock .gold').allTextContents(),[ask.choices.find(c=>c.do==='no_block').label]);
    await leave(page);
  }
  {
    const {page,ask}=await reach('rivals');
    await tuck(page);
    for(const [w,h] of BESIDE){
      await resize(page,w,h);
      await tidy(page,'pick at '+w+'x'+h,docked);
      await tidy(page,'Choose at '+w+'x'+h);
    }
    await resize(page,1512,982);
    assert.equal(await page.locator('.mat>.pickBar').count(),0,'the bar stands in the dock');
    for(const c of ask.options)await page.click('.mat [data-choose="'+c.id+'"]');
    assert.equal(await page.textContent('.dock .count'),ask.options.length+' of '+ask.max);
    const reply=await sent(page,()=>page.click('.dock [data-picks=confirm]'));
    assert(reply.ok&&ask.choices.find(c=>c.n===reply.choice).cards.length===ask.options.length);
    await leave(page);
  }
  // The tray over the wide mat, put away, and an order the engine's list cut short.
  {
    const {page,ask}=await reach('bottom');
    await tuck(page);
    for(const [w,h] of BESIDE){
      await resize(page,w,h);
      await tidy(page,'tray at '+w+'x'+h,trayed);
      if(h>620)await tidy(page,'dock beside the tray at '+w+'x'+h,docked);
      await page.click('[data-tray=hide]');
      await tidy(page,'tray put away at '+w+'x'+h,docked);
      await page.click('.dock [data-tray=show]');
    }
    await resize(page,1512,982);
    // Escape closes the list before the tray under it.
    await page.click('[data-list=show]'); // the phone's tray covered the dock, this one leaves it free
    await page.keyboard.press('Escape');
    assert(await page.isHidden('#moveList')&&await page.isVisible('.tray'));
    await page.keyboard.press('Escape');
    assert.equal(await page.locator('.tray').count(),0);
    await page.click('[data-tray=show]');
    for(const c of ask.cards)await page.click('.tray [data-choose="'+c.id+'"]');
    assert((await sent(page,()=>page.click('.tray [data-picks=confirm]'))).ok);
    await leave(page);
  }
  // An upright phone has the list under the hand either way, and the same page to the pixel.
  {
    const {page}=await reach('main');
    await styled(page,390,844);
    const boxes=()=>page.evaluate(()=>['.mat','.hand','aside','.you .board .card'].map(s=>{const {x,y,width,height}=$(s).getBoundingClientRect();return [x,y,width,height];}));
    const before=await boxes(), panel=()=>page.evaluate(()=>$('aside').outerHTML), list=await panel();
    await tuck(page);
    assert.deepEqual(await boxes(),before);
    assert(await panel()===list&&!await page.locator('.dock,.tucked').count(),'the same panel');
    await page.setViewportSize({width:844,height:390});
    await page.waitForSelector('.dock');
    await page.setViewportSize({width:390,height:844});
    await page.waitForSelector('.dock',{state:'detached'});
    await leave(page);
  }
  // A finished match and the guided game show the whole panel.
  {
    const {page}=await reach('won');
    await tuck(page);
    assert.equal(await page.locator('.dock').count(),1);
    await sent(page,async()=>{await page.click('[data-list=show]');await page.click('#moveList [data-move="'+winningLine.at(-1)+'"]');});
    await page.waitForSelector('.actions.finish');
    assert.equal(await page.locator('.dock,.tucked').count(),0);
    assert(await page.isVisible('aside #rematch')&&await page.isVisible('aside .history li'));
    await ready(page);
    await page.evaluate(()=>update({op:'new',mode:'guided'}));
    let steps=0;
    while(!await page.locator('.table').count()&&steps++<3)await sent(page,()=>page.click('main [data-move]'));
    await ready(page);
    assert(await page.evaluate(()=>!!match.ask.lesson&&document.body.dataset.moves==='tucked'));
    assert.equal(await page.locator('.dock,.tucked').count(),0);
    assert.match(await page.textContent('aside .moves p'),/^Lesson /);
    await leave(page);
  }
},'The move list tucked away: setting, card sizes, dock, sheet, keyboard, tray, upright phone, result and lesson.').catch(error=>{console.error(error);process.exitCode=1;});
