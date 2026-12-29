// A whole recorded match (ST-01 against ST-02, seed 11) with the move list tucked away. At every decision each choice is either
// reachable from the dock, a control or a card, or the list has opened by itself; and the answers go in by all of those ways.
const assert=require('node:assert/strict');
const {run,docked,tuck}=require('./choices_harness.cjs');
const {winningLine}=require('./gui_harness.cjs');

// Runs in the page: the choices the list holds, and those that can be given without it, read off what is drawn.
function ways(){
  const ids=(selector,key)=>new Set([...document.querySelectorAll(selector)].map(n=>+n.dataset[key]));
  const shown=ids('.dock [data-move]','move'), bar=ids('.mat [data-answer]','answer');
  const cards=ids('.mat .card[data-card]','card'), controls=ids('.mat .choose','choose');
  const piles=new Set([...match.view.you.trash,...match.view.opponent.trash].map(c=>c.id));
  const direct=match.ask.choices.filter(c=>shown.has(c.n)||bar.has(c.n)||[c.card,c.target,...c.cards||[]].some(id=>id&&(cards.has(id)||piles.has(id)))||
    c.cards?.length&&c.cards.every(id=>controls.has(id))||c.do==='use_trigger'&&controls.size).map(c=>c.n);
  return {ask:match.ask,direct,listed:[...ids('#moveList [data-move]','move')],open:!$('#moveList').hidden,decision:match.ask.decision};
}

run(async ({view,reach,ready,leave,sent,tidy})=>{
  const {page}=await reach('first');
  await tuck(page);
  const used={dock:0,control:0,card:0,list:0}, kinds={}, alone=[];
  for(let i=1;i<winningLine.length;i++){
    await ready(page);
    const {ask,direct,listed,open}=await page.evaluate(ways), all=ask.choices.map(c=>c.n), label='decision '+i+' ('+ask.kind+')';
    kinds[ask.kind]=(kinds[ask.kind]||0)+1;
    assert.deepEqual(listed.sort((a,b)=>a-b),all,label+': the list is complete');
    const missing=all.filter(n=>!direct.includes(n));
    assert.equal(open,missing.length>0,label+': the list opens exactly when an answer is only there');
    if(open){alone.push(label);await page.keyboard.press('Escape');}
    await tidy(page,label,docked);
    const choice=ask.choices[winningLine[i]], n=choice.n;
    const visible=async selector=>await page.locator(selector).count()>0;
    const asks=choice.do==='end_turn'&&await page.evaluate(()=>!!(match.untouched||match.ask.choices.some(m=>m.do==='activate_effect'&&!idleGift(m))));
    const reply=await sent(page,async()=>{
      if(i%4===0||!direct.includes(n)){
        used.list++;
        await page.click('[data-list=show]');
        await page.click('#moveList [data-move="'+n+'"]');
      }else if(await visible('.dock [data-move="'+n+'"],.dock [data-answer="'+n+'"],.tray [data-answer="'+n+'"]')){
        used.dock++;
        await page.click('.mat :is([data-move="'+n+'"],[data-answer="'+n+'"])');
      }else if(choice.cards?.length===1&&ask.max===1){
        used.control++;
        await page.click('.mat [data-choose="'+choice.cards[0]+'"]');
      }else{
        used.card++;
        await page.click('.mat .card[data-card="'+choice.card+'"]');
        await page.click('dialog [data-move="'+n+'"]');
      }
      if(asks)await page.click('#question [value=yes]');
    });
    assert(reply.ok&&reply.choice===n,label);
    await page.waitForFunction(()=>match.ask.kind!=='waiting'||match.view.result,null,{timeout:20000});
  }
  await ready(page);
  assert.equal(await page.textContent('.actions h2'),'Victory');
  // The result stands where the dock stood on the night sea, and in the panel in the flat view.
  assert.equal(await page.locator('.dock').count(),view==='night'?1:0);
  assert(await page.isVisible(view==='night'?'.dock #rematch':'aside #rematch'));
  for(const [way,times] of Object.entries(used))assert(times>0,'no answer by '+way);
  console.log({decisions:winningLine.length-1,kinds,used,openedByItself:alone});
  await leave(page);
},'A whole match with the move list tucked away.').catch(error=>{console.error(error);process.exitCode=1;});
