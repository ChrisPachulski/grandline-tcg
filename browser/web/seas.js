'use strict';

// The seas a match can be played on, and what a playmat is there. The table is one scene (seaScene in table.js: the moon over the
// rival's Leader, its road, the mirrored cards). An environment is the weather of that scene, and a playmat is the light that
// lies in the water under its owner's cards. Everything is drawn here, in code. The names, in the order they are saved, are in
// store.json with those of the sleeves and playmats.
const seas=(()=>{
  // What each environment gives the one shader below. Colours are light, 0 to 1. A line with a name of the shader adds to the
  // place it is written into: heavens is every direction of the sky, and so also what the waves mirror.
  const calmSky={
    low:'.052,.150,.200', high:'.013,.043,.082', rise:'.30', glow:'.231,.220,.1705', halo:'.0672,.1008,.1134', heavens:'',
    stars:'.978', cloud:'.07,.16,.2', lining:'.55,.5,.36', cover:'smoothstep(.05,.42,puff+.12)*.42',
    face:'1.,.955,.83', seas:'.80,.77,.67', ring:'.95,.82,.55', veil:'1.-.35*cloud', sky:'',
    haze:'.10,.225,.27', deep:'.010,.062,.090', shoal:'.016,.135,.165', crest:'.021,.0714,.0714', chop:'1.', mirror:'.42', sheen:'.025', bend:'4.2',
    lap:'.62,.80,.82', road:'1.,.87,.62', defs:'', sea:'', near:'', quiet:'.5', quieter:'.58', flank:'1.'
  };
  // Two low islands on the skyline, the nearer one with palms. x and the height are shares of the window's height.
  const tropics=`
  float isle(float x){
    float wide=min(1.,view.x/view.y*.65);
    vec2 a=vec2(x+.485*wide,x-.60*wide)/vec2(.085,.120);
    return .020*exp(-a.x*a.x)+.013*exp(-a.y*a.y)+.006*exp(-sq(a.x*1.7-1.4));
  }
  float islet(float x){return smoothstep(.0012,.006,isle(x));}
  float palm(vec2 q,float high,float lean){
    float bow=lean*q.y*q.y/high;
    float trunk=smoothstep(.0016,.0007,abs(q.x-bow))*step(0.,q.y)*step(q.y,high);
    vec2 v=q-vec2(lean*high,high);
    v.y+=v.x*v.x*26.;
    float leaf=.0185*(.22+.78*pow(abs(sin(atan(v.y,v.x)*2.5+.5)),1.5));
    return max(trunk,smoothstep(leaf,leaf-.0022,length(v)));
  }
  float land(vec2 s){
    float x=s.x+.485*min(1.,view.x/view.y*.65), h=-s.y, ground=isle(s.x);
    float dark=smoothstep(.0012,-.0012,h-ground)*step(.0012,ground);
    return max(dark,max(palm(vec2(x+.030,h-.016),.040,-.24),max(palm(vec2(x-.004,h-.018),.050,.20),palm(vec2(x-.040,h-.013),.030,.38))));
  }`;
  const seasons=[
    // Tropical: a warm clear night over a lagoon. The river of stars, two low islands, and moonlight folded on the sand below.
    {defs:tropics, low:'.060,.205,.215', high:'.020,.034,.100', rise:'.26', glow:'.26,.205,.13', halo:'.105,.105,.085', stars:'.962',
      cloud:'.05,.13,.17', cover:'smoothstep(.16,.50,puff+.10)*.25', face:'1.,.925,.745', seas:'.86,.74,.56', ring:'1.,.74,.42',
      sky:`
      vec2 r=vec2(s.x*.86-s.y*1.9-.42,s.x*.30+s.y*1.1);
      float dust=slope(r*vec2(.9,.6)+.4).x+.7*slope(r*2.3).y;
      float river=exp(-r.x*r.x*(16.+20.*dust))*smoothstep(0.,-.09,s.y);
      col+=(vec3(.17,.15,.25)+vec3(.16,.09,.05)*dust)*river*(.42+.9*max(dust,0.));
      col+=vec3(.8,.85,.9)*step(.90,star)*river*exp(-dot(off,off)*70.)*.45;
      if(s.y>-.085)col=mix(col,vec3(.012,.040,.050),land(s));`,
      haze:'.115,.265,.275', deep:'.004,.086,.104', shoal:'.010,.225,.222', crest:'.022,.108,.098', lap:'.42,.93,.86', road:'1.,.83,.55',
      sea:'col*=1.-.55*smoothstep(.030,0.,sy)*islet(s.x);',
      near:'col+=vec3(.035,.225,.205)*pow(folds*1.9,1.5)*smoothstep(.14,.80,sy)*lit*mix(.35,1.,open);'},
    // Sunset: the last light. The sun stands low, the sky burns down from it to the sides, and the water is wine and copper.
    {low:'.155,.066,.088', high:'.036,.030,.082', rise:'.24', glow:'.42,.23,.08', halo:'.36,.125,.035',
      heavens:'c+=vec3(.40,.135,.045)*exp(-up*11.)*exp(-d.x*d.x*3.4)+vec3(.10,.020,.055)*exp(-up*4.5);',
      stars:'.990', cloud:'.105,.040,.070', lining:'.95,.42,.16', cover:'smoothstep(.10,.34,slope(vec2(s.x*.42+time*.0014,s.y*6.5)).y+.5*slope(vec2(s.x*1.2,s.y*11.+.4)).y+.10)*.80',
      face:'1.10,.90,.60', seas:'1.10,.90,.60', ring:'1.,.48,.18', veil:'1.-.42*cloud',
      sky:'col=mix(col,col*vec3(1.,.66,.42),disc*smoothstep(-.9,.9,m.y));',
      haze:'.30,.125,.095', deep:'.028,.020,.052', shoal:'.110,.045,.085', crest:'.105,.040,.045', lap:'.92,.66,.50', road:'1.,.56,.25', quiet:'.40', quieter:'.48', flank:'.80'},
    // Moonlit: the night sea as it was first drawn.
    {},
    // Storm: weather far off. The moon is behind the bank, the sea is steel and runs higher, and now and then the sky lights up.
    {low:'.062,.098,.108', high:'.012,.020,.030', rise:'.16', glow:'.13,.15,.145', halo:'.060,.078,.080',
      heavens:'c+=vec3(.210,.250,.190)*exp(-up*42.);c+=vec3(.34,.42,.58)*bolt.y*exp(-up*6.)*exp(-sq(d.x-bolt.x)*7.);',
      stars:'2.', cloud:'.009,.016,.024', lining:'.46,.53,.50', cover:'smoothstep(-.10,.26,puff+.7*slope(vec2(s.x*1.7+time*.004,s.y*5.2)).x+.16)*smoothstep(-.010,-.040,s.y+.05*slope(vec2(s.x*1.1+time*.002,.2)).x)*.94',
      face:'.90,.93,.88', seas:'.66,.71,.69', ring:'.50,.58,.56', veil:'1.-.72*cloud',
      sky:`
      // Rain hangs under the bank, and the bolt comes down behind it.
      float rain=slope(vec2(s.x*3.4+s.y*1.3,.13+s.y*.25)).x+.5;
      col=mix(col,vec3(.085,.115,.125),rain*smoothstep(-.115,-.004,s.y)*.55*smoothstep(.10,.50,abs(s.x)));
      float lean=slope(vec2(bolt.z,s.y*2.6)).x*.085+slope(vec2(bolt.z+.4,s.y*9.)).x*.020;
      float wire=abs(s.x-bolt.x*1.05-lean);
      col+=(vec3(.75,.85,1.)*exp(-wire*620.)+vec3(.20,.27,.45)*exp(-wire*42.))*bolt.y*smoothstep(-.165,-.10,s.y);`,
      haze:'.205,.250,.225', deep:'.008,.032,.042', shoal:'.028,.088,.100', crest:'.075,.105,.108', chop:'1.45', mirror:'.32',
      lap:'.74,.84,.86', road:'.72,.84,.86', quieter:'.50', flank:'.46',
      sea:'col+=vec3(.40,.50,.68)*bolt.y*exp(-sq((s.x-bolt.x*1.05+n.x*.10)/(.05+sy*.30)))*smoothstep(.02,.30,n.y+.14)*exp(-sy*3.2);',
      near:'col+=vec3(.36,.44,.44)*smoothstep(.26,.56,b.y+c.y*.8+d.y*.6)*smoothstep(.02,.22,sy)*.70*lit*mix(.4,1.,open);'},
    // Northern lights: a cold clear night with curtains of light over it, and all of them again in the water.
    {low:'.018,.070,.098', high:'.007,.014,.040', rise:'.25', glow:'.17,.20,.20', halo:'.030,.058,.072',
      heavens:`
      float a=d.x/(abs(d.z)+.35), k=up/(abs(d.z)+.35);
      float hem=k-.046-.026*sin(a*3.3+time*.050)-.013*sin(a*9.1-time*.083+1.)+.03*a;
      float two=k-.105-.026*sin(a*4.6-time*.041+2.4)-.06*a;
      float pleat=haze>0.?.72:clamp(.62+1.5*slope(vec2(a*.95+.10*sin(a*4.+time*.07)-time*.0025,.31+time*.0012)).x,.12,1.35);
      float veil=smoothstep(-.002-haze,.010+haze,hem)*exp(-max(hem,0.)*8.)*pleat+.60*smoothstep(-.003-haze,.016+haze,two)*exp(-max(two,0.)*7.)*(1.3-pleat);
      c+=mix(vec3(.06,.66,.38),vec3(.34,.17,.66),smoothstep(.02,.15,hem))*veil*(.74+.26*sin(a*2.3+time*.06+.8));`,
      stars:'.968', cloud:'.03,.07,.10', cover:'0.', face:'.93,.97,.96', seas:'.72,.79,.80', ring:'.42,.66,.66',
      haze:'.045,.170,.165', deep:'.005,.030,.052', shoal:'.008,.070,.095', crest:'.012,.075,.066', lap:'.55,.90,.80', road:'.72,.92,.86'},
    // Before dawn: no wind. The sea is a mirror under a band of rose, the moon is paling and the morning star is up.
    {low:'.290,.205,.225', high:'.058,.084,.170', rise:'.20', glow:'.15,.14,.13', halo:'.060,.055,.060',
      heavens:'c+=vec3(.34,.150,.060)*exp(-up*30.)*exp(-d.x*d.x*2.6)+vec3(.045,.030,.060)*exp(-up*5.);',
      stars:'.994', cloud:'.105,.085,.125', lining:'.34,.27,.24', cover:'smoothstep(.12,.40,slope(vec2(s.x*.30+time*.0008,s.y*5.2+.3)).y+.4*slope(vec2(s.x*.9,s.y*9.)).y+.08)*.62',
      face:'.93,.91,.86', seas:'.74,.73,.74', ring:'.48,.42,.40',
      sky:'vec2 q2=s-vec2(.34*min(1.,view.x/view.y),-.118);col+=vec3(1.,.95,.85)*(exp(-dot(q2,q2)*90000.)+.16*exp(-dot(q2,q2)*3200.));',
      haze:'.27,.165,.150', deep:'.018,.036,.072', shoal:'.034,.066,.110', crest:'.030,.038,.052', chop:'.36', mirror:'.70', sheen:'.15', bend:'2.8',
      lap:'.80,.76,.80', road:'.92,.80,.72', flank:'.72', sea:'col=mix(col,vec3(HAZE),exp(-sy*22.)*.55);'}
  ].map(own=>({...calmSky,...own}));

  // The moon road. The eye stands at the rail, one length above the water; every pixel under the skyline is a ray that meets
  // the sea, so the waves, the road of moonlight and the mirrored cards all belong to one place.
  const water=e=>`
  precision highp float;
  varying vec2 uv;
  uniform vec2 view;
  uniform float time, turn, horizon;
  uniform vec3 moon, heading, bolt;
  uniform vec4 box[16], mark[16], lamp[12], rings[4], hush[8], course, cloth;
  uniform vec4 bound;
  uniform ivec2 rows;
  uniform sampler2D surface, faces, dyes;
  const float FOCAL=.95;
  const vec3 HAZE=vec3(${e.haze});
  vec2 slope(vec2 p){return texture2D(surface,p).rg-.5;}
  float sq(float v){return v*v;}
  float grain(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
  vec3 moonward(){return normalize(vec3(0.,(horizon-moon.y)/view.y,FOCAL));}
  // How far the waves blur a sharp edge of the sky: nothing in the sky itself.
  float haze=0.;
  // How near the last direction asked for was to the moon, as the logarithm of its cosine.
  float aim=0.;
  ${e.defs}
  vec3 heavens(vec3 d){
    float up=max(d.y,0.);
    vec3 c=mix(vec3(${e.low}),vec3(${e.high}),smoothstep(0.,${e.rise},up));
    aim=log2(max(dot(d,moonward()),.0001));
    c+=vec3(${e.glow})*exp2(aim*140.)+vec3(${e.halo})*exp2(aim*14.);
    ${e.heavens}
    return c;
  }
  void main(){
    vec2 p=vec2(uv.x*view.x,(1.-uv.y)*view.y);
    vec2 s=vec2(p.x-moon.x,p.y-horizon)/view.y;
    vec3 col;
    // How open the water is here: 0 behind words that stand on it.
    float open=1.;
    for(int i=0;i<8;i++){
      if(hush[i].z<=0.)break;
      vec2 d=max(abs(p-hush[i].xy)-hush[i].zw,0.);
      open=min(open,smoothstep(2.,46.,length(d*vec2(.6,1.))));
    }
    if(p.y<horizon){
      vec3 dir=normalize(vec3(s.x,-s.y,FOCAL));
      col=heavens(dir);
      // Stars, each its own size and pace.
      vec2 g=floor(p/7.);
      float star=grain(g);
      vec2 off=fract(p/7.)-vec2(grain(g+3.),grain(g+7.));
      col+=vec3(.75,.86,.9)*step(${e.stars},star)*exp(-dot(off,off)*(30.+60.*grain(g+1.)))*(.35+.65*grain(g+5.))
        *(.8+.2*sin(time*(1.+star*2.)+star*90.))*smoothstep(-.005,-.05,s.y);
      // Thin cloud, lit from behind near the moon.
      vec2 q=vec2(s.x*.55+time*.0018,s.y*2.4);
      float puff=slope(q*.5).x+slope(q*1.1+.3).y*.6, cloud=${e.cover};
      float gap=length((p-moon.xy)/moon.z);
      col=mix(col,vec3(${e.cloud})+vec3(${e.lining})*exp(-gap*.55),cloud);
      // The moon: a lit disc with its seas.
      float disc=smoothstep(1.02,.98,gap);
      vec2 m=(p-moon.xy)/moon.z;
      float seas=smoothstep(.02,.3,slope(m*.16+.21).x+.6*slope(m*.33+.6).y+.08);
      vec3 face=mix(vec3(${e.face}),vec3(${e.seas}),seas)*(1.-.18*dot(m,m));
      col=mix(col,face,disc*(${e.veil}));
      col+=vec3(${e.ring})*exp(-max(gap-1.,0.)*2.6)*.30*(1.-disc);
      ${e.sky}
      col=mix(col,HAZE,exp(s.y*110.)*.75)*mix(${e.quiet},1.,open);
    } else {
      float sy=max(s.y,.0012);
      vec2 w=vec2(s.x,FOCAL)/sy;
      float far=length(w);
      vec2 a=slope(w*.055+time*vec2(.004,-.011));
      vec2 b=slope(w*.13+.05*a+time*vec2(-.010,-.017));
      vec2 c=slope(w*.34-.04*b+time*vec2(.020,-.030));
      vec3 sand=texture2D(surface,w*.9+time*vec2(-.036,-.052)).rgb;
      vec2 d=sand.rg-.5;
      // The folds of moonlight on the bed, from the same place of the same picture.
      float folds=sand.b;
      vec2 n=(a*.55+b*.62+c*.5+d*.34)*${e.chop};
      // Rings lie flat on the sea, so they are wide and low on the screen.
      float squash=1./clamp(.16+sy*.75,.18,.8);
      for(int i=0;i<4;i++){
        float age=time-rings[i].z;
        if(age>0.&&age<2.2){
          vec2 delta=(p-rings[i].xy)*vec2(1.,squash);
          float r=length(delta), front=r-age*190.;
          n+=delta/max(r,1.)*.42*rings[i].w*exp(-front*front*.0022)*sin(front*.17)*(1.-age/2.2);
        }
      }
      haze=.09;
      vec3 dir=normalize(vec3(s.x,-sy,FOCAL));
      vec3 N=normalize(vec3(-n.x*.5,1.,-n.y*.62));
      vec3 r=reflect(dir,N);
      r.y=abs(r.y);
      float fres=mix(${e.sheen},1.,pow(1.-clamp(dot(-dir,N),0.,1.),${e.bend}));
      float nearer=smoothstep(horizon,view.y*.78,p.y);
      float lit=mix(.72,1.12,turn>0.?mix(.5,nearer,turn):mix(.5,1.-nearer,-turn));
      vec3 deep=mix(vec3(${e.deep}),vec3(${e.shoal}),smoothstep(-.3,.4,a.y+b.y*.7))*mix(.8,1.18,nearer);
      col=mix(deep,heavens(normalize(r)),fres*.92)*lit;
      col+=vec3(${e.crest})*smoothstep(.22,.6,b.y+c.y*.6)*lit;
      ${e.sea}
      ${e.near}
      // The playmat: a cloth of light that lies in the water under its owner's row, seen through the waves.
      if(cloth.w>0.){
        vec2 m=vec2((p.x-cloth.x)/view.y/sy/cloth.z,(FOCAL/sy-cloth.y)/(cloth.z*1.176))+n*vec2(.030,.045);
        float on=smoothstep(1.015,.985,abs(m.x))*smoothstep(-.012,.012,m.y)*smoothstep(1.012,.988,m.y)*cloth.w;
        if(on>0.){
          vec3 dye=texture2D(dyes,vec2(m.x*.5+.5,1.-m.y)).rgb;
          // On an upright phone the numbers and the hand leave little of it to see, so what is left is brighter.
          float glow=view.x<620.?2.6:1.;
          col=col*(1.-.30*on)+dye*on*glow*(.55+1.7*folds)*(1.-.6*fres)*mix(.45,1.,open);
        }
      }
      // Each card stands on the water: dark where it meets the sea, a bright lap at its foot, and its own face mirrored.
      float shade=0., mirrorOver=0.;
      for(int i=0;i<16;i++){
        if(i>=rows.y||i>=rows.x&&p.y<bound.y)break;
        if(i<rows.x&&p.y>bound.x)continue;
        vec4 k=mark[i], q=box[i];
        if(k.x<-.5)continue;
        float dy=p.y-q.y;
        if(dy<-14.||dy>q.w*1.05||abs(p.x-q.x)>q.z*2.4)continue;
        float reach=max(dy,0.);
        float x=(p.x-q.x+n.x*(5.+reach*.55))/q.z;
        float v=reach/(q.w*.86)+n.y*(.02+reach*.0011);
        float body=smoothstep(1.03,.93,abs(x))*smoothstep(-3.,2.,dy);
        vec2 at=(vec2(mod(k.x,8.),floor(k.x/8.))+vec2(clamp(x,-.98,.98)*.5+.5,clamp(1.-v,.01,.99)))/8.;
        vec3 mirrored=texture2D(faces,at).rgb*mix(1.,.45,k.y);
        float fade=exp(-reach/(q.w*${e.mirror}))*step(v,1.)*k.w;
        col=mix(col,mirrored*vec3(.62,.80,.84)*.80,body*fade*.80);
        mirrorOver=max(mirrorOver,body*fade);
        shade=max(shade,k.w*exp(-abs(dy-3.)*.16)*smoothstep(1.25,.8,abs(x)));
        float lap=exp(-sq((dy-3.+n.y*9.)*.42))*smoothstep(1.16,.9,abs((p.x-q.x)/q.z))*(.45+.9*smoothstep(-.1,.3,c.x+d.y));
        float legal=k.z;
        col+=mix(vec3(${e.lap}),vec3(.41,.90,.79)*1.5,legal)*lap*.52*k.w;
        // Mint light under a card that can act spreads over the water in front of it.
        col+=vec3(.16,.62,.52)*legal*.32*exp(-reach*.03)*exp(-sq((p.x-q.x)/(q.z*1.25)))*step(0.,dy);
      }
      // The road of moonlight: rough far water spreads it, near water breaks it into sparks.
      float sharp=mix(900.,170.,smoothstep(1.2,16.,far));
      float road=exp2(aim*sharp)*mix(2.1,1.15,smoothstep(1.2,9.,far))+exp2(aim*46.)*.17;
      float band=exp(-sq((s.x+n.x*.05)/(.050+sy*.235)));
      float glint=smoothstep(.05,.36,n.y+n.x*.35+.10)*(.55+.9*smoothstep(.0,.35,d.y+c.x));
      road+=band*(glint*mix(.70,1.25,smoothstep(.7,.05,sy))+.085)*(1.-.45*mirrorOver);
      // On a phone the numbers lie on the road, so it is dimmer there.
      col+=vec3(${e.road})*road*lit*(view.x<800.?.40:1.08)*mix(.16,1.,open);
      // Lanterns for Life lay long broken lines of light towards the eye.
      if(p.x>bound.z&&p.x<bound.w)for(int j=0;j<12;j++){
        vec4 l=lamp[j];
        if(l.w<.5)break;
        float dy=p.y-l.y;
        if(dy<2.||dy>210.)continue;
        float x=(p.x-l.x+n.x*(10.+dy*.5))/(3.5+dy*.045);
        vec3 tone=l.w>1.5?vec3(1.,.80,.45):vec3(1.,.50,.44);
        col+=tone*exp(-x*x)*exp(-dy*.017)*(.35+1.5*smoothstep(-.12,.34,c.y+d.y))*.62;
      }
      // An attack ploughs the water between the two cards.
      if(heading.x>0.){
        vec2 run=course.zw-course.xy;
        float len=max(length(run),1.), t=dot(p-course.xy,run)/(len*len);
        float head=clamp(heading.y*1.9,0.,1.);
        vec2 side=vec2(-run.y,run.x)/len;
        float off=dot(p-course.xy,side)+n.x*15.;
        float width=9.+46.*max(head-t,0.);
        float along=smoothstep(-.01,.05,t)*smoothstep(head+.01,head-.03,t);
        vec3 tone=heading.z>.5?vec3(1.,.50,.42):vec3(.50,.84,1.);
        float churn=.35+1.1*smoothstep(-.12,.36,slope(vec2(t*len*.004-time*.5,off*.012)).x+d.x*.7);
        float core=exp(-off*off/(width*width*.16)), arms=exp(-sq((abs(off)-width)/(3.+width*.10)));
        col+=(tone*core*1.05*churn+mix(tone,vec3(.92,.98,1.),.55)*arms*.55*churn)*along*heading.x;
        col+=tone*exp(-off*off/5200.)*along*.20*heading.x+tone*exp(-dot(p-course.zw,p-course.zw)/11000.)*.55*heading.x*smoothstep(.8,1.,head);
      }
      col*=(1.-.42*shade)*mix(${e.quieter},1.,open);
      col=mix(HAZE*mix(.9,1.,lit),col,smoothstep(0.,.022,s.y));
    }
    // The numbers of both players stand at the sides, on the skyline and under it: a bright skyline gives way there.
    col*=mix(1.,${e.flank},smoothstep(.24,.56,abs(s.x))*exp(-abs(s.y+.004)*13.));
    gl_FragColor=vec4(col+(grain(p+time)-.5)*.012,1.);
  }`;

  // A flash of the storm [where, how bright, its shape]: one every nine seconds or so, with one soft return. Never a flicker.
  const chance=n=>{const v=Math.sin(n*127.1+3.7)*43758.5453;return v-Math.floor(v);};
  function flash(now,still,shape){
    if(still)return [-.30*Math.min(1.55,shape),.62,.37];
    const turn=Math.floor(now/9), t=now-turn*9-2-4*chance(turn);
    const at=(chance(turn+.3)<.5?-1:1)*(.16+.24*chance(turn+.6))*Math.min(1.55,shape);
    return [at,t<0?0:Math.min(1,t/.07)*Math.exp(-t*3.4)+(t<.42?0:.5*Math.min(1,(t-.42)/.12)*Math.exp((.42-t)*3)),chance(turn+.9)];
  }

  // ---- playmats --------------------------------------------------------------------------------------------
  // Each is drawn once as light on black, 1.7 times as wide as deep; the far edge is at the top. TAU is a full turn.
  const TAU=Math.PI*2, WIDE=870, DEEP=512;
  const line=(c,colour,width,path)=>{c.strokeStyle=colour;c.lineWidth=width;c.beginPath();path();c.stroke();};
  const pool=(c,x,y,r,colour,strength)=>{
    const g=c.createRadialGradient(x,y,0,x,y,r);
    g.addColorStop(0,'rgba('+colour+','+strength+')');
    g.addColorStop(.55,'rgba('+colour+','+strength*.38+')');
    g.addColorStop(1,'rgba('+colour+',0)');
    c.fillStyle=g;c.fillRect(0,0,WIDE,DEEP);
  };
  const hem=(c,colour,width,inset,round=16)=>line(c,colour,width,()=>c.roundRect(inset,inset,WIDE-2*inset,DEEP-2*inset,round));
  // A place on a circle around the middle of the mat, a little nearer to the eye than the Leader's foot.
  const hub={x:WIDE/2,y:DEEP*.50};
  const on=(turn,r)=>[hub.x+Math.cos(turn)*r,hub.y+Math.sin(turn)*r];
  const mats=[
    // Chart: rhumb lines from a compass rose, and the border of a sea chart with its degrees.
    c=>{
      pool(c,hub.x,hub.y,430,'40,120,140',.26);
      for(let i=0;i<32;i++)line(c,i%4?'rgba(130,200,205,.22)':'rgba(243,204,134,.34)',i%4?2.2:3,()=>{c.moveTo(...on(i*TAU/32,96));c.lineTo(...on(i*TAU/32,900));});
      for(const r of [96,104])line(c,'rgba(243,204,134,.62)',3,()=>c.arc(hub.x,hub.y,r,0,TAU));
      for(let i=0;i<8;i++){
        const a=i*TAU/8, long=i%2?52:88;
        c.fillStyle=i%2?'rgba(130,200,205,.50)':'rgba(243,204,134,.75)';
        c.beginPath();c.moveTo(...on(a,long));c.lineTo(...on(a+.30,20));c.lineTo(...on(a-.30,20));c.fill();
      }
      c.clearRect(0,0,WIDE,30);c.clearRect(0,DEEP-30,WIDE,30);c.clearRect(0,0,30,DEEP);c.clearRect(WIDE-30,0,30,DEEP);
      hem(c,'rgba(150,210,212,.55)',3,8,2);hem(c,'rgba(150,210,212,.55)',3,28,2);
      c.setLineDash([42,42]);hem(c,'rgba(243,204,134,.44)',10,18,1);c.setLineDash([]);
    },
    // Felt: a green baize with its nap brushed two ways and a stitched edge.
    c=>{
      pool(c,hub.x,hub.y,560,'24,150,96',.74);
      for(let i=-DEEP;i<WIDE;i+=26)for(const way of [1,-1])
        line(c,way>0?'rgba(120,240,180,.17)':'rgba(10,60,46,.55)',way>0?6:5,()=>{const x=way>0?i:i+DEEP;c.moveTo(x,0);c.lineTo(x+way*DEEP,DEEP);});
      hem(c,'rgba(60,190,130,.75)',9,9,22);
      c.setLineDash([17,12]);hem(c,'rgba(205,255,225,.80)',4,27,16);c.setLineDash([]);
    },
    // Teak: the planks of a deck, running away from you, with their seams lit and a brass rail.
    c=>{
      const plank=87, tones=['138,74,36','158,88,42','122,62,32','170,98,48','146,80,38'];
      for(let i=0;i<10;i++){
        const x=i*plank, g=c.createLinearGradient(x,0,x+plank,0), tone=tones[(i*3)%5];
        g.addColorStop(0,'rgba('+tone+',.30)');g.addColorStop(.5,'rgba('+tone+',.66)');g.addColorStop(1,'rgba('+tone+',.30)');
        c.fillStyle=g;c.fillRect(x,0,plank,DEEP);
        for(let j=0;j<4;j++)line(c,'rgba(40,18,8,.36)',3,()=>{const at=x+14+j*19;c.moveTo(at,0);c.bezierCurveTo(at+9*Math.sin(i+j),DEEP*.3,at-9*Math.cos(i*2+j),DEEP*.7,at+4,DEEP);});
        const butt=((i*197)%400)+56;
        line(c,'rgba(14,8,6,.9)',7,()=>{c.moveTo(x,butt);c.lineTo(x+plank,butt);});
        for(const dy of [-16,16])for(const dx of [16,plank-16]){c.fillStyle='rgba(255,205,130,.75)';c.beginPath();c.arc(x+dx,butt+dy,4,0,TAU);c.fill();}
        line(c,'rgba(255,176,92,.62)',4,()=>{c.moveTo(x,0);c.lineTo(x,DEEP);});
      }
      hem(c,'rgba(243,190,110,.9)',8,8,8);
    },
    // Tide pool: two warm shallows with rings running out of them, among bubbles.
    c=>{
      for(const [x,y,r] of [[250,170,330],[640,350,340]]){
        pool(c,x,y,r,'44,196,184',.62);
        for(let i=1;i<6;i++)line(c,'rgba(170,255,238,'+(.52-.075*i)+')',4,()=>c.ellipse(x,y,38*i+4*i*i,31*i+3.4*i*i,.2,0,TAU));
      }
      for(let i=0;i<64;i++){
        const x=chance(i)*WIDE, y=chance(i+.5)*DEEP, r=3+7*chance(i+.2);
        line(c,'rgba(190,255,244,.52)',2.4,()=>c.arc(x,y,r,0,TAU));
      }
      hem(c,'rgba(95,220,205,.45)',5,10,60);
    },
    // Brass: the rings and the graduated arc of a ship's instrument.
    c=>{
      pool(c,hub.x,hub.y,470,'176,120,52',.40);
      for(let i=0;i<8;i+=2){c.fillStyle='rgba(226,170,90,.20)';c.beginPath();c.moveTo(hub.x,hub.y);c.arc(hub.x,hub.y,424,(i-.5)*TAU/8,(i+.5)*TAU/8);c.fill();}
      for(const [r,w] of [[70,4],[132,3],[196,7],[210,3],[300,3],[404,7],[424,3]])line(c,'rgba(255,206,128,.66)',w,()=>c.arc(hub.x,hub.y,r,0,TAU));
      for(let i=0;i<72;i++)line(c,'rgba(255,214,146,.72)',i%6?2.6:6,()=>{c.moveTo(...on(i*TAU/72,210));c.lineTo(...on(i*TAU/72,i%6?226:246));});
      for(let i=0;i<120;i++)line(c,'rgba(255,214,146,.60)',i%10?2.6:6,()=>{c.moveTo(...on(i*TAU/120,404));c.lineTo(...on(i*TAU/120,i%10?388:366));});
      hem(c,'rgba(255,206,128,.80)',6,9,30);
    },
    // Starboard: the night sky to steer by, its constellations joined up.
    c=>{
      pool(c,hub.x,-20,760,'52,84,190',.52);
      for(let i=0;i<150;i++){c.fillStyle='rgba(205,222,255,'+(.35+.6*chance(i+.4))+')';c.beginPath();c.arc(chance(i+.1)*WIDE,chance(i+.7)*DEEP,1.6+2.6*chance(i+.8)**3,0,TAU);c.fill();}
      const signs=[[[84,300],[150,262],[214,276],[272,330],[262,406],[366,430],[388,350],[272,330]],[[560,120],[628,74],[690,132],[752,84],[812,140]],
        [[560,440],[600,342],[676,300],[770,322],[806,420],[676,300]],[[92,88],[176,132],[262,92],[330,150]]];
      for(const sign of signs){
        line(c,'rgba(140,176,255,.60)',3,()=>{for(const [i,[x,y]] of sign.entries())if(i)c.lineTo(x,y);else c.moveTo(x,y);});
        for(const [x,y] of sign){pool(c,x,y,24,'170,200,255',.55);c.fillStyle='rgb(240,246,255)';c.beginPath();c.arc(x,y,5.5,0,TAU);c.fill();}
      }
      hem(c,'rgba(120,152,240,.70)',5,9,18);
    }
  ];
  // Its sides are powers of two, so that it can be read small as well as large; the shader gives it its shape back.
  function dye(index){
    const sheet=document.createElement('canvas');
    sheet.width=1024;sheet.height=512;
    const c=sheet.getContext('2d');
    c.scale(1024/WIDE,512/DEEP);
    (mats[index]||mats[0])(c);
    c.setTransform(1,0,0,1,0,0);
    c.globalCompositeOperation='destination-over';
    c.fillStyle='#000';c.fillRect(0,0,1024,512);
    return sheet;
  }

  // ---- drawing ---------------------------------------------------------------------------------------------
  // The slopes and the light of the sea's own surface (shallows in table.js) as one picture for the shaders.
  function surface(gl){
    const {size,slopes,light}=shallows(), pixels=new Uint8ClampedArray(size*size*4);
    for(let i=0;i<light.length;i++){
      pixels[i*4]=128+slopes[2*i];
      pixels[i*4+1]=128+slopes[2*i+1];
      pixels[i*4+2]=light[i]*3;
      pixels[i*4+3]=255;
    }
    const picture=gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D,picture);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,size,size,0,gl.RGBA,gl.UNSIGNED_BYTE,new Uint8Array(pixels.buffer));
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
    return picture;
  }
  // Draws the night sea of one WebGL context. Every environment is a program of its own, made when it is first asked for, so none
  // pays for another's weather. pos is the place of the corner attribute, bed the picture surface() made.
  function painter(gl,pos,bed){
    const programs=new Map(), faces=gl.createTexture(), dyes=gl.createTexture(), corners=gl.createBuffer();
    let worn=-1, spared=null, count=0;
    // The picture without the places that stay dark, as strips of rectangles between their edges.
    function lay(covers,width,height){
      gl.bindBuffer(gl.ARRAY_BUFFER,corners);
      gl.vertexAttribPointer(pos,2,gl.FLOAT,false,0,0);
      const key=[width,height,...covers.flat()].join();
      if(key===spared)return;
      spared=key;
      const rows=[...new Set([0,height,...covers.flatMap(c=>[c[1],c[3]])])].filter(y=>y>=0&&y<=height).sort((a,b)=>a-b), points=[];
      for(let i=1;i<rows.length;i++){
        const top=rows[i-1], foot=rows[i], put=(from,to)=>{
          if(to<=from)return;
          const [l,r,t,b]=[from/width*2-1,to/width*2-1,1-top/height*2,1-foot/height*2];
          points.push(l,t,r,t,l,b,l,b,r,t,r,b);
        };
        let x=0;
        for(const c of covers.filter(c=>c[1]<=top&&c[3]>=foot&&c[2]>c[0]).sort((a,b)=>a[0]-b[0])){put(x,Math.min(c[0],width));x=Math.max(x,c[2]);}
        put(x,width);
      }
      count=points.length/2;
      gl.bufferData(gl.ARRAY_BUFFER,new Float32Array(points),gl.DYNAMIC_DRAW);
    }
    function program(sky){
      const kind=seasons[sky]?sky:0;
      if(programs.has(kind))return programs.get(kind);
      const own=gl.createProgram();
      for(const [type,source] of [[gl.VERTEX_SHADER,'attribute vec2 pos;varying vec2 uv;void main(){uv=pos*.5+.5;gl_Position=vec4(pos,0.,1.);}'],[gl.FRAGMENT_SHADER,water(seasons[kind])]]){
        const shader=gl.createShader(Number(type));
        gl.shaderSource(shader,String(source));
        gl.compileShader(shader);
        if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))console.error(gl.getShaderInfoLog(shader));
        gl.attachShader(own,shader);
      }
      gl.bindAttribLocation(own,pos,'pos');
      gl.linkProgram(own);
      const at={}, made=gl.getProgramParameter(own,gl.LINK_STATUS)?{own,u:name=>at[name]??=gl.getUniformLocation(own,name)}:null;
      programs.set(kind,made);
      return made;
    }
    function load(unit,picture,source){
      gl.activeTexture(unit);
      gl.bindTexture(gl.TEXTURE_2D,picture);
      if(!source)return;
      gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,source);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
      // Cards and playmats lie at a slant.
      const fine=gl.getExtension('EXT_texture_filter_anisotropic');
      if(fine && picture===dyes)gl.texParameterf(gl.TEXTURE_2D,fine.TEXTURE_MAX_ANISOTROPY_EXT,4);
    }
    // scene is what seaScene knows of the table. still: the picture that is shown when nothing may move.
    function draw(scene,{width,height,now,still,sky,mat}){
      const made=program(sky);
      if(!made)return false;
      const {own,u}=made;
      gl.useProgram(own);
      load(gl.TEXTURE1,faces,scene.stale()?scene.atlas:null);
      load(gl.TEXTURE2,dyes,worn===mat?null:dye(mat));
      worn=mat;
      load(gl.TEXTURE0,bed,null);
      gl.uniform1i(u('surface'),0);
      gl.uniform1i(u('faces'),1);
      gl.uniform1i(u('dyes'),2);
      gl.uniform2f(u('view'),width,height);
      gl.uniform1f(u('time'),now);
      gl.uniform1f(u('turn'),scene.turn);
      gl.uniform4fv(u('box'),scene.box);
      gl.uniform4fv(u('mark'),scene.mark);
      gl.uniform4fv(u('lamp'),scene.lamp);
      const rings=new Float32Array(16).fill(-99);
      scene.rings.forEach((r,i)=>{rings.set(r,i*4);});
      gl.uniform4fv(u('rings'),rings);
      const [horizon,...moon]=scene.lie;
      gl.uniform1f(u('horizon'),horizon);
      gl.uniform3fv(u('moon'),moon);
      gl.uniform4fv(u('hush'),scene.hush);
      gl.uniform2i(u('rows'),...scene.rows);
      gl.uniform4fv(u('bound'),scene.bound);
      gl.uniform3fv(u('heading'),scene.heading(now,still));
      gl.uniform4fv(u('course'),scene.course());
      gl.uniform3fv(u('bolt'),flash(now,still,width/height));
      gl.uniform4fv(u('cloth'),lie(scene.berth(now,still),horizon,height));
      lay(scene.covers(),width,height);
      gl.drawArrays(gl.TRIANGLES,0,count);
      return true;
    }
    return {draw};
  }
  // Where the playmat lies: from a little behind the feet of its owner's row towards the eye, as wide as the row. berth is
  // [the Leader's middle, the foot of the row, half its width, a card's height, how far it has come up].
  function lie([x,foot,half,tall,up],horizon,height){
    if(!up)return [0,0,1,0];
    const across=half/(foot-horizon), far=.95*height/(foot-.45*tall-horizon);
    return [x,far-across*1.176,across,up];
  }

  // ---- pictures for choosing -------------------------------------------------------------------------------
  // A small table on the night sea, drawn by the same shader, so that a captain sees what the match will look like.
  // <canvas class="seaView" data-sky data-mat> is filled by hang(); without WebGL it stays away and the plain sample shows.
  const VIEW={width:800,height:450}, still=40;
  /** @type {{foot: number, wide: number, tall: number, cards: [string, number][]}[]} */
  const crews=[
    {foot:206,wide:33,tall:90,cards:[['ST02-009',-86],['ST02-001',0],['ST02-013',86]]},
    {foot:352,wide:43,tall:117,cards:[['ST01-012',-108],['ST01-001',0],['ST01-004',108]]}];
  let studio=null;
  const pictures=new Map();
  async function open(){
    const canvas=document.createElement('canvas'), gl=canvas.getContext('webgl',{antialias:false,depth:false,powerPreference:'low-power'});
    if(!gl)return null;
    const faces=await Promise.all(crews.flatMap(row=>row.cards).map(async([number])=>{
      const face=new Image();
      face.src='/thumb/'+number;
      await face.decode().catch(()=>{});
      return face;
    }));
    const atlas=document.createElement('canvas'), pen=atlas.getContext('2d');
    atlas.width=atlas.height=1024;
    const box=new Float32Array(64), mark=new Float32Array(64), places=[];
    for(const row of crews)for(const [,shift] of row.cards){
      const i=places.length, face=faces[i], lead=shift===0?1.17:1, half=row.wide*lead, tall=row.tall*lead, x=VIEW.width/2+shift, foot=row.foot+(shift?0:6);
      const ready=face.naturalWidth>0;
      if(ready)pen.drawImage(face,i%8*128,Math.floor(i/8)*128,128,128);
      box.set([x,foot,half,tall],i*4);
      mark.set([ready?i:-1,0,0,1],i*4);
      places.push({face,ready,x:x-half,y:foot-tall,w:2*half,h:tall});
    }
    gl.enableVertexAttribArray(0);
    let fresh=true;
    const own=crews[1], scene={atlas,box,mark,lamp:new Float32Array(48),hush:new Float32Array(32),rings:[],turn:1,rows:[crews[0].cards.length,places.length],
      bound:new Float32Array([312,330,1e5,0]),lie:[144,VIEW.width/2,82,31],stale(){const was=fresh;fresh=false;return was;},
      heading:()=>[0,0,0],course:()=>[0,0,0,0],covers:()=>[],berth:()=>[VIEW.width/2,own.foot+6,250,own.tall,1]};
    return {canvas,gl,places,scene,painter:painter(gl,0,surface(gl))};
  }
  function picture(table,sky,mat,wide){
    const key=[sky,mat,wide].join();
    if(pictures.has(key))return pictures.get(key);
    const {canvas,gl,places,scene}=table, scale=wide/VIEW.width;
    canvas.width=wide;canvas.height=Math.round(VIEW.height*scale);
    gl.viewport(0,0,canvas.width,canvas.height);
    if(gl.isContextLost() || !table.painter.draw(scene,{...VIEW,now:still,still:true,sky,mat}))return null;
    const made=document.createElement('canvas'), pen=made.getContext('2d');
    made.width=canvas.width;made.height=canvas.height;
    pen.drawImage(canvas,0,0);
    pen.scale(scale,scale);
    for(const p of places)if(p.ready){
      pen.save();
      pen.beginPath();pen.roundRect(p.x,p.y,p.w,p.h,p.w*.06);
      pen.shadowColor='#000a';pen.shadowBlur=9*scale;pen.fill();
      pen.shadowColor='transparent';pen.clip();
      pen.drawImage(p.face,p.x,p.y,p.w,p.h);
      pen.restore();
    }
    pictures.set(key,made);
    return made;
  }
  async function hang(root=document){
    const views=/** @type {NodeListOf<HTMLCanvasElement>} */(root.querySelectorAll('canvas.seaView'));
    if(!views.length)return;
    studio??=open();
    const table=await studio;
    let since=performance.now();
    for(const view of views){
      if(!view.isConnected)continue;
      const wide=Math.min(1200,Math.max(320,Math.ceil(view.clientWidth*devicePixelRatio/80)*80)), made=table && picture(table,Number(view.dataset.sky),Number(view.dataset.mat),wide);
      if(!made){view.remove();continue;}
      view.width=made.width;view.height=made.height;
      view.getContext('2d').drawImage(made,0,0);
      view.classList.add('drawn');
      // The page stays quick while a shelf of new pictures fills.
      if(performance.now()-since>14){
        await new Promise(next=>{setTimeout(next);});
        since=performance.now();
      }
    }
  }
  const view=(sky,mat)=>'<canvas class="seaView" data-sky="'+sky+'" data-mat="'+mat+'" width="16" height="9" aria-hidden="true"></canvas>';
  return {painter,surface,hang,view};
})();
