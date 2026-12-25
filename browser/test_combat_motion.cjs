// Replay public combat events against the real motion module. No host, deck state or network needed.
const {chromium}=require('playwright');
const path=require('node:path');
const assert=require('node:assert/strict');

async function run(){
  const browser=await chromium.launch({args:require('./settle.cjs').GPU});
  try{
    const page=await browser.newPage({viewport:{width:844,height:390}});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.setContent('<div class="mat"><div class="side opponent"><button data-trash>Trash</button>'+
      '<div class="board"><button class="card" data-card="2"></button></div></div>'+
      '<div class="divide"><span>Turn</span></div><div class="side you"><div class="board">'+
      '<button data-card="1" class="card"></button></div></div><div class="hand"><button data-card="3"></button></div></div>');
    for(const file of ['table.css','interface.css'])await page.addStyleTag({path:path.join(__dirname,'web',file)});
    await page.addStyleTag({content:'.mat{width:70vw;height:100vh}.board{grid-column:2}.you .card{grid-column:5}'});
    await page.evaluate(()=>{
      window.$=s=>document.querySelector(s);
      window.match={view:{seat:1}};
      window.duelFX={arrival(){},life(){}};
      // Which effect each step asks for, in order. What they draw is test_effects.cjs's business.
      window.effects={begin(){},act(){},clear(){},name:()=>null};
      for(const kind of ['wake','land','wall','sink','lift','shatter'])effects[kind]=()=>traces.push(kind);
      window.rival='Rin';
      window.playerName=()=>rival;
      window.traces=[];
      window.audioDeck={cue:s=>traces.push(s)};
      const native=Element.prototype.animate;
      Element.prototype.animate=function(frames,options){
        if(this.matches('.floating'))traces.push(this.className+':'+options.duration);
        return native.call(this,frames,options);
      };
    });
    await page.addScriptTag({path:path.join(__dirname,'web','motion.js')});
    const replay=(events,pace='quick')=>page.evaluate(async({events,pace})=>{
      document.body.dataset.motion=pace;
      traces.length=0;
      await motion.combat(events);
      if($('.lifted,.floating')) throw Error('stale actor after combat');
      return traces;
    },{events,pace});
    const attack={kind:'attack_declared',attacker:1,target:2};
    const block={kind:'block_declared',attacker:1,blocker:2};
    const result={...attack,kind:'battle_result',attacker_power:5000,target_power:6000,attacker_won:false};
    const ko={kind:'knocked_out',card:{id:2}};
    assert.deepEqual(await replay([attack]),['wake']);
    // A blocked declaration must not lunge a second time at the original target.
    assert.deepEqual(await replay([attack,block]),['floating:100','wall','block','floating:127.5']);
    assert.deepEqual(await replay([result],'cinematic'),['wake','floating:200','land','strike','floating:255']);
    assert.deepEqual(await replay([{...result,target:3},{...ko,card:{id:3}}]),[],'no hand flights');
    assert.deepEqual(await replay([attack,block,result,ko],'off'),[]);
    await page.evaluate(()=>{document.body.dataset.motion="quick";});
    await page.emulateMedia({reducedMotion:'reduce'});
    await page.waitForFunction(()=>!motion.active());
    assert.deepEqual(await replay([attack,result,ko]),[]);
    await page.emulateMedia({reducedMotion:'no-preference'});
    await page.waitForFunction(()=>motion.active());
    assert.deepEqual(await replay([attack,{...result,attacker_power:6000,attacker_won:true},ko]),
      ['wake','floating:100','land','strike','floating:127.5','sink','ko','floating:165']);
    assert.equal(await page.locator('[data-card="2"]').isVisible(),false);
    // The rival's name, and the longest a captain can have.
    for(const rival of ['Rin','W'.repeat(18)])for(const [width,height] of [[390,844],[667,320],[1440,900]]){
      await page.setViewportSize({width,height});
      const fit=await page.evaluate(async rival=>{
        window.rival=rival;
        traces.length=0;
        match.events=[{kind:'turn_started',seat:2}];
        await motion.settle(motion.snapshot(),{ask:{kind:'main'}});
        const label=$('.turnBanner');
        const box=label.getBoundingClientRect();
        return traces.join()==='turn' && label.textContent===rival+'’s turn' &&
          label.scrollWidth<=label.clientWidth+1 && box.left>=-1 && box.right<=innerWidth+1 &&
          getComputedStyle(label).pointerEvents==='none';
      },rival);
      assert(fit,rival+': turn banner at '+width+'x'+height);
    }
    await page.waitForFunction(()=>!document.querySelector('.turnBanner,.impact,.spark'),null,{timeout:3000});
    assert.deepEqual(errors,[]);
    console.log('Attack, block, win, loss, KO, hand privacy, turn banners and motion preferences passed');
  }finally{await browser.close();}
}
run().catch(error=>{console.error(error);process.exitCode=1;});
