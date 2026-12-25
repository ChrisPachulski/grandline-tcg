// The light card effects throw on the sea and the face-off before the opening deal: each appears for its event, covers nothing,
// holds nobody up, ends without a trace and is absent with motion off or reduced.
const assert=require('node:assert/strict');
const {run}=require('./choices_harness.cjs');

// Runs in the page: what each public event sets off, through the same calls a reply makes.
function moments(){
  const {you,opponent}=match.view, [mine,theirs]=[you,opponent].map(s=>s.leader.id), man=you.character_area[0], foe=opponent.character_area[0]||opponent.leader;
  const event={id:950,number:'ST01-014'};
  return {
    splash:()=>duelFX.arrival($('.you .board [data-card="'+man.id+'"]')),
    tide:()=>duelFX.reveal([{kind:'event_activated',seat:1,card:event}]),
    wake:()=>motion.combat([{kind:'attack_declared',seat:1,attacker:mine,target:theirs}]),
    land:()=>motion.combat([{kind:'battle_result',attacker:mine,target:theirs,attacker_power:6000,target_power:5000,attacker_won:true}]),
    wall:()=>motion.combat([{kind:'block_declared',seat:1,blocker:man.id,attacker:theirs}]),
    lift:()=>motion.combat([{kind:'counter_used',seat:1,card:event,target:mine,power:0}]),
    sink:()=>motion.combat([{kind:'knocked_out',seat:2,card:{id:foe.id,number:foe.number}}]),
    shatter:()=>motion.combat([{kind:'life_lost',seat:2,life_count:4,to:'hand'}]),
    rose:()=>duelFX.resolve([{kind:'effect_started',card:{id:mine,number:you.leader.number},text:'[Activate: Main] Test'}])
  };
}
const KINDS=['splash','tide','wake','land','wall','lift','sink','shatter','rose'];
// The effect is caught in the page while it lasts: what is drawn, where it lies and what a press on a card would reach.
const caught=(page,kind)=>page.evaluate(async([source,kind])=>{
  (0,eval)('('+source+')')()[kind]();
  for(const late=performance.now()+5000;performance.now()<late;){
    await new Promise(requestAnimationFrame);
    const canvas=$('.mat>.seaLight');
    if(!canvas||!effects.showing().includes(kind))continue;
    const data=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
    let lit=0;
    for(let i=3;i<data.length;i+=4)if(data[i]>24)lit++;
    if(lit<200)continue;
    const style=getComputedStyle(canvas);
    return {canvases:document.querySelectorAll('.seaLight').length,behind:style.zIndex==='-1',through:style.pointerEvents==='none'};
  }
  return null;
},[moments.toString(),kind]);
const gone=page=>page.waitForFunction(()=>!effects.showing().length&&!document.querySelector('.seaLight,.keyword,.floating,.impact,.resolved,.abilityCue,.lifeBreak'));
// An effect lasts about a second and is sampled as it plays. A machine busy with other scenarios can miss one, so an
// effect that was not seen is shown once more, and the step's output says so.
const shown=async(page,kind)=>{
  const first=await caught(page,kind);
  if(first)return first;
  console.warn('test_effects.cjs: '+kind+' was not seen while it played; shown once more');
  await gone(page);
  return caught(page,kind);
};

run(async ({reach,ready,leave,url})=>{
  const moving={reducedMotion:'no-preference'};
  {
    const {page}=await reach('main',moving);
    for(const pace of ['cinematic','quick'])for(const kind of KINDS){
      await page.evaluate(pace=>{document.body.dataset.motion=pace;render();},pace);
      assert.deepEqual(await shown(page,kind),{canvases:1,behind:true,through:true},kind+' at '+pace);
      await gone(page);
    }
    // A drawing of the table in the middle of an effect does not lose it, and switching motion off ends it at once.
    const kept=await page.evaluate(async()=>{
      document.body.dataset.motion='cinematic';
      duelFX.arrival($('.you .leader'));
      await new Promise(requestAnimationFrame);
      render();
      await new Promise(requestAnimationFrame);await new Promise(requestAnimationFrame);
      const after=[effects.showing().join(),!!$('.mat>.seaLight')];
      document.body.dataset.motion='off';
      document.dispatchEvent(new Event('waterchange'));
      return [...after,effects.showing().length,!!$('.seaLight')];
    });
    assert.deepEqual(kept,['splash',true,0,false]);
    // Off, then the device's own preference: none of it is drawn.
    const none=async label=>{
      for(const kind of KINDS){
        const seen=await page.evaluate(async([source,kind])=>{
          await (0,eval)('('+source+')')()[kind]();
          await new Promise(requestAnimationFrame);
          return [effects.showing().length,document.querySelectorAll('.seaLight,.keyword,.floating').length];
        },[moments.toString(),kind]);
        assert.deepEqual(seen,[0,0],kind+' '+label);
      }
    };
    await none('with motion off');
    await page.evaluate(()=>{document.body.dataset.motion='cinematic';});
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.waitForFunction(()=>!motion.active());
    await none('with reduced motion');
    await page.emulateMedia({reducedMotion:'no-preference'});
    await page.waitForFunction(()=>motion.active());

    // The word on the card is one the server lists for it, and only where it matters.
    const words=await page.evaluate(()=>{
      const {you,opponent,turn}=match.view, man=you.character_area[0], r=$('.you .leader').getBoundingClientRect();
      const named=(moment,keywords,more={},target=opponent.leader.id)=>{
        Object.assign(man,{keywords,played_turn:1},more);
        const label=effects.name(man.id,r,moment,target), text=label?.textContent||'';
        label?.remove();
        return text;
      };
      const all=['Rush','Blocker','Double Attack','Banish'];
      return [named('attack',all,{played_turn:turn}),named('attack',all,{played_turn:turn-1}),named('attack',[],{played_turn:turn}),named('attack',['Unblockable']),
        named('block',all),named('block',[]),named('land',all),named('land',all,{},you.character_area[1].id),named('land',['Banish']),effects.name(999999,r,'block')];
    });
    assert.deepEqual(words,['Rush','','','Unblockable','Blocker','','Double Attack · Banish','','Banish',null]);
    // A card this seat was not shown has no number: nothing is drawn from it, and nothing breaks.
    await page.evaluate(()=>{
      duelFX.resolve([{kind:'effect_started',card:null,text:'x'}]);
      duelFX.reveal([{kind:'event_activated',seat:2,card:null}]);
      if(effects.showing().length)throw Error('an effect for a hidden card');
    });
    await gone(page);
    await leave(page);
  }
  // A real play: the table takes the next move while the splash is still running.
  {
    const {page,ask}=await reach('first',moving);
    const play=ask.choices.find(c=>c.do==='play_card'&&c.category==='character');
    const free=await page.evaluate(async choice=>{
      const done=update({op:'move',choice});
      await done;
      return [$('#game').inert,effects.showing()];
    },play.n);
    assert.equal(free[0],false);
    assert(free[1].includes('splash'),'the splash holds nobody up: '+free[1]);
    await gone(page);

    // The face-off: both Leaders and both names, once for a new match, ended at once by a click or a key.
    const begin=()=>page.evaluate(()=>{window.settledNew=false;update({op:'new',deck:'ST-01',opponent:'ST-02',level:'fast',first:'you',seed:11}).then(()=>{window.settledNew=true;});});
    await page.evaluate(()=>{window.met=0;new MutationObserver(l=>{for(const r of l)for(const n of r.addedNodes)if(n instanceof Element&&n.matches('.faceoff'))met++;}).observe(document.body,{childList:true});});
    // Each picture of the sea while the hand waits for its deal: no card is mirrored before it is there.
    await page.evaluate(()=>{
      window.waited=window.early=0;
      const {read}=seaScene;
      seaScene.read=(...at)=>{read(...at);const fan=$('.fan');if(fan&&getComputedStyle(fan).visibility==='hidden'){waited++;if(seaScene.rows[1])early++;}};
    });
    for(const end of ['click','key','time']){
      await begin();
      await page.waitForSelector('.faceoff');
      assert.deepEqual(await page.locator('.champion').evaluateAll(all=>all.map(n=>[n.className,n.querySelector('strong').textContent,n.querySelector('span').textContent])),
        await page.evaluate(()=>['opponent','you'].map(side=>['champion '+side,info(match.view[side].leader).name,playerName(side==='you')])));
      assert.equal(await page.evaluate(()=>document.querySelector('.fan')&&getComputedStyle($('.fan')).visibility),'hidden','the hand waits for its deal');
      if(end==='click')await page.mouse.click(200,300);
      if(end==='key')await page.keyboard.press('Space');
      if(end!=='time')assert.equal(await page.locator('.faceoff').count(),0,'gone with the '+end);
      await page.waitForSelector('.faceoff',{state:'detached'});
      await page.waitForFunction(()=>settledNew&&!$('#game').inert);
      assert.equal(await page.evaluate(()=>getComputedStyle($('.fan')).visibility),'visible');
    }
    assert.equal(await page.evaluate(()=>met),3,'one for each new match');
    const {sea,waited,early}=await page.evaluate(()=>({sea:document.body.classList.contains('atSea'),waited,early}));
    assert.equal(waited>0,sea,'the sea was drawn behind the face-off');
    assert.equal(early,0,'mirrors of cards that are not dealt yet, in '+early+' of '+waited+' pictures');
    await page.addInitScript(()=>{window.met=0;addEventListener('DOMContentLoaded',()=>new MutationObserver(l=>{for(const r of l)for(const n of r.addedNodes)if(n instanceof Element&&n.matches('.faceoff'))met++;}).observe(document.body,{childList:true}));});
    await page.reload();
    await page.waitForSelector('.fan');
    await ready(page);
    assert.equal(await page.evaluate(()=>met),0,'none on a reload');
    await page.evaluate(()=>{document.body.dataset.motion='off';});
    await begin();
    await page.waitForFunction(()=>window.settledNew);
    assert.equal(await page.evaluate(()=>met),0,'none with motion off');
    await leave(page);
  }
  // Between two people it is remembered by the tab, so a reload in the opening does not repeat it. No room is opened here: the
  // page is given a room's answers.
  {
    const {page}=await reach('first',moving);
    const solo=await page.evaluate(async()=>{await update({op:'new',deck:'ST-01',opponent:'ST-02',level:'fast',first:'you',seed:11});return match;});
    const players=['Ada','Bea'].map((name,i)=>({name,face:'ST01-001',leader:['ST01-001','ST02-001'][i],online:true}));
    const state={...solo,token:'room-1',players,settings:{level:'human'}};
    await page.route('**/room',r=>r.fulfill({json:{code:'ABC234',seat:1,first:'host',started:true,players,state}}));
    await page.evaluate(()=>{sessionStorage.setItem('grandline.room',JSON.stringify({key:'k',code:'ABC234'}));});
    await page.addInitScript(()=>{window.met=0;addEventListener('DOMContentLoaded',()=>new MutationObserver(l=>{for(const r of l)for(const n of r.addedNodes)if(n instanceof Element&&n.matches('.faceoff'))met++;}).observe(document.body,{childList:true}));});
    for(const times of [1,0]){
      await page.goto('about:blank');
      await page.goto(url+'#duel');
      await page.waitForSelector('.fan');
      await page.waitForFunction(()=>!$('#game').inert&&!document.querySelector('.faceoff,.dealing'));
      assert.equal(await page.evaluate(()=>met),times,times?'shown when the match is first seen':'not again after a reload');
    }
    await page.close();
  }
},'Nine effects at two paces, behind the cards and gone after; keywords; motion off and reduced; the face-off once per match, and no card mirrored before its deal.').catch(error=>{console.error(error);process.exitCode=1;});
