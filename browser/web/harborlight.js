'use strict';
// Perspective rendering of the ports. The shadow map and a reflected view of the actual meshes are
// cached at rest. One scene draw then animates the water, pennants, sails, wings and tide wheels.
const harborLight=(()=>{
 const vertex=`#version 300 es
 precision highp float;precision highp int;
 layout(location=0) in vec3 pos;
 layout(location=1) in vec3 normal;
 layout(location=2) in vec3 color;
 layout(location=3) in vec3 tag;
 layout(location=4) in vec2 texturePoint;
 uniform float time,halfH,eye,tilt,wind;
 uniform vec2 viewport,camera;
 uniform int pass;
 out vec3 point,albedo,unit;
 out vec2 patchUV;
 flat out int kind;
 out float phase;
 out vec3 lightSpace;
 mat2 rot(float a){return mat2(cos(a),sin(a),-sin(a),cos(a));}
 void main(){
   vec3 p=pos;unit=normal;albedo=color;kind=int(tag.x+.1);phase=tag.y;patchUV=texturePoint;
   if(kind==15){
     float ang=time*.285;
     p.xy=rot(ang)*(p.xy-tag.yz)+tag.yz;
     unit.xy=rot(ang)*unit.xy;
   }else if(kind>=20){
     phase=tag.z;
     if(kind==21){
       p.y=.24+mod(p.y-time*(.21+.16*phase),3.7);
       p.x+=sin(time*.76+phase*31.)*.45;
       p.z+=cos(time+phase*22.)*.24;
     }
     if(kind==22){p.y=.25+mod(p.y+time*(.36+.34*phase),3.5);p.x+=.24*sin(time+p.z*.82);}
     if(kind==23){p.y+=.105*sin(phase*5.+time);p.x+=.12*sin(time*1.2+p.y);}
     if(kind==24){p.z+=sin(time*.85+p.z*2.)*.035;p.x+=.033*cos(phase*3.+time*.76);}
   }else if(kind==14){
     p.x+=sin(time*.31+pos.z)*1.38;
     p.y+=sin(time*4.75+pos.z)*.15*phase;
   }else{
     if(tag.z>0.){
       float roll=.021*sin(time*.96+tag.z),pitch=.012*sin(time*1.267+tag.z);
       p.x+=p.y*roll;p.z+=p.y*pitch;
       p.y+=.045*sin(time*1.267+tag.z)+.018*sin(time*1.82+p.z*2.);
     }
     if(kind==1)p.z+=.14*phase*sin(p.x*4.-time*3.);
     if(kind==2)p.z+=.05*phase*sin(p.y*2.3-time*1.7);
     if(kind==10)p.y+=sin(p.x*7.+time*2.8)*.022;
     if(kind==3&&p.y<.45)p.y+=.035*sin(p.z+time*2.);
   }
   point=p;
   lightSpace=vec3((p.x+.575*p.y)/14.,(p.z-.41*p.y)/17.,-p.y/12.);
   if(pass==1){gl_Position=vec4(lightSpace,1.);return;}
   if(pass==3){gl_Position=vec4(p.x/13.,p.z/15.,-p.y/12.,1.);return;}
   if(pass==2)p.y=-p.y;
   p.xz=rot(camera.x)*p.xz;
   float sn=sin(tilt),cs=cos(tilt);
   float depth=p.y*cs+p.z*sn;
   float w=1.-depth/eye;
   gl_Position=vec4(camera.y*(p.x+wind*p.y)/8.,camera.y*(p.y*sn-p.z*cs)/halfH,-depth/34.,w);
   if(kind>=20){
     gl_PointSize=clamp(camera.y*tag.y*viewport.x/(16.*max(.3,w)),1.6,240.);
     gl_Position.z-=kind==20?.009:.001;
   }
 }`;
 const fragment=`#version 300 es
 precision highp float;precision highp int;
 precision highp sampler2DShadow;
 in vec3 point,unit,albedo,lightSpace;
 in vec2 patchUV;
 in float phase;
 flat in int kind;
 out vec4 paint;
 uniform vec3 sea,deep,coast,sun;
 uniform vec2 viewport,camera;
 uniform vec4 chart;
 uniform vec4 surge;
 uniform vec3 board;
 uniform float time,eye,tilt,dusk;
 uniform int pass;
 uniform sampler2DShadow shadows;
 uniform sampler2D mirror,noiseMap,relief;
 uniform vec3 reefs[32];
 uniform int shoreCount;
 const float TAU=6.2831853;
 float noise(vec2 uv){return texture(noiseMap,uv/128.).r;}
 float soft(vec2 p){return noise(p)*.57+noise(p*2.13)*.29+noise(p*4.37)*.14;}
 float line(float d, float w){float a=max(fwidth(d)*.65,.0007);return 1.-smoothstep(w-a,w+a,abs(d));}
 float light(){
   vec3 q=lightSpace*.5+.5;
   if(any(greaterThan(abs(lightSpace.xy),vec2(.992))))return 1.;
   float bias=.00135+min(.0017,(abs(dFdx(q.z))+abs(dFdy(q.z)))*.48);
   q.z-=bias;
   return .25*(texture(shadows,q+vec3(.00054,.00039,0.))+texture(shadows,q+vec3(-.00039,.00054,0.))
       +texture(shadows,q+vec3(-.00054,-.00039,0.))+texture(shadows,q+vec3(.00039,-.00054,0.)));
 }
 // A top-down height field shades the creases around bases of buildings, hulls and rocks.
 // The samples are in metres on the miniature, so the contact stays in place in all three views.
 float horizon(vec2 uv,vec2 d,float y,float reach){
   float h=(.5-texture(relief,uv+d*vec2(1./26.,1./30.)*reach).r)*24.-y;
   return smoothstep(.024,reach*1.28,h)*(1.-smoothstep(2.5,6.,h));
 }
 float shelter(vec3 n){
   vec2 uv=(point.xz+n.xz*.04)/vec2(26.,30.)+.5;
   float y=point.y+.035;
   float close=horizon(uv,vec2(1,0),y,.095)+horizon(uv,vec2(0,1),y,.095)
             +horizon(uv,vec2(-1,0),y,.095)+horizon(uv,vec2(0,-1),y,.095);
   float farSide=horizon(uv,vec2(.71,.71),y,.36)+horizon(uv,vec2(-.71,.71),y,.36)
             +horizon(uv,vec2(.71,-.71),y,.36)+horizon(uv,vec2(-.71,-.71),y,.36);
   return min(1.,close*.152+farSide*.098);
 }
 vec3 water(float brightness){
   vec2 q=point.xz;
   float shoal=12.;
   for(int i=0;i<32;i++){
     if(i>=shoreCount)break;
     vec3 f=reefs[i];
     shoal=min(shoal,length(q-f.xy)-f.z*1.09);
   }
   vec2 drift=vec2(.28,.52)*time;
   vec2 f=vec2(soft(q*1.98+drift),soft(q*2.58-drift))-.5;
   vec2 uv=q+f*.32;
   float wave=soft(uv*vec2(3.4,6.2)+drift)+soft(uv*vec2(5.,11.)-drift)*.56;
   float fleck=noise(uv*vec2(9.,23.)+drift)*.36;
   float haze=exp(-max(0.,shoal)*.82);
   float white=smoothstep(.99,1.205,wave+fleck*.64);
   float ripple=sin(shoal*26.-time*2.6+f.x*4.);
   float foam=(.8+.19*ripple)*smoothstep(.6,.92,wave+fleck)*exp(-abs(shoal-.1)*5.);
   float lace=abs(noise(uv*2.2+drift*.33)-noise(uv*2.3-drift*.6));
   vec3 c=mix(deep,sea,clamp(.41+f.y*.76+wave*.22,0.,1.));
   c=mix(c,coast,haze*.54);
   c+=coast*(.095+ .15*haze)*(1.-smoothstep(.02,.075,lace));
   c*=.65+brightness*.35;
   vec4 reflected=texture(mirror,gl_FragCoord.xy/viewport+f*vec2(.026,.046)+vec2(.0025,.014)*(wave-.8));
   c=mix(c,reflected.rgb,reflected.a*(.18+.33*dusk));
   c+=vec3(.49,.77,.78)*(.55*foam+white*.29);
   c+=sun*.45*smoothstep(1.135,1.36,wave+fleck)*brightness;
   vec2 flash=uv*vec2(12.,34.)+drift;
   float spark=noise(flash)*.75+noise(flash*.45-2.*drift)*.25;
   c+=sun*(.58+.26*dusk)*smoothstep(.804,.968,spark)*smoothstep(.8,1.1,wave);
   c+=sun*vec3(.73,.74,.6)*pow(max(0.,reflected.r-reflected.b),2.)*reflected.a*(.32+1.18*dusk);
   c+=vec3(.15,.26,.29)*line(shoal+.046*ripple+f.y*.19,.018)*smoothstep(.4,.91,wave+fleck);
   return c;
 }
 vec3 enamel(){
   vec2 v=point.xz-vec2(0.,chart.x);
   vec2 p=v*vec2(1.,1./max(.5,cos(tilt)));
   float r=length(p),a=atan(p.y,p.x);
   float t=smoothstep(.04,2.5,r);
   vec2 cell=fract(v*vec2(3.,2.7)+.5)-.5;
   float speck=texture(noiseMap,point.xz*.8).r;
   float brush=(noise(v*.78)-.5)*.045+(speck-.5)*.032;
   vec3 c=albedo*(.79+.25*t)+brush;
   c+=vec3(.024,.045,.055)*(1.-smoothstep(0.,5.,r));
   float trim=min(chart.y-abs(point.x),min(point.z-chart.z,chart.w-point.z));
   vec3 gold=vec3(.94,.75,.38);
   // The captain's own playmat sits inside the brass edge.
   float mat=board.x;
   if(mat==1.){
    c=mix(c,vec3(.045,.222,.20)+(noise(v*139.)-.5)*.052,.8);
   }else if(mat==2.){
    vec2 grain=v*vec2(3.4,1.);
    float cut=abs(fract(grain.x)-.5);
    float knots=soft(vec2(grain.x*.8,grain.y*2.));
    float wood=sin(63.*grain.x+knots*3.)*.04+noise(vec2(grain.x*26.,grain.y*1.4))*.15;
    c=mix(c,vec3(.34,.177,.103)*(.68+wood+.32*noise(vec2(floor(grain.x),0.)))-smoothstep(.466,.5,cut)*.083,.87);
   }else if(mat==3.){
    float pool=abs(noise(v*2.5+time*.031)-noise(v*1.8-time*.032));
    c=mix(c,vec3(.019,.249,.315),.52)+coast*.067*(1.-smoothstep(.03,.088,pool));
   }else if(mat==4.){
    c=mix(c,vec3(.29,.199,.10),.65)+gold*(noise(v*vec2(.96,83.))-.5)*.056;
    gold=vec3(.98,.83,.47);
   }else if(mat==5.){
    float lights=pow(noise(v*7.),34.);
    c=mix(c,vec3(.083,.088,.245),.7)+vec3(.21,.36,.58)*lights;
   }
   float spokesPerCircle=6.+mod(board.y,5.)*2.;
   float facets=abs(fract(a*spokesPerCircle/TAU+.5)-.5);
   float ray=1.-smoothstep(.34,.38,facets+.47*abs(r-1.24));
   float glint=.55+.45*cos(3.*a+board.y-.28*time);
   c+=mix(gold,coast,.42)*(.026+.03*glint)*ray;
   float d=abs(fract(a*8./TAU+.5)-.5);
   float spokes=1.-smoothstep(.0,.004,d);
   float compass=line(r-1.95,.014)*.55+line(r-2.03,.008)*.42+line(r-2.16,.012)*.35;
   compass+=line(r-1.1,.02)*.42+line(r-.60,.022)*.28;
   compass+=smoothstep(1.92,1.96,r)*(1.-smoothstep(2.,2.16,r))*step(.81,fract(a*120./TAU))*.68;
   compass+=spokes*(1.-smoothstep(1.8,6.,r))*.3;
   float petal=abs(fract(a*8./TAU+.5)-.5);
   compass+=smoothstep(.21,.49,r)*(1.-smoothstep(1.3,1.78,r))*(1.-smoothstep(.025,.047,abs(petal-(1.8-r)*.16)))*.38;
   c+=gold*compass*.27;
   float marks=(line(trim-.18,.012)+line(trim-.24,.007)+line(trim-.53,.005)*.4);
   c=mix(c,gold,clamp(marks*.61,0.,.82));
   c+=gold*.13*line(abs(v.y)-.043,.006)*smoothstep(1.86,2.2,r);
   c+=gold*.019*(1.-smoothstep(.05,.21,length(cell)));
   float border=line(trim-.37,.081)*(1.-smoothstep(.34,.48,abs(fract((point.x+point.z)*2.23)-.5)));
   c+=gold*.115*border;
   float endDistance=board.z>0.?chart.w-point.z:point.z-chart.z;
   if(board.z!=0.){
    vec3 beacon=board.z>0.?vec3(.38,.84,.74):vec3(.96,.65,.27);
    c+=beacon*.112*exp(-abs(endDistance-.36)*2.8)*(.8+.2*sin(time*1.73));
    c+=beacon*.091*exp(-abs(r-2.135)*21.)*smoothstep(.06,.74,board.z*p.y);
   }
   c*=.66+.34*smoothstep(.07,.68,trim);
   return c;
 }
 void main(){
   if(pass==1||pass==3){paint=vec4(1.);return;}
   if(kind>=20){
     vec2 p=2.*gl_PointCoord-1.;
     float r=length(p),t=time*1.8+phase*48.;
     float a=0.;
     if(kind==20){a=(.54+sin(t)*.038)*(exp(-4.6*r*r)+.61*exp(-26.*r))*(.46+dusk*.72);}
     if(kind==21){vec2 q=vec2(dot(p,vec2(sin(t),cos(t))),dot(p,vec2(cos(t),-sin(t))));q.x*=1.+abs(cos(t*1.37))*2.7;a=(1.-smoothstep(.61,.98,length(q)))*.88;}
     if(kind==22){a=exp(-4.*r*r)*(.72+.27*cos(t));}
     if(kind==23){a=exp(-2.9*r*r)*(.21+.07*sin(t));}
     if(kind==24){a=exp(-4.7*r*r)*(.41+.38*cos(t));}
     if(kind==25){a=(1.-smoothstep(.57,.98,r))*.81;}
     paint=vec4(albedo,a);return;
   }
   if(pass==2 && point.y<.01)discard;
   float lit=light();
   vec3 n=normalize(unit);
   vec3 viewer=normalize(vec3(sin(camera.x)*sin(tilt),cos(tilt),cos(camera.x)*sin(tilt))*eye-point);
   if(dot(n,viewer)<0.)n=-n;
   vec3 l=normalize(vec3(-.575,1.,.41));
   float diffuse=max(0.,dot(n,l));
   float top=max(0.,n.y);
   vec3 c=albedo*(vec3(.42,.48,.57)+top*.22+.69*lit*diffuse*sun);
   c*=1.-.43*dusk;
   // The sun warms high faces. Flecked stone and paint catch cool reflected light from below.
   if(kind==0){
     vec2 grain=point.xz+point.y*vec2(1.04,.27);
     float patina=(soft(grain*6.)-.5)*.14+(noise(grain*77.)-.5)*.053;
     c*=.96+patina+.07*smoothstep(.25,2.8,point.y);
     c+=sea*.062*(1.-top)*exp(-point.y*1.8);
   }
   if(kind==12){
     // Staggered courses of glazed clay. Thin lips catch light above the recessed joints.
     vec2 grid=patchUV*vec2(10.,6.);
     grid.x+=.5*mod(floor(grid.y),2.);
     vec2 t=fract(grid);
     float joint=min(min(t.x,1.-t.x),min(t.y,1.-t.y));
     float glaze=.12*sin(t.x*3.14159)+.19*(noise(floor(grid)+.5)-.5);
     float lip=smoothstep(.85,.948,t.y)-smoothstep(.948,1.,t.y);
     float tiles=.69+.25*smoothstep(.0,.13,joint)+glaze+lip*.28;
     c*=mix(1.,tiles,1.-smoothstep(.35,.93,max(fwidth(grid.x),fwidth(grid.y))));
   }
   if(kind==13){
     float u=dot(point.xz,vec2(.83,.37));
     float v=point.y*8.-u*.68;
     float grain=noise(vec2(u*2.,v*8.)+noise(point.xz*6.)*.63);
     c*=.95+.16*grain-.14*line(fract(v)-.01,.021);
   }
   if(kind==16){
     vec2 q=point.xz*13.+point.y*vec2(6.,-11.);
     float leaves=soft(q)+.18*noise(q*5.);
     c*=.73+.31*leaves+.22*smoothstep(.47,.64,leaves);
     c+=vec3(.14,.125,.061)*smoothstep(.73,.89,leaves)*(top+.2)*lit;
   }
   if(kind==17){
     float row=point.y*6.,column=dot(point.xz,vec2(2.9,3.15))+.5*mod(floor(row),2.);
     vec2 d=abs(fract(vec2(column,row))-.5);
     c*=1.-.23*smoothstep(.424,.493,max(d.x,d.y))+.12*(noise(vec2(floor(row),floor(column)))-.5);
   }
   c+=vec3(.048,.065,.11)*pow(1.-max(0.,dot(n,viewer)),2.);
   c*=.71+.29*smoothstep(-.07,.48,point.y);
   if(kind==5)c=water(lit);
   if(kind==2){
     vec2 uv=patchUV;
     float selvedge=step(.91,fract(uv.x*10.+.05));
     c*=.984-.085*selvedge+.055*sin(uv.y*3.1416)+.028*sin(uv.x*62.83)+.05*(noise(uv*221.)-.5);
     if(uv.y<1.){
      vec2 q=(uv-.5)*vec2(1.45,1.);
      float r=length(q),ang=atan(q.y,q.x);
      float ring=max(line(r-.313,.012),line(r-.274,.007));
      ring=max(ring,(1.-smoothstep(.005,.026,abs(r-.327)))*step(.84,fract(ang*48./TAU))*.82);
      float points=cos(ang*8.)*.5+.5;
      float emblem=1.-smoothstep(.096,.116,r-.18*pow(points,4.));
      vec3 ink=mix(vec3(.062,.168,.21),vec3(.97,.83,.57),1.-step(.44,albedo.g));
      c=mix(c,ink,max(emblem,ring)*.92);
      c=mix(c,vec3(.88,.64,.23),max(line(r-.085,.018),1.-smoothstep(.022,.048,r)));
      float piping=max(line(min(uv.x,1.-uv.x)-.029,.005),line(min(uv.y,1.-uv.y)-.039,.008));
      c=mix(c,ink,piping*.64);
     }else{
      float band=step(.47,fract(uv.x*6.))*.18;
      c=mix(c,vec3(.31,.13,.079),band);
     }
   }
   if(kind==3)c=albedo*(1.23+.135*sin(time*2.1+point.z*2.))+.17;
   if(kind==6)c=albedo*(.9+.28*sin(phase*22.-time*5.+point.x*5.))+.045;
   if(kind==7)c+=sun*.5*pow(max(0.,dot(n,normalize(l+viewer))),13.)+.03;
   if(kind==8)c=enamel()*(.94+.06*lit);
   if(kind==10)c=albedo*(.83+.1*sin(time*3.+point.x*6.));
   if(kind==11)c+=albedo*.73+vec3(.18,.12,.21)*pow(1.-max(0.,n.y),3.);
   if(pass==2){paint=vec4(c,1.);return;}
   if(kind!=8&&kind!=3&&kind!=6&&kind!=11){
    float occlusion=shelter(n);
    c*=1.-occlusion*(kind==5?.41:.50-.14*lit);
    c+=sea*vec3(.041,.047,.054)*occlusion;
   }
   vec2 uv=gl_FragCoord.xy/viewport;
   float age=time-surge.z,dist=length((uv-surge.xy)*vec2(viewport.x/viewport.y,1.));
   if(age>=0.&&age<.86)c+=vec3(.76,.65,.36)*surge.w*exp(-abs(dist-age*.47)*67.)*(1.-age/.86);
   c=mix(c,vec3(.49,.66,.76),smoothstep(6.,18.,-point.z)*.22*(1.-dusk));
   c*=.93+.07*smoothstep(0.,.32,min(uv.x,1.-uv.x));
   paint=vec4(c,1.);
 }`;
 function make(canvas){
  const gl=canvas.getContext('webgl2',{alpha:false,antialias:true,depth:true,powerPreference:'high-performance'});
  if(!gl)throw Error('3D is unavailable');
  const prog=gl.createProgram();
  for(const [type,source] of [[gl.VERTEX_SHADER,vertex],[gl.FRAGMENT_SHADER,fragment]]){
   const s=gl.createShader(type);
   gl.shaderSource(s,source);gl.compileShader(s);
   if(!gl.getShaderParameter(s,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(s));
   gl.attachShader(prog,s);gl.deleteShader(s);
  }
  gl.linkProgram(prog);if(!gl.getProgramParameter(prog,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(prog));
  gl.useProgram(prog);gl.enable(gl.DEPTH_TEST);gl.depthFunc(gl.LEQUAL);
  const uniform=name=>gl.getUniformLocation(prog,name);
  const uniforms=Object.fromEntries('time halfH eye tilt wind pass sea deep coast sun viewport camera chart board surge dusk shadows mirror noiseMap relief reefs shoreCount'.split(' ').map(name=>[name,uniform(name)]));
  const f=(name,v)=>gl.uniform1f(uniforms[name],v),i=(name,v)=>gl.uniform1i(uniforms[name],v);
  const geom=gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER,geom);
  for(let a=0;a<5;a++){gl.vertexAttribPointer(a,a===4?2:3,gl.FLOAT,false,56,a*12);gl.enableVertexAttribArray(a);}
  function tex(unit,repeat=false){
   const target=gl.TEXTURE_2D, t=gl.createTexture();
   gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(target,t);
   for(const wrap of [gl.TEXTURE_WRAP_S,gl.TEXTURE_WRAP_T])gl.texParameteri(target,wrap,repeat?gl.REPEAT:gl.CLAMP_TO_EDGE);
   for(const mode of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(target,mode,gl.LINEAR);
   return t;
  }
  const target=gl.TEXTURE_2D,fb=gl.FRAMEBUFFER;
  const dim=1536;
  const depth=tex(0);
  gl.texImage2D(target,0,gl.DEPTH_COMPONENT24,dim,dim,0,gl.DEPTH_COMPONENT,gl.UNSIGNED_INT,null);
  gl.texParameteri(target,gl.TEXTURE_COMPARE_MODE,gl.COMPARE_REF_TO_TEXTURE);
  gl.texParameteri(target,gl.TEXTURE_COMPARE_FUNC,gl.LEQUAL);
  const shade=gl.createFramebuffer();gl.bindFramebuffer(fb,shade);
  gl.framebufferTexture2D(fb,gl.DEPTH_ATTACHMENT,target,depth,0);
  gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
  if(gl.checkFramebufferStatus(fb)!==gl.FRAMEBUFFER_COMPLETE)throw Error('No depth target');
  const reflection=tex(1),map=gl.createFramebuffer(),z=gl.createRenderbuffer();
  gl.bindFramebuffer(fb,map);gl.bindRenderbuffer(gl.RENDERBUFFER,z);
  gl.framebufferTexture2D(fb,gl.COLOR_ATTACHMENT0,target,reflection,0);
  gl.framebufferRenderbuffer(fb,gl.DEPTH_ATTACHMENT,gl.RENDERBUFFER,z);
  gl.bindFramebuffer(fb,null);
  tex(2,true);
  let seed=382;
  const noise=Uint8Array.from({length:128*128},()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed>>>24;});
  gl.texImage2D(target,0,gl.R8,128,128,0,gl.RED,gl.UNSIGNED_BYTE,noise);
  const relief=tex(3),heights=gl.createFramebuffer(),heightSize=1024;
  for(const mode of [gl.TEXTURE_MIN_FILTER,gl.TEXTURE_MAG_FILTER])gl.texParameteri(target,mode,gl.NEAREST);
  gl.texImage2D(target,0,gl.DEPTH_COMPONENT24,heightSize,heightSize,0,gl.DEPTH_COMPONENT,gl.UNSIGNED_INT,null);
  gl.bindFramebuffer(fb,heights);
  gl.framebufferTexture2D(fb,gl.DEPTH_ATTACHMENT,target,relief,0);
  gl.drawBuffers([gl.NONE]);gl.readBuffer(gl.NONE);
  if(gl.checkFramebufferStatus(fb)!==gl.FRAMEBUFFER_COMPLETE)throw Error('No relief target');
  gl.bindFramebuffer(fb,null);
  i('shadows',0);i('mirror',1);i('noiseMap',2);i('relief',3);
  let count=0,key='',projection='',active;
  const back=[0,0,-99,0];
  function draw(port,stage,lens,width,height,now,wind,pulse,ratio=1,view=null,turn=0){
   const ref=[port.id,stage,lens,width,height].join(',');
   const yaw=view?.yaw||0,zoom=view?.zoom||1,pitch=view?.pitch||0;
   const tw=768,th=Math.max(4,Math.min(2048,Math.floor(tw*height/width)));
   const pose=[ref,yaw,zoom,pitch].join('/');
   const w=Math.max(1,Math.round(width*ratio)),h=Math.max(1,Math.round(height*ratio));
   if(canvas.width!==w||canvas.height!==h){canvas.width=w;canvas.height=h;}
   f('time',now);f('wind',wind);gl.uniform2f(uniforms.viewport,w,h);
   gl.uniform3f(uniforms.board,Number(document.body.dataset.mat)||0,archipelago.ports.indexOf(port),turn);
   if(key!==ref){
    key=ref;
    active=archipelago.build(port,stage,lens,width/height,active?.storage);
    gl.bufferData(gl.ARRAY_BUFFER,active.vertices,gl.STATIC_DRAW);
    count=active.count;
    canvas.dataset.triangles=String(count/3);
    f('halfH',active.half);f('eye',active.eye);
    for(const [key,value] of [['sea',port.sea],['deep',port.deep],['coast',port.shallows],['sun',port.sun]])
     gl.uniform3fv(uniforms[key],archipelago.rgb(value));
    f('dusk',['stars','festival','cinder'].includes(port.id)?.86:0);
    i('shoreCount',active.shoals.length/3);gl.uniform3fv(uniforms.reefs,active.shoals);
    gl.uniform4f(uniforms.chart,active.middle,active.rim,active.high,active.low);
    // Do not sample an attachment while writing it, even through a shader path the pass does not take.
    gl.activeTexture(gl.TEXTURE0);gl.bindTexture(target,null);
    gl.bindFramebuffer(fb,shade);gl.viewport(0,0,dim,dim);
    i('pass',1);gl.clear(gl.DEPTH_BUFFER_BIT);gl.drawArrays(gl.TRIANGLES,0,count-6);
    gl.bindTexture(target,depth);
    gl.activeTexture(gl.TEXTURE3);gl.bindTexture(target,null);
    gl.bindFramebuffer(fb,heights);gl.viewport(0,0,heightSize,heightSize);
    i('pass',3);gl.clear(gl.DEPTH_BUFFER_BIT);gl.drawArrays(gl.TRIANGLES,0,count-6);
    gl.bindTexture(target,relief);
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(target,reflection);
    gl.texImage2D(target,0,gl.RGBA8,tw,th,0,gl.RGBA,gl.UNSIGNED_BYTE,null);
    gl.renderbufferStorage(gl.RENDERBUFFER,gl.DEPTH_COMPONENT16,tw,th);
   }
   f('tilt',Math.max(0,Math.min(1.11,active.theta+pitch)));
   gl.uniform2f(uniforms.camera,yaw,zoom);
   if(projection!==pose){
    projection=pose;
    gl.activeTexture(gl.TEXTURE1);gl.bindTexture(target,null);
    gl.bindFramebuffer(fb,map);
    if(gl.checkFramebufferStatus(fb)!==gl.FRAMEBUFFER_COMPLETE)throw Error('No reflection target');
    gl.clearColor(0,0,0,0);gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    i('pass',2);gl.viewport(0,0,tw,th);gl.drawArrays(gl.TRIANGLES,0,count-6);
    gl.bindTexture(target,reflection);gl.bindFramebuffer(fb,null);
   }
   gl.uniform4fv(uniforms.surge,pulse||back);
   i('pass',0);gl.viewport(0,0,w,h);gl.clearColor(.03,.12,.2,1);
   gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
   gl.drawArrays(gl.TRIANGLES,0,count);
   gl.enable(gl.BLEND);gl.depthMask(false);
   gl.blendFunc(gl.SRC_ALPHA,gl.ONE);
   gl.drawArrays(gl.POINTS,count,active.lights);
   gl.blendFunc(gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA);
   gl.drawArrays(gl.POINTS,count+active.lights,active.flecks);
   gl.depthMask(true);gl.disable(gl.BLEND);
  }
  return {draw,lost:()=>gl.isContextLost()};
 }
 return {make};
})();
