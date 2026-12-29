// The move list tucked away: the setting, the size of the cards, the dock, the sheet behind Moves, the keyboard and the
// decisions that open the list by themselves. test_tucked_match.cjs plays a whole match this way.
const assert=require('node:assert/strict');
const {run,docked,tuck,trayed}=require('./choices_harness.cjs');
const {winningLine}=require('./gui_harness.cjs');
const {steady}=require('./settle.cjs');

const BESIDE=[[1512,982],[1440,900],[1024,768],[844,390]];
// A new size's styles arrive over the next frames: the header's height tells when they have.
const styled=async(page,w,h)=>{
  await page.setViewportSize({width:w,height:h});
  await page.waitForFunction(top=>$('.mat').getBoundingClientRect().top===top,h<=620?39:w<=800?58:74);
  await page.evaluate(steady,[w,h]);
};
const width=page=>page.evaluate(()=>$('.you .board .card').getBoundingClientRect().width);
const focused=(page,selector)=>page.evaluate(s=>document.activeElement.matches(s),selector);
// Runs in the page: the result on the night sea. All of it shows, clear of the cards, and the table has kept its rows.
function ended(){
  const problems=[],box=n=>n.getBoundingClientRect(),dock=$('.dock'),d=box(dock);
  const meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  if(!$('.tucked')||!$('aside').hidden)problems.push('the panel is back');
  if($('.dock h2').textContent!=='Victory'||!$('.dock #rematch'))problems.push('not the result');
  if(dock.scrollHeight>dock.clientHeight+1)problems.push('the result is cut '+dock.scrollHeight+' > '+dock.clientHeight);
  for(const n of dock.querySelectorAll('h2,p,a,button')){
    const r=box(n);
    if(r.width&&(r.left<d.left-1||r.right>d.right+1||r.top<d.top-1||r.bottom>d.bottom+1))problems.push(n.textContent+' leaves the dock');
    for(const card of document.querySelectorAll('.board .card'))if(r.width&&meet(r,box(card)))problems.push(n.textContent+' covers a card');
  }
  if(d.left<box($('.hand')).right-1)problems.push('the result covers the hand');
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  return problems;
}
const listed=page=>page.locator('aside [data-move]').evaluateAll(n=>n.map(e=>+e.dataset.move).sort((a,b)=>a-b));

run(async ({view,reach,ready,leave,sent,resize,tidy})=>{
  const night=view==='night';
  // Without a saved choice the night sea has the list behind Moves and the flat view has it beside the table. A choice wins in
  // both, and only what was chosen is saved: changing something else leaves the default to the view.
  {
    const {page}=await reach('main',{prefs:null});
    const shown=()=>page.evaluate(()=>[document.body.dataset.view,document.querySelectorAll('.dock').length,$('aside').hidden]);
    const saved=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('grandline.preferences')));
    assert.deepEqual(await shown(),['night',1,true]);
    await page.click('#preferences');
    assert.deepEqual([await page.inputValue('#tableView'),await page.inputValue('#moveListPlace')],['night','tucked']);
    await page.check('#still');
    assert.deepEqual(await saved(),{still:true});
    await page.selectOption('#tableView','flat');
    assert.deepEqual([await shown(),await page.inputValue('#moveListPlace'),await saved()],[['flat',0,false],'beside',{still:true,view:'flat'}]);
    await page.selectOption('#moveListPlace','beside');
    await page.selectOption('#tableView','night');
    assert.deepEqual([await shown(),await saved()],[['night',0,false],{still:true,view:'night',moves:'beside'}],'the choice is kept');
    await page.reload();
    await page.waitForSelector('.mat');
    await ready(page);
    assert.deepEqual(await shown(),['night',0,false],'and after a reload');
    await leave(page);
  }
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
      // On the night sea a landscape phone's rows are as tall as its cards already: only the width is left to gain.
      assert(after[w]>before[w]*(night&&h<=620?1.08:1.2),w+': '+before[w]+' to '+after[w]);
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
    assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('grandline.preferences'))),{motion:'quick',still:false,moves:'tucked',view});
    await page.evaluate(()=>{location.hash='table';});
    await page.waitForSelector('.dock');
    await ready(page);
    // The keyboard: Moves, then the gold button. Enter opens the list and Escape gives the focus back.
    await page.focus('[data-list=show]');
    if(night)await page.keyboard.press('Tab');  // the battle log's own button
    await page.keyboard.press('Tab');
    assert(await focused(page,'.dock [data-action=end_turn]'));
    await page.keyboard.press('Shift+Tab');
    if(night){
      assert(await focused(page,'.logButton'));
      await page.keyboard.press('Enter');
      assert(await page.locator('dialog[open] .history li').count()>0,'the battle log opens when it is asked for');
      await page.keyboard.press('Escape');
      await page.waitForSelector('dialog[open]',{state:'detached'});
      await page.focus('[data-list=show]');
    }
    await page.keyboard.press('Enter');
    assert(await focused(page,'#moveList')&&await page.isVisible('#moveList'));
    assert.equal(await page.getAttribute('[data-list=show]','aria-expanded'),'true');
    assert.deepEqual(await listed(page),ask.choices.map(c=>c.n),'the list is complete');
    assert.equal(await page.isVisible('aside .history li'),!night);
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
  // Decisions no engine seed is needed for: answers without a card stand on the table beside the card that asks; the list never opens by itself.
  {
    const {page}=await reach('main');
    await tuck(page);
    const pose=(kind,labels)=>page.evaluate(([kind,labels])=>{
      const {leader}=match.view.you;
      match.ask={kind,decision:match.ask.decision+1,text:'[On Play] Choose.',source:{id:leader.id,number:leader.number},
        choices:labels.map((label,n)=>({n,do:kind,label}))};
      render();
    },[kind,labels]);
    const inDock=()=>page.locator('.dock [data-move]').allTextContents(), asked=()=>page.locator('.question [data-move]').allTextContents();
    await pose('yes_no',['Yes','No']);
    for(const [w,h] of [...BESIDE,[667,375]]){
      await resize(page,w,h);
      await tidy(page,'yes or no at '+w+'x'+h,docked);
      assert.deepEqual([await inDock(),await asked()],[[],['Yes','No']]);
      assert(await page.evaluate(()=>{const q=$('.question').getBoundingClientRect(),m=$('.mat').getBoundingClientRect();return q.top>=m.top&&q.bottom<=m.bottom&&q.left>=m.left&&q.right<=m.right;}),'inside the table at '+w+'x'+h);
    }
    await resize(page,1512,982);
    await pose('pick_number',['0','1','2','3']);
    for(const [w,h] of [[1512,982],[844,390]]){
      await resize(page,w,h);
      assert.deepEqual([await asked(),await page.isHidden('#moveList')],[['0','1','2','3'],true]);
    }
    await resize(page,1512,982);
    const long='An answer this client has never seen, with a label far too long to stand in the dock'.repeat(9);
    await pose('a_new_kind',[long]);
    assert.deepEqual([await asked(),await page.isHidden('#moveList')],[[long],true]);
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
  // A choice whose card lies in your Trash, or face up in your Life, marks the way to it. No card printed so far activates from
  // there, so the decision is edited in the page.
  {
    const {page}=await reach('main');
    await tuck(page);
    const pose=(where,number)=>page.evaluate(([where,number])=>{
      const {you}=match.view, card={id:777,number:number||you.hand[0].number};
      window.kept??={trash:you.trash,life:you.life,ask:match.ask};
      you.trash=where==='trash'?[card]:kept.trash;
      you.life=where==='life'?[{...card,face_up:true},...kept.life.slice(1)]:kept.life;
      const use={n:50,do:'activate_effect',card:777,number:card.number,label:'Use it'}, end={n:51,do:'end_turn',label:'End your turn'};
      match.ask={...kept.ask,decision:match.ask.decision+1,choices:where?[use,end]:[end]};
      render();
    },[where,number]);
    const marked=()=>page.locator('.mat .stats .legal').evaluateAll(n=>n.map(b=>b.dataset.trash||'Life'));
    const docked=()=>page.locator('.dock .answers button').allTextContents();
    await pose('');
    assert.deepEqual(await marked(),[]);
    for(const [w,h] of BESIDE){
      await styled(page,w,h);
      await pose('trash');
      assert.deepEqual([await marked(),await page.isHidden('#moveList')],[['you'],true],'Trash at '+w+'x'+h);
      await page.click('.you [data-trash]');
      await page.click('dialog .card.legal');
      assert.equal(await page.locator('dialog [data-move="50"]').count(),1);
      await page.keyboard.press('Escape');
      await pose('life');
      assert.deepEqual(await marked(),['Life'],'Life at '+w+'x'+h);
      await page.click('.you .lifeFace');
      assert.equal(await page.locator('dialog [data-move="50"]').count(),1);
      await page.keyboard.press('Escape');
    }
    // A card without a record opens no dialog: its choice stands in the dock.
    await pose('trash','ZZ99-999');
    assert.deepEqual([await marked(),await docked()],[[],['Use it','End your turn']]);
    await page.close();
  }
  // The open list and a window that changes only in width: the dock keeps its size, what the list covers does not.
  {
    const {page}=await reach('main');
    await tuck(page);
    await page.evaluate(()=>{const {you}=match.view, [card]=you.character_area;while(you.character_area.length<5)you.character_area.push({...card,id:900+you.character_area.length});you.stage_area=[{id:950,number:card.number,rested:false,cost:1}];render();});
    const miscovered=()=>{
      const list=$('#moveList').getBoundingClientRect();
      return [...document.querySelectorAll('.mat button')].filter(b=>{
        const r=b.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
        return r.width&&b.inert!==(x>list.left&&x<list.right&&y>list.top&&y<list.bottom);
      }).map(b=>(b.inert?'dead: ':'covered: ')+(b.getAttribute('aria-label')||b.textContent));
    };
    for(const [height,narrow,wide] of [[900,900,1240],[1080,1720,2560]]){
      await styled(page,narrow,height);
      await page.click('[data-list=show]');
      for(const w of [wide,narrow]){
        await styled(page,w,height);
        await tidy(page,'under the list at '+w+'x'+height,miscovered);
      }
      await page.click('.closeList');
    }
    // The battle log has the whole of its column on narrow landscape phones too.
    await page.evaluate(()=>{match.history=Array.from({length:40},(_,i)=>'Line '+i);render();});
    for(const [w,h] of [[667,375],[740,360],[844,390]]){
      await resize(page,w,h);
      if(await page.isHidden('#moveList'))await page.click('[data-list=show]');
      await tidy(page,'battle log at '+w+'x'+h,()=>{
        const gap=$('#moveList .history').getBoundingClientRect().bottom-$('#moveList .history ol').getBoundingClientRect().bottom;
        return Math.abs(gap)>1?['left empty under the log: '+gap]:[];
      });
    }
    await page.close();
  }
  // A hand that scrolls beside the open list: a card is out of reach exactly while the list lies over it.
  {
    const {page}=await reach('main');
    await tuck(page);
    const count=14;
    await page.evaluate(count=>{const {you}=match.view, own=you.hand;you.hand=Array.from({length:count},(_,i)=>own[i]||{...own[i%own.length],id:8000+i});you.hand_count=count;render();},count);
    const miscovered=()=>{
      const list=$('#moveList').getBoundingClientRect();
      return [...document.querySelectorAll('.hand button')].filter(b=>{
        const r=b.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
        return r.width&&b.inert!==(x>list.left&&x<list.right&&y>list.top&&y<list.bottom);
      }).map(b=>(b.inert?'dead: ':'covered: ')+b.getAttribute('aria-label'));
    };
    const scrolled=()=>page.evaluate(()=>$('.hand>div').scrollLeft);
    for(const [w,h] of [[1024,768],[1512,982]]){
      await styled(page,w,h);
      await page.evaluate(()=>{$('.hand>div').scrollLeft=0;});
      await page.click('[data-list=show]');
      const strip=await page.locator('.hand>div').boundingBox();
      await page.mouse.move(strip.x+60,strip.y+60);
      for(const turn of [200,200,-150]){
        const before=await scrolled();
        await page.mouse.wheel(turn,0);
        await page.waitForFunction(at=>$('.hand>div').scrollLeft!==at,before);
        await tidy(page,'hand scrolled by '+turn+' at '+w+'x'+h,miscovered);
      }
      const before=await scrolled();
      await page.click('.scrollHand.back');
      await page.waitForFunction(at=>$('.hand>div').scrollLeft<at,before);
      await tidy(page,'hand paged back at '+w+'x'+h,miscovered);
      await page.click('.closeList');
    }
    await page.close();
  }
  // The focus. On a phone the tray lies over Moves: a list closed above it gives the focus to the tray.
  for(const close of ['button','Escape']){
    const {page}=await reach('looked',{viewport:{width:844,height:390}});
    await tuck(page);
    await page.evaluate(()=>{window.looking=match.ask;match.ask={kind:'main',decision:looking.decision-1,choices:[{n:0,do:'end_turn',label:'End your turn'}]};render();});
    await page.click('[data-list=show]');
    await page.evaluate(()=>{match.ask=looking;render();});
    if(close==='Escape')await page.keyboard.press('Escape');
    else await page.click('.closeList');
    assert(await page.isHidden('#moveList')&&await focused(page,'.tray'),'the tray has the focus after '+close);
    await page.close();
  }
  // An answer from the list that opens the tray: the focus belongs to the tray and does not jump to Moves once it is answered.
  {
    const {page}=await reach('nami');
    await tuck(page);
    await page.click('[data-list=show]');
    await sent(page,()=>page.click('#moveList [data-move="0"]'));
    await ready(page);
    assert(await focused(page,'.tray'));
    while(await page.locator('.tray').count()){
      await sent(page,()=>page.evaluate(()=>update({op:'move',choice:match.ask.choices[0].n})));
      await ready(page);
    }
    assert(!await focused(page,'[data-list=show]'),'Moves does not take the focus');
    await leave(page);
  }
  // More DON!! stands clear of the hand and the centre line at the heights around a 900px window.
  {
    const {page,ask}=await reach('main');
    await tuck(page);
    await sent(page,()=>page.evaluate(n=>update({op:'move',choice:n}),ask.choices.find(c=>c.do==='give_don').n));
    await ready(page);
    for(const h of [850,861,870,880,896,920,941]){
      await styled(page,1440,h);
      await tidy(page,'more DON!! at 1440x'+h,()=>{
        const under=$('.hand').getBoundingClientRect().top-$('.moreDon button').getBoundingClientRect().bottom;
        return under<2?['the buttons are '+under+'px above the hand']:[];
      });
      await tidy(page,'the row at 1440x'+h,docked);
    }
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
  // A finished match, and the guided game, which shows the whole panel.
  {
    const {page}=await reach('won');
    await tuck(page);
    assert.equal(await page.locator('.dock').count(),1);
    await sent(page,async()=>{await page.click('[data-list=show]');await page.click('#moveList [data-move="'+winningLine.at(-1)+'"]');});
    await page.waitForSelector('.actions.finish');
    await ready(page);
    if(night){
      // On the night sea the table stays as it was: the result stands where the dock stood, and the log is in the header.
      for(const [w,h] of [...BESIDE,[667,375]]){
        await resize(page,w,h);
        await tidy(page,'result at '+w+'x'+h,ended);
      }
      await resize(page,1512,982);
      await page.click('#log');
      assert(await page.isVisible('dialog[open] .history li'));
      await page.keyboard.press('Escape');
    }else{
      assert.equal(await page.locator('.dock,.tucked').count(),0);
      assert(await page.isVisible('aside #rematch')&&await page.isVisible('aside .history summary')&&await page.isHidden('aside .history li'),'beside the table the log is folded');
    }
    await page.evaluate(()=>update({op:'new',mode:'guided'}));
    let steps=0;
    while(!await page.locator('.table').count()&&steps++<3)await sent(page,()=>page.click('main [data-move]'));
    await ready(page);
    assert(await page.evaluate(()=>!!match.ask.lesson&&document.body.dataset.moves==='tucked'));
    assert.equal(await page.locator('.dock,.tucked').count(),0);
    assert.match(await page.textContent('aside .moves p'),/^Lesson /);
    await leave(page);
  }
},'The move list tucked away: setting, card sizes, dock, sheet, keyboard, tray, focus, marks on the Trash and Life, upright phone, result and lesson.').catch(error=>{console.error(error);process.exitCode=1;});
