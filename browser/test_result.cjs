// The end of a match on the centre line: one banner, one sound, nothing with motion off, and gone with its table. The hand that
// makes room for the result stays whole.
const assert=require('node:assert/strict');
const {run}=require('./choices_harness.cjs');
const {winningLine}=require('./gui_harness.cjs');

run(async ({view,reach})=>{
  // With the move list tucked away the result takes room from the hand, which slides aside. Its four cards fit, so no arrow
  // comes up for them, and on the night sea none is cut on its way.
  {
    const {page}=await reach('won',{reducedMotion:'no-preference',prefs:{view,moves:'tucked'}});
    const slide=await page.evaluate(async choice=>{
      update({op:'move',choice});
      const late=performance.now()+20000, cut=[];
      while(!$('.finish')&&performance.now()<late)await new Promise(requestAnimationFrame);
      let frames=0, moved=0;
      for(const end=performance.now()+700;performance.now()<end;frames++){
        const strip=$('.hand>div'), r=strip.getBoundingClientRect(), clips=getComputedStyle(strip).overflowX!=='visible';
        for(const card of strip.querySelectorAll('.card')){
          const c=card.getBoundingClientRect();
          if(card.getAnimations().some(a=>a.playState==='running'))moved++;
          if(clips&&(c.left<r.left-1||c.right>r.right+1))cut.push(Math.round(c.right-r.right));
        }
        await new Promise(requestAnimationFrame);
      }
      return {frames,moved,cut,cards:document.querySelectorAll('.hand .card').length,arrows:$('.hand').classList.contains('expanded')};
    },winningLine.at(-1));
    assert.equal(slide.cards,4);
    assert(slide.moved>0,'the hand slides');
    if(view==='night')assert.deepEqual(slide.cut,[],'cards cut on their way in '+slide.frames+' frames');
    assert.equal(slide.arrows,false,'arrows beside a hand that fits');
    await page.waitForFunction(()=>!busy);
    await page.close();
  }
  // The match ends on the centre line, once, with one sound; not with motion off or reduced.
  for(const [name,last,word,tone,motion] of [['won',winningLine.at(-1),'Victory','rgb(243, 204, 134)','cinematic'],['lost',6,'Defeat','rgb(239, 244, 237)','cinematic'],
    ['lost',6,null,null,'off'],['lost',6,null,null,'reduced']]){
    const {page}=await reach(name,motion==='reduced'?{}:{reducedMotion:'no-preference'});
    await page.evaluate(motion=>{
      if(motion==='off')document.body.dataset.motion='off';
      window.seen=[];window.heard=[];
      new MutationObserver(all=>{for(const n of all.flatMap(m=>[...m.addedNodes]))if(n.classList?.contains('turnBanner')){
        const s=getComputedStyle(n);
        seen.push({text:n.textContent,color:s.color,events:s.pointerEvents,font:s.fontFamily,lasts:n.getAnimations()[0]?.effect.getTiming().duration});
      }}).observe(document.body,{childList:true});
      const {cue,events}=audioDeck;
      audioDeck.cue=kind=>{heard.push(kind);cue(kind);};
      audioDeck.events=state=>{if(state.view.result&&state.earned)heard.push('earned');events(state);};
    },motion);
    await page.click('main [data-move="'+last+'"]');
    await page.waitForFunction(()=>match.view.result&&!busy,null,{timeout:20000});
    await page.waitForFunction(()=>!$('.turnBanner'));
    await page.waitForFunction(()=>getComputedStyle($('.divide')).opacity==='1');
    const result=await page.evaluate(()=>{render();return {seen:seen.filter(b=>!/turn/.test(b.text)),sounds:heard.filter(k=>['victory','defeat','earned'].includes(k)),
      line:$('.divide').textContent.trim(),opacity:getComputedStyle($('.divide')).opacity,panel:$('.actions h2').textContent};});
    assert.deepEqual([result.line,result.opacity,result.panel],['Match complete','1',name==='won'?'Victory':'Defeat']);
    assert.equal(result.sounds.length,1,'one sound for the result: '+result.sounds);
    if(!word)assert.deepEqual(result.seen,[],'no banner with motion '+motion);
    else{
      assert.equal(result.seen.length,1,'the result is announced once');
      const [shown]=result.seen;
      assert.deepEqual([shown.text,shown.color,shown.events],[word,tone,'none']);
      assert.match(shown.font,/Georgia/);
      assert.equal(shown.lasts,1600);
    }
    if(name==='won'){
      // A draw is announced in the same place. No seed reaches one here, so the result is edited in the page.
      // The banner is read in the page, in the frame that shows it: it is gone 1.6 s later, sooner than two questions
      // from here can take on a busy machine.
      const banner=await page.evaluate(async()=>{
        const before={...match,view:{...match.view,result:null}};
        match={...match,view:{...match.view,result:{winner:0,draw:true,reason:'both_lost'}}};
        render();motion.settle(new Map(),before);
        const late=performance.now()+9000;
        while(!$('.turnBanner')&&performance.now()<late)await new Promise(requestAnimationFrame);
        const node=$('.turnBanner');
        return node&&[node.textContent,getComputedStyle(node).color];
      });
      assert.equal(banner?.[0],'Draw');
      assert.equal(banner?.[1],'rgb(239, 244, 237)');
    }
    await page.close();
  }
  // The banner goes with its table: by a link at once, and with a rematch as soon as the new match is drawn.
  for(const way of ['link','rematch']){
    const {page}=await reach('lost',{reducedMotion:'no-preference'});
    await page.click('main [data-move="6"]');
    await page.waitForFunction(()=>$('.turnBanner')?.textContent==='Defeat',null,{polling:20});
    const left=await page.evaluate(async way=>{
      const late=performance.now()+8000;
      const until=async test=>{while(!test()&&performance.now()<late)await new Promise(done=>setTimeout(done,5));};
      if(way==='link')location.hash='store';
      else{
        await until(()=>!busy);
        if(!$('.turnBanner'))return 'the banner had already gone';
        $('#rematch').click();
      }
      await until(()=>way==='link'?document.body.dataset.screen==='store':!match.view.result&&$('.opening'));
      return document.querySelectorAll('.turnBanner').length;
    },way);
    assert.equal(left,0,'no banner over the next screen: '+way);
    await page.waitForFunction(()=>!busy);
    await page.close();
  }
},'Victory, Defeat and Draw once each on the centre line with one sound, no banner over the next screen, and a hand that slides aside whole.').catch(error=>{console.error(error);process.exitCode=1;});
