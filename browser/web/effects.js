'use strict';

// What the water does when a card acts: light on the sea under the cards, in the acting card's colour. It draws what the
// server's events told this seat and decides nothing. Nobody waits for it: a move can be made while it still fades.
const effects=(()=>{
  // The six card colours as light on a dark sea. Black is a moonlit edge around spilled ink.
  const tints={Red:[255,98,74],Green:[54,214,142],Blue:[70,160,255],Purple:[180,120,255],Black:[164,182,214],Yellow:[255,204,70]};
  const brass=[243,204,134], frost=[239,244,237], ink='7,23,37';
  const TAU=Math.PI*2;
  const clamp=(v,a=0,b=1)=>Math.max(a,Math.min(b,v));
  const out=p=>1-(1-p)**3, rgba=(c,a)=>'rgba('+c.join()+','+clamp(a)+')';
  const pale=(c,by=.55)=>c.map(v=>Math.round(v+(255-v)*by));
  // Up quickly, then down slowly.
  const swell=(p,peak=.16)=>p<peak?p/peak:((1-p)/(1-peak))**1.5;
  const pace=()=>window.motion?.pace()||0;

  // ---- who acts --------------------------------------------------------------------------------------------
  // Only cards the events name or the board shows. The computer's reply can bring the record of a card the page has not met.
  let records={};
  const record=number=>records[number]||match.cards[number];
  const known=id=>{const c=Number.isInteger(id)&&lookup(id);return c&&{...c,record:record(c.number)};};
  const colours=r=>{
    const own=(r?.colors||[]).map(name=>tints[name]).filter(Boolean);
    return own.length?own.slice(0,2):[brass];
  };
  // 0 for a card of cost 1, 1 for a cost of 8 or more and for a Leader.
  const heft=r=>r?.category==='leader'?1:clamp(((r?.cost??3)-1)/7);
  // The card behind what happens next: a K.O. and a lost Life take the colour of the card that did it.
  let actor=null;
  function begin(cards){records=cards||{};actor=null;}
  function act(e){
    const number=e.card?.number, r=['attack_declared','battle_result'].includes(e.kind)?known(e.attacker)?.record:
      ['effect_started','event_activated','trigger_activated'].includes(e.kind)&&number?record(number):null;
    if(r)actor=r;
  }

  // ---- the stage ------------------------------------------------------------------------------------------
  // One canvas lies on the mat under everything on it, so no face, tag or number is ever covered. It exists only while
  // something moves, and moves into the new mat when the table is drawn again.
  let stage=null, pen=null, live=[], frame=0, wide=0, high=0;
  function lay(){
    const mat=$('.mat');
    if(!mat)return false;
    if(!stage){
      stage=document.createElement('canvas');
      stage.className='seaLight';
      stage.setAttribute('aria-hidden','true');
      pen=stage.getContext('2d');
    }
    if(stage.parentNode!==mat)mat.prepend(stage);
    return true;
  }
  function measure(){
    // The sheet itself, not the mat: over the table's own sea it reaches up to the window's edge (interface.css).
    const r=stage.getBoundingClientRect();
    if(r.width!==wide||r.height!==high||!stage.width||stage.width===300){
      wide=r.width;high=r.height;
      const scale=Math.min(devicePixelRatio||1,Math.sqrt(2400000/(wide*high)));
      stage.width=Math.round(wide*scale);
      stage.height=Math.round(high*scale);
    }
    return r;
  }
  function clear(){
    cancelAnimationFrame(frame);
    frame=0;
    live=[];
    stage?.remove();
    stage=pen=null;
    for(const label of document.querySelectorAll('.keyword'))label.remove();
  }
  function tick(now){
    live=live.filter(e=>now<e.from+e.ms);
    if(!live.length||!pace()||!lay())return clear();
    pen.setTransform(1,0,0,1,0,0);
    pen.clearRect(0,0,stage.width,stage.height);
    pen.setTransform(stage.width/wide,0,0,stage.height/high,0,0);
    for(const e of live)if(now>=e.from){
      pen.save();
      e.draw(clamp((now-e.from)/e.ms),(now-e.from)/e.pace);
      pen.restore();
    }
    frame=requestAnimationFrame(tick);
  }
  // Starts one effect. make gets a function from the window's coordinates to the mat's and returns what draws a frame.
  function run(kind,ms,make,wait=0){
    if(!pace()||!lay())return;
    const mat=measure(), at=r=>({x:r.x-mat.x+r.width/2,y:r.y-mat.y+r.height/2,w:r.width,h:r.height});
    live.push({kind,from:performance.now()+wait*pace(),ms:ms*pace(),pace:pace(),draw:make(at)});
    if(!frame)frame=requestAnimationFrame(tick);
  }

  // ---- light through water ---------------------------------------------------------------------------------
  // The folds of light the sea itself throws on its bed, as a tile of white with only their brightness.
  let folds=null;
  function tile(){
    if(folds)return folds;
    const {size,light}=shallows();
    folds=document.createElement('canvas');
    folds.width=folds.height=size;
    const paint=folds.getContext('2d'), data=paint.createImageData(size,size);
    for(let i=0;i<light.length;i++){
      data.data.fill(255,i*4,i*4+3);
      data.data[i*4+3]=255*clamp(.3+.7*clamp((light[i]/16-.55)/2.2)**1.15);
    }
    paint.putImageData(data,0,0);
    return folds;
  }
  const scratch=document.createElement('canvas');
  // Lights the shape that mask paints: the folds drift through it in the card's colour, two colours from side to side.
  function lit(to,{x,y,w,h},hues,time,strength,mask,{grain=1,detail=512}={}){
    const scale=Math.min(1.4,detail/Math.max(w,h)), W=Math.ceil(w*scale), H=Math.ceil(h*scale);
    if(scratch.width<W||scratch.height<H){scratch.width=Math.max(W,scratch.width);scratch.height=Math.max(H,scratch.height);}
    const c=scratch.getContext('2d');
    c.setTransform(1,0,0,1,0,0);
    c.globalCompositeOperation='source-over';
    c.clearRect(0,0,W,H);
    c.setTransform(scale,0,0,scale,-x*scale,-y*scale);
    mask(c);
    const water=c.createPattern(tile(),'repeat'), size=.62*grain;
    c.globalCompositeOperation='source-in';
    water.setTransform(new DOMMatrix([size,.1*size,-.1*size,size,time*.021,time*-.034]));
    c.fillStyle=water;
    c.fillRect(x,y,w,h);
    c.globalCompositeOperation='source-atop';
    const across=c.createLinearGradient(x,y,x+w,y);
    across.addColorStop(0,rgba(hues[0],1));
    across.addColorStop(.4,rgba(hues[0],1));
    across.addColorStop(.6,rgba(hues.at(-1),1));
    c.fillStyle=across;
    c.fillRect(x,y,w,h);
    to.save();
    to.globalCompositeOperation='lighter';
    // A second pass lets the brightest folds burn out to white, as light on water does.
    for(let left=strength;left>0;left--){
      to.globalAlpha=Math.min(1,left);
      to.drawImage(scratch,0,0,W,H,x,y,w,h);
    }
    to.restore();
  }
  function glow(to,x,y,r,colour,alpha,squash=1){
    if(r<=0||alpha<=0)return;
    to.save();
    to.translate(x,y);
    to.scale(1,squash);
    const g=to.createRadialGradient(0,0,0,0,0,r);
    g.addColorStop(0,'rgba('+colour+','+clamp(alpha)+')');
    g.addColorStop(.45,'rgba('+colour+','+clamp(alpha*.38)+')');
    g.addColorStop(1,'rgba('+colour+',0)');
    to.fillStyle=g;
    to.fillRect(-r,-r,2*r,2*r);
    to.restore();
  }
  // A line with soft shoulders: water has no hard edge.
  function soft(c,width,alpha,path,colour='255,255,255'){
    c.lineCap=c.lineJoin='round';
    for(const [k,a] of [[1.15,.07],[.85,.11],[.58,.19],[.33,.36],[.12,.8]]){
      c.lineWidth=Math.max(.6,width*k);
      c.strokeStyle='rgba('+colour+','+clamp(a*alpha)+')';
      c.beginPath();
      path(c);
      c.stroke();
    }
  }
  // Light alone lies flat. The dark trough behind a crest is what makes it stand up out of the water.
  const trough=(width,alpha,path)=>{
    // Round ends, and wide and faint outside to narrow and darker inside: the hollow has no edge of its own.
    pen.lineCap=pen.lineJoin='round';
    for(const [k,a] of [[1.5,.05],[1.15,.09],[.85,.13],[.55,.17],[.3,.2]]){
      pen.lineWidth=width*k;
      pen.strokeStyle='rgba(2,12,22,'+clamp(a*alpha)+')';
      pen.beginPath();
      path(pen);
      pen.stroke();
    }
  };
  // The outline of a flat card striking the water, which rounds off as it runs outward. Its edge is never quite regular.
  function outline(at,reach,round,phase,rough){
    const points=[], n=6-4*round, a=at.w/2+reach, b=at.h/2+reach, r=(a+b)/2;
    for(let i=0;i<=96;i++){
      const t=i/96*TAU, x=Math.cos(t), y=Math.sin(t);
      const box=(Math.abs(x/a)**n+Math.abs(y/b)**n)**(-1/n);
      const wave=1+rough*(Math.sin(t*5+phase)*.5+Math.sin(t*9-phase*2.3)*.32+Math.sin(t*17+phase*4)*.18);
      const d=(box+(r-box)*round)*wave;
      points.push([at.x+x*d,at.y+y*d]);
    }
    return c=>{points.forEach(([x,y],i)=>{if(i)c.lineTo(x,y);else c.moveTo(x,y);});};
  }
  // The light on the water comes from the upper left, so a crest is bright there and thin on its far side.
  function sheen(at,r,colour,alpha){
    const g=pen.createLinearGradient(at.x-r*.7,at.y-r*.7,at.x+r*.7,at.y+r*.7);
    for(const [stop,a] of [[0,1],[.38,.8],[.7,.2],[1,.45]])g.addColorStop(stop,rgba(colour,a*alpha));
    return g;
  }
  function crestLine(width,style,path){
    pen.lineCap=pen.lineJoin='round';
    pen.strokeStyle=style;
    pen.lineWidth=width;
    pen.beginPath();
    path(pen);
    pen.stroke();
  }
  const around=(at,r)=>({x:at.x-r,y:at.y-r,w:2*r,h:2*r});
  // Drops thrown up and out, falling back into the water.
  function drops(count,hues,{x,y},throwing){
    const all=Array.from({length:count},(_,i)=>({...throwing(i),hue:pale(hues[i%hues.length],.35+.4*Math.random()),born:Math.random()*.16,lasts:.55+.3*Math.random()}));
    return (to,p)=>{
      to.save();
      to.globalCompositeOperation='lighter';
      to.lineCap='round';
      for(const d of all){
        const q=(p-d.born)/d.lasts;
        if(q<=0||q>=1)continue;
        const spot=q=>{const s=d.near+(d.far-d.near)*out(q);return [x+(d.x||0)+Math.cos(d.angle)*s,y+(d.y||0)+Math.sin(d.angle)*s-d.lift*4*q*(1-q)];};
        const [a,b]=[spot(Math.max(0,q-.09)),spot(q)];
        to.strokeStyle=rgba(d.hue,(1-q)**.7*.95);
        to.lineWidth=d.size*(1-q*.55);
        to.beginPath();
        to.moveTo(...a);
        to.lineTo(...b);
        to.stroke();
      }
      to.restore();
    };
  }

  // ---- one idea for each moment ----------------------------------------------------------------------------
  // Played: the card lands flat on the sea. Its own outline runs out as a ring; a heavy card sends three and a high spray.
  function splash(node){
    const card=known(+node.dataset.card), r=node.getBoundingClientRect();
    if(!card)return;
    const hues=colours(card.record), big=heft(card.record), dark=card.record?.colors?.includes('Black');
    if(big>.5)document.dispatchEvent(new CustomEvent('swell',{detail:{x:r.x+r.width/2,y:r.y+r.height/2}}));
    run('splash',480+420*big,at=>{
      const c=at(r), u=c.w, far=u*(.75+2.35*big), rings=big<.25?1:big<.7?2:3, phase=Math.random()*TAU;
      const spray=drops(Math.round(9+34*big),hues,c,()=>({angle:Math.random()*TAU,near:u*.55,far:u*.75+far*(.35+.65*Math.random()),
        lift:u*(.12+.5*big)*Math.random(),size:u*(.02+.022*Math.random()*(1+big))}));
      return (p,t)=>{
        if(dark)glow(pen,c.x,c.y,far*.9+u,ink,.8*swell(p,.1));
        pen.save();
        pen.globalCompositeOperation='lighter';
        for(const [i,h] of hues.entries())glow(pen,c.x+(hues.length>1?(i-.5)*u:0),c.y,(u+far*.45)*(.7+.3*out(p)),h.join(),(.55+.25*big)*swell(clamp(p*2.1),.12));
        pen.restore();
        const ring=i=>clamp((p-i*.12)/(1-i*.05)), body=u*(.34+.2*big);
        for(let i=0;i<rings;i++)if(ring(i)>0)
          trough(body*.8,1.25*(1-ring(i))*(1-i*.3),outline(c,far*out(ring(i))-body*.6,out(ring(i)),phase+i,.03+.03*ring(i)));
        lit(pen,around(c,far+u*1.2),hues,t,(1.6+.5*big)*(1-p)**.8,m=>{
          for(let i=0;i<rings;i++){
            const q=ring(i);
            if(q>0)soft(m,body*(1-q*.35),(1-q)**.8*(1-i*.24),outline(c,far*out(q),out(q),phase+i,.03+.03*q));
          }
        },{grain:.85+.2*big,detail:620});
        pen.globalCompositeOperation='lighter';
        for(let i=0;i<rings;i++)if(ring(i)>0)
for(const [w,a] of [[.11,.35],[.035,1]])
            crestLine(u*w*(1+.5*big),sheen(c,far*out(ring(i))+u*.7,pale(hues[0],.78),a*(1-ring(i))**1.15*(1-i*.3)),outline(c,far*out(ring(i))+body*.14,out(ring(i)),phase+i,.03+.03*ring(i)));
        spray(pen,p);
      };
    });
  }

  // Event or Trigger: a tide runs from its card along its player's half.
  function tide(number,half,from,own){
    const r=record(number), hues=colours(r), big=heft(r);
    actor=r||actor;
    run('tide',620+160*big,at=>{
      const area=at(half), start=at(from).x, left=area.x-area.w/2, top=area.y-area.h/2, u=at(from).w*.5, phase=Math.random()*TAU;
      const edge=(x,lag=0)=>c=>{
        for(let i=0;i<=28;i++){
          const v=i/28, bow=Math.sin(v*Math.PI);
          const px=x-bow*u*.55+u*.1*Math.sin(v*8+phase+lag)+u*.03*Math.sin(v*19-phase*2), py=top+area.h*v;
          if(i)c.lineTo(px,py);else c.moveTo(px,py);
        }
      };
      return (p,t)=>{
        const x=start+(left-u-start)*(1-(1-p)**1.45), band=u*(2.6+1.7*big), fade=clamp((1-p)*2.2)*clamp(p*9);
        const view={x:left-u,y:top-u*.2,w:area.w+2*u,h:area.h+u*.4};
        lit(pen,view,hues,t*(own?1:-1),(1.7+.5*big)*fade,m=>{
          for(let i=0;i<9;i++)soft(m,band*.36,.62*(1-i/9)**1.2,edge(x+i*band/9,i*.5));
          soft(m,u*.55,1,edge(x+u*.12));
          m.globalCompositeOperation='destination-in';
          const veil=m.createLinearGradient(0,view.y,0,view.y+view.h);
          for(const [stop,a] of [[0,0],[.13,1],[.87,1],[1,0]])veil.addColorStop(stop,'rgba(0,0,0,'+a+')');
          m.fillStyle=veil;
          m.fillRect(view.x,view.y,view.w,view.h);
        },{grain:1.1,detail:760});
        pen.globalCompositeOperation='lighter';
        for(const [back,w,k] of [[0,.16,.4],[0,.05,1],[band*.38,.04,.45],[band*.7,.03,.25]]){
          const foam=pen.createLinearGradient(0,top,0,top+area.h);
          for(const [stop,a] of [[0,0],[.18,1],[.8,.8],[1,0]])foam.addColorStop(stop,rgba(pale(hues[0],.7),a*k*fade));
          crestLine(u*w,foam,edge(x+back,back/u));
        }
      };
    });
  }

  // Attack: the card's wake, two lines of foam opening behind it. start and end are the two cards in the window.
  function wake(id,start,end,windup,length){
    const r=known(id)?.record, hues=colours(r), big=heft(r);
    run('wake',windup+length+430,at=>{
      const a=at(start), b=at(end), dx=b.x-a.x, dy=b.y-a.y, span=Math.hypot(dx,dy)||1, u=Math.min(a.w,span*.7);
      const nx=-dy/span, ny=dx/span, open=u*(.62+.42*big), pad=u*1.5;
      const view={x:Math.min(a.x,b.x)-pad,y:Math.min(a.y,b.y)-pad,w:Math.abs(dx)+2*pad,h:Math.abs(dy)+2*pad};
      return (_,t)=>{
        const head=clamp((t-windup)/length)**1.6;
        if(!head)return;
        // Each point of the wake is as old as the time since the card passed it.
        const age=s=>Math.max(0,t-windup-length*(s*head)**(1/1.6)), late=clamp((t-windup-length)/430);
        const side=(sign,wide)=>c=>{
          for(let i=0;i<=26;i++){
            const s=i/26, f=s*head, w=sign*wide*(u*.1+open*Math.sqrt(age(s)/360))*(1+.05*Math.sin(s*9+sign*2));
            const x=a.x+dx*f+nx*w, y=a.y+dy*f+ny*w;
            if(i)c.lineTo(x,y);else c.moveTo(x,y);
          }
        };
        lit(pen,view,hues,t,(1.9+.6*big)*(1-late)**1.2,m=>{
          for(const sign of [-1,1])soft(m,u*(.24+.1*big),.95,side(sign,1));
          soft(m,u*(.5+.3*big),.4,side(1,.12));
          // The oldest water settles first.
          m.globalCompositeOperation='destination-in';
          const aged=m.createLinearGradient(a.x,a.y,a.x+dx*head,a.y+dy*head);
          aged.addColorStop(0,'rgba(0,0,0,'+(.55-.55*late)+')');
          aged.addColorStop(.6,'rgba(0,0,0,.9)');
          m.fillStyle=aged;
          m.fillRect(view.x,view.y,view.w,view.h);
        },{grain:.8,detail:620});
        pen.globalCompositeOperation='lighter';
        for(const sign of [-1,1])for(const [w,k] of [[.1,.3],[.03,.95]]){
          const foam=pen.createLinearGradient(a.x,a.y,a.x+dx*head,a.y+dy*head), hue=pale(hues[sign<0?0:hues.length-1],.75);
          foam.addColorStop(0,rgba(hue,.12*k));
          foam.addColorStop(1,rgba(hue,k*(1-late)**1.6));
          crestLine(u*w,foam,side(sign,1));
        }
      };
    });
  }
  // Landing: a wave breaks over the target and runs on the way the attack came. A repelled one is thrown back in the
  // defender's colour.
  function land(id,target,start,end,won){
    const hitter=known(id)?.record, r=won?hitter:known(target)?.record, hues=colours(r), big=heft(won?hitter:r);
    if(won&&big>.8)document.dispatchEvent(new CustomEvent('swell',{detail:{x:end.x+end.width/2,y:end.y+end.height/2}}));
    run('land',(won?520:430)+230*big,at=>{
      const a=at(start), b=at(end), u=b.w, way=Math.atan2(b.y-a.y,b.x-a.x)+(won?0:Math.PI), phase=Math.random()*TAU;
      const reach=u*(won?1.3+1.5*big:1+.5*big), open=won?1.25:.8, cos=Math.cos(way), sin=Math.sin(way);
      // A Leader stands close to the table's edge: the wave runs out sideways where it has no room ahead.
      const room=Math.max(u*.95,Math.min(cos>.01?(wide-b.x)/cos:cos<-.01?b.x/-cos:1e4,sin>.01?(high-b.y)/sin:sin<-.01?b.y/-sin:1e4)-u*.12);
      const bend=won?1.95:1.3;
      const spray=drops(Math.round((won?14:9)+26*big),hues,b,()=>({angle:way+(Math.random()+Math.random()-1)*open,near:u*.45,
        far:u*.8+reach*(.3+.75*Math.random()),lift:u*.3*Math.random(),size:u*(.022+.03*Math.random())}));
      // A crescent, thickest where it runs ahead.
      const crest=(m,q,width,strength,draw=soft)=>{
        const ahead=Math.min(u*.62+reach*out(q),u*.62+(room-u*.62)*out(q)), across=u*.5+reach*(won?1.2:.8)*out(q);
        for(let i=-13;i<13;i++){
          const f=(i+.5)/13, thick=Math.cos(f*Math.PI/2);
          const spot=j=>{
            const s=j/13*bend, n=1+.025*Math.sin(j*.7+phase)+.015*Math.sin(j*1.3-phase), f=Math.cos(s)*ahead*n, l=Math.sin(s)*across*n;
            return [b.x+cos*f-sin*l,b.y+sin*f+cos*l];
          };
          draw(m,Math.max(1,width*thick),strength*thick,c=>{c.moveTo(...spot(i));c.lineTo(...spot(i+1));});
        }
      };
      return (p,t)=>{
        pen.save();
        pen.globalCompositeOperation='lighter';
        glow(pen,b.x,b.y,u*(1.15+1.1*big),pale(hues[0],.25).join(),(won?.85:.5)*swell(p,.05)**1.3);
        pen.restore();
        lit(pen,around(b,reach+u*1.5),hues,t,(1.8+.8*big)*(1-p)**.8,m=>{
          crest(m,p,u*(.46+.26*big)*(1-.3*p),1);
          if(big>.4&&p>.14)crest(m,(p-.14)/.86,u*.3,.6);
        },{grain:.85,detail:620});
        pen.globalCompositeOperation='lighter';
        crest(pen,p,u*.05*(1+.6*big),1,(_,w,strength,path)=>crestLine(w,rgba(pale(hues[0],.8),strength*.95*(1-p)**1.2),path));
        spray(pen,p);
      };
    });
  }

  // Block: a breakwater. A straight wall of water stands up across the attack's way and holds, and the blow runs back off it.
  function wall(id,start,end){
    const r=known(id)?.record, hues=colours(r), big=heft(r);
    run('wall',660,at=>{
      const a=at(start), b=at(end), u=b.w, dx=a.x-b.x, dy=a.y-b.y, span=Math.hypot(dx,dy)||1, x=dx/span, y=dy/span;
      const near=clamp(span*.46,u*.75,u*1.5), mid={x:b.x+x*near,y:b.y+y*near}, half=u*(1.45+.55*big), back=Math.atan2(-y,-x);
      // back: how far behind the front, towards the blocker. Only the ends curl that way.
      const line=(back,grown)=>c=>{
        for(let i=0;i<=24;i++){
          const f=i/12-1, along=f*half*grown, deep=back+u*.12*f**4;
          const px=mid.x+x*deep-y*along, py=mid.y+y*deep+x*along;
          if(i)c.lineTo(px,py);else c.moveTo(px,py);
        }
      };
      const spray=drops(12,hues,mid,()=>{
        const f=(Math.random()*2-1)*half*.85;
        return {x:-y*f,y:x*f,angle:back+(Math.random()-.5)*1.6,near:u*.1,far:u*(.5+.6*Math.random()),lift:u*.2*Math.random(),size:u*(.02+.022*Math.random())};
      });
      return (p,t)=>{
        const hold=p<.55?1:1-((p-.55)/.45)**1.5, grown=out(clamp(p/.17));
        trough(u*.4,1.3*hold,line(-u*.24,grown));
        lit(pen,around(mid,half+u*.9),hues,t,2.1*hold,m=>{
          for(let i=0;i<6;i++)soft(m,u*.42,.85,line(u*(.08+i*.17),grown*(1-i*.035)));
          // Brightest at the face that takes the blow, thinning out towards the blocker.
          m.globalCompositeOperation='destination-in';
          const depth=m.createLinearGradient(mid.x-x*u*.2,mid.y-y*u*.2,mid.x+x*u*1.15,mid.y+y*u*1.15);
          for(const [stop,a] of [[0,1],[.3,.85],[.62,.32],[1,0]])depth.addColorStop(stop,'rgba(0,0,0,'+a+')');
          m.fillStyle=depth;
          m.fillRect(mid.x-half*2,mid.y-half*2,half*4,half*4);
        },{grain:.9,detail:620});
        pen.globalCompositeOperation='lighter';
        for(const [w,k] of [[.13,.4],[.045,1]])crestLine(u*w,rgba(pale(hues[0],.75),k*hold),line(0,grown));
        for(let k=0;k<3;k++){
          const q=clamp((p-.13-k*.09)/.5);
          if(q>0&&q<1)crestLine(u*.03,rgba(pale(hues[0],.45),.6*(1-q)**1.3),line(-u*(.1+.7*out(q)),.82-.16*k));
        }
        spray(pen,p);
      };
    });
  }

  // Counter: the water closes in on the card and holds it up, with bubbles rising past it.
  function lift(number,target,power){
    const r=record(number), hues=colours(r), big=clamp((power||1000)/2000);
    run('lift',620,at=>{
      const c=at(target), u=c.w, phase=Math.random()*TAU;
      const bubbles=Array.from({length:Math.round(9+13*big)},(_,i)=>({x:(i%2?1:-1)*(.52+.5*Math.random())*u,born:Math.random()*.42,size:u*(.03+.055*Math.random()),sway:Math.random()*TAU,rise:.85+.5*Math.random()}));
      return (p,t)=>{
        const close=out(clamp(p/.6)), fade=clamp((1-p)*2.4);
        lit(pen,around(c,u*2.9),hues,-t,(1.8+.6*big)*fade*clamp(p*8),m=>{
          for(let i=0;i<3;i++){
            const q=out(clamp((p-i*.1)/.55));
            soft(m,u*(.24+.12*i*(1-q)),.35+.65*q,outline(c,u*(.95+.25*big)*(1-q)*(1+i*.2)+u*.07,(1-q)*.55,phase+i,.035*(1-q)));
          }
        },{grain:.8});
        pen.save();
        pen.globalCompositeOperation='lighter';
        soft(pen,u*.12,.8*close*fade,outline(c,u*.06,0,phase,0),pale(hues[0],.45).join());
        for(const [i,b] of bubbles.entries()){
          const q=(p-b.born)/.58;
          if(q<=0||q>=1)continue;
          pen.strokeStyle=rgba(pale(hues[i%hues.length],.5),Math.sin(q*Math.PI));
          pen.lineWidth=Math.max(1,u*.02);
          pen.beginPath();
          pen.arc(c.x+b.x+Math.sin(q*7+b.sway)*u*.05,c.y+c.h*(.62-b.rise*1.15*q),b.size*(.6+.4*q),0,TAU);
          pen.stroke();
        }
        pen.restore();
      };
    });
  }

  // K.O.: the sea opens where the card stood and closes over it.
  function sink(id,at0){
    const own=known(id)?.record, hues=colours(actor||own), big=heft(own);
    run('sink',700,at=>{
      const c=at(at0), u=c.w, far=u*(1.35+.75*big), turn=Math.random()*TAU;
      return (p,t)=>{
        const open=swell(p,.24), r=far*(1-.72*p**1.7);
        glow(pen,c.x,c.y,r*.95,ink,1.1*open);
        glow(pen,c.x,c.y,r*.55,'2,8,15',1.3*open);
        const arm=(k,shift=0)=>m=>{
          for(let i=0;i<=30;i++){
            const f=i/30, d=r*(1-f)**1.25+u*.05, s=turn+k*TAU/3+shift+f*3.9+p*5.2;
            if(i)m.lineTo(c.x+Math.cos(s)*d,c.y+Math.sin(s)*d*.94);else m.moveTo(c.x+Math.cos(s)*d,c.y+Math.sin(s)*d*.94);
          }
        };
        lit(pen,around(c,far+u*.5),hues,t,2.3*open,m=>{
          for(let k=0;k<3;k++){soft(m,u*.46,1,arm(k));soft(m,u*.3,.6,arm(k,.55));}
          // The arms thin out where the still water begins.
          m.globalCompositeOperation='destination-in';
          const rim=m.createRadialGradient(c.x,c.y,0,c.x,c.y,r);
          for(const [stop,a] of [[0,1],[.45,.9],[1,0]])rim.addColorStop(stop,'rgba(0,0,0,'+a+')');
          m.fillStyle=rim;
          m.fillRect(c.x-far-u,c.y-far-u,2*(far+u),2*(far+u));
        },{grain:.75});
        pen.globalCompositeOperation='lighter';
        for(let k=0;k<3;k++)for(const [w,a] of [[.1,.3],[.032,1]]){
          const foam=pen.createRadialGradient(c.x,c.y,0,c.x,c.y,r), hue=pale(hues[k%hues.length],.75);
          for(const [stop,b] of [[0,.9],[.5,.8],[1,0]])foam.addColorStop(stop,rgba(hue,a*b*open));
          crestLine(u*w,foam,arm(k));
        }
      };
    });
  }

  // Life: the ice around the Leader breaks into plates, and one crack runs to the Life count.
  function shatter(leader,life){
    const hues=colours(actor), arms=11;
    run('shatter',760,at=>{
      const c=at(leader), goal=at(life), u=c.w, reach=[.5,.98,1.55,2.3];
      const turn=Math.random()*TAU, spokes=Array.from({length:arms},(_,i)=>{
        const a=turn+(i+(Math.random()-.5)*.55)/arms*TAU, last=Math.random()<.45?3:2;
        return reach.slice(0,last+1).map((r,j)=>{const s=a+(j?(Math.random()-.5)*.16:0), d=u*r*(1+(Math.random()-.5)*.22);return [c.x+Math.cos(s)*d,c.y+Math.sin(s)*d];});
      });
      const cracks=spokes.map(line=>({line:[[c.x,c.y],...line],width:u*.026,late:0})), plates=[];
      spokes.forEach((own,i)=>{
        const next=spokes[(i+1)%arms];
        for(const j of [1,2])if(Math.random()<(j===1?.5:.22))cracks.push({line:[own[j],next[j]],width:u*.016,late:.03+.05*j});
        plates.push([own[0],own[1],next[1],next[0]],[own[1],own[2],next[2],next[1]]);
      });
      const toward=[[c.x,c.y]];
      for(let i=1;i<4;i++)toward.push([c.x+(goal.x-c.x)*i/4+(Math.random()-.5)*u*.2,c.y+(goal.y-c.y)*i/4+(Math.random()-.5)*u*.2]);
      cracks.push({line:[...toward,[goal.x,goal.y]],width:u*.05,late:0});
      const facets=plates.map((points,i)=>{
        const x=points.reduce((s,p)=>s+p[0],0)/4, y=points.reduce((s,p)=>s+p[1],0)/4, out=Math.atan2(y-c.y,x-c.x);
        return {points,x,y,late:i%2?.1:.04,dx:Math.cos(out)*u*(.12+.3*Math.random()),dy:Math.sin(out)*u*(.12+.3*Math.random()),spin:(Math.random()-.5)*.5,
          shine:.04+.32*Math.random()**2.2,hue:Math.random()<.34?pale(hues[i%hues.length],.25):frost};
      });
      const trace=(k,p)=>m=>{
        const shown=clamp((p-k.late)/.13)*(k.line.length-1);
        m.moveTo(...k.line[0]);
        for(let i=1;i<=Math.ceil(shown);i++){
          const f=Math.min(1,shown-i+1), [ax,ay]=k.line[i-1], [bx,by]=k.line[i];
          m.lineTo(ax+(bx-ax)*f,ay+(by-ay)*f);
        }
      };
      return (p,t)=>{
        const fade=p<.32?1:((1-p)/.68)**1.5, apart=clamp((p-.2)/.8);
        lit(pen,around(c,u*2.7),hues,t*.25,1.1*fade,m=>{
          const g=m.createRadialGradient(c.x,c.y,u*.3,c.x,c.y,u*2.6*clamp(p/.14+.2));
          g.addColorStop(0,'rgba(255,255,255,.75)');
          g.addColorStop(1,'rgba(255,255,255,0)');
          m.fillStyle=g;
          m.fillRect(c.x-u*2.7,c.y-u*2.7,u*5.4,u*5.4);
        },{grain:.6});
        pen.save();
        pen.globalCompositeOperation='lighter';
        // The plates catch the light one by one, then drift apart.
        for(const f of facets){
          const show=clamp((p-f.late)/.06);
          if(!show)continue;
          pen.save();
          pen.translate(f.x+f.dx*apart,f.y+f.dy*apart);
          pen.rotate(f.spin*apart);
          pen.scale(1-.22*apart,1-.22*apart);
          pen.fillStyle=rgba(f.hue,f.shine*show*fade*1.4);
          pen.beginPath();
          for(const [x,y] of f.points)pen.lineTo(x-f.x,y-f.y);
          pen.closePath();
          pen.fill();
          pen.strokeStyle=rgba(f.hue,.35*show*fade);
          pen.lineWidth=Math.max(.7,u*.008);
          pen.stroke();
          pen.restore();
        }
        pen.lineCap='round';
        pen.lineJoin='miter';
        for(const k of cracks)for(const [w,colour,a] of [[k.width*3,hues[0],.2],[k.width*.8,frost,.95]]){
          pen.lineWidth=Math.max(.8,w);
          pen.strokeStyle=rgba(colour,a*fade*(1-.6*apart));
          pen.beginPath();
          trace(k,p)(pen);
          pen.stroke();
        }
        pen.restore();
      };
    });
  }

  // Ability: a compass rose opens behind the card and swings to north.
  function rose(node,number,wait=0){
    const r=record(number), hues=colours(r), box=node.getBoundingClientRect();
    run('rose',640,at=>{
      const c=at(box), u=c.w;
      return (p,t)=>{
        const show=clamp(p*6)*clamp((1-p)*2.6), size=u*(.9+.42*out(clamp(p/.5))), turn=-.85*(1-out(clamp(p/.62)));
        pen.save();
        pen.globalCompositeOperation='lighter';
        glow(pen,c.x,c.y,size*1.5,hues[0].join(),.42*show);
        pen.restore();
        lit(pen,around(c,size*1.6),hues,t,1.5*show,m=>{soft(m,u*.34,.85,s=>{s.arc(c.x,c.y,size*1.04,0,TAU);});},{grain:.8});
        pen.translate(c.x,c.y);
        pen.rotate(turn);
        pen.globalCompositeOperation='lighter';
        for(let i=0;i<8;i++){
          const long=i%2?.98:1.5, hue=hues[Math.floor(i/4)%hues.length];
          pen.save();
          pen.rotate(i*Math.PI/4);
          // Each point is lit on one side, as on a chart.
          for(const [sign,colour,a] of [[-1,pale(hue,.3),.66],[1,hue,.3]]){
            pen.fillStyle=rgba(colour,a*show);
            pen.beginPath();
            pen.moveTo(0,-size*long);
            pen.lineTo(sign*size*.17,-size*.42);
            pen.lineTo(0,0);
            pen.fill();
          }
          pen.restore();
        }
        pen.strokeStyle=rgba(pale(hues.at(-1),.3),.8*show);
        pen.lineWidth=Math.max(1,u*.016);
        pen.beginPath();
        pen.arc(0,0,size*1.04,0,TAU);
        for(let i=0;i<48;i++){
          const a=i*TAU/48, inner=i%4?1.08:1.02;
          pen.moveTo(Math.cos(a)*size*inner,Math.sin(a)*size*inner);
          pen.lineTo(Math.cos(a)*size*1.13,Math.sin(a)*size*1.13);
        }
        pen.stroke();
      };
    },wait);
  }

  // ---- the keyword that matters now ------------------------------------------------------------------------
  // Only a keyword the server lists on the card. moment is attack, land or block.
  function word(id,moment,target){
    const card=known(id), has=name=>card?.keywords?.includes(name)?name:'';
    if(!card)return '';
    if(moment==='block')return has('Blocker');
    if(moment==='attack')return (card.played_turn===match.view.turn&&(has('Rush')||has('Rush: Character')))||has('Unblockable');
    const leader=[match.view.you.leader.id,match.view.opponent.leader.id].includes(target);
    return leader?[has('Double Attack'),has('Banish')].filter(Boolean).join(' · '):'';
  }
  function name(id,r,moment,target){
    const text=pace()?word(id,moment,target):'';
    if(!text)return null;
    const label=document.createElement('strong');
    label.className='keyword';
    label.setAttribute('aria-hidden','true');
    label.textContent=text;
    label.style.fontSize=clamp(r.width*.17,11,22)+'px';
    document.body.append(label);
    const half=label.offsetWidth/2+4;
    label.style.left=clamp(r.x+r.width/2,half,innerWidth-half)+'px';
    label.style.top=r.y+r.height*.6+'px';
    label.animate([{opacity:0,scale:.7},{opacity:1,scale:1.08,offset:.14},{opacity:1,scale:1,offset:.24},{opacity:1,scale:1,offset:.8},{opacity:0,scale:1}],
      {duration:900*pace(),easing:'ease-out',fill:'both'}).finished.then(()=>label.remove(),()=>label.remove());
    return label;
  }

  // ---- the face-off ----------------------------------------------------------------------------------------
  // Before the opening deal the two Leaders come in on their own water. Where it meets, the helm turns once; then each card
  // goes to its captain's portrait. Any click or key ends it at once.
  let leave=null;
  async function faceoff(){
    leave?.();
    if(!pace() || !$('.opening .duel'))return;
    const sides=['opponent','you'].map(side=>{
      const {number}=match.view[side].leader, r=record(number);
      return {side,number,hues:colours(r),name:r?.name||'',captain:playerName(side==='you')};
    });
    const screen=document.createElement('section');
    screen.className='faceoff';
    screen.setAttribute('aria-hidden','true');
    screen.innerHTML='<canvas></canvas>'+sides.map(s=>'<figure class="champion '+s.side+'"><img src="/art/'+s.number+'" alt=""><figcaption><strong>'+
      esc(s.name)+'</strong><span>'+esc(s.captain)+'</span></figcaption></figure>').join('')+'<i class="meeting">'+icon('helm')+'</i>';
    document.body.append(screen);
    const ended=/** @type {Promise<void>} */(new Promise(resolve=>{leave=()=>resolve();})), stop=leave;
    const quit=()=>stop();
    for(const event of ['pointerdown','keydown','hashchange','resize'])window.addEventListener(event,quit,{capture:true});
    let drawing=0;
    try{
      // A picture that is slow to arrive is not waited for: the match matters more.
      const ready=Promise.all([...screen.querySelectorAll('img')].map(img=>img.decode())).then(()=>true,()=>false);
      if(!await Promise.race([ready,ended.then(()=>false),new Promise(resolve=>setTimeout(()=>resolve(false),700))]))return;
      const total=1500*pace(), upright=innerHeight>innerWidth, begun=performance.now();
      const move=(node,frames)=>node.animate(frames,{duration:total,fill:'both'});
      for(const {side} of sides){
        const card=screen.querySelector('.'+side+' img'), words=screen.querySelector('.'+side+' figcaption'), sign=side==='you'?-1:1;
        const r=card.getBoundingClientRect(), goal=$('.captain.'+side+' .avatar')?.getBoundingClientRect();
        const away=upright?'0px '+-sign*innerHeight*.6+'px':sign*innerWidth*.6+'px 0px', drift=upright?'0px '+-sign*10+'px':sign*14+'px 0px';
        const home=goal?.width?{translate:goal.x+goal.width/2-r.x-r.width/2+'px '+(goal.y+goal.height/2-r.y-r.height/2)+'px',scale:goal.width/r.width}:{translate:drift,scale:.9};
        move(card,[{translate:away,scale:1.12,rotate:sign*7+'deg',opacity:1,easing:'cubic-bezier(.12,.8,.24,1)'},
          {translate:drift,scale:1,rotate:sign*1.5+'deg',opacity:1,offset:.34,easing:'linear'},
          {translate:'0px 0px',scale:1.015,rotate:sign*.8+'deg',opacity:1,offset:.79,easing:'cubic-bezier(.6,0,.75,.4)'},
          {...home,rotate:'0deg',opacity:0}]);
        move(words,[{opacity:0,translate:drift},{opacity:0,translate:drift,offset:.2,easing:'ease-out'},{opacity:1,translate:'0px 0px',offset:.38},
          {opacity:1,translate:'0px 0px',offset:.77},{opacity:0,translate:'0px 0px',offset:.88},{opacity:0,translate:'0px 0px'}]);
      }
      move(screen.querySelector('.meeting'),[{opacity:0,scale:.2,rotate:'-120deg'},{opacity:0,scale:.2,rotate:'-120deg',offset:.3,easing:'cubic-bezier(.16,1,.3,1)'},
        {opacity:1,scale:1,rotate:'0deg',offset:.56},{opacity:1,scale:1,rotate:'0deg',offset:.8},{opacity:0,scale:1.5,rotate:'20deg',offset:.95},{opacity:0}]);
      const canvas=screen.querySelector('canvas'), to=canvas.getContext('2d'), w=innerWidth, h=innerHeight, scale=Math.min(devicePixelRatio||1,Math.sqrt(2400000/(w*h)));
      canvas.width=Math.round(w*scale);
      canvas.height=Math.round(h*scale);
      const spray=drops(46,[...sides[1].hues,...sides[0].hues],{x:w/2,y:h/2},i=>({angle:(upright?0:Math.PI/2)+(i%2?Math.PI:0)+(Math.random()-.5)*1.5,
        near:10,far:Math.min(w,h)*(.2+.55*Math.random()),lift:30*Math.random(),size:1.5+3*Math.random()}));
      let met=false;
      const draw=now=>{
        const p=clamp((now-begun)/total), come=out(clamp(p/.34)), hit=clamp((p-.32)/.4), gone=clamp((1-p)/.2);
        if(p>=.32 && !met){met=true;window.audioDeck?.cue('meet');}
        if(p>.79)screen.classList.add('leaving');
        to.setTransform(1,0,0,1,0,0);
        to.clearRect(0,0,canvas.width,canvas.height);
        to.setTransform(scale,0,0,scale,0,0);
        // The seam leans, so each side of the window matches its half of the table: the rival above, you below.
        const long=upright?w:h, short=upright?h:w, band=short*.5;
        for(const s of sides){
          const sign=(s.side==='you'?-1:1)*(upright?-1:1);
          const front=back=>c=>{
            for(let i=0;i<=30;i++){
              const v=i/30, lean=(v-.5)*(upright?-.12:-.16)*short;
              const across=short/2+lean+sign*((1-come)*short*.62+back)+short*.012*Math.sin(v*13+now/170*sign+back)+short*.007*Math.sin(v*29-now/120);
              const [x,y]=upright?[v*long,across]:[across,v*long];
              if(i)c.lineTo(x,y);else c.moveTo(x,y);
            }
          };
          lit(to,{x:0,y:0,w,h},s.hues,(now-begun)/pace()*sign*-.6,(1.25+1.5*swell(hit,.08))*gone,m=>{
            for(let i=0;i<10;i++)soft(m,band*.3,.42*(1-i/10)**1.3,front(band*(i/10+.04)));
            soft(m,short*.02,.9,front(0));
          },{grain:1.7,detail:900});
        }
        if(hit>0 && hit<1){
          to.save();
          to.globalCompositeOperation='lighter';
          glow(to,w/2,h/2,Math.min(w,h)*(.3+.5*out(hit)),frost.join(),.75*swell(hit,.08)**1.5);
          to.restore();
          spray(to,hit);
        }
        drawing=requestAnimationFrame(draw);
      };
      drawing=requestAnimationFrame(draw);
      await Promise.race([ended,new Promise(resolve=>setTimeout(resolve,total))]);
    }finally{
      cancelAnimationFrame(drawing);
      for(const event of ['pointerdown','keydown','hashchange','resize'])window.removeEventListener(event,quit,{capture:true});
      if(leave===stop)leave=null;
      screen.remove();
    }
  }

  for(const event of ['resize','hashchange'])window.addEventListener(event,clear);
  document.addEventListener('waterchange',()=>{if(!pace())clear();});
  return {begin,act,splash,tide,wake,land,wall,lift,sink,shatter,rose,name,faceoff,clear,showing:()=>live.map(e=>e.kind)};
})();
window.effects=effects;
