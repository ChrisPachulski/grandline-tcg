// Three seams a player meets in a match: the mint ring belongs to cards with a move of their own, the opponent has one name
// everywhere, and an Activate in the move list says what it does. (A private table's shared address: test_friends.cjs.)
const assert=require('node:assert/strict');
const path=require('node:path');
const {run,tuck}=require('./choices_harness.cjs');

const shot=(page,name)=>process.env.GL_SHOTS_DIR&&page.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.png')});
// How a card of yours looks and answers to the pointer.
const looks=(page,id)=>page.evaluate(id=>{
  const node=$('.you .board [data-card="'+id+'"]'),style=getComputedStyle(node);
  return {ring:node.classList.contains('legal')&&style.boxShadow!=='none',cursor:style.cursor,rested:!!node.querySelector('.rest')};
},id);
const middle=async(page,selector)=>{const b=await page.locator(selector).first().boundingBox();return [b.x+b.width/2,b.y+b.height/2];};

run(async({reach,ready,sent,resize,leave})=>{
  // With DON!! active: Chopper attacks and is rested with no move left, the others can still attack.
  {
    const {page,ask}=await reach('main');
    const own=id=>c=>c.card===id&&c.do!=='give_don';
    const attack=ask.choices.find(m=>m.do==='attack'&&!ask.choices.some(o=>o.do==='activate_effect'&&o.card===m.card)), spent=attack.card;
    assert.deepEqual(await looks(page,spent),{ring:true,cursor:'grab',rested:false},'an attacker is ringed and grabbable');
    await sent(page,()=>page.evaluate(n=>{update({op:'move',choice:n});},attack.n));
    await page.waitForFunction(()=>!busy&&match.ask.kind==='main'&&!$('#game').inert);
    const state=await page.evaluate(()=>({choices:match.ask.choices,don:match.view.you.don_active,
      board:[match.view.you.leader,...match.view.you.character_area].map(c=>c.id),hand:match.view.you.hand.map(c=>c.id)}));
    assert(state.don>1&&!state.choices.some(own(spent))&&state.choices.some(m=>m.do==='give_don'&&m.card===spent));
    assert.deepEqual(await looks(page,spent),{ring:false,cursor:'pointer',rested:true},'a card that can only receive DON!! is plain');
    for(const id of state.board.filter(id=>id!==spent)){
      assert(state.choices.some(own(id)));
      assert.deepEqual(await looks(page,id),{ring:true,cursor:'grab',rested:false});
    }
    // Hand cards as before: ringed while they can be played.
    assert.deepEqual(await page.locator('.hand .card').evaluateAll(n=>n.map(c=>c.classList.contains('legal'))),
      state.hand.map(id=>state.choices.some(m=>m.card===id)));
    await shot(page,'seams-ring-1512x982');
    // The stack still marks every recipient, dragged or pressed, by mouse and by keyboard.
    const recipients=state.choices.filter(m=>m.do==='give_don').map(m=>m.card).sort();
    const marked=()=>page.locator('.aim').evaluateAll(n=>n.map(c=>+c.dataset.card).sort());
    const from=await middle(page,'#don');
    await page.mouse.move(...from);await page.mouse.down();await page.mouse.move(from[0]-60,from[1],{steps:4});
    assert.deepEqual(await marked(),recipients,'dragging the stack');
    await page.keyboard.press('Escape');await page.mouse.up();
    await page.focus('#don');await page.keyboard.press('Enter');
    assert.deepEqual(await marked(),recipients,'pressing the stack');
    await page.focus('.you .board [data-card="'+spent+'"]');
    let reply=await sent(page,()=>page.keyboard.press('Enter'));
    assert.deepEqual([reply.ok,reply.choice],[true,state.choices.find(m=>m.do==='give_don'&&m.card===spent).n],'keyboard, from the stack');
    await ready(page);
    // The card's own dialog, by keyboard; then the follow-up buttons under it.
    const plus=page.locator('dialog[open] [data-action=give_don]');
    await page.focus('.you .board [data-card="'+spent+'"]');await page.keyboard.press('Enter');
    assert.equal(await plus.count(),1);
    await plus.focus();
    reply=await sent(page,()=>page.keyboard.press('Enter'));
    assert(reply.ok);
    await ready(page);
    assert.deepEqual(await page.locator('.gifted:has([data-card="'+spent+'"]) .moreDon button').allTextContents(),['+1 DON!!','All']);
    assert((await sent(page,()=>page.click('[data-give=one]'))).ok);
    await ready(page);
    assert.equal(await page.evaluate(id=>match.view.you.character_area.find(c=>c.id===id).don.length,spent),3);
    // Tucked away, the gift is still reached through the card, so the list stays closed.
    await tuck(page);
    assert(await page.isHidden('#moveList'));
    assert.equal((await looks(page,spent)).ring,false);
    await page.click('.you .board [data-card="'+spent+'"]');
    assert((await sent(page,()=>plus.click())).ok);
    await leave(page);
    console.log('Ring and pointer: '+(state.board.length-1)+' cards with a move, one that can only receive DON!!; stack, keyboard, dialog and follow-up give it.');
  }

  // The guided first game points at one move at a time: its card is ringed even when the step is to give it a DON!!, and no other.
  {
    const {page}=await reach('first');
    await page.evaluate(()=>update({op:'new',mode:'guided'}));
    const gifts=[];
    let steps=0;
    for(;;){
      await page.waitForFunction(()=>!busy&&(match.ask.kind!=='waiting'||match.view.result),null,{timeout:20000});
      const step=await page.evaluate(()=>match.view.result?null:({lesson:match.ask.lesson,move:match.ask.choices[0],count:match.ask.choices.length,
        board:[...document.querySelectorAll('.you .board .card')].map(n=>({id:+(/** @type {HTMLElement} */(n)).dataset.card,
          ring:n.classList.contains('legal')&&getComputedStyle(n).boxShadow!=='none',cursor:getComputedStyle(n).cursor}))}));
      if(!step)break;
      assert(++steps<80);
      assert.deepEqual([step.lesson,step.count],[steps,1]);
      const {move}=step, gift=move.do==='give_don', named=[move.card,...(move.cards||[])];
      for(const {id,ring,cursor} of step.board){
        assert.equal(ring,named.includes(id),'lesson '+steps+', '+move.do+': card '+id);
        // Nothing is dragged from a card that takes a DON!!, so only its ring says it is meant.
        if(!ring||gift)assert.equal(cursor,'pointer','lesson '+steps+': card '+id);
      }
      if(gift){
        assert(step.board.some(c=>c.ring)&&step.board.some(c=>!c.ring));
        gifts.push(steps);
        await shot(page,'seams-lesson-'+steps+'-1512x982');
      }
      await page.evaluate(()=>update({op:'move',choice:match.ask.choices[0].n}));
    }
    assert.deepEqual(gifts,[36,50]);
    await leave(page);
    console.log('Lesson: '+steps+' steps, each ringing only the card it names; DON!! steps '+gifts.join(' and ')+' included.');
  }

  // One name for the opponent: board, centre line, log, dock and Trash.
  {
    const {page}=await reach('first');
    const names=[];
    for(const style of ['pressure','control','guard','']){
      await page.evaluate(async style=>{
        await update({op:'new',deck:'ST-01',opponent:'ST-02',mode:'bot',level:'fast',seed:21,first:'ai',...(style?{style}:{})});
        while(match.view.turn<4&&!match.view.result){
          while(busy||match.ask.kind==='waiting')await new Promise(done=>setTimeout(done,20));
          const {choices}=match.ask;
          await update({op:'move',choice:(choices.find(closing)||choices[0]).n});
        }
        while(busy||match.ask.kind==='waiting')await new Promise(done=>setTimeout(done,20));
      },style);
      const name=(await page.textContent('.opponent .stats strong')).trim(), log=await page.evaluate(()=>match.history);
      names.push(name);
      assert(log.some(l=>l.startsWith(name+' ')),name+' acts in the log: '+log.join(' | '));
      assert(log.some(l=>l.endsWith(' · '+name+'’s turn')),name+' has turns in the log');
      const others=['Rin','Mako','Nori','Computer','Opponent','AI'].filter(n=>n!==name);
      assert.deepEqual(log.filter(l=>others.some(n=>new RegExp('\\b'+n+'\\b').test(l))),[],'no second name beside '+name);
      await page.click('[data-trash=opponent]');
      assert.equal(await page.textContent('#title'),name+'’s trash');
      if(style==='pressure')await shot(page,'seams-trash-1512x982');
      await page.click('#closeDialog');
      await page.click('[data-trash=you]');
      assert.equal(await page.textContent('#title'),'Your trash');
      await page.click('#closeDialog');
    }
    assert.deepEqual(names,['Rin','Mako','Nori','Computer']);
    await tuck(page);
    assert.equal(await page.textContent('.dock .newest'),await page.evaluate(()=>match.history.at(-1)));
    // Against a person the board and the Trash use the captain's name, spelt as they spell it (rooms.py: test_words.py).
    for(const [other,name] of [['driftwood','driftwood'],['<b>Io</b>','<b>Io</b>'],['Reef','Opponent'],['YOU','Opponent']]){
      await page.evaluate(other=>{match.players=[{name:'Reef'},{name:other}];render();},other);
      assert.equal((await page.textContent('.opponent .stats strong')).trim(),name);
      await page.click('[data-trash=opponent]');
      assert.equal(await page.textContent('#title'),name+'’s trash');
      await page.click('#closeDialog');
    }
    await page.evaluate(()=>{delete match.players;render();});
    await leave(page);
    console.log('One name on the board, in the log and over the Trash: '+names.join(', ')+'.');
  }

  // What an Activate does, wherever the move list uses its short labels.
  {
    const {page,ask}=await reach('main');
    const luffy=ask.choices.find(m=>m.do==='activate_effect'&&m.number==='ST01-001');
    assert(luffy.text.endsWith('Give this Leader or 1 of your Characters up to 1 rested DON!! card.'));
    const labels=()=>page.locator('aside .moves .move').evaluateAll(nodes=>nodes.map(b=>{
      const text=b.querySelector('.ability'),line=text&&parseFloat(getComputedStyle(text).lineHeight);
      return {n:+b.dataset.move,text:/** @type {HTMLElement} */(b.querySelector('.short')).innerText.replace(/\s+/g,' ').trim(),high:b.offsetHeight,
        lines:text?Math.round(text.clientHeight/line):0,inside:b.scrollWidth<=b.clientWidth+1&&b.scrollHeight<=b.clientHeight+1};
    }));
    const check=async where=>{
      const {choices,named}=await page.evaluate(()=>({choices:match.ask.choices,
        named:Object.fromEntries(match.ask.choices.filter(m=>m.card).map(m=>[m.n,info(lookup(m.card)).name+' #'+m.card]))}));
      const shown=await labels();
      for(const {n,text,high,lines,inside} of shown){
        const m=choices.find(c=>c.n===n);
        assert(high>=40&&inside,where+': '+text+' is '+high+'px');
        if(m.do==='activate_effect'){
          assert.equal(text,'Activate '+named[n]+' '+m.text.replace(/^(\[[^\]]+\] )+/,'')+(await page.evaluate(n=>idleGift(match.ask.choices.find(c=>c.n===n)),n)?' No rested DON!! to give yet':''),where);
          assert(lines===1||lines===2,where+': '+lines+' lines');
        }else if(m.do==='play_card')assert.equal(text,'Play · '+m.cost+' DON!! '+named[n],where);
        else if(m.do==='give_don')assert.equal(text,'+1 DON!! '+named[n],where);
        else assert(text.startsWith('Attack '+named[n]+' → '),where+': '+text);
      }
      const acts=shown.filter(s=>s.text.startsWith('Activate '));
      assert.equal(new Set(acts.map(s=>s.text)).size,acts.length,where+': two abilities read the same');
      // The list still scrolls to its last move.
      const reached=await page.evaluate(()=>{
        const list=$('aside .moves'),last=/** @type {HTMLElement} */(list.lastElementChild),taller=list.scrollHeight>list.clientHeight;
        list.scrollTop=list.scrollHeight;
        const fits=last.getBoundingClientRect().bottom<=list.getBoundingClientRect().bottom+1;
        list.scrollTop=0;
        return taller&&fits;
      });
      assert(reached,where+' scrolls');
      return acts.length;
    };
    const SIZES=[[390,844],[844,390],[667,320],[1512,982]];
    for(const two of [false,true]){
      if(two)await page.evaluate(n=>{
        const first=match.ask.choices.find(m=>m.n===n);
        match.ask.choices.push({...first,n:match.ask.choices.length,effect:'ST01-001#2',
          text:'[Activate: Main] [Once Per Turn] You may trash 1 card from your hand: Draw 2 cards, and this Leader gains +1000 power during this turn.'});
        render();
      },luffy.n);
      for(const [width,height] of SIZES){
        await resize(page,width,height);
        assert.equal(await check((two?'two abilities':'main')+' at '+width+'x'+height),two?3:2);
      }
    }
    await resize(page,844,390);
    await tuck(page);
    await page.click('[data-list=show]');
    assert.equal(await check('the Moves sheet at 844x390'),3);
    await shot(page,'seams-sheet-844x390');
    await leave(page);
    console.log('Activate labels say what they do at '+SIZES.length+' sizes and in the Moves sheet, at most two lines, and the list scrolls.');
  }
},'Ring, opponent name and Activate labels passed.').catch(e=>{console.error(e);process.exitCode=1;});
