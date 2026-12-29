'use strict';
// The gallery previews changes without replacing a saved game. Its only writes are this device's presentation
// and coaching preferences when the player picks a destination.
const islands=(()=>{
 const canvas=/** @type {HTMLCanvasElement} */($('#arenaWater'));
 const ports=archipelago.ports;
 const lenses={harbor:'Harbor',map:'Overhead',near:'Ringside',wide:'Wide'};
 const which=id=>ports.find(p=>p.id===id)||ports[0];
 const lens=id=>Object.hasOwn(lenses,id)?id:'harbor';
 const compact=name=>name.replace('The Glass Reef','Glass Reef');
 const options=(entries,value)=>Object.entries(entries).map(([id,name])=>'<option value="'+id+'"'+(id===value?' selected':'')+'>'+esc(name)+'</option>').join('');
 const camera=prefs=>'<label>Arena<select id="arenaPort">'+options(Object.fromEntries(ports.map(p=>[p.id,p.name])),which(prefs.port).id)+'</select></label>'+
    '<label>Camera<select id="arenaLens">'+options(lenses,lens(prefs.lens))+'</select></label>';
 const selected=()=>chosenPrefs.view==='arena'?'arena':document.body.dataset.view;
 let desired=ports[0],angle='harbor',model=null,valid=true,frame=0,paused=true,clock=0,last=0;
 let jitter=0,pulse=null,wind=0,lean=0,room=0;
 let free=null,landing=null;
 const still=matchMedia('(prefers-reduced-motion:reduce)');
 const live=()=>['table','watch','duel'].includes(document.body.dataset.screen)&&!!document.body.dataset.arena;
 const home=()=>landing?.isConnected&&document.body.dataset.screen==='home'&&
  (!chosenPrefs.view||chosenPrefs.view==='arena')&&!Number(document.body.dataset.sky);
 const browse=()=>['arenas','cup','training'].includes(document.body.dataset.screen)||home();
 const steady=()=>still.matches||document.body.classList.contains('calm')||document.body.dataset.motion==='off';
 function finish(){
  cancelAnimationFrame(frame);frame=0;last=0;paused=true;canvas.hidden=true;
  const drawn=document.body.classList.contains('hasArena');
  document.body.classList.remove('hasArena');
  if(drawn)document.dispatchEvent(new Event('waterchange'));
 }
 function draw(t){
  frame=0;
  if(document.hidden||(!live()&&!browse())||!valid)return;
  const gallery=document.body.dataset.screen==='arenas';
  const resting=steady(),p=gallery?desired:which(chosenPrefs.port);
  const view=home()?'harbor':gallery?angle:lens(chosenPrefs.lens);
  if(!resting&&last){
   const delta=Math.min((t-last)/1000,.09);
   clock+=delta;
   jitter+=((delta>.041?1:0)-jitter)*.033;
   lean+=(wind-lean)*(1-Math.exp(-delta*5));
  }
  last=t;
  try{
   model=model||harborLight.make(canvas);
   if(model.lost())return;
   const w=live()&&room?room:innerWidth,h=innerHeight;
   if(canvas.style.width!==w+'px')canvas.style.width=w+'px';
   const ratio=Math.min(devicePixelRatio,Math.sqrt((jitter>.48?1170000:2200000)/(w*h)));
   const turn=live()&&match?.view?.turn&&!match.view.result?(match.view.active_seat===match.view.seat?1:-1):0;
   model.draw(p,live()||!!free?.stage,view,w,h,resting?41:clock,resting||free?0:lean,resting?null:pulse,ratio,free,turn);
   if(canvas.dataset.ready!=='3d')canvas.dataset.ready='3d';
   canvas.hidden=false;
   document.body.classList.add('hasArena');
  }catch(error){
   valid=false;canvas.dataset.ready='fallback';console.warn('Arena unavailable',error);
   finish();announce();return;
  }
  if(!resting)frame=requestAnimationFrame(tick);
 }
 function tick(t){
  if(t-last<15){frame=requestAnimationFrame(tick);return;}
  draw(t);
 }
 function sync(){
  if(document.body.dataset.screen!=='arenas')free=null;
  if(!landing?.isConnected)landing=null;
  if(!valid||(!live()&&!browse())){if(!paused)finish();return;}
  room=live()?$('.mat')?.clientWidth||innerWidth:innerWidth;
  if(paused){paused=false;clock=41;wind=lean=0;pulse=null;}
  if(!frame)frame=requestAnimationFrame(draw);
 }
 // Let the main menu paint before compiling the harbor scene. A quick Resume can skip it altogether.
 function welcome(node){
  requestAnimationFrame(()=>{
   if(!node.isConnected)return;
   landing=node;
   sync();
  });
 }
 function assign(prefs){
  const ds=document.body.dataset;
  if(prefs.view==='arena'){ds.arena=which(prefs.port).id;ds.lens=lens(prefs.lens);}
  else{delete ds.arena;delete ds.lens;}
  const ctl=$('#cameraCycle');
  if(ctl){
   const name=lenses[lens(prefs.lens)];
   ctl.title='Camera · '+name+' · Change view';
   ctl.setAttribute('aria-label',ctl.title);
   ctl.querySelector('span').textContent=name;
  }
 }
 function mounted(){
  const row=$('.mat .divide');
  if(!live()||!row||match.view.battle||match.view.result||$('.mat .tray'))return;
  const label='Camera · '+lenses[lens(chosenPrefs.lens)]+' · Change view';
  row.insertAdjacentHTML('beforeend','<button id="cameraCycle" type="button" title="'+label+'" aria-label="'+label+'">'+
   '<svg viewBox="0 0 24 24"><path d="M3 8h4l2-3h6l2 3h4v12H3z"/><circle cx="12" cy="14" r="4"/></svg><span>'+lenses[lens(chosenPrefs.lens)]+'</span></button>');
  $('#cameraCycle').onclick=()=>{
   const steps=Object.keys(lenses);
   const next=steps[(steps.indexOf(lens(chosenPrefs.lens))+1)%steps.length];
   const prefs={...chosenPrefs,lens:next};
   applyPrefs(prefs);
   try{localRecords.write('grandline.preferences',prefs);}catch{ /* Applies for this visit. */ }
  };
 }
 function announce(){
  const node=$('#portName');
  if(!node||!browse())return;
  const at=ports.indexOf(desired);
  $('#exploreArena').hidden=!valid;
  if(!valid&&free)leaveOrbit();
  node.textContent=desired.name;
  $('#portSubtitle').textContent=valid?desired.description:'3D is unavailable here. You can still play on the night sea.';
  $('#portIndex').textContent='Arena '+String(at+1).padStart(2,'0')+' of '+ports.length;
  for(const item of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('[data-port]'))){
   const chosen=item.dataset.port===desired.id;
   item.setAttribute('aria-pressed',String(chosen));
   if(chosen)item.scrollIntoView({block:'nearest',inline:'nearest'});
  }
  for(const b of /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('button[data-lens]')))
   b.setAttribute('aria-pressed',String(b.dataset.lens===angle));
 }
 function choose(p,a){desired=which(p);angle=lens(a);announce();sync();}
 function pick(offset){choose(ports[(ports.indexOf(desired)+offset+ports.length)%ports.length].id,angle);}
 // Navigation around a miniature is always temporary. The play camera never turns the card hit targets.
 function leaveOrbit(){
  free=null;
  $('#portExplorer').hidden=true;$('#islandGallery').hidden=false;
  $('#exploreArena').focus({preventScroll:true});sync();
 }
 function travel(dx=0,dy=0,factor=1){
  if(!free)return;
  free.yaw=(free.yaw+dx)%(2*Math.PI);
  free.pitch=Math.max(-free.start,Math.min(1.11-free.start,free.pitch+dy));
  free.zoom=Math.max(.85,Math.min(2.6,free.zoom*factor));
  $('#distance').textContent=Math.round(free.zoom*100)+'%';
  $('#closer').disabled=free.zoom>=2.6;
  $('#farther').disabled=free.zoom<=.85;
  sync();
 }
 function resetOrbit(){
  free={stage:!!free?.stage,yaw:0,pitch:0,zoom:1,start:archipelago.tilt(angle)};
  travel();
 }
 function explore(){
  if(!valid)return;
  const section=$('#portExplorer');
  $('#islandGallery').hidden=true;section.hidden=false;
  section.innerHTML='<div id="orbitPad" tabindex="0" role="region" aria-label="Explore '+esc(desired.name)+'. Drag or use arrow keys to turn. Scroll or use plus and minus to zoom."></div>'+
   '<div class="orbitTop"><button type="button" id="outOfPort">'+icon('back')+' Arenas</button>'+
   '<strong>'+esc(desired.name)+'</strong><button type="button" id="showStage" aria-pressed="false">Show table</button></div>'+
   '<div class="orbitFoot"><p>Drag to turn · Scroll or pinch to zoom</p>'+
   '<div><button id="portLeft" aria-label="Turn left">'+icon('back')+'</button><button id="portRight" aria-label="Turn right">'+icon('forward')+'</button>'+
   '<button id="farther" aria-label="Zoom out">−</button><output id="distance">100%</output><button id="closer" aria-label="Zoom in">+</button>'+
   '<button id="centerPort">'+icon('again')+' Reset</button></div></div>';
  const pad=$('#orbitPad'),toggle=$('#showStage'),touches=new Map();
  const gap=()=>{const [a,b]=[...touches.values()];return b?Math.hypot(a.x-b.x,a.y-b.y):0;};
  pad.onpointerdown=e=>{
   if(e.button!==0)return;
   pad.setPointerCapture(e.pointerId);
   touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
  };
  pad.onpointermove=e=>{
   const previous=touches.get(e.pointerId);
   if(!previous)return;
   const span=gap();
   touches.set(e.pointerId,{x:e.clientX,y:e.clientY});
   if(touches.size>1){if(span>6&&gap()>6)travel(0,0,gap()/span);return;}
   travel((e.clientX-previous.x)*Math.PI*1.48/innerWidth,(e.clientY-previous.y)*1.43/innerHeight);
  };
  pad.onlostpointercapture=pad.onpointerup=pad.onpointercancel=e=>{touches.delete(e.pointerId);};
  pad.addEventListener('wheel',e=>{
   e.preventDefault();
   travel(0,0,Math.exp(-Math.max(-.24,Math.min(.24,e.deltaY*(e.deltaMode?.045:.002)))));
  },{passive:false});
  $('#outOfPort').onclick=leaveOrbit;
  $('#portLeft').onclick=()=>travel(-Math.PI/8);
  $('#portRight').onclick=()=>travel(Math.PI/8);
  $('#closer').onclick=()=>travel(0,0,1.2);
  $('#farther').onclick=()=>travel(0,0,1/1.2);
  toggle.onclick=()=>{
   free.stage=!free.stage;
   toggle.textContent=free.stage?'Show ship':'Show table';
   toggle.setAttribute('aria-pressed',String(free.stage));
   resetOrbit();
  };
  $('#centerPort').onclick=resetOrbit;
  resetOrbit();pad.focus({preventScroll:true});
 }
 function use(){
  const saved={...chosenPrefs,view:valid?'arena':'night',port:desired.id,lens:angle};
  applyPrefs(saved);
  try{localRecords.write('grandline.preferences',saved);}catch{/* Applies for this visit. */}
  liveCoach.enable($('#arenaLive').checked);
 }
 function catalog(app,guest){
  desired=which(chosenPrefs.port);angle=lens(chosenPrefs.lens);
  const select=Object.entries(lenses).map(([id,label])=>'<button type="button" data-lens="'+id+'">'+label+'</button>').join('');
  app.innerHTML='<section id="islandGallery">'+
   '<div class="portTop"><a class="brand" href="#home">'+icon('helm')+'<span>Grandline</span></a>'+
   '<div class="lensPicker" role="group" aria-label="Camera">'+select+'</div>'+
   '<div class="portExtras">'+(guest?'':'<button id="openTraining" type="button">'+icon('book')+'<span>Training</span></button>'+
   '<button id="enterCup" type="button">'+icon('star')+'<span>'+(harborCup.saved()?'Resume cup':'Harbor Cup')+'</span></button>')+
   '<a href="#home" id="portClose" title="Return to main menu" aria-label="Return to main menu">'+icon('close')+'</a></div></div>'+
   '<button type="button" class="prevIsland" aria-label="Previous arena">'+icon('back')+'</button>'+
   '<button type="button" class="nextIsland" aria-label="Next arena">'+icon('forward')+'</button>'+
   '<div class="portBase"><div class="portDetails"><div aria-live="polite"><div class="portIndexLine"><small id="portIndex"></small>'+
   '<button id="exploreArena" type="button">'+icon('rose')+' Explore</button></div><h1 id="portName"></h1><p id="portSubtitle"></p></div>'+
   '<div class="useArena"><div class="drillPick"'+(guest?' hidden':'')+'><label for="arenaDrill">Practice position</label>'+
   '<select id="arenaDrill">'+options({pressure:'Turn 9 · Choose an attack',search:'Turn 1 · Play Nami',pick:'Turn 1 · Search five cards',
    defend:'Turn 10 · Block or take it?',finish:'Turn 13 · Find the win',attack:'Turn 9 · Zoro vs Buggy',
    order:'Setup · Turn order',mulligan:'Setup · Keep or redraw',curve:'Turn 2 · Build a board',counter:'Turn 6 · Counter',
    cost:'Turn 6 · Pay the cost',rescue:'Turn 6 · Play from Trash'},'pressure')+'</select></div>'+
   '<div class="arenaButtons"><label class="toggle"'+(guest?' hidden':'')+'><input id="arenaLive" type="checkbox" checked> Live coach</label>'+
   '<button type="button" id="arenaUse">'+(guest?'Use for multiplayer':'Set sail')+'</button>'+
   (guest?'':'<button type="button" id="arenaLaunch" class="gold">'+icon('rose')+' Practice</button>')+'</div></div></div>'+
   '<div class="portStrip" role="group" aria-label="Arenas">'+ports.map((p,i)=>
    '<button type="button" data-port="'+p.id+'" title="'+p.name+'" aria-label="'+p.name+'"><i style="background-position:'+
    ((i%4)*100/3)+'% '+(Math.floor(i/4)*50)+'%"></i><span>'+compact(p.name)+'</span></button>').join('')+'</div></div></section>'+
   '<section id="portExplorer" hidden></section>';
  const remembered=localRecords.read('grandline.liveCoach',{});
  $('#arenaLive').checked=remembered.on!==false;
  $('#islandGallery').onclick=event=>{
   const b=/** @type {HTMLElement} */(event.target).closest('button');
   if(!b)return;
   if(b.dataset.port)choose(b.dataset.port,angle);
   if(b.dataset.lens)choose(desired.id,b.dataset.lens);
   if(b.classList.contains('prevIsland'))pick(-1);
   if(b.classList.contains('nextIsland'))pick(1);
   if(b.id==='exploreArena'){explore();return;}
   if(b.id==='openTraining'){use();location.hash='training';return;}
   if(b.id==='enterCup'){use();location.hash='cup';return;}
   if(b.id==='arenaUse'||b.id==='arenaLaunch'){
    use();
    if(b.id==='arenaUse')location.hash=guest?'lobby':'play';
    else watcher.start({example:true,drill:$('#arenaDrill').value});
   }
  };
  choose(desired.id,angle);
 }
 document.addEventListener('keydown',e=>{
  if(document.body.dataset.screen!=='arenas'||dialog.open||e.altKey||e.ctrlKey||e.metaKey||e.repeat||
     (e.target instanceof Element&&e.target.closest('select,input,textarea')))return;
  if(free){
   const cmd={Escape:leaveOrbit,ArrowLeft:()=>travel(-.18),ArrowRight:()=>travel(.18),ArrowUp:()=>travel(0,-.08),
    ArrowDown:()=>travel(0,.08),'+':()=>travel(0,0,1.15),'=':()=>travel(0,0,1.15),'-':()=>travel(0,0,1/1.15),Home:resetOrbit};
   if(Object.hasOwn(cmd,e.key)){e.preventDefault();cmd[e.key]();}
   return;
  }
  if(e.key==='Escape')location.hash='home';
  if(e.key==='ArrowRight'||e.key==='ArrowLeft'){e.preventDefault();pick(e.key==='ArrowRight'?1:-1);}
 });
 document.addEventListener('waterchange',sync);
 document.addEventListener('visibilitychange',()=>{if(document.hidden){cancelAnimationFrame(frame);frame=last=0;}else sync();});
 window.addEventListener('resize',sync);
 window.addEventListener('pointermove',e=>{
  if(paused||e.pointerType==='touch'||steady())return;
  wind=(e.clientX/innerWidth-.5)*(browse()?.34:.045);
 },{passive:true});
 const hit=(x,y,power)=>{if(!paused&&!free&&!steady())pulse=[x/(live()&&room?room:innerWidth),1-y/innerHeight,clock,power];};
 document.addEventListener('swell',event=>{const {x,y}=/** @type {CustomEvent} */(event).detail;hit(x,y,1);});
 document.addEventListener('pointerdown',e=>{if(!dialog.open)hit(e.clientX,e.clientY,.24);});
 canvas.addEventListener('webglcontextlost',e=>{e.preventDefault();model=null;valid=false;finish();announce();});
 canvas.addEventListener('webglcontextrestored',()=>{valid=true;announce();sync();});
 still.addEventListener('change',sync);
 return {catalog,assign,camera,selected,mounted,welcome};
})();
