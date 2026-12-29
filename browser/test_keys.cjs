// The table played from the keyboard, on the night sea and in Flat view: the numbered moves, the gold button, E, M, the arrow
// keys, and when no key does anything. test_watch.cjs has the keys of a replay.
const assert=require('node:assert/strict');
const {run}=require('./choices_harness.cjs');

const focused=page=>page.evaluate(()=>{const n=/** @type {HTMLElement} */(document.activeElement);return n===document.body?'BODY':n.dataset.card||n.id||n.className||n.tagName;});
const text=page=>page.evaluate(()=>$('#question p')?.textContent);
// Runs in the page: the player's cards from left to right, as they stand.
const line=(page,where)=>page.evaluate(where=>[...document.querySelectorAll(where)].sort((a,b)=>a.getBoundingClientRect().left-b.getBoundingClientRect().left).map(n=>n.dataset.card),where);
// Every command the page sends to the table from now on.
function commands(page){
  const sent=[];
  page.on('request',r=>{if(r.url().endsWith('/table')&&r.method()==='POST')sent.push(r.postDataJSON());});
  return sent;
}
const quiet=async(page,sent,what)=>{
  await page.waitForTimeout(150);
  assert.deepEqual(sent.map(c=>c.op),[],what);
};

run(async({view,reach,ready,leave,sent,url})=>{
  // Numbers: the first nine moves of the open list wear one, the gold button does not, and a key makes that move once.
  {
    const {page,ask}=await reach('main');
    const marks=await page.$$eval('.moves .move',n=>n.map(b=>[b.dataset.key,b.getAttribute('aria-keyshortcuts'),getComputedStyle(b,'::before').content]));
    assert(marks.length>9);
    marks.forEach(([key,shortcut,drawn],i)=>assert.deepEqual([key,shortcut,/^"\d"/.test(drawn)],i<9?[String(i+1),String(i+1),true]:[undefined,null,false],'move '+(i+1)));
    assert.equal(await page.locator('.actions>.gold[data-key]').count(),0);
    assert(await page.evaluate(()=>[...document.querySelectorAll('.moves .move[data-key]')].every(b=>b.scrollWidth<=b.clientWidth+1)),'the number leaves the words their room');
    const second=await page.$eval('.moves [data-key="2"]',b=>+b.dataset.move);
    const heard=commands(page);
    const reply=await sent(page,async()=>{await page.keyboard.down('2');await page.keyboard.down('2');await page.keyboard.down('2');});
    assert(reply.ok&&reply.choice===second);
    await ready(page);
    await page.keyboard.down('2');
    await page.keyboard.up('2');
    assert.equal(heard.filter(c=>c.op==='move').length,1,'a held key makes one move');
    // M belongs to a list that is tucked away. This one stands beside the table and stays.
    await page.keyboard.press('m');
    assert(await page.isVisible('aside .moves'));
    // With a modifier a key is the browser's or the system's.
    heard.length=0;
    for(const key of ['Control+e','Alt+1','Meta+Enter'])await page.keyboard.press(key);
    await quiet(page,heard,'a key with a modifier');
    // Enter presses the gold button. Something was done in this turn, but the Leader's ability is left, so that is asked.
    const end=await page.evaluate(()=>[match.untouched,match.ask.choices.find(c=>c.do==='end_turn').n]);
    assert.equal(end[0],undefined);
    await page.keyboard.press('Enter');
    await page.waitForSelector('#question');
    assert.match(await text(page),/^End your turn\? You can still use the abilities of .+ and .+\.$/);
    const ended=await sent(page,()=>page.click('#question .gold'));
    assert(ended.ok&&ended.choice===end[1]);
    await leave(page);
    assert(ask.choices.length>9);
  }
  // E and Enter end a turn as the button does, with its question while nothing was done in it.
  {
    const {page}=await reach('first');
    const heard=commands(page);
    for(const key of ['e','E','Enter',' ']){
      await page.keyboard.press(key);
      await page.waitForSelector('#question');
      assert.equal(await text(page),'End your turn? You have not made a move this turn.');
      // The question has the keyboard to itself.
      for(const other of ['1','m','e'])await page.keyboard.press(other);
      await page.keyboard.press('Escape');
      await page.waitForSelector('#question',{state:'detached'});
    }
    await quiet(page,heard,'nothing was agreed to');
    await page.keyboard.press('e');
    await page.waitForSelector('#question');
    const reply=await sent(page,()=>page.click('#question .gold'));
    assert(reply.ok);
    assert.equal(await page.evaluate(n=>match.settings.deck&&n,reply.choice),reply.choice);
    await leave(page);
  }
  // Tucked away: M opens and closes the list, a number counts only while it is open, and Enter goes on with the gold button.
  {
    const {page}=await reach('main',{prefs:{view,moves:'tucked'}});
    const heard=commands(page);
    assert(await page.isHidden('#moveList'));
    await page.keyboard.press('1');
    await quiet(page,heard,'a list out of sight');
    await page.keyboard.press('m');
    assert(await page.isVisible('#moveList'));
    assert.equal(await focused(page),'moveList');
    await page.keyboard.press('m');
    assert(await page.isHidden('#moveList'));
    assert.equal(await focused(page),'BODY');
    await page.keyboard.press('M');
    await page.keyboard.press('Escape');
    assert(await page.isHidden('#moveList'),'Escape closes it as before');
    await page.keyboard.press('m');
    const first=await page.$eval('#moveList [data-key="1"]',b=>+b.dataset.move);
    const reply=await sent(page,()=>page.keyboard.press('1'));
    assert(reply.ok&&reply.choice===first);
    await ready(page);
    assert(await page.isHidden('#moveList'));
    assert.equal(await focused(page),'BODY');
    // A button the mouse pressed is not pressed again by Enter: that is the gold one's key.
    await page.click('[data-list=show]');
    await page.click('.closeList');
    const end=await page.evaluate(()=>match.ask.choices.find(c=>c.do==='end_turn').n);
    await page.keyboard.press('Enter');
    await page.waitForSelector('#question');
    const ended=await sent(page,()=>page.click('#question .gold'));
    assert(ended.ok&&ended.choice===end);
    await leave(page);
  }
  // The arrows go from card to card with the focus ring, Enter opens a card, and its moves have numbers of their own.
  {
    const {page}=await reach('main');
    const board=await line(page,'.you .board .card'), hand=await line(page,'.hand .card');
    assert(board.length>2&&hand.length>1);
    await page.keyboard.press('ArrowRight');
    const start=await focused(page);
    assert([...board,...hand].includes(start));
    assert(await page.evaluate(()=>document.activeElement.classList.contains('legal')),'the first press goes to a card that has a move');
    assert(await page.evaluate(()=>{const s=getComputedStyle(document.activeElement);return s.outlineStyle==='solid'&&parseFloat(s.outlineWidth)>=2;}),'with the ring');
    while((await focused(page))!==hand[0])await page.keyboard.press('ArrowLeft');
    await page.keyboard.press('ArrowLeft');
    assert.equal(await focused(page),hand[0],'the row ends there');
    for(const id of hand.slice(1)){await page.keyboard.press('ArrowRight');assert.equal(await focused(page),id);}
    await page.keyboard.press('ArrowUp');
    assert(board.includes(await focused(page)));
    while((await focused(page))!==board[0])await page.keyboard.press('ArrowLeft');
    for(const id of board.slice(1)){await page.keyboard.press('ArrowRight');assert.equal(await focused(page),id);}
    await page.keyboard.press('ArrowDown');
    assert(hand.includes(await focused(page)));
    // The Leader has moves of its own here.
    const leader=await page.$eval('.you .leader',n=>n.dataset.card);
    await page.keyboard.press('ArrowUp');
    while((await focused(page))!==board[0])await page.keyboard.press('ArrowLeft');
    while((await focused(page))!==leader)await page.keyboard.press('ArrowRight');
    const heard=commands(page);
    await page.keyboard.press('Enter');
    await page.waitForSelector('dialog[open] .inspect');
    const moves=await page.$$eval('.inspect .move',n=>n.map(b=>[b.dataset.key,+b.dataset.move]));
    assert(moves.length&&moves.every(([key],i)=>key===(i<9?String(i+1):undefined)));
    for(const key of ['e','m','ArrowLeft'])await page.keyboard.press(key);
    await quiet(page,heard,'only numbers count on an open card');
    await page.keyboard.press('Escape');
    assert.equal(await focused(page),leader,'the card has the focus again');
    // The computer's steps or another window draw the table anew: the keyboard stays on its card.
    await page.evaluate(()=>render());
    assert.equal(await focused(page),leader);
    await page.keyboard.press(' ');
    await page.waitForSelector('dialog[open] .inspect');
    const reply=await sent(page,()=>page.keyboard.press('1'));
    assert(reply.ok&&reply.choice===moves[0][1]);
    await ready(page);
    assert.equal(await focused(page),'BODY','a move of the player ends the stay on the card');
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('Escape');
    assert.equal(await focused(page),'BODY','Escape leaves the card');
    // Fields keep their keys: a text field on the page, and any dialog that has one.
    heard.length=0;
    await page.evaluate(()=>{const field=document.createElement('input');field.id='typed';document.body.append(field);field.focus();});
    await page.keyboard.type('1 em');
    await page.keyboard.press('Enter');
    assert.equal(await page.inputValue('#typed'),'1 em');
    await page.evaluate(()=>$('#typed').remove());
    await page.click('#preferences');
    await page.focus('#closeDialog');
    for(const key of ['1','e','m','ArrowRight'])await page.keyboard.press(key);
    await page.click('dialog [data-report]');
    await page.keyboard.type('e 1 m');
    assert.equal(await page.inputValue('#reportText'),'e 1 m');
    assert.equal(await page.locator('#question').count(),0);
    await page.click('#closeDialog');
    await quiet(page,heard,'a field or its dialog');
    // How to play lists the keys, on the table and on its own page.
    await page.click('#help');
    await page.click('[data-guide=keys]');
    assert.equal(await page.getAttribute('[data-guide=keys]','aria-pressed'),'true');
    const keys=await page.$$eval('#lesson dt',n=>n.map(d=>d.textContent));
    assert.deepEqual(keys,['1 to 9','Enter or Space','E','Z','M','Arrow keys','Esc','Left, Right and Space']);
    await page.click('[data-guide="1"]');
    assert.match(await page.textContent('#lesson'),/Power up/);
    await page.click('#closeDialog');
    await page.goto(url+'#guide');
    await page.click('[data-lesson=keys]');
    assert.equal(await page.locator('.reader .keys kbd').count(),12);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    // On another page the table's keys are not heard.
    await page.click('[data-lesson="0"]');
    for(const key of ['e','1','m'])await page.keyboard.press(key);
    await quiet(page,heard,'away from the table');
    await leave(page);
  }
  // Enter and Space let an attack through, and Confirm is the gold button of a pick: it counts once the pick is whole.
  for(const key of ['Enter',' ']){
    const {page,ask}=await reach('block');
    const pass=ask.choices.find(c=>c.do==='no_block').n;
    const reply=await sent(page,()=>page.keyboard.press(key));
    assert(reply.ok&&reply.choice===pass);
    await leave(page);
  }
  {
    const {page}=await reach('hand');
    const heard=commands(page);
    await page.keyboard.press('Enter');
    await quiet(page,heard,'Confirm waits for the picks');
    await page.locator('.hand [data-choose]').nth(0).click();
    await page.locator('.hand [data-choose]').nth(1).click();
    const reply=await sent(page,()=>page.keyboard.press('Enter'));
    assert(reply.ok);
    await leave(page);
  }
  // The opening hand: the arrows read it and Enter keeps it.
  {
    const {page}=await reach('first');
    await page.evaluate(()=>update({op:'new',deck:'ST-01',opponent:'ST-02',first:'you',level:'fast',seed:11}));
    await page.waitForSelector('.fan');
    await ready(page);
    const fan=await line(page,'.fan .card');
    await page.keyboard.press('ArrowRight');
    assert.equal(await focused(page),fan[0]);
    await page.keyboard.press('ArrowRight');
    assert.equal(await focused(page),fan[1]);
    await page.keyboard.press('Escape');
    const reply=await sent(page,()=>page.keyboard.press('Enter'));
    assert.equal(await page.evaluate(()=>match.view.you.hand.length)>=5&&reply.ok,true);
    await leave(page);
  }
},'the moves by number, the gold button, E, M and the arrow keys, and no key in a field, a question or on another page.');
