// The move list tucked away: how many cards to choose is whole in the dock, however long the card's text beside it is.
const assert=require('node:assert/strict');
const {run,docked,tuck}=require('./choices_harness.cjs');

// Each window, the lines the dock leaves for the text of a decision, and how many with the tray put away.
const ROOMS=[[1512,982,4,2],[1440,900,4,2],[1280,800,2,2],[1024,768,2,2],[900,740,2,1],[932,430,1,1],[844,390,1,1],[667,375,1,1],[667,320,1,1]];
const LONG='[On Play] You may trash 1 card from your hand: '+
  'Look at 5 cards from the top of your deck; reveal up to 1 Character card with a cost of 5 or less and add it to your hand. '.repeat(3);

// Runs in the page: what keeps the count, up to the end of its sentence, from being read in full.
function unread([words,lines]){
  const asked=$('.dock .asked'), amount=asked?.querySelector('.amount');
  if(!amount)return ['no count in the dock'];
  const p=asked.getBoundingClientRect(), d=$('.dock').getBoundingClientRect(), style=getComputedStyle(asked);
  const problems=[], range=document.createRange(), after=amount.nextSibling;
  range.setStartBefore(amount);
  range.setEnd(after,after.data.indexOf('.')+1);
  if(range.toString()!==words)problems.push('it says '+range);
  if(style.webkitLineClamp!==String(lines))problems.push(style.webkitLineClamp+' lines');
  if(asked.scrollHeight<=asked.clientHeight)problems.push('the text is not cut, so this shows nothing');
  if(!p.height||p.top<d.top||p.bottom>d.bottom)problems.push('the text leaves the dock');
  for(const r of range.getClientRects()){
    // The last line ends in an ellipsis, which takes the place of what stands there.
    const right=r.bottom>p.bottom-parseFloat(style.lineHeight)/2?p.right-parseFloat(style.fontSize):p.right;
    if(r.top<p.top-1||r.bottom>p.bottom+1||r.left<p.left-1||r.right>right+1)
      problems.push('"'+words+'" is clipped: '+[r.left,r.top,r.right,r.bottom].map(Math.round)+' in '+[p.left,p.top,right,p.bottom].map(Math.round));
  }
  return problems;
}

run(async ({reach,leave,resize,tidy})=>{
  let checked=0;
  // One of your cards, up to two of theirs, two from the hand, and one or two of the cards in the tray.
  for(const [name,count] of [['leader','Choose 0–1'],['rivals','Choose 0–2'],['hand','Choose 2'],['looked','Choose 0–1'],['hidden','Choose 2']]){
    const {page}=await reach(name);
    await tuck(page);
    const tray=await page.locator('.tray').count()>0;
    for(const paying of [false,true]){
      const words=count+(paying?' to pay the cost.':'.');
      await page.evaluate(([text,paying])=>{match.ask.text=text;match.ask.paying_cost=paying;render();},[LONG,paying]);
      const whole=(label,lines)=>tidy({evaluate:check=>page.evaluate(check,[words,lines]),waitForTimeout:ms=>page.waitForTimeout(ms)},label,unread);
      for(const [w,h,lines,away] of ROOMS){
        await resize(page,w,h);
        const label=name+', "'+words+'" at '+w+'x'+h;
        // On a phone the open tray lies over the dock and has the count itself.
        if(!tray||h>620){await whole(label,lines);checked++;}
        if(tray){
          await page.click('[data-tray=hide]');
          // On a phone the text of a pick of several stands in the heading's place then, on two lines.
          await whole(label+', tray put away',h<=620&&name==='hidden'?2:away);
          checked++;
        }
        await tidy(page,label,docked);
        if(tray)await page.click('.dock [data-tray=show]');
      }
    }
    await leave(page);
  }
  // The panel keeps its order, the card's text and then the count, and a sixth Character its one sentence.
  {
    const {page,ask}=await reach('hand');
    assert((await page.textContent('aside .moves>p')).endsWith(ask.text+' Choose 2.'));
    await leave(page);
  }
  {
    const {page}=await reach('sixth');
    await tuck(page);
    assert.match(await page.textContent('.dock .asked'),/^Your Character area is full\. Choose 1 Character to trash/);
    await leave(page);
  }
  console.log(checked+' docks measured');
},'The count of a decision is whole in the dock with 1, 2 and 4 lines of text, with and without a cost, the tray up and put away.').catch(error=>{console.error(error);process.exitCode=1;});
