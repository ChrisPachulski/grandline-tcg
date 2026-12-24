// The moving night sea leaves out the places that a card lies over (covers in table.js): none of them ever shows.
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const {mkdtempSync,rmSync}=require('node:fs');
const os=require('node:os');
const path=require('node:path');
const assert=require('node:assert/strict');
const {GPU}=require('./test_look.cjs');
const {winningLine}=require('./gui_harness.cjs');

// The page behind the sea is made magenta, which no card and no sea is over a wide area.
async function whole(){
  const home=mkdtempSync(path.join(os.tmpdir(),'grandline-sea-'));
  const server=spawn('python3',['-Bu',path.join(__dirname,'gui.py'),'--port','0'],{env:{...process.env,HOME:home}});
  server.stderr.pipe(process.stderr);
  let browser, looked=0;
  try{
    const url=String((await once(server.stdout,'data'))[0]).match(/http:\/\/\S+/)[0];
    browser=await chromium.launch({args:GPU});
    const eye=await browser.newPage();
    for(const [width,height] of [[1512,982],[844,390],[390,844]]){
      const p=await browser.newPage({viewport:{width,height}});
      p.setDefaultTimeout(20000);
      await p.goto(url+'#table');
      await p.waitForSelector('.mat,.opening');
      await p.evaluate(()=>update({op:'new',deck:'ST-01',opponent:'ST-02',level:'fast',first:'you',seed:11}));
      const ready=()=>p.waitForFunction(()=>!busy&&!$('#game').inert&&(match.ask.kind!=='waiting'||match.view.result));
      for(const choice of winningLine.slice(0,9)){
        await ready();
        await p.evaluate(n=>{update({op:'move',choice:n});},choice);
      }
      await ready();
      await p.addStyleTag({content:'body{background:#f0f!important}body:before{display:none!important}'});
      const magenta=async()=>{
        const png=(await p.screenshot()).toString('base64');
        looked++;
        return eye.evaluate(async data=>{
          const image=new Image();
          image.src='data:image/png;base64,'+data;
          await image.decode();
          const pen=new OffscreenCanvas(image.width,image.height).getContext('2d');
          pen.drawImage(image,0,0);
          const {data:dots}=pen.getImageData(0,0,image.width,image.height);
          let n=0;
          for(let i=0;i<dots.length;i+=4)if(dots[i]>150&&dots[i+1]<90&&dots[i+2]>150)n++;
          return n;
        },png);
      };
      // The still sea is drawn whole, so what is magenta there belongs to a card's picture.
      const compare=async what=>{
        await p.evaluate(()=>{document.body.classList.add('calm');document.dispatchEvent(new Event('waterchange'));});
        const own=await magenta();
        await p.evaluate(()=>{document.body.classList.remove('calm');document.dispatchEvent(new Event('waterchange'));});
        await p.waitForFunction(()=>seaScene.covers().length>0);
        await p.waitForTimeout(150);
        const seen=await magenta();
        assert(seen<own+250,what+' at '+width+'x'+height+': '+(seen-own)+' pixels of the sea are missing');
      };
      await compare('a table at rest');
      // More cards than the strip of the hand holds.
      await p.evaluate(()=>{const {hand}=match.view.you;for(let i=0;hand.length<13;i++)hand.push({...hand[i],id:7000+i});render();});
      await p.keyboard.press('Escape');
      await p.waitForTimeout(100);
      await compare('a hand that scrolls');
      await p.evaluate(()=>{$('.hand>div').scrollLeft=90;});
      await compare('a hand scrolled along');
      await p.close();
    }
  }finally{
    await browser?.close();
    server.kill('SIGINT');
    rmSync(home,{recursive:true,force:true});
  }
  console.log('The moving sea leaves out only what cards cover: '+looked+' pictures at 3 sizes.');
}
whole().catch(e=>{console.error(e);process.exitCode=1;});
