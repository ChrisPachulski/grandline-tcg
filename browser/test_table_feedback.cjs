// Exercise public feedback in the complete page, including narrow phones and hidden cards.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const assert=require('node:assert/strict');
const {resized}=require('./settle.cjs');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');

async function run(){
  const home=fs.mkdtempSync(path.join(os.tmpdir(),'grandline-feedback-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.setDefaultTimeout(10000);
    await page.goto(url);await page.waitForSelector('.destinations');
    await page.evaluate(async()=>{
      const post=async data=>(await fetch('/table',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})).json();
      const s=await post({op:'state'});
      const start=await post({op:'new',token:s.token,decision:s.ask.decision,first:'you',level:'fast',deck:'ST-01',opponent:'ST-02',seed:11});
      if(!start.ask)throw Error(start.error);
    });
    await page.goto(url+'#table');
    await page.click('.openingActions .gold');
    await page.waitForSelector('.mat .you.inTurn');
    await page.waitForSelector('main:not([inert])');
    const shot=async label=>{
      if(process.env.GL_FEEDBACK_SHOTS)await page.screenshot({path:path.join(process.env.GL_FEEDBACK_SHOTS,label+'.png')});
    };
    await page.waitForSelector('.turnBanner',{state:'detached'});
    await shot('turn');
    assert.equal(await page.locator('.you .lifeTrack i:not(.spent)').count(),5);
    await page.evaluate(()=>{
      const {you,opponent}=match.view;
      match.view.battle={attacker:you.leader.id,target:opponent.leader.id,step:'counter'};
      render();
    });
    const namesFit=()=>page.evaluate(()=>[...document.querySelectorAll('.duelScore .fighter')].every(el=>el.scrollWidth<=el.clientWidth+1));
    assert(await namesFit(),'both starter names fit on desktop');
    await shot('battle');
    await page.evaluate(()=>{
      const {you,opponent}=match.view;
      match.cards[you.leader.number].name='An exceptionally long public leader name <test>';
      opponent.life_count=0;
      render();
    });
    for(const [width,height] of [[1440,900],[844,390],[667,320],[390,844]]){
      await resized(page,width,height);
      const result=await page.evaluate(()=>{
        const a=$('.attackValue').getBoundingClientRect(),b=$('.defenseValue').getBoundingClientRect();
        const line=$('.divide').getBoundingClientRect();
        return line.right<=innerWidth+1&&line.left>=0&&document.documentElement.scrollWidth<=innerWidth&&a.left>=line.left&&a.right<b.left&&b.right<=line.right&&a.width>10&&b.width>10&&
          !$('.duelScore test')&&!!$('.opponent .life.empty')&&!!$('.attackValue.edge');
      });
      assert(result,'both totals visible at '+width);
      if(width>=1280)assert(await namesFit(),'long names should use available desktop space');
      await shot('clash-'+width);
    }
    await page.evaluate(()=>{
      duelFX.resolve([{kind:'effect_started',card:null,text:'private card'}]);
      if($('.abilityCue'))throw Error('revealed hidden source');
      const leader=match.view.opponent.leader;
      duelFX.resolve([{kind:'effect_started',card:leader,text:'[When Attacking] Test'},{kind:'effect_started',card:leader},
        {kind:'power_changed',card:leader.id}]);
      duelFX.life(false,$('.opponent .life'),$('.opponent .board'));
      duelFX.arrival($('.you .leader'));
      if(effects.showing().join()!=='rose,splash')throw Error('one rose for the ability and one splash: '+effects.showing());
      // Read in the same step that draws it: the cue leaves by itself, and a busy machine can be later than that.
      if(document.querySelectorAll('.abilityCue.fromRival').length!==1)throw Error('one cue from the rival: '+document.querySelectorAll('.abilityCue').length);
      if($('.abilityCue small').textContent!=='When Attacking')throw Error('the cue names its timing: '+$('.abilityCue small').textContent);
    });
    assert.equal(await page.locator('.lifeBreak img').count(),0);
    assert.equal(await page.locator('.opponent .powerSurge').count(),1);
    await page.waitForTimeout(230);
    await shot('feedback');
    await page.waitForSelector('.lifeBreak,.abilityCue,.seaLight',{state:'detached'});
    await page.evaluate(()=>{
      document.body.dataset.motion='off';
      duelFX.resolve([{kind:'effect_started',card:match.view.you.leader}]);
      duelFX.arrival($('.you .leader'));
      duelFX.life(true,$('.you .life'),$('.you .board'));
    });
    assert.equal(await page.locator('.lifeBreak,.abilityCue,.seaLight').count(),0);
    assert.deepEqual(errors,[]);
    console.log('Turn, battle totals at four sizes, hidden source, public activation, Life, landing and motion off passed.');
  }finally{
    await browser?.close();
    if(server.exitCode===null&&server.signalCode===null){const done=once(server,'exit');server.kill('SIGINT');await done;}
    fs.rmSync(home,{recursive:true,force:true});
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
