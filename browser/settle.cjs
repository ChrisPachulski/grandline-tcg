// Shared by the browser scenarios: waits for the page itself instead of for a fixed time.

// Runs in the page. Resolves once the window has the given size (when one is given), the layout box of every element is
// the same on three frames in a row, and no animation that ends is still running. A new size's styles arrive over the
// next frames: the resize listeners and observers have then run and changed nothing more. Looping animations (the
// water) and transforms do not count as layout. After five seconds it resolves anyway, as the fixed wait it replaces
// did, and the assertions that follow decide.
function steady(size){
  return new Promise(done=>{
    const late=performance.now()+5000;
    let last='',same=0;
    const tick=()=>{
      if(performance.now()>late)return done(false);
      if(size&&(innerWidth!==size[0]||innerHeight!==size[1]))return requestAnimationFrame(tick);
      const now=[...document.body.querySelectorAll('*')].map(n=>n.offsetLeft+','+n.offsetTop+','+n.offsetWidth+','+n.offsetHeight).join(';');
      same=now===last?same+1:0;
      last=now;
      const moving=document.getAnimations().some(a=>a.playState==='running'&&Number.isFinite(Number(a.effect?.getComputedTiming().endTime)));
      if(same>=2&&!moving)done(true);else requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

// Says so in the step's output when the five seconds ran out, so a page that never comes to rest is seen.
const told=(calm,what)=>{if(!calm)console.warn('settle.cjs: '+what+' was still changing after 5 s');};

// The page once its layout has stopped changing.
const settled=async page=>told(await page.evaluate(steady,null),'the page');

// Gives the window a new size and returns once the page has drawn it.
async function resized(page,width,height){
  await page.setViewportSize({width,height});
  told(await page.evaluate(steady,[width,height]),'the page at '+width+'x'+height);
}

// Settings of the table as a player's browser keeps them, for a page or a whole context. Nothing is written over: a page that
// is loaded again finds what was chosen in it. A page that may not keep anything is left alone.
const kept=(target,prefs)=>target.addInitScript(p=>{
  try{if(!localStorage.getItem('grandline.preferences'))localStorage.setItem('grandline.preferences',JSON.stringify(p));}catch{}
},prefs);

// The graphics card, for every browser a scenario starts. Without these a headless browser on a Mac draws WebGL on the
// processor, which the night sea makes many times slower, on an Intel Mac past the scenarios' own time limits.
const GPU=process.platform==='darwin'?['--enable-gpu','--use-angle=metal','--ignore-gpu-blocklist']:[];

module.exports={resized,settled,steady,kept,GPU};
