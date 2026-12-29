// Moments of a whole match where a player could not tell what was asked or what an answer would do: each is reached on a real
// table and read off the page, with the move list beside the table and tucked away.
const assert=require('node:assert/strict');
const {run,tuck}=require('./choices_harness.cjs');

const text=(page,selector)=>page.locator(selector).first().innerText().then(t=>t.replace(/\s+/g,' ').trim());
const both=async(page,check)=>{await check('.actions');await tuck(page);await check('.dock');};

run(async ({reach,ready,leave,sent,resize})=>{
  {
    const {page,ask,view}=await reach('sixth');
    assert.deepEqual([ask.purpose,view.you.character_area.length],['trash_for_sixth',5]);
    const coming=await page.evaluate(()=>info(match.ask.source).name);
    // Every small picture of the panel is whole.
    const cut=()=>page.evaluate(()=>{const list=$('.moves').getBoundingClientRect(),cards=[...document.querySelectorAll('.choices .card')].map(c=>c.getBoundingClientRect());
      return [cards.length,cards.filter(c=>c.left<list.left-.5||c.right>list.right+.5).length,$('.choices').scrollWidth>$('.choices').clientWidth+1];});
    for(const [w,h] of [[1512,982],[1280,800],[844,390],[390,844],[1512,982]]){
      await resize(page,w,h);
      assert.deepEqual(await cut(),[5,0,false],w+'x'+h);
    }
    await both(page,async where=>{
      assert.equal(await text(page,where+' h2'),'Trash one');
      assert((await text(page,where)).includes('Your Character area is full. Choose 1 Character to trash to make room for '+coming+'.'),where);
    });
    await leave(page);
  }
  {
    const {page,ask,view}=await reach('crowded');
    assert.deepEqual([ask.kind,view.you.character_area.length],['trigger',5]);
    const name=await page.evaluate(()=>info(match.ask.card).name);
    assert((await text(page,'.tray header')).includes('Your Character area is full: to play '+name+' you must trash one of yours.'));
    await leave(page);
  }
  {
    const {page,ask}=await reach('trigger');
    assert(!(await text(page,'.tray header')).includes('is full'),'room is left');
    const skip=ask.choices.find(c=>c.do==='skip_trigger').n, words='Do not use: add it to your hand';
    assert.equal(await text(page,'.tray [data-answer="'+skip+'"]'),words);
    assert.equal(await text(page,'.actions [data-move="'+skip+'"]'),words);
    const {ok,body}=await sent(page,()=>page.click('.tray [data-answer="'+skip+'"]'));
    assert(ok&&body.view.you.hand.some(c=>c.id===ask.card.id),'and there it goes');
    await leave(page);
  }
  {
    const {page,ask}=await reach('search');
    assert(ask.options.length&&ask.options.every(c=>c.number==='ST03-012'&&c.zone==='deck'&&c.searched));
    assert.equal(await page.locator('.tray .sleeved').count(),0);
    assert.deepEqual(await page.locator('.tray .card img').evaluateAll(n=>n.map(i=>i.alt)),ask.options.map(()=>'Pacifista'));
    await leave(page);
  }
  {
    const {page,ask}=await reach('number');
    assert.deepEqual([ask.kind,ask.purpose],['pick_number','don_give']);
    await both(page,async place=>{
      const where=place==='.dock'?'.question':place;  // with the list tucked away it is asked beside its card
      assert.equal(await text(page,where+' h2'),'DON!! to give');
      assert.deepEqual(await page.locator(where+' [data-action=pick_number]').allInnerTexts(),['Give 2 DON!!','Give 1 DON!!']);
    });
    // Brook's text is the question: the line under it says what happened before.
    const [asked,newest,last]=[await text(page,'.dock .asked'),await text(page,'.dock .newest'),await page.evaluate(()=>match.history.at(-1))];
    assert(asked.includes('Give up to 2 rested DON!! cards')&&last.includes('Give up to 2 rested DON!! cards')&&!newest.includes('Give up to'),newest);
    assert(!/Number \d/.test(await page.innerText('main')));
    // The other counts say what they count, too.
    assert.deepEqual(await page.evaluate(()=>[['don_add',2],['don_add',0],['draw',1],['mill',2],['to_life',1],['look',1],['cost',3],['life',1],['new_reason',4]]
      .map(([purpose,value])=>said({do:'pick_number',value},{kind:'pick_number',purpose,text:''}))),
      ['Add 2 DON!!','Add no DON!!','Draw 1 card','Trash 2 cards from the deck','Add 1 card to Life','Look at 1 card','Cost 3','Take 1 Life card','Choose 4']);
    assert.equal(await page.evaluate(()=>said({do:'pick_number',value:1},{purpose:'life',text:'Trash up to 1 card from the top of your opponent\'s Life cards.'})),'Trash 1 Life card');
    await leave(page);
  }
  {
    const {page}=await reach('main');
    const rows=()=>page.locator('.moves .move').evaluateAll(n=>n.map(b=>b.dataset.action));
    const ordered=async()=>{const kinds=await rows(), first=kinds.indexOf('give_don');
      assert(first>0&&kinds.includes('attack')&&kinds.slice(first).every(k=>k==='give_don'),kinds.join());};
    const foot=()=>page.evaluate(()=>{const m=$('.moves');return [m.scrollHeight-m.clientHeight-m.scrollTop>4,m.classList.contains('more'),getComputedStyle(m).maskImage!=='none'];});
    await resize(page,1512,900);
    await ordered();
    assert.deepEqual(await foot(),[true,true,true],'more rows lie below');
    await page.evaluate(()=>{$('.moves').scrollTop=1e4;});
    await page.waitForFunction(()=>!$('.moves').classList.contains('more'));
    assert.deepEqual(await foot(),[false,false,false],'the last row is whole');
    await tuck(page);
    await page.click('[data-list=show]');
    await ordered();
    assert.equal(await page.locator('.dock .gold').innerText(),'End your turn');
    await leave(page);
  }
  for(const [name,words] of [['don','Choose 1'],['rivals','Choose 0–2']]){
    const {page}=await reach(name);
    const where=name==='don'?'.tray header':'.actions';
    assert.equal(await text(page,where+' .amount'),words);
    for(const width of [1512,1100,844,390]){
      await resize(page,width,width===390?844:width===844?390:900);
      assert.equal(await page.locator(where+' .amount').first().evaluate(n=>n.getClientRects().length),1,name+' at '+width);
    }
    await leave(page);
  }
  {
    const {page}=await reach('lost');
    await page.evaluate(()=>update({op:'move',choice:match.ask.choices.at(-1).n}));
    await ready(page);
    assert(await page.evaluate(()=>!!match.view.result));
    assert.match(await text(page,'.finish p'),/^Turn \d+ · Your Leader was hit with no Life left$/);
    assert.deepEqual(await page.evaluate(()=>['life','deck_out','concession','effect'].map(reason=>resultWords({reason,winner:1},1,'Rin'))),
      ['Rin’s Leader was hit with no Life left','Rin’s deck ran out of cards','Rin conceded','A card’s effect ended the match']);
    await leave(page);
  }
  {
    const {page,view}=await reach('first');
    const stage=view.you.hand.find(c=>c.category==='stage'), person=view.you.hand.find(c=>c.category==='character');
    await page.click('.hand [data-card="'+stage.id+'"]');
    assert.equal(await text(page,'dialog .inspect strong'),'Cost 2');
    await page.click('#closeDialog');
    await page.click('.hand [data-card="'+person.id+'"]');
    assert.match(await text(page,'dialog .inspect strong'),/^Cost \d+ · Power \d+ · Counter \d+$/);
    await page.click('#closeDialog');
    await page.click('#preferences');
    assert.equal(await text(page,'#title'),'Table settings');
    assert.deepEqual((await page.locator('dialog h3').allInnerTexts()).map(t=>t.trim()),['Motion','Layout','Sound']);
    await leave(page);
  }
  // A card still back side out in the opening deal shows its back, not its own face mirrored.
  {
    const {page}=await reach('first',{reducedMotion:'no-preference'});
    await page.evaluate(()=>{
      const look=()=>{
        const flight=document.getAnimations().find(a=>a.effect instanceof KeyframeEffect && String(a.effect.getKeyframes()[0]?.transform).includes('rotateY(180deg)'));
        if(!flight)return requestAnimationFrame(look);
        const {delay,duration}=flight.effect.getTiming();
        flight.pause();flight.currentTime=delay+duration*.09;window.held=flight.effect.target;
      };
      look();
      update({op:'new',deck:'ST-01',opponent:'ST-02',level:'fast',first:'you',seed:11});
    });
    await page.waitForFunction(()=>window.held);
    const seen=await page.evaluate(()=>{
      const r=held.getBoundingClientRect();
      // The table is inert while cards fly, and inert things cannot be hit.
      for(let n=held;n;n=n.parentElement)n.inert=false;
      for(const n of [held,...held.querySelectorAll('img,.cardBack')])n.style.pointerEvents='auto';
      const hit=document.elementsFromPoint(Math.min(r.x+r.width/2,innerWidth-4),r.y+r.height/2);
      return [new DOMMatrix(getComputedStyle(held).transform).m33<0,hit.some(n=>n.matches('.cardBack')&&held.contains(n)),hit.some(n=>n.matches('img')&&held.contains(n))];
    });
    assert.deepEqual(seen,[true,true,false],'turned away, back showing, face not');
    await page.evaluate(()=>{for(const a of held.getAnimations())a.play();});
    await leave(page);
  }
},'The moments that left a player guessing say what they ask.').catch(error=>{console.error(error);process.exitCode=1;});
