// Reporting and blocking a rival: the button only where the host offers it, one reason or a block to send, and what is sent.
// The rival is simulated: the page's own solo match is shown as a match between two people. GL_SHOTS_DIR=folder keeps pictures.
const {chromium}=require('playwright');
const {once}=require('node:events');
const {spawn}=require('node:child_process');
const path=require('node:path');
const assert=require('node:assert/strict');

const shots=process.env.GL_SHOTS_DIR;

async function run(){
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0']);
  server.stderr.pipe(process.stderr);
  let browser;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:require('./settle.cjs').GPU});
    const page=await (await browser.newContext({viewport:{width:1440,height:900},reducedMotion:'reduce'})).newPage();
    page.setDefaultTimeout(20000);
    const errors=[], sent=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.goto(url+'#table');
    await page.waitForSelector('main [data-move]');
    assert(await page.isHidden('#rival'),'never against the computer');
    const solo=await page.evaluate(()=>match);
    const players=[{name:'Reef',face:'ST01-001',leader:'ST01-001',online:true},{name:'<b>Kelp</b>',face:'ST02-001',leader:'ST02-001',online:true}];
    const room={code:'A1',seat:1,first:'roll',started:true,queue:'extra',finished:false,players};
    let offered=false, refuse=false;
    await page.route('**/room',async route=>{
      const body=route.request().postDataJSON();
      if(body.op==='report'||body.op==='block'){
        sent.push({op:body.op,code:body.code,key:body.key,reason:body.reason,block:body.block});
        return refuse?route.fulfill({status:400,json:{error:'That match is no longer open.'}}):route.fulfill({json:{noted:true}});
      }
      return route.fulfill({json:{...room,...(offered?{conduct:true}:{}),state:{...solo,settings:{level:'human',mode:'extra'},players,events:[]}}});
    });
    const join=async()=>{
      await page.evaluate(()=>{sessionStorage.setItem('grandline.room',JSON.stringify({code:'A1',key:'k1'}));location.hash='duel';location.reload();});
      await page.waitForFunction(()=>typeof match!=='undefined'&&match?.players&&!busy);
      await page.waitForSelector('#concede:not([hidden])');
    };
    await join();
    assert(await page.isHidden('#rival'),'a friend\'s table or a private host has no reports');
    offered=true;
    await join();
    await page.waitForSelector('#rival:not([hidden])');
    for(const [width,height] of [[1440,900],[1024,768],[390,844],[844,390]]){
      await page.setViewportSize({width,height});
      await page.click('#rival');
      const place=await page.evaluate(()=>{
        const inside=e=>{const r=e.getBoundingClientRect();return r.left>=0&&r.right<=innerWidth+1&&r.width>0;};
        return {button:inside($('#rival')),dialog:inside($('dialog .conduct')),
          beside:[...document.querySelectorAll('.conduct label')].every(e=>{
            const words=document.createRange();words.selectNodeContents(e.lastChild);
            const gap=words.getBoundingClientRect().left-e.querySelector('input').getBoundingClientRect().right;
            return gap>=4&&gap<=16;
          }),nav:document.documentElement.scrollWidth<=innerWidth+1};
      });
      assert.deepEqual(place,{button:true,dialog:true,beside:true,nav:true},width+'x'+height);
      if(shots)await page.screenshot({path:path.join(shots,'conduct-'+width+'.png')});
      await page.click('#closeDialog');
    }
    await page.setViewportSize({width:1440,height:900});
    await page.click('#rival');
    assert.equal(await page.textContent('.conduct h2'),'Report or block <b>Kelp</b>','the name is text, never markup');
    assert(await page.isDisabled('.conduct button'),'nothing to send yet');
    await page.check('[value=stalling]');
    await page.check('[name=block]');
    await page.click('.conduct button');
    await page.waitForFunction(()=>$('.conduct p').textContent==='Report sent. You will not be matched again.');
    await page.click('#closeDialog');
    await page.click('#rival');
    await page.check('[name=block]');
    refuse=true;
    await page.click('.conduct button');
    await page.waitForFunction(()=>$('.conduct p').textContent==='That match is no longer open.');
    assert(await page.isEnabled('.conduct button'),'a refusal can be tried again');
    assert.deepEqual(sent,[{op:'report',code:'A1',key:'k1',reason:'stalling',block:true},
      {op:'block',code:'A1',key:'k1',reason:undefined,block:undefined}]);
    assert.deepEqual(errors,[]);
    console.log('Report and block: offered, sent and refused correctly at four sizes.');
  }finally{
    await browser?.close();
    server.kill();
  }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
