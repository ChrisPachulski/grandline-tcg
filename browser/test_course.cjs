// The guided games of the course, each walked from its first step to its last in both views of the table: the marked card is the only one
// ringed, the words are the ones written for the step and can be read whole at three sizes, and the lesson ends as written.
const assert=require('node:assert/strict');
const path=require('node:path');
const {run}=require('./choices_harness.cjs');
const {games}=require('./web/course.json');

const shot=(page,name)=>process.env.GL_SHOTS_DIR&&page.screenshot({path:path.join(process.env.GL_SHOTS_DIR,name+'.png')});
const SMALL=[[844,390],[390,844]];

// Runs in the page: what the step marks and says. A card can stand on the table and in the list of a choice; both count.
const look=()=>{
  const {ask,view,course:told}=match, move=ask.choices?.[0];
  const drawn=[...document.querySelectorAll('#game [data-card]')].map(n=>({id:+(/** @type {HTMLElement} */(n)).dataset.card,
    ring:n.classList.contains('legal')&&getComputedStyle(n).boxShadow!=='none'}));
  return {over:!!view.result,told,moves:[...document.querySelectorAll('#game [data-move]')].map(n=>+(/** @type {HTMLElement} */(n)).dataset.move),
    count:ask.choices?.length,move,named:move?[move.card,...(move.cards||[])].filter(id=>id!=null&&drawn.some(d=>d.id===id)):[],
    ringed:[...new Set(drawn.filter(d=>d.ring).map(d=>d.id))],
    words:(document.querySelector('#game .intro p')||document.querySelector('aside .moves>p'))?.textContent.trim()};
};
// Runs in the page: the words of the step, or of the end, stand whole inside the window, and nothing runs out at the side.
const whole=()=>{
  const problems=[],words=document.querySelector('.lessonEnd')||document.querySelector('#game .intro p')||document.querySelector('aside .moves>p');
  if(!words)return ['no words'];
  const list=words.closest('.moves');
  if(list)list.scrollTop=0;
  const meant=document.querySelector('.hand .card.legal')?.getBoundingClientRect();
  if(meant&&(meant.left<-1||meant.right>innerWidth+1))problems.push('the marked card is out of view');
  const r=words.getBoundingClientRect();
  if(r.left<0||r.right>innerWidth||r.top<0||r.bottom>innerHeight+1)problems.push('words at '+[r.left,r.top,r.right,r.bottom].map(Math.round));
  if(list){const l=list.getBoundingClientRect();if(r.bottom>l.bottom+1)problems.push('words end '+Math.round(r.bottom-l.bottom)+'px below the list');}
  // At the end every button of the result is there as well, clear of the header.
  for(const n of document.querySelectorAll('.finish :is(button,a,h2,.laurel)')){
    const b=n.getBoundingClientRect();
    if(b.width&&(b.bottom>innerHeight+1||b.top<$('body>header').getBoundingClientRect().bottom-1||b.right>innerWidth))problems.push((n.textContent||'the helm')+' at '+Math.round(b.top)+' to '+Math.round(b.bottom));
  }
  if(document.documentElement.scrollWidth>innerWidth)problems.push('page overflow');
  return problems;
};

run(async({view,reach,ready,resize,leave})=>{
  const {page}=await reach('first');
  let walked=0;
  for(const [at,game] of games.entries()){
    const steps=game.line.filter(entry=>typeof entry==='object');
    const longest=steps.reduce((best,s,i)=>s.say.length>steps[best].say.length?i:best,0);
    await page.evaluate(id=>update({op:'new',mode:'guided',lesson:id}),game.id);
    for(const [i,step] of steps.entries()){
      const where=view+' '+game.id+' step '+(i+1);
      await page.waitForFunction(()=>!busy&&(match.ask.kind!=='waiting'||match.view.result),null,{timeout:20000});
      const seen=await page.evaluate(look);
      assert(!seen.over,where);
      assert.deepEqual([seen.count,seen.move.n,seen.move.do],[1,step.n,step.do],where);
      assert.deepEqual(seen.moves,[step.n],where+': one move can be pressed');
      assert.deepEqual(seen.ringed.sort(),[...new Set(seen.named)].sort(),where+': the marked card and no other');
      assert.equal(seen.words,'Step '+(i+1)+' of '+steps.length+' · '+step.say,where);
      if(i===longest)for(const [w,h] of [...SMALL,[1512,982]]){
        await resize(page,w,h);
        assert.deepEqual(await page.evaluate(whole),[],where+' at '+w+'x'+h);
        await shot(page,'lesson-'+game.id+'-'+(i+1)+'-'+view+'-'+w+'x'+h);
      }
      if(['order','use_trigger','skip_trigger'].includes(step.do))await shot(page,'lesson-'+game.id+'-'+(i+1)+'-'+view+'-1512x982');
      if(step.do==='order')assert.deepEqual(await page.evaluate(()=>[$('.tray .count').textContent,/** @type {HTMLButtonElement} */($('.tray [data-picks=confirm]')).disabled,!!$('.tray [data-picks=reset]')]),['4 of 4',false,false],where+': the order is laid out');
      // A card that is not marked opens for reading and offers nothing.
      if(i===longest){
        const other=await page.evaluate(named=>[...document.querySelectorAll('.hand [data-card],.you .board [data-card]')].map(n=>+(/** @type {HTMLElement} */(n)).dataset.card).find(id=>!named.includes(id)),seen.named);
        if(other!=null){
          await page.evaluate(id=>/** @type {HTMLElement} */($('#game [data-card="'+id+'"]')).click(),other);
          assert.equal(await page.locator('dialog[open] [data-move]').count(),0,where+': card '+other+' offers a move');
          await page.click('#closeDialog');
        }
      }
      // By mouse in one game, by keyboard in the next, by the card's own dialog or the list as a finger would in the third.
      if(at%3===1&&await page.evaluate(()=>!$('.opening')))await page.keyboard.press(/^(end_turn|no_block|no_counter)$/.test(step.do)?'Enter':'1');
      else await page.click('#game [data-move="'+step.n+'"]');
      await page.waitForFunction(n=>!busy&&(match.view.result||match.course.step>n),i+1,{timeout:20000});
      walked++;
    }
    await ready(page);
    const end=await page.evaluate(()=>({result:match.view.result,course:match.course,title:$('.verdict h2').textContent,words:$('.lessonEnd').textContent,
      gold:[...document.querySelectorAll('.actions .gold')].map(b=>b.textContent),line:$('.divide').textContent}));
    assert.equal(end.result.winner,1);
    assert.deepEqual([end.title,end.line,end.result.reason],game.id==='finish'?['Victory','Match complete','life']:['Lesson complete','Lesson complete','lesson'],game.id);
    assert.equal(end.words,game.end);
    // The way on is the page's one gold button: the first guided game that is still to be played.
    assert.deepEqual(end.gold,['Next: Guided First Game']);
    if(at===0)for(const [w,h] of [...SMALL,[1512,982]]){
      await resize(page,w,h);
      assert.deepEqual(await page.evaluate(whole),[],view+' '+game.id+' end at '+w+'x'+h);
      await shot(page,'lesson-'+game.id+'-end-'+view+'-'+w+'x'+h);
    }
  }
  // Lessons pay nothing and leave no line in the history: the course alone knows of them.
  const kept=await page.evaluate(()=>({course:crew.course(),matches:JSON.parse(localStorage.getItem('grandline.matches')||'[]').length,current:localStorage.getItem('grandline.current'),
    captain:JSON.parse(localStorage.getItem('grandline.captain.v1')||'{}')}));
  assert.deepEqual(Object.keys(kept.course).sort(),games.map(g=>'game:'+g.id).sort());
  assert.deepEqual([kept.matches,kept.current,kept.captain.xp||0,Object.keys(kept.captain.awards||{}).length],[0,'null',0,0]);
  await leave(page);
  console.log(games.length+' guided games, '+walked+' steps, each ringing only the card it names; words whole at 3 sizes.');
},'The guided games of the course passed.').catch(e=>{console.error(e);process.exitCode=1;});
