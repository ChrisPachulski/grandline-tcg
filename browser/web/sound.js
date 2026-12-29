'use strict';
// A browser-local mix. No sound is scheduled until the player opts in.
const audioDeck=(()=>{
  const defaults={enabled:false,volume:55,music:35,surf:36,effects:72};
  let mix={...defaults},ctx,master,bus={},noise,musicTimer,bar=0;
  try{Object.assign(mix,JSON.parse(localStorage.getItem('grandline.mix')));}catch{}
  function note(channel,freq,duration,level,wait=0,end=freq,type='sine'){
    const osc=ctx.createOscillator(),gain=ctx.createGain(),t=ctx.currentTime+wait;
    osc.type=type;
    osc.frequency.setValueAtTime(freq,t);
    osc.frequency.exponentialRampToValueAtTime(end,t+duration);
    gain.gain.setValueAtTime(0,t);
    gain.gain.linearRampToValueAtTime(level,t+Math.min(.025,duration/4));
    gain.gain.exponentialRampToValueAtTime(.0001,t+duration);
    osc.connect(gain).connect(bus[channel]);
    osc.start(t);osc.stop(t+duration+.01);
  }
  function wash(channel,hz,duration,level,wait=0){
    const source=ctx.createBufferSource(),filter=ctx.createBiquadFilter(),gain=ctx.createGain();
    const t=ctx.currentTime+wait;
    source.buffer=noise;
    filter.type='bandpass';filter.frequency.value=hz;filter.Q.value=.62;
    source.connect(filter).connect(gain).connect(bus[channel]);
    gain.gain.setValueAtTime(0,t);
    gain.gain.linearRampToValueAtTime(level,t+duration*.27);
    gain.gain.exponentialRampToValueAtTime(.0001,t+duration);
    source.start(t,Math.random()*1.5,duration);
  }
  function music(){
    // Eight bars of a lilting plucked theme, with overlapping shoreline swells.
    const chords=[[146.83,220,293.66,369.99],[110,164.81,277.18,329.63],[123.47,185,246.94,293.66],[98,146.83,246.94,293.66]];
    const chord=chords[bar%4];
    const melody=[440,493.88,369.99,329.63,587.33,554.37,493.88,440][bar%8];
    [0,2,1,3,2,1].forEach((n,i)=>{
      note('music',chord[n],1.65,.2,i*.49);
      note('music',chord[n]*2,.55,.035,i*.49);
    });
    note('music',melody,2.4,.095,.46);
    note('music',melody*1.002,1.6,.048,.5);
    wash('surf',380,5.3,.44);wash('surf',1750,3.4,.078,.65);
    bar++;
  }
  function sync(){
    /** @type {NodeListOf<HTMLElement>} */(document.querySelectorAll('[data-mute]')).forEach(button=>{
      button.setAttribute('aria-pressed',String(mix.enabled));
      button.title=mix.enabled?'Mute audio':'Enable audio';
      button.setAttribute('aria-label',button.title);
    });
    if(!ctx)return;
    const audible=mix.enabled&&!document.hidden;
    master.gain.setTargetAtTime(audible?mix.volume/100:0,ctx.currentTime,.025);
    for(const name of Object.keys(bus))bus[name].gain.setTargetAtTime(mix[name]/100,ctx.currentTime,.025);
    if(audible && !musicTimer){music();musicTimer=setInterval(music,2940);}
    if(!audible){clearInterval(musicTimer);musicTimer=null;}
  }
  function unlock(){
    if(!mix.enabled)return;
    if(!ctx){
      const Audio=window.AudioContext||window.webkitAudioContext;
      if(!Audio)return;
      ctx=new Audio();
      master=ctx.createGain();master.gain.value=0;master.connect(ctx.destination);
      for(const name of ['music','surf','effects']){
        bus[name]=ctx.createGain();bus[name].gain.value=0;bus[name].connect(master);
      }
      noise=ctx.createBuffer(1,ctx.sampleRate*7,ctx.sampleRate);
      const samples=noise.getChannelData(0);
      for(let i=0;i<samples.length;i++)samples[i]=Math.random()*2-1;
      sync();
    }
    if(ctx.state==='suspended')ctx.resume().catch(()=>{});
  }
  function cue(kind){
    if(!ctx||!mix.enabled||document.hidden)return;
    const tone=(f,d,v,t=0,end=f)=>note('effects',f,d,v,t,end);
    switch(kind){
      case 'deal':for(let i=0;i<5;i++)wash('effects',2300,.12,.25,i*.095);break;
      case 'play':wash('effects',1600,.16,.35);tone(212,.17,.32,.04,77);break;
      case 'ability':wash('effects',1800,.26,.12);tone(587,.34,.085,.03);tone(880,.45,.07,.12);break;
      case 'strike':wash('effects',780,.36,.58);tone(167,.36,.51,.04,40);break;
      case 'don':tone(659,.3,.16);tone(988,.45,.16,.06);break;
      case 'unwrap':wash('effects',3100,.21,.25);wash('effects',5200,.22,.2,.17);
        for(let i=0;i<6;i++)wash('effects',2100,.09,.14,.28+i*.05);break;
      case 'flip':wash('effects',2800,.12,.16);tone(440,.095,.055,.035,660);break;
      case 'foil':tone(880,.32,.09);tone(1318.5,.45,.09,.08);tone(1760,.5,.06,.18);break;
      // Each rival has four notes of their own, before the first cards.
      case 'pressure':[293.66,440,587.33,880].forEach((f,i)=>{tone(f,.22,.17,.5+i*.11);});break;
      case 'control':[587.33,554.37,440,466.16].forEach((f,i)=>{tone(f,.5,.14,.5+i*.23);});break;
      case 'guard':[146.83,220,146.83,293.66].forEach((f,i)=>{tone(f,.75,.2,.5+i*.27);});break;
      case 'victory':
        wash('effects',950,1.4,.16);
        [293.66,440,587.33,739.99,880,1174.66].forEach((f,i)=>{tone(f,1.28,.14,i*.106);});
        tone(146.83,1.52,.23,.31);break;
      case 'pack': [293.66,369.99,440,587.33,880].forEach((f,i)=>{tone(f,1,.19,i*.12);});break;
      case 'defeat':tone(293.66,.75,.18);tone(220,1.2,.17,.24);break;
      case 'block':note('effects',520,.2,.2,0,500,'square');note('effects',784,.16,.11,0,760,'triangle');wash('effects',3200,.12,.25);break;
      case 'ko':wash('effects',420,.5,.6);tone(110,.5,.5,0,45);tone(330,.24,.17,.05,90);break;
      case 'life':tone(880,.12,.2,0,660);tone(587.33,.36,.22,.08,293.66);wash('effects',2600,.22,.3,.02);break;
      case 'counter':[523.25,659.25,783.99].forEach((f,i)=>{tone(f,.28,.13,i*.05);});break;
      case 'draw':wash('effects',3000,.09,.22);break;
      case 'meet':wash('effects',620,.9,.5);tone(98,.9,.34,0,65.4);tone(293.66,.8,.1,.05);tone(440,1,.08,.1);break;
      case 'turn':tone(392,.36,.15);tone(523.25,.55,.15,.16);break;
      default:tone(580,.085,.085,0,380);
    }
  }
  function save(){
    try{localStorage.setItem('grandline.mix',JSON.stringify(mix));}catch{}
    unlock();sync();
  }
  // The Audio page and the table's settings show the same controls over the same mix.
  function mixer(){
    const tracks={volume:'Master volume',music:'Music',surf:'Ocean ambience',effects:'Card & menu effects'};
    return '<div class="soundTitle"><h3>'+icon('music')+' Sound</h3><label class="toggle"><input id="enableAudio" type="checkbox" '+(mix.enabled?'checked':'')+'>Enable audio</label></div>'+
      '<div class="tracks">'+Object.entries(tracks).map(([key,title])=>'<label>'+title+'<output>'+mix[key]+'%</output><input type="range" min="0" max="100" value="'+mix[key]+'" data-track="'+key+'"></label>').join('')+'</div>';
  }
  function wire(){
    $('#enableAudio').onchange=e=>{mix.enabled=e.target.checked;save();cue('don');};
    $('.tracks').oninput=e=>{
      mix[e.target.dataset.track]=+e.target.value;
      e.target.previousElementSibling.textContent=e.target.value+'%';
      save();
    };
  }
  function screen(){
    $('#pageBody').innerHTML='<div class="pageTitle crewHeading"><h1>Audio</h1><a href="#settings">‹ Settings</a></div>'+
      '<section class="soundPanel">'+mixer()+
      '<div class="testSounds">'+['deal','don','strike','victory'].map(k=>'<button data-preview-sound="'+k+'">'+(k==='don'?'DON!!':k)+'</button>').join('')+'</div></section>';
    wire();
    $('.testSounds').onclick=e=>{
      const kind=e.target.dataset.previewSound;
      if(!kind)return;
      if(!mix.enabled){mix.enabled=true;$('#enableAudio').checked=true;save();}
      cue(kind);
    };
  }
  document.addEventListener('visibilitychange',sync);
  document.addEventListener('pointerdown',unlock);
  document.addEventListener('keydown',unlock);
  document.addEventListener('click',e=>{
    if(/** @type {Element} */(e.target).closest('[data-mute]')){mix.enabled=!mix.enabled;save();}
    if(/** @type {Element} */(e.target).closest('button,a')&&!/** @type {Element} */(e.target).closest('[data-preview-sound]'))cue('tap');
  },true);
  function events(state){
    if(state.view.result){if(state.earned)cue(state.view.result.winner===state.view.seat?'victory':'defeat');return;}
    if(state.ask.kind==='mulligan'){cue('deal');if(rivals.profile(state.settings))cue(state.settings.style);return;}
    if(window.motion?.active?.())return; // motion.js cues each hit, K.O., Life, draw and play as it animates
    const kinds=new Set(state.events.map(e=>e.kind));
    if(kinds.has('attack_declared')||kinds.has('battle_result')) cue('strike');
    else if(kinds.has('don_given')) cue('don');
    else if(kinds.has('card_played')||kinds.has('counter_used'))cue('play');
  }
  sync();
  return {cue,screen,events,sync,mixer,wire,button:()=>'<button data-mute aria-label="'+(mix.enabled?'Mute audio':'Enable audio')+'" aria-pressed="'+mix.enabled+'">'+icon('music')+'</button>'};
})();
window.audioDeck=audioDeck;
