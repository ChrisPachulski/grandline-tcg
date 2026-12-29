'use strict';
// The course: from the short texts through the guided games to real matches. What is done is read from the captain, and from the
// matches and stars it already has; a step only opens the screen it is played on. The server knows the lessons (course.json).
const course=(()=>{
  let catalog;
  const FIRST={id:'first',title:'Guided First Game',topic:'A whole match',about:'Every move of a first match marked, from the opening hand to the last hit.',deck:'ST-01',opponent:'ST-02'};
  const NEW=3;   // finished matches after which a captain who never opened the course is not new any more
  const games=()=>[FIRST,...catalog.course.games];
  const game=id=>games().find(g=>g.id===(id||'first'));
  // What the captain has of matches already played: the first game before the course existed, the stars and a ranked match.
  const receipts=()=>/** @type {any[]} */(Object.values((harbor.profile?harbor.voyage():localRecords.read('grandline.voyage.v1',{})).receipts||{}));
  const learned=id=>!!crew.course()['game:'+id]||id==='first'&&receipts().some(r=>r.mode==='guided'&&r.won);
  function stages(){
    const marks=crew.course();
    const levels=Object.entries(rivals.levels);
    const all=[
      {title:'Read',about:'Seven short texts: the rules, your decks and where things are.',steps:catalog.course.texts.map((id,i)=>(
        {key:'text:'+id,name:guides[i][0],title:guides[i][2],line:'read “'+guides[i][2]+'”',go:'Read it',done:!!marks['text:'+id],open:()=>hub.read(i)}))},
      {title:'Guided games',about:'Real matches with the next move marked and the reason for it. They pay nothing and can be played again.',steps:games().map(g=>(
        {key:'game:'+g.id,name:g.topic,title:g.title,about:g.about,go:'Go to the lesson',done:learned(g.id),open:()=>selection.begin({course:{mode:'guided',lesson:g.id==='first'?null:g.id}})}))},
      {title:'Rival captains',about:'Your own decisions now. Beat each captain for the star of that level, with any deck.',steps:levels.flatMap(([level,label])=>rivals.captains().map(([style,p])=>(
        {key:'rival:'+style+':'+level,name:label,title:p.name+' · '+p.role,line:p.name+' at '+label,go:'Face '+p.name,done:rivals.wins(style).has(level),open:()=>selection.begin({course:{mode:'bot',style,level}})})))},
      ...([{title:'Ranked',about:'Best of one, for your Deck Rank, against a person or the computer.',steps:[
        {key:'ranked',name:'Standard or Extra',title:'Finish a ranked match',line:'a ranked match',go:'Go to Ranked',done:receipts().some(r=>r.mode?.endsWith('_ranked')&&!r.conceded&&!r.brought),
          open:()=>selection.begin({course:{mode:'standard_ranked',computer:true}})}]}])
    ];
    // Whoever has never played learns by playing first.
    return trial.on()?[all[1],all[0],...all.slice(2)]:all;
  }
  const steps=()=>stages().flatMap(s=>s.steps);
  const next=()=>steps().find(s=>!s.done);
  // A guest on somebody's Mac has no captain here to keep it with, and no solo matches.
  const offered=()=>!!catalog?.course&&!catalog.guest;
  async function mark(step,on=true){
    if(!!crew.course()[step]===on)return;
    if(!harbor.profile)return crew.learn(step,on);
    // Kept for a retry on this device when the Mac cannot be reached; the page goes on either way.
    try{await harbor.change('course',{step,on});}catch{}
  }
  // A guided game is done once its last marked move was made. A captain on the Mac is marked there.
  function played({settings,view}){
    if(!harbor.profile&&view.result?.winner===view.seat&&view.result.reason!=='concession')mark('game:'+(settings.lesson||'first'));
  }
  // The line on the main menu: for a captain who has begun the course, or is new enough to need it.
  function pointer(){
    if(!offered()||crew.course().hidden)return '';
    const step=next();
    if(!step||!Object.keys(crew.course()).length&&receipts().filter(r=>r.mode!=='guided').length>=NEW)return '';
    return '<div class="coursePointer"><button data-course="'+step.key+'"><small>Course</small> Next: '+esc(step.line||step.title)+'</button>'+
      '<button data-course-menu="hide" aria-label="Take the course off the main menu" title="Take the course off the main menu">'+icon('close')+'</button></div>';
  }
  const about=s=>s.about?'<small>'+esc(s.name)+'</small><b>'+esc(s.title)+'</b><span>'+esc(s.about)+'</span>':'<small>'+esc(s.name)+'</small><b>'+esc(s.title)+'</b>';
  function page(){
    const all=steps(), done=all.filter(s=>s.done).length, step=next();
    $('#pageBody').insertAdjacentHTML('beforeend','<section class="courseNow"><div><small>'+(step?'Next step · '+esc(step.name):'Course complete')+'</small><h2>'+
      (step?esc(step.title):'You have sailed the whole course')+'</h2><label>'+done+' of '+all.length+' steps<progress value="'+done+'" max="'+all.length+'"></progress></label></div>'+
      (step?'<button class="gold" data-course="'+step.key+'">'+esc(step.go)+'</button>':'<button class="gold" data-solo>'+icon('sail')+' Set sail</button>')+'</section>'+
      '<div class="courseStages">'+stages().map((stage,i)=>'<section class="courseStage stage'+(i+1)+'"><h2>'+stage.title+' <span>'+stage.steps.filter(s=>s.done).length+' / '+stage.steps.length+'</span></h2><p>'+stage.about+'</p><ol>'+
        stage.steps.map((s,n)=>'<li><button data-course="'+s.key+'"'+(s.key===step?.key?' aria-current="step"':'')+(s.done?' class="done"':'')+'><i'+(s.done?' role="img" aria-label="Done">'+icon('check'):' aria-hidden="true">'+(n+1))+'</i><span>'+about(s)+'</span></button></li>').join('')+
      '</ol></section>').join('')+'</div>'+
      (step?'<p class="subtle courseMenu">The next step also stands on the main menu. <button data-course-menu="'+(crew.course().hidden?'show">Show it there':'hide">Take it off')+'</button></p>':''));
  }
  // Under a finished guided game: the next one still to be played, before anything else that is left.
  function onward(){
    const step=offered()&&(steps().find(s=>!s.done&&s.key.startsWith('game:'))||next());
    return step?'<button class="gold" data-course="'+step.key+'">'+(step.key.startsWith('game:')?'Next: '+esc(step.title):'Continue the course')+'</button><button id="rematch">Play again</button>':'<button class="gold" id="rematch">Play again</button>';
  }
  document.addEventListener('click',e=>{
    const b=/** @type {HTMLElement|null} */(/** @type {Element} */(e.target).closest?.('[data-course],[data-course-menu]'));
    if(!b||!offered())return;
    if(b.dataset.course)return void steps().find(s=>s.key===b.dataset.course)?.open();
    const on=b.dataset.courseMenu==='hide';
    mark('hidden',on).then(()=>{
      if(location.hash==='#course'){hub.reread();/** @type {HTMLElement|null} */($('[data-course-menu]'))?.focus();}
      else{b.closest('.coursePointer')?.remove();/** @type {HTMLElement|null} */($('.destinations [data-solo]'))?.focus();}
    });
  });
  return {init:data=>{catalog=data;},offered,mark,played,pointer,page,onward,games,game,learned};
})();
