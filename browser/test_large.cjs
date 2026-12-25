// The duel table in the larger windows of PRODUCT.md, with the move list beside the table and tucked away: every card whole,
// tags and badges on their own cards, nothing out of its box, and the battle arrow on its cards after a new window size. The
// DON!! tag, the copy number and the arrow's tip are checked at 1512x982 too, and the tray's cover of the hand on a turned tablet.
const assert=require('node:assert/strict');
const {run,docked,trayed,tuck}=require('./choices_harness.cjs');
const {winningLine}=require('./gui_harness.cjs');

const LARGE=[[1728,1117],[1920,1080],[2560,1440]];
const LAYOUTS=['beside','tucked'];

// Runs in the page.
function whole(){
  const problems=[],box=n=>n.getBoundingClientRect(),all=s=>[...document.querySelectorAll(s)].filter(n=>box(n).width);
  const meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  const strip=box($('.hand')), cards=all('.board>*'), tray=$('.tray');
  if(!all('.board .card').length)problems.push('no cards');
  for(const n of all('.hand .card,.board .card,.tray .card'))
    if(Math.abs(n.offsetWidth/n.offsetHeight/.737-1)>.01)problems.push('cropped #'+n.dataset.card+' '+n.offsetWidth+'x'+n.offsetHeight);
  for(const n of all('.hand .card'))if(box(n).top<strip.top||box(n).bottom>strip.bottom)problems.push('#'+n.dataset.card+' leaves the hand');
  // The tray lies over the boards on purpose.
  if(!tray)for(const n of [...cards,...all('.board .card b')]){
    const own=n.closest('.board>*'), name=n.className+' of #'+(own.querySelector('[data-card]')||own).dataset.card;
    for(const other of cards)if(other!==own&&meet(box(n),box(other)))problems.push(name+' covers another card');
    for(const part of all('.stats>*,.resources>*,.divide>span,.hand,.dock,.mat>.pickBar'))if(meet(box(n),box(part)))problems.push(name+' meets '+part.className);
  }
  // The DON!! card behind one card may touch the edge of the copy number beside it, never its digits.
  const row=n=>[...n.closest('.board').children].sort((a,b)=>box(a).left-box(b).left), before=n=>{const own=row(n);return own[own.indexOf(n.closest('.board>*'))-1];};
  if(!tray)for(const n of all('.board .underlay'))for(const tag of before(n)?.querySelectorAll('.identity')||[])
    if(box(tag).right-box(n).left>5.5&&box(tag).bottom>box(n).top&&box(tag).top<box(n).bottom)problems.push('DON!! covers the number '+tag.textContent);
  // The Life pips stand beside the heart. On the night sea they are the lanterns, beside the count, and the heart is not drawn.
  for(const n of all('.lifeTrack')){
    const count=document.createRange();
    count.selectNodeContents(n.nextSibling);
    if(!box(n.previousElementSibling).width){if(count.getBoundingClientRect().left-box(n).right>16)problems.push('the lanterns drift from the count');}
    else if(box(n).left-box(n.previousElementSibling).right>16)problems.push('the Life pips drift from the heart');
  }
  // On the night sea what is left to do hangs beside the two totals: it stays on the mat, and off everything else there.
  const need=$('.divide em'), night=document.body.dataset.view==='night', hangs=n=>night&&need&&n.matches('.divide>span')&&getComputedStyle(n).overflowX==='visible';
  if(night&&need){
    const r=box(need), mat=box($('.mat'));
    if(r.left<mat.left||r.right>mat.right)problems.push('what is left to do leaves the mat');
    for(const part of all('.board>*,.board .card b,.stats>*,.resources>*,.duelScore .fighter,.duelScore b,.dock,.mat>.pickBar'))if(!need.contains(part)&&meet(r,box(part)))problems.push('what is left to do meets '+part.className);
  }
  for(const n of all('header,.stats,.stats>*,.resources,.divide>span,.duelScore .fighter,.dock,.dock button,aside .actions,aside h2,aside button,.tray,.tray button'))
    if(n.scrollWidth>n.clientWidth+1&&n.clientWidth&&!hangs(n))problems.push('runs out of '+n.tagName+' '+n.className+': '+n.textContent.slice(0,40));
  for(const side of all('.side'))for(const n of side.querySelectorAll('.stats,.resources'))
    if(box(n).top<box(side).top-.5||box(n).bottom>box(side).bottom+.5)problems.push(n.className+' leaves its row');
  if(document.documentElement.scrollWidth>innerWidth||document.documentElement.scrollHeight>innerHeight+1)problems.push('page overflow');
  return problems;
}
// Runs in the page: the arrow leaves the middle of the attacker and ends at the middle of its target.
function aimed(){
  const line=$('.battleArrow .shaft')?.getAttribute('d').match(/-?[\d.]+/g).map(Number), head=$('.battleArrow .head')?.getAttribute('d').match(/-?[\d.]+/g).map(Number);
  if(!line)return ['no arrow'];
  const mat=$('.mat').getBoundingClientRect(), a=$('.attacking').getBoundingClientRect(), b=$('.defending').getBoundingClientRect();
  const off=[line[0]-(a.left+a.width/2-mat.left),line[1]-(a.bottom+14-mat.top),head[0]-(b.left+b.width/2-mat.left),head[1]-(b.top-14-mat.top)];
  return off.some(n=>Math.abs(n)>1)?['the arrow is off by '+off.map(Math.round)]:[];
}

// Runs in the page: the tag for given DON!! keeps off its card's copy number, every tag of the other cards and the arrow's head,
// whichever card with DON!! attacks or is attacked.
function clear(){
  const problems=[], box=n=>n.getBoundingClientRect(), number=n=>'#'+n.closest('.card').dataset.card;
  const meet=(a,b)=>a.left<b.right-.5&&b.left<a.right-.5&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  const given=[...document.querySelectorAll('.board .given')], {you,opponent}=match.view;
  if(given.length<8)problems.push('too few cards with DON!!');
  for(const tag of given)for(const other of document.querySelectorAll('.board .card b'))
    if((other.matches('.identity')||number(other)!==number(tag))&&meet(box(tag),box(other)))problems.push('DON!! of '+number(tag)+' meets '+other.className+' of '+number(other));
  for(const mine of [you.leader,...you.character_area])for(const theirs of [opponent.leader,...opponent.character_area])for(const [from,to] of [[mine,theirs],[theirs,mine]]){
    match.view.battle={attacker:from.id,target:to.id,step:'counter'};
    motion.battle();
    const head=box($('.battleArrow .head'));
    for(const tag of given)if(meet(head,box(tag)))problems.push('the arrow from #'+from.id+' to #'+to.id+' touches the DON!! of '+number(tag));
  }
  return problems;
}
// Runs in the page: redraws the hand with this many cards and says whether they all show.
function holds(count){
  const {you}=match.view, own=you.hand.filter(c=>c.id<8000);
  you.hand=Array.from({length:count},(_,i)=>own[i]||{...own[i%own.length],id:8000+i});
  you.hand_count=count;
  render();
  const strip=$('.hand>div');
  return strip.scrollWidth<=strip.clientWidth+1;
}

// Runs in the page: a changed cost and a three-figure copy number stand apart. Where cards are too small for both at full size
// the number also keeps under the printed power and off the name, which takes the last eighth of the card.
function priced(){
  const small=$('.board .card').offsetWidth<66&&(innerHeight>620||!$('.tucked')&&innerHeight===375);
  const problems=[], box=n=>n.getBoundingClientRect(), cards=[...document.querySelectorAll('.board .card:has(.cost)')];
  if(cards.length<6)problems.push('too few changed costs');
  for(const card of cards){
    const c=box(card), cost=box(card.querySelector('.cost')), number=box(card.querySelector('.identity'));
    if(cost.right>number.left-.5&&cost.bottom>number.top-.5&&number.bottom>cost.top-.5)problems.push('cost and copy number meet on #'+card.dataset.card);
    if(small&&(number.top<c.top+c.height*.1||number.bottom>c.bottom-c.height/8||cost.right>c.left+c.width*.45))problems.push('printed text covered on #'+card.dataset.card);
  }
  return problems;
}
// Runs in the page: two cards side by side with 10 DON!! each, and with 9, with and without changed costs. Their tags keep a
// pixel apart and off every cost and copy number, and hold all their words.
function paired(){
  const problems=[], {you}=match.view, plain=you.character_area.find(c=>c.id===905), {cost}=match.cards[plain.number];
  const meet=(a,b,apart)=>a.left<b.right+apart&&b.left<a.right+apart&&a.top<b.bottom-.5&&b.top<a.bottom-.5;
  const kept=[you.character_area,you.leader.don], many=n=>Array.from({length:n},(_,i)=>500+i);
  you.leader.don=many(10);
  for(const changed of [()=>false,()=>true,i=>i%2===1]){
    you.character_area=[10,2,10,9,9].map((n,i)=>({...plain,id:884+i,rested:i===1,don:many(n),cost:changed(i)?cost+10:cost}));
    render();
    const tags=[...document.querySelectorAll('.you .board .card b:is(.given,.cost,.identity)')].map(n=>({n,r:n.getBoundingClientRect()}));
    const given=tags.filter(t=>t.n.matches('.given'));
    if(given.length!==6)problems.push('six cards should carry DON!!');
    for(const a of given){
      if(a.n.scrollWidth>a.n.clientWidth+1||!/^\+\d+ DON!!$/.test(a.n.textContent))problems.push('cut tag '+a.n.textContent);
      for(const b of tags)if(a!==b&&meet(a.r,b.r,b.n.matches('.given')?1:-.5))
        problems.push(a.n.textContent+' of #'+a.n.closest('.card').dataset.card+' meets '+b.n.className+' of #'+b.n.closest('.card').dataset.card);
    }
  }
  [you.character_area,you.leader.don]=kept;
  render();
  return problems;
}
// Runs in the page: the hand's two arrows show exactly when its cards do not all fit.
function paged(){
  const hand=$('.hand'), strip=$('.hand>div'), shown=hand.classList.contains('expanded');
  hand.classList.remove('expanded');
  const cut=strip.scrollWidth>strip.clientWidth+1;
  hand.classList.toggle('expanded',shown);
  return shown===cut&&[...hand.querySelectorAll('.scrollHand')].every(b=>b.hidden!==cut)?[]:['the arrows are '+(shown?'on':'off')+' and the cards '+(cut?'do not fit':'fit')];
}

run(async ({reach,ready,leave,sent,resize,tidy})=>{
  for(const layout of LAYOUTS){
    const at=(name,w,h)=>name+', '+layout+' at '+w+'x'+h;
    const open=async name=>{
      const reached=await reach(name);
      if(layout==='tucked')await tuck(reached.page);
      return reached;
    };
    // A main phase with five cards in hand, then the most a table can wear.
    {
      const {page}=await open('first');
      assert(await page.locator('.hand .card').count()>=5);
      for(const [w,h] of LARGE){
        await resize(page,w,h);
        await tidy(page,at('main phase',w,h),whole);
        if(layout==='tucked')await tidy(page,at('dock',w,h),docked);
        // Wider than the 165px the hand stopped at, so the room of a tall window is used.
        assert(await page.evaluate(()=>$('.hand .card').offsetWidth>180),at('hand',w,h));
      }
      // A fuller hand makes the cards smaller before it scrolls.
      for(const [w,h,most] of [[1728,1117,7],[1920,1080,8],[2560,1440,11]]){
        await resize(page,w,h);
        for(const count of [7,most]){
          assert(await page.evaluate(holds,count),at(count+' cards in hand',w,h));
          await tidy(page,at(count+' cards in hand',w,h),whole);
        }
      }
      // The arrows follow a new window size.
      for(const count of [5,7]){
        await page.evaluate(holds,count);
        for(const [w,h] of [[1512,982],[1024,768],[844,390],[1440,900],[1728,1117]]){
          await resize(page,w,h);
          await tidy(page,at('arrows of '+count+' cards',w,h),paged);
        }
      }
      await page.evaluate(holds,5);
      if(layout==='tucked'){
        await page.click('[data-list=show]');
        for(const [w,h] of LARGE){await resize(page,w,h);await tidy(page,at('open list',w,h),whole);}
        await page.click('.closeList');
      }
      // This match has no such cards at this point: the view is edited in the page.
      await page.evaluate(()=>{
        const {you,opponent}=match.view, from=you.hand.find(c=>match.cards[c.number].power), {power,cost}=match.cards[from.number];
        const worn=(id,extra)=>({...from,id,rested:false,don:[],keywords:[],power,cost,...extra});
        you.character_area=[worn(901,{keywords:['Blocker','Rush'],power:power+2000,don:[1,2]}),
          worn(902,{keywords:['Banish','Double Attack','Unblockable'],cost:cost+2,don:[3,4],rested:true}),
          worn(903,{keywords:['Rush: Character'],rested:true,cost:0}),worn(904,{power:12000,don:[5,6,7,8,9,10,11,12,13,14]}),worn(905,{})];
        opponent.character_area=[1,2,3,4,5].map(n=>worn(910+n,{keywords:['Blocker'],cost:10,rested:true,don:[20+n]}));
        for(const [side,id] of [[you,930],[opponent,940]]){
          side.life=Array.from({length:5},(_,i)=>({face_up:true,id:id+i,number:from.number}));
          side.life_count=5;
        }
        match.view.battle={attacker:opponent.leader.id,target:905,step:'counter'};
        render();
      });
      assert.match(await page.textContent('.duelScore em'),/^Need/);
      for(const [w,h] of LARGE){await resize(page,w,h);await tidy(page,at('full table',w,h),whole);await tidy(page,at('long arrow',w,h),aimed);}
      await page.evaluate(()=>{for(const side of [match.view.you,match.view.opponent])side.leader.don=[41,42,43];});
      for(const [w,h] of [[1512,982],[1728,1117]]){
        await resize(page,w,h);
        await page.evaluate(()=>render());
        await tidy(page,at('DON!! tags',w,h),clear);
      }
      await page.evaluate(()=>{
        const {you,opponent}=match.view, plain=you.character_area.find(c=>c.id===905), cost=match.cards[plain.number].cost+10;
        you.character_area=[[188],[888,{rested:true}],[903,{don:[1,2]}],[804,{rested:true,don:[3,4,5,6,7,8,9,10,11,12]}],[905,{cost:9}]].map(([id,extra])=>({...plain,id,cost,...extra}));
        opponent.character_area=[[606],[688,{don:[13]}]].map(([id,extra])=>({...plain,id,cost,...extra}));
        match.view.battle=null;
      });
      for(const [w,h] of [[1512,982],[1440,900],[1024,768],[844,390],[667,375],[667,320],[390,844],[360,780],[320,568],[360,640],[768,1024],[820,1180],[834,1194],[1024,1366]]){
        await resize(page,w,h);
        await page.evaluate(()=>render());
        await tidy(page,at('changed costs',w,h),priced);
        await tidy(page,at('DON!! side by side',w,h),paired);
      }
      for(const [w,h] of LARGE){await resize(page,w,h);await tidy(page,at('DON!! side by side',w,h),paired);}
      await page.close();
    }
    {
      const {page}=await open('block');
      // A card under the pointer is lifted, and the arrow keeps to its place.
      await page.mouse.move(3,3);
      for(const [w,h] of LARGE){
        await resize(page,w,h);
        await tidy(page,at('block',w,h),whole);
        await tidy(page,at('arrow',w,h),aimed);
      }
      await leave(page);
    }
    // One of five looked-at cards.
    {
      const {page,ask}=await open('looked');
      assert.equal(ask.kind,'pick_cards');
      for(const [w,h] of LARGE){
        await resize(page,w,h);
        await tidy(page,at('tray',w,h),trayed);
        await tidy(page,at('cards beside the tray',w,h),whole);
      }
      await leave(page);
    }
    // Fourteen cards, more than any of these decisions offers, still show at once in the largest window.
    {
      const {page}=await open('looked');
      await page.evaluate(()=>{
        const {ask}=match, [first]=ask.options;
        match.ask={...ask,decision:ask.decision+1,options:Array.from({length:14},(_,i)=>({...first,id:7000+i})),
          choices:Array.from({length:14},(_,n)=>({n,do:'pick_cards',cards:[7000+n],label:'Card '+n}))};
        render();
      });
      await resize(page,2560,1440);
      await tidy(page,at('fourteen cards',2560,1440),whole);
      await page.waitForFunction(()=>{const area=$('.trayCards');return area.scrollHeight<=area.clientHeight+1&&$('.tray .card').offsetWidth>=166;});
      await page.close();
    }
    {
      const {page}=await open('won');
      if(layout==='tucked')await page.click('[data-list=show]');
      await sent(page,()=>page.click('aside [data-move="'+winningLine.at(-1)+'"]'));
      await page.waitForSelector('.actions.finish');
      await ready(page);
      for(const [w,h] of LARGE){await resize(page,w,h);await tidy(page,at('finished match',w,h),whole);}
      await leave(page);
    }
  }
  // A tablet turned on its side with the tray open. Upright the tray covers the hand, on its side it does not. A hand that stays
  // out of reach is so from the first turn; three show that each turn sets it anew.
  {
    const {page}=await reach('bottom',{viewport:{width:744,height:1133}});
    await page.waitForSelector('.tray');
    assert(await page.evaluate(()=>$('.hand').inert),'the tray covers the hand of an upright tablet');
    for(let turn=1;turn<=3;turn++){
      await resize(page,1133,744);
      // The first turn of a new page can take the browser longer than that to lay out: wait for the hand to be in the window.
      await page.waitForFunction(()=>$('.hand .card').getBoundingClientRect().bottom<=innerHeight&&$('.tray').getBoundingClientRect().bottom<$('.hand .card').getBoundingClientRect().top);
      const card=await page.locator('.hand .card').first().boundingBox();
      await page.mouse.move(3,3);
      await page.mouse.move(card.x+card.width/2,card.y+card.height/2);
      await page.waitForSelector('#closeup:not([hidden])',{timeout:2000}).catch(()=>assert.fail('the hand does not respond after turn '+turn));
      await page.mouse.click(card.x+card.width/2,card.y+card.height/2);
      await page.waitForSelector('dialog[open] .inspect');
      await page.keyboard.press('Escape');
      await resize(page,744,1133);
      await page.waitForFunction(()=>$('.hand').inert,null,{timeout:2000}).catch(()=>assert.fail('not covered again after turn '+turn));
    }
    await leave(page);
  }
},'Large windows: whole cards, tags, Life, arrows, tray, dock, open list, full hands and result at '+LARGE.map(s=>s.join('x')).join(', ')+', in both layouts; DON!! tags at 1512x982; a turned tablet.')
  .catch(error=>{console.error(error);process.exitCode=1;});
