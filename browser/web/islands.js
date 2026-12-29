'use strict';
// The coastal dioramas are geometry, built in the client. x points east, y is height above the water,
// z comes toward the viewer. A location owns its palette, skyline, harbor works and wildlife.
const archipelago=(()=>{
 const ports=[
  ['beacon','Beacon Bay','A striped lighthouse and a fleet coming home.','073958','14b4bf','77f4d3','d88651','e8f1dc','405b66','578944','ffdfaa','124153'],
  ['blossom','Petal Passage','Red gates, flowering islands and a quiet canal.','10304f','168e93','a6e5bb','963949','ffe2c1','515965','de7f99','ffd3ac','183847'],
  ['ice','Glacier Watch','The northern fleet keeps watch among the floes.','0a234e','2673a1','84e4ff','47799e','edf7fb','54789e','316774','cedaff','18354f'],
  ['reef','The Glass Reef','Sheltered lagoons, coral gardens and palm islands.','064273','12b9c4','92f0d1','e77546','f9ddac','637473','42a969','ffe8bd','174554'],
  ['cinder','Ember Narrows','A channel of black stone under rivers of fire.','24152e','5c3446','ef8042','bd4528','e3ac76','473245','963845','ff946a','382233'],
  ['mills','Windward Isles','Sails and windmills on green cliffs.','103753','238797','a4e7c2','aa5440','ffebc4','526770','8cb753','fff0c5','153e41'],
  ['brass','Copperworks','Tide engines, aqueducts and copper foundries.','102d40','1c7577','92d2ae','af5c30','ceb482','566269','449587','ffc372','12333d'],
  ['sand','Sunspire','Turquoise domes on a coast of golden stone.','12426a','229caa','a2e3cc','1097a1','ffe4af','cf894f','548948','ffe2a1','18414d'],
  ['falls','Jade Falls','Mountain springs pour into a forest inlet.','06383e','228876','88e4aa','395e4d','e4c68e','506268','559548','c6ffe7','123c36'],
  ['stars','Starfall Sound','A brass observatory under a violet tide.','121634','413c84','33ccd6','55509a','b7b7ea','3f426b','9963b1','c8bafa','232345'],
  ['festival','Lantern Quay','The last boats sail under a sky of lanterns.','0d1535','1b5362','27a5ad','a73d4c','e2be8a','554466','cb6685','ffbc79','202442'],
  ['wreck','Wreckers’ Cove','A wreck, a signal fire and the last of the privateers.','0c2636','266070','79ad98','8b4643','d7c4a4','4c5760','516744','e6d4b5','15313e']
 ].map(([id,name,description,deep,sea,shallows,roof,wall,stone,leaf,sun,cloth])=>({id,name,description,deep,sea,shallows,roof,wall,stone,leaf,sun,cloth}));
 const colors=new Map();
 function rgb(value){
  if(typeof value!=='string')return value;
  if(!colors.has(value))colors.set(value,[0,2,4].map(i=>parseInt(value.slice(i,i+2),16)/255));
  return colors.get(value);
 }
 const mul=(c,k)=>rgb(c).map(x=>x*k);
 const mix=(a,b,t)=>rgb(a).map((x,i)=>x+(rgb(b)[i]-x)*t);
 const tau=Math.PI*2,sin=Math.sin,cos=Math.cos;
 const minus=(a,b)=>[a[0]-b[0],a[1]-b[1],a[2]-b[2]];
 const cross=(a,b)=>[a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
 const norm=a=>{const k=Math.hypot(...a)||1;return a.map(x=>x/k);};
 const tilt=lens=>({harbor:.675,map:0,near:.936,wide:.54}[lens]??.675);
 // A packed triangle stream. Material numbers select movement and shading in harborlight.js.
 // The renderer has already uploaded the previous view when it gives its storage back.
 function build(p,stage,lens,aspect,storage=null){
  const {id,roof,wall,stone,leaf}=p;
  let seed=413+ports.indexOf(p)*9183;
  const random=()=>{seed=(1664525*seed+1013904223)>>>0;return seed/4294967296;};
  const between=(a,b)=>a+random()*(b-a);
  const pick=a=>a[Math.floor(random()*a.length)];
  const tint=(c,high=.16)=>mul(c,between(1-high,1+high));
  const light='ffcf74',brass='d8a455',copper='aa5934',rope='d3b077',ink='183044',timber='803c26',ash='263343',red='cd4033',ivory='fff0ca';
  const night=['festival','stars','cinder'].includes(id), snow=id==='ice',pink=id==='blossom'||id==='festival';
  const rock=mul(stone,.78),windows=night?'ffd083':'34788a';
  let values=storage||new Float32Array(14*3*(stage?46000:68000)),used=0;
  const lights=[],flecks=[];
  function reserve(n){
   if(used+n<=values.length)return;
   const next=new Float32Array(Math.max(used+n,Math.floor(values.length*1.4)));
   next.set(values.subarray(0,used));values=next;
  }
  let x0=0,y0=0,z0=0,co=1,si=0,scale=1,ship=0;
  const move=(x,y,z)=>[x0+(x*co+z*si)*scale,y0+y*scale,z0+(z*co-x*si)*scale];
  function place(x,y,z,yaw,k,fn){
   const before=[x0,y0,z0,co,si,scale];
   [x0,y0,z0]=move(x,y,z);
   const a=co,b=si;co=a*cos(yaw)-b*sin(yaw);si=b*cos(yaw)+a*sin(yaw);scale*=k;
   fn();[x0,y0,z0,co,si,scale]=before;
  }
  function tri(a,b,c,shade,material=0){
   const normal=norm(cross(minus(b,a),minus(c,a))), color=rgb(shade);
   const nx=normal[0]*co+normal[2]*si,ny=normal[1],nz=normal[2]*co-normal[0]*si;
   reserve(42);
   for(const q of [a,b,c]){
    values[used++]=x0+(q[0]*co+q[2]*si)*scale;
    values[used++]=y0+q[1]*scale;
    values[used++]=z0+(q[2]*co-q[0]*si)*scale;
    values[used++]=nx;values[used++]=ny;values[used++]=nz;
    values[used++]=color[0];values[used++]=color[1];values[used++]=color[2];values[used++]=material;
    values[used++]=q[3]||0;values[used++]=ship;values[used++]=q[4]||0;values[used++]=q[5]||0;
   }
  }
  const quad=(a,b,c,d,shade,m=0)=>{tri(a,b,c,shade,m);tri(a,c,d,shade,m);};
  // The same world projection places each flame, blossom and patch of light at its parent mesh.
  function mote(x,y,z,width,col,kind=20){
   const q=move(x,y,z),c=rgb(col),salt=Math.abs((q[0]*59+q[2]*17+q[1]*197)%1);
   (kind===20?lights:flecks).push(...q,0,1,0,...c,kind,width*scale,salt,0,0);
  }
  function box(x,y,z,w,h,d,col,m=0){
   const i=w/2,j=d/2,k=h/2;
   const l=[[x-i,y-k,z-j],[x+i,y-k,z-j],[x+i,y-k,z+j],[x-i,y-k,z+j]],t=l.map(v=>[v[0],y+k,v[2]]);
   quad(t[0],t[3],t[2],t[1],col,m);
   for(let n=0;n<4;n++){const r=(n+1)%4;quad(l[n],t[n],t[r],l[r],col,m);}
   if(y>0)quad(l[0],l[1],l[2],l[3],mul(col,.83),m);
  }
  function drum(x,y,z,r,top,h,col,sides=10,m=0,phase=0){
   const v=(a,k,height)=>[x+cos(a)*k,y+height,z+sin(a)*k];
   for(let i=0;i<sides;i++){
    const a=tau*i/sides+phase,b=tau*(i+1)/sides+phase;
    const A=v(a,r,0),B=v(b,r,0),C=v(b,top,h),D=v(a,top,h);
    if(top>.0001){quad(A,D,C,B,col,m);tri([x,y+h,z],C,D,col,m);}
    else tri(A,D,B,col,m);
   }
  }
  // Rounded crowns, boulders and domes. Irregular rings keep the rock faces connected.
  function globe(x,y,z,w,h,d,col,n=7,rows=4,rough=0,m=0){
   const ring=(angle,j)=>{const a=j*tau/n+.22*sin(angle),r=cos(angle)*(1+rough*(random()-.5));return [x+w*r*cos(a),y+h*sin(angle),z+d*r*sin(a)];};
   let last;
   for(let i=0;i<=rows;i++){
    const row=Array.from({length:n},(_,j)=>ring(Math.PI*(i/rows-.5),j));
    if(last)for(let j=0;j<n;j++){
     const u=(j+1)%n, c=rough?tint(col,.095):col;
     if(i!==1)tri(last[j],row[j],last[u],c,m);
     if(i!==rows)tri(row[j],row[u],last[u],c,m);
    }
    last=row;
   }
  }
  function rod(a,b,r,col,n=6,m=0){
   const dir=norm(minus(b,a)),i=norm(cross(dir,Math.abs(dir[1])>.95?[0,0,1]:[0,1,0])),j=cross(dir,i);
   const bit=(pos,t)=>pos.map((v,k)=>v+r*(i[k]*cos(t)+j[k]*sin(t)));
   for(let k=0;k<n;k++){
    const t=k*tau/n,s=(k+1)*tau/n;
    quad(bit(a,t),bit(a,s),bit(b,s),bit(b,t),col,m);
   }
  }
  function loop(x,y,z,r,tube,col,rot=0,count=26,m=0){
   const q=a=>[x+r*cos(a),y+r*sin(a)*sin(rot),z+r*sin(a)*cos(rot)];
   for(let i=0;i<count;i++)rod(q(i*tau/count),q((i+1)*tau/count),tube,col,5,m);
  }
  function post(x,y,z,h=.48,r=.066){
   drum(x,y,z,r,r,h,timber,8);drum(x,y+h*.72,z,r*1.09,r*1.09,h*.14,rope,8);drum(x,y+h-.03,z,r*1.09,r,.036,brass,8,7);
  }
  function flag(x,y,z,size,c=red){
   for(let i=0;i<5;i++){
    const end=n=>[x+n*size*.156,y+size*(.08*sin(n*1.32)-.018*n),z+.08*sin(n),n/5];
    const low=n=>{const q=end(n);q[1]-=size*(.4-.04*n);return q;};
    quad(end(i),low(i),low(i+1),end(i+1),c,1);
   }
  }
  function lamp(x,y,z,k=1){
   place(x,y,z,0,k,()=>{
    drum(0,0,0,.074,.04,.53,ink,6);drum(0,.48,0,.14,.1,.07,brass,6,7);
    drum(0,.55,0,.10,.125,.23,light,6,3);drum(0,.78,0,.17,.04,.13,ink,6);drum(0,.9,0,.045,0,.07,brass,5,7);
    mote(0,.71,.11,night?2.4:1.06,'ff9b37');
   });
  }
  function crate(x,y,z,k){
   const a=k*.5;box(x,y+a,z,k,k,k,'995831');
   for(const s of [-1,1]){
    box(x+s*a*.9,y+a,z,k*.1,k*1.04,k*1.05,'c89151');box(x,y+k*.99,z+s*a*.9,k,.05,k*.12,'ce9b62');
   }
   rod([x-a,y+k,z-a],[x+a,y+k,z+a],.035,'c89151',4);
  }
  function pier(x,z,length,yaw=0){
   place(x,0,z,yaw,1,()=>{
    const count=Math.ceil(length/.19);
    for(let i=0;i<count;i++){
     const z=(i+.5)*length/count;
     box(0,.22,z,1.04,.108,length/count-.012,tint('ad7243',.14),13);
     if(i%2===0)for(const side of [-1,1])drum(side*.389,.274,z,.018,.019,.007,ink,5);
    }
    for(const s of [-1,1]){
     box(s*.38,.13,length/2,.10,.14,length,'472b25');
     for(let n=0;n<=Math.floor(length/.83);n++){
      const z=.1+n*.83;
      post(.48*s,-.1,z,.57);
      if(!n)continue;
      const line=i=>[.48*s,.44-.097*sin(i*.7854),z-(4-i)*.2075];
      for(let i=0;i<4;i++)rod(line(i),line(i+1),.012,rope,4);
     }
    }
    lamp(-.45,.35,length-.2,.76);crate(.13,.28,.42,.4);
    drum(.22,.28,.96,.14,.16,.31,'884932',8);drum(.22,.47,.96,.164,.165,.048,ink,8);
   });
  }
  function pine(x,y,z,k){
   drum(x,y,z,.065*k,.038*k,.97*k,'513732',5);
   for(let i=0;i<3;i++){
    const r=k*(.35-i*.056),a=y+k*(.18+.26*i);
    drum(x,a,z,r,0,.65*k,mul(leaf,.83+i*.12),8,0,i*.4);
    if(snow)drum(x,a+.105*k,z,.93*r,0,.59*k,tint('e3f3ff',.05),8,0,i*.4);
   }
  }
  function tree(x,y,z,k){
   const trunk=pink?'542d36':'553b25';
   drum(x,y,z,.102*k,.053*k,.95*k,trunk,7);
   for(let i=0;i<6;i++){
    const a=i*2.4,b=k*(i===5?.12:.32);
    const tx=x+cos(a)*b,tz=z+sin(a)*b,ty=y+k*(i===5?1.23:between(.79,1.025));
    if(i%2===0)rod([x,y+.45*k,z],[tx,ty,tz],k*.048,trunk,4);
    const crown=tint(pink?pick(['ef8b9e','ffbec2','ed789f','ffcaca']):leaf,.13);
    globe(tx,ty,tz,.45*k,.35*k,.45*k,crown,7,4,.39,16);
    // Small leaf sprays break the tree silhouette. Their fixed arrangement keeps neighboring homes in place.
    for(let j=0;j<13;j++){
     const a=j*2.4+i,dy=(j%5)*.078-.067,r=.413-dy*.42;
     const x=tx+cos(a)*r*k,z=tz+sin(a)*r*k,y=ty+dy*k;
     const tone=mul(crown,.95+.19*sin(a*1.711)+dy*.54);
     const q=(s,t,h)=>[x+k*(s*cos(a)+t*sin(a)),y+h*k,z+k*(s*sin(a)-t*cos(a))];
     const axis=q(.125,.017,-.02),base=q(-.16,0,.022);
     for(const half of [-1,1]){
      const b=q(-.05,half*.098,.028),c=q(.078,half*.079,.042);
      quad(base,b,c,axis,tone,16);
      tri(base,axis,q(-.04,half*.032,-.113),mul(tone,.8),16);
     }
    }
    for(let j=0;j<11;j++){
     const a=j*2.39+i,l=.16+.245*(j%4)/3;
     mote(tx+cos(a)*l*k,ty+(.35-.32*l)*k,tz+sin(a)*l*k,(pink?.066:.045)*k,pink?j%2?'ffdde0':'fff1cb':j%2?'b3cf5b':'81cd61',25);
    }
   }
  }
  function palm(x,y,z,k){
   const dx=between(-.55,.55),axis=t=>[x+dx*k*t*t,y+t*1.62*k,z+.19*k*t];
   for(let i=0;i<7;i++)rod(axis(i/7),axis((i+1)/7),k*(.09-i*.005),i%2?'9e572f':'ba7740',6);
   const [a,b,c]=axis(1);
   for(let i=0;i<11;i++){
    const angle=i*2.39,length=k*between(.7,1.16);
    const v=(t,side)=>[a+length*(t*cos(angle)-side*.145*sin(t*3.14)*sin(angle)),b+(sin(t*3.5)*.36+.04*(i%3)-.2*t*t-.06*Math.abs(side))*k,c+length*(t*sin(angle)+side*.145*sin(t*3.14)*cos(angle))];
    const tone=tint(pick(['278657','317d42','77ae39','519f45']),.13);
    for(let j=0;j<5;j++)for(const s of [-1,1])quad(v(j/5,0),v(j/5,s),v((j+1)/5,s),v((j+1)/5,0),mul(tone,s>0?1:.75));
   }
   for(let i=0;i<3;i++)globe(a+.1*sin(i*2.1),b-.02,c+.1*cos(i*2.1),.092,.12,.1,'98592a',5,3);
  }
  function house(x,y,z,k,yaw,style=0){
   place(x,y,z,yaw,k,()=>{
    const tone=tint(wall,.11),tile=tint(roof,.25),h=style===1?1.35:between(.76,1.18),slate=mul(tile,.51);
    box(0,.09,0,1.23,.21,1.03,rock,17);box(0,h/2+.12,0,1.13,h,.94,tone);
    for(const side of [-1,1]){
     box(side*.525,.15+h*.5,0,.067,h,.98,'754336');
     for(let i=0;i<(h>1.14?2:1);i++){
      const wy=.49+i*.53;
      box(side*.334,wy,.48,.218,.307,.048,'563e3a');
      box(side*.334,wy,.508,.16,.24,.027,windows,night?3:0);
      if(night)mote(side*.334,wy,.546,.82,'ff9744');
      box(side*.334,wy,.527,.022,.25,.027,timber);
      box(side*.334,wy+.034,.526,.16,.019,.019,timber);
      box(side*.334,wy-.17,.526,.28,.056,.114,timber);
      box(side*.334,wy-.09,.55,.26,.09,.121,tint(leaf));
      for(let j=-2;j<=2;j++)mote(side*.334+j*.049,wy-.038+.018*sin(j*3.5),.59,.047,j%2?'fff696':'fa6579',25);
      box(side*.572,wy,.05,.048,.3,.24,timber);
      box(side*.603,wy,.05,.015,.23,.15,windows,night?3:0);
     }
    }
    box(0,.35,.485,.22,.51,.06,ink);box(0,.09,.55,.38,.13,.21,stone,17);
    box(0,.35,.516,.174,.464,.026,'653d2a',13);
    box(0,.51,.533,.129,.092,.015,windows,night?3:0);
    box(.065,.322,.545,.035,.036,.016,brass,7);
    box(0,h+.1,0,1.32,.115,1.16,'623c32');
    if(style===2){
     box(0,h+.19,0,1.28,.13,1.1,tone);
     globe(0,h+.25,0,.49,.5,.48,tile,14,7,0,7);drum(0,h+.62,0,.06,.015,.42,brass,10,7);
     loop(0,h+.3,0,.494,.018,brass);
    }else{
     for(const side of [-1,1]){
      const e=side*.692,b=h+.14,t=h+.6;
      tri([0,t,.48],[0,b,.48],[e,b,.48],tone);
      quad([e,b,.64,0,0,1],[0,t,.64,0,0,0],[0,t,-.64,0,1,0],[e,b,-.64,0,1,1],tile,12);
      rod([e,b,.64],[e,b,-.64],.044,slate,7);
      for(const s of [-1,1])rod([e,b,s*.634],[0,t,s*.634],.031,slate,6);
      for(let i=0;i<8;i++){
       const v=i/8;
       rod([e*(1-v),b+.46*v,-.635],[e*(1-v),b+.46*v,.635],.017,mul(tile,1.13),4);
      }
     }
     rod([0,h+.615,-.68],[0,h+.615,.68],.052,slate,6);box(.26,h+.48,-.22,.17,.43,.19,wall);box(.26,h+.7,-.22,.2,.08,.22,slate);
    }
    if(style===1){
     for(let j=0;j<7;j++){
      const x=-.55+.16*j,c=j%2?ivory:red;
      quad([x,.79,.5],[x+.16,.79,.5],[x+.16,.605,1],[x,.605,1],c);
      quad([x,.605,1],[x+.16,.605,1],[x+.16,.537,1],[x,.537,1],c);
      tri([x,.537,1],[x+.16,.537,1],[x+.08,.493,1],c);
     }
     for(const s of [-1,1])rod([s*.54,.07,.965],[s*.54,.61,.965],.027,timber);
    }
   });
  }
  function beacon(x,y,z,k){
   place(x,y,z,0,k,()=>{
    drum(0,0,0,.68,.61,.30,stone,12,17);
    for(let j=0;j<5;j++)drum(0,.28+j*.455,0,.485-.036*j,.449-.036*j,.46,j%2?red:wall,16);
    for(let j=0;j<3;j++)for(let i=0;i<5;i++)place(0,.584+j*.85,0,tau*i/5+.21,1,()=>{
     const z=.46-j*.068;
     box(0,0,z,.109,.185,.044,ink);box(0,-.106,z+.012,.137,.031,.08,'c2ae81');
     box(0,.037,z+.025,.072,.064,.015,night?light:'5fa8b3',night?3:0);
    });
    for(let j=1;j<5;j++)drum(0,.28+j*.455,0,.498-j*.036,.494-j*.036,.023,j%2?'9c3326':'c4ab8a',16);
    drum(0,2.5,0,.42,.545,.18,ash,16);drum(0,2.68,0,.554,.554,.08,brass,16,7);
    drum(0,2.77,0,.26,.26,.475,light,12,3);
    mote(0,3.11,.26,2.67,'ffd583');
    for(let j=0;j<12;j++){const a=tau*j/12;
     rod([.52*cos(a),2.74,.52*sin(a)],[.52*cos(a),3.01,.52*sin(a)],.018,ash,4);
     if(j%2===0)rod([.29*cos(a),2.74,.29*sin(a)],[.29*cos(a),3.3,.29*sin(a)],.025,ash,4);
    }
    loop(0,3.01,0,.519,.024,'394359');
    drum(0,3.21,0,.46,.44,.09,ink,12);drum(0,3.3,0,.45,.047,.39,roof,12);
    drum(0,3.68,0,.047,.013,.38,brass,7,7);flag(.02,4.01,0,.58,red);
    house(-.51,0,.09,.67,.6);
   });
  }
  function sailboat(x,z,k,yaw,cloth,large=false,wreck=false){
   const was=ship;
   place(x,0,z,yaw,k,()=>{
    ship=wreck?0:between(.3,6);
    const keel=[[-1.53,.01,.56],[-1.18,.39,.37],[-.57,.51,.32],[.68,.51,.34],[1.19,.44,.47],[1.39,.39,.58]];
    for(let i=1;i<keel.length;i++){
     const [z1,w1,h1]=keel[i-1],[z2,w2,h2]=keel[i];
     if(wreck&&i===3)continue;
     const at=(t,h,s)=>[s*t[1]*(.54+.46*h),-.12+(t[2]+.12)*h,t[0]];
     for(const s of [-1,1]){
      const a=keel[i-1],b=keel[i];
      quad(at(a,0,s),at(a,1,s),at(b,1,s),at(b,0,s),i%2?'603328':'6e3921',13);
      for(const h of [.31,.59,1])rod(at(a,h,s),at(b,h,s),h===.31?.012:.029,h===1?brass:ink,5);
      if(w1>.34)globe(w1*s,h1-.11,z1,.033,.037,.037,ink,6,3);
     }
     quad([-w1,h1,z1],[w1,h1,z1],[w2,h2,z2],[-w2,h2,z2],'c1824a',13);
    }
    box(0,.27,1.385,.81,.6,.026,'583628');box(0,.58,1.368,.83,.086,.085,brass);
    const mast=(zz,h,w)=>{
     rod([0,.1,zz],[0,h,zz+(wreck?.86:0)],.046,'603c32');
     if(wreck)return;
     flag(0,h-.015,zz,.65,roof);
     drum(0,h*.73,zz,.084,.164,h*.049,ink,10);
     drum(0,h*.779,zz,.168,.168,.033,brass,10,7);
     if(large)for(const s of [-1,1]){
      const shroud=(i,d)=>[s*(.45-.36*i/11),.43+(h*.74-.43)*i/11,zz-.32+.32*i/11+d*(.19-.13*i/11)];
      for(const d of [-1,1])rod(shroud(0,d),shroud(11,d),.009,timber,4);
      for(let i=1;i<11;i++)rod(shroud(i,-1),shroud(i,1),.0063,rope,4);
     }
     const sheet=(y,dx,dy,crest=false)=>{
      const v=(a,b)=>[dx*(a-.5)*(1+.18*b),y-b*dy-.065*sin(a*Math.PI),zz+.32*sin(b*Math.PI)+.06*sin(a*Math.PI),sin(b*Math.PI),a,crest?b:b+2];
      rod([-dx*.58,y,zz],[dx*.58,y,zz],.025,timber);
      rod([-.65*dx,y-dy,zz],[.65*dx,y-dy,zz],.024,rope,4);
      for(let i=0;i<6;i++)for(let j=0;j<5;j++)
       quad(v(i/6,j/5),v((i+1)/6,j/5),v((i+1)/6,(j+1)/5),v(i/6,(j+1)/5),i===0||i===5?mul(cloth,.79):cloth,2);
      for(const s of [-1,1])rod([s*.57*dx,y,zz],[s*.4,.42,zz-.32],.009,'392926',4);
     };
     sheet(h*.71,w,h*.43,true);if(large)sheet(h*.92,w*.72,h*.192);
     for(const sign of [-1,1])rod([0,h-.10,zz],[.35*sign,.4,zz-.42],.012,ink,4);
    };
    mast(-.24,large?2.87:2.05,large?1.67:1.29);
    if(large)mast(.77,2.08,1.2);
    if(!wreck){
     rod([0,.36,-1.15],[0,.79,-2.08],.038,timber);
     rod([0,.79,-2.08],[0,large?2.67:1.93,-.24],.012,ink,4);
     tri([0,.86,-1.94],[0,large?2.45:1.76,-.31],[.12,.65,-.36],ivory,2);
     for(const s of [-1,1]){
      for(let i=0;i<8;i++){
       const d=i/7,zz=-.94+d*2;
       const q=[s*(.456+.06*sin(d*3.14)),.245,zz];
       globe(.../** @type {[number,number,number]} */(q),.032,.05,.051,'ffbd60',6,3,0,7);
       rod([q[0],.33,zz],[q[0],.46,zz],.019,brass,4,7);
      }
      rod([s*.47,.46,-.94],[s*.47,.46,1.06],.019,rope,5);
      for(let i=0;i<31;i++)mote(s*(.46+i*.016+sin(i*4.13)*.086),.025,-.66+i*.104,.093+cos(i*1.47)*.041,'ceffff',24);
     }
     for(let j=-1;j<=1;j++)box(j*.207,.374,.27,.17,.062,.3,j?'b6874c':ink,13);
     for(const s of [-1,1])for(let i=0;i<5;i++){
      const z=-.72+i*.31;
      box(.39*s,.39,z,.128,.13,.167,'4b2a22',13);
      rod([.35*s,.468,z],[.601*s,.49,z],.048,ink,7);
      rod([.57*s,.49,z],[.602*s,.49,z],.058,brass,7,7);
     }
     box(0,.56,1.08,.62,.25,.45,timber,13);box(0,.71,1.08,.74,.09,.47,roof,13);
     for(let j=-1;j<=1;j++)box(j*.165,.576,1.33,.117,.087,.03,light,3);
     mote(0,.6,1.34,.7,light);
    }
    ship=was;
   });
  }
  function gate(x,y,z,k,yaw){
   place(x,y,z,yaw,k,()=>{
    for(const a of [-1,1]){
     drum(a*.58,0,0,.092,.087,1.7,red,10);drum(a*.58,0,0,.12,.11,.3,ash,9);drum(a*.58,1.34,0,.11,.11,.065,brass);
     lamp(a*.94,.18,0,.72);
    }
    box(0,1.25,0,1.86,.094,.117,red);box(0,1.625,0,2.02,.17,.19,red);box(0,1.47,.093,.215,.32,.056,brass);
    for(let i=-5;i<=5;i++)box(i*.202,1.71+.11*(i/5)**4,0,.208,.11,.23,ink);
   });
  }
  function pagoda(x,y,z,k,tiers=3){
   place(x,y,z,.23,k,()=>{
    for(let i=0;i<tiers;i++){
     const r=1.06-i*.16,a=.65*i;
     box(0,a+.3,0,r*1.23,.61,r*1.23,wall);
     for(let j=-2;j<=2;j++){
      box(j*.25*r,a+.27,.63*r,.161*r,.36,.047,j===0?timber:light,j===0?0:3);
      box(.63*r,a+.27,j*.25*r,.047,.36,.16*r,windows,night?3:0);
     }
     for(let j=0;j<4;j++)place(0,0,0,j*Math.PI/2,1,()=>{
      box(0,a+.51,0,1.54*r,.12,.09,red);
      box(-.64*r,a+.3,-.64*r,.087,.6,.087,red);
      const v=(t,d)=>[t*d*r,a+.46+.53*(1-d)+.16*d*t*t*t*t,d*r];
      for(let m=0;m<12;m++){
       const t=2*m/12-1,s=2*(m+1)/12-1;
       quad(v(t,1),v(s,1),v(s,.28),v(t,.28),m%2?'293849':'334d60');rod(v(t,1),v(s,1),.029,'cc8661',5);
      }
      rod(v(1,1),v(1,.28),.04,ink,5);
     });
    }
    drum(0,tiers*.65,0,.26,0,.58,brass,8,7);
   });
  }
  function bastion(x,y,z,k,style='tower'){
   place(x,y,z,0,k,()=>{
    const t=style==='pipe',side=style==='dome';
    const n=12,block=t?copper:stone;
    for(let j=0;j<6;j++){
     const h=.315*j;
     drum(0,h,0,.58-j*.027,.564-j*.027,.32,tint(block,.1),n,t?7:17);
     drum(0,h+.275,0,.59-j*.027,.59-j*.027,.04,mul(block,.65),n);
     if(j===2||j===4)for(let m=0;m<6;m++)place(0,h,0,tau*m/6+.25,1,()=>{
      box(0,.107,.56-j*.027,.11,.199,.045,t?light:ink,t?3:0);
     });
    }
    drum(0,1.83,0,.46,.68,.2,block,n);drum(0,2.03,0,.68,.67,.1,t?brass:wall,n);
    if(t){
     for(let j=0;j<5;j++){drum(0,2.1+j*.275,0,.35-j*.017,.34-j*.017,.28,j%2?'53473c':copper,10);}
     drum(0,3.47,0,.28,.32,.12,brass,10,7);drum(0,3.58,0,.25,.25,.02,ink,10);
     for(let i=0;i<9;i++)mote(.039*i,3.59+i*.17,.02,.39+.051*i,'dbdee6',23);
    }else if(side){
     globe(0,2.08,0,.625,.86,.625,roof,18,10,0,7);
     for(let j=0;j<8;j++)place(0,0,0,tau*j/8,1,()=>{
      for(let m=0;m<5;m++){const v=i=>[cos(i*.31)*.63,2.08+.86*sin(i*.31),0];rod(v(m),v(m+1),.017,brass,4,7);}
     });
     drum(0,2.9,0,.055,0,.454,brass,8,7);
    }else{
     for(let m=0;m<10;m++)place(0,2.22,0,tau*m/10,1,()=>box(0,0,.555,.226,.22,.2,wall));
     if(snow)drum(0,2.15,0,.49,.08,1.02,roof,10);
     const top=snow?3.64:3.04;
     rod([0,2.11,0],[0,top,0],.028,brass);flag(0,top,0,.81,red);
    }
   });
  }
  function wheel(x,y,z,r,wind=false){
   const prev=ship,[cx,cy]=move(x,y,z);ship=cy;
   // The pivot is carried with each vertex. The blades turn as one solid assembly.
   const v=(a,r,d)=>[x+r*cos(a),y+r*sin(a),z+d,cx];
   const count=wind?4:14;
   for(let i=0;i<count;i++){
    const a=i*tau/count,s=wind?.19:.12;
    const A=v(a-s,r*.21,0),B=v(a+s,r*.21,0),C=v(a+s*.64,r,0),D=v(a-s*.64,r,0);
    quad(A,B,C,D,wind?ivory:brass,15);
    if(wind)for(let j=0;j<5;j++){
     const q=r*(.32+j*.138);quad(v(a-s*.84,q,.012),v(a+s*.84,q,.012),v(a+s*.84,q+.025,.012),v(a-s*.84,q+.025,.012),copper,15);
    }
    else quad(v(a-.098,r*.88,.015),v(a+.098,r*.88,.015),v(a+.098,r*1.09,.015),v(a-.098,r*1.09,.015),copper,15);
   }
   ship=prev;
   if(!wind){loop(x,y,z,r*.85,.051,copper,Math.PI/2);loop(x,y,z,r*.72,.031,brass,Math.PI/2);}
   globe(x,y,z+.05,r*.16,r*.16,.135,brass,10,5,0,7);
  }
  function mill(x,y,z,k){
   drum(x,y,z,.66*k,.395*k,1.78*k,wall,14,17);
   drum(x,y+1.75*k,z,.64*k,0,.72*k,roof,14);
   box(x,y+.37*k,z+.595*k,.27*k,.68*k,.07*k,timber);
   wheel(x,y+1.65*k,z+.6*k,1.36*k,true);
  }
  function scope(x,y,z,k){
   place(x,y,z,0,k,()=>{
    drum(0,0,0,.89,.72,1.15,stone,12);
    drum(0,1.13,0,.91,.91,.14,brass,14,7);
    globe(0,1.24,0,.82,.82,.82,roof,16,8,0,7);
    loop(0,1.97,0,1.2,.045,brass,.65);loop(0,1.97,0,.97,.028,light,1.95,24,3);
    loop(0,1.97,0,1.31,.018,brass,1.46);
    rod([-.1,1.41,.1],[.84,2.72,.14],.183,brass,10,7);
    rod([.74,2.59,.14],[.98,2.93,.16],.246,ink,12);
    rod([.95,2.9,.16],[1.04,2.99,.18],.28,brass,12,7);
    globe(1.045,3.01,.17,.23,.13,.24,'62cdff',10,6,0,3);
    mote(1.07,3.08,.18,2,'74dbff');
   });
  }
  function falls(x,y,z,h,lava=false){
   const c=lava?'ff692b':'9bffff';
   for(let j=0;j<9;j++){
    const dx=(j-4)*.078,a=y+h*between(.9,1);
    const v=(t,side)=>[x+dx+.042*side,a*(1-t*t),z+t*.42+t*t*.23,t];
    for(let i=0;i<6;i++)quad(v(i/6,-1),v(i/6,1),v((i+1)/6,1),v((i+1)/6,-1),tint(c),6);
    globe(x+dx*1.42,.07,z+.6+random()*.18,.22,between(.07,.26),.25,tint(lava?'ff872b':'a8eaee'),6,3,.32,10);
    if(j%3===1)mote(x+dx,.24,z+.82,1.35,lava?'ff6213':'85eaf3');
   }
  }
  function ridge(x,z,k,h){
   drum(x,-.18,z,k,k*.77,h+.18,rock,9);
   drum(x,h-.085,z,k*.79,k*.73,.18,snow?'effaff':id==='cinder'?stone:leaf,9);
   for(let i=0;i<13;i++){
    const a=i*tau/13;
    globe(x+cos(a)*k*.86,.07,z+sin(a)*k*.8,k*.32,between(.26,.72)*h,k*.37,tint(stone),7,4,.48);
   }
  }
  function ruin(x,y,z,k){
   place(x,y,z,.3,k,()=>{
    for(let m=-1;m<=1;m++){
     const h=m===0?1.16:2.18;
     box(m*.81,.11,0,.61,.21,.59,wall);drum(m*.81,.2,0,.21,.146,h,wall,10);
     box(m*.81,h+.24,0,.5,.13,.56,wall);
     if(m!==0)for(let i=0;i<3;i++)drum(m*.81,1.88+i*.11,0,.19,.19,.04,brass);
    }
    box(0,2.55,0,2.32,.23,.53,stone);box(0,2.69,0,2.41,.11,.5,'7eb67c');
    for(let i=0;i<7;i++)box(i*.28-.84,2.54,.279,.16,.12,.03,brass,7);
   });
  }
  function walkway(x,z,k,yaw){
   place(x,0,z,yaw,k,()=>{
    const v=(i,s,h)=>[s*.36,.34+.43*sin(i/18*Math.PI)+h,(i-9)*.16];
    for(let i=0;i<18;i++){
     const a=v(i,0,0);
     box(a[0],a[1],a[2],.94,.13,.164,tint(pink?red:timber,.1));
     for(const s of [-1,1]){
      if(i%2===0)rod(v(i,s,0),v(i,s,.39),.031,pink?red:ink);
      rod(v(i,s,.34),v(i+1,s,.34),.034,brass,5);
     }
    }
   });
  }
  const wide=lens==='wide',theta=tilt(lens);
  const eye={harbor:23,map:54,near:18,wide:35}[lens]??23;
  const half=Math.max(3.1,Math.min(8,8/aspect)),sn=sin(theta),cs=cos(theta);
  // The stage rim stays below the cards' bounds. Its sides and the scenery share a single perspective camera.
  const floorZ=(yn,h=0)=>((yn*2-1)*half*(1-h*cs/eye)+h*sn)/(cs+(yn*2-1)*half*sn/eye);
  const floorX=(xn,z,h=0)=>xn*8*(1-(z*sn+h*cs)/eye);
  const low=floorZ(.836,.41),high=floorZ(.092,.41),middle=floorZ(.361,.41);
  const rim=wide?4.94:lens==='near'?5.68:lens==='map'?5.76:5.65;
  function plate(){
   // A short, eight-sided raised table with a dark enamel face and an engraved brass instrument ring.
   const lip=(width,front,back,y)=>{
    const cut=.28;
    return [[-width+cut,y,back],[width-cut,y,back],[width,y,back+cut],[width,y,front-cut],[width-cut,y,front],[-width+cut,y,front],[-width,y,front-cut],[-width,y,back+cut]];
   };
   const levels=[[.13,-.23,'162a35'],[.17,.02,brass],[.105,.085,'43362a'],[.10,.25,'213447'],[.115,.297,'deae58'],[.086,.323,'805229'],[0,.37,'344e5c'],[-.028,.412,'f6ce79'],[-.064,.416,'192d36'],[-.103,.42,brass],[-.138,.424,p.cloth]];
   let prev;
   for(const [offset,h,c] of levels){
    const row=lip(rim+Number(offset),low+Number(offset),high-Number(offset),h);
    if(prev)for(let j=0;j<8;j++){const next=(j+1)%8;quad(prev[j],prev[next],row[next],row[j],c,c===brass?7:0);}
    prev=row;
   }
   for(let i=0;i<8;i++)tri(prev[i],prev[(i+1)%8],[0,.424,middle],p.cloth,8);
   for(const s of [-1,1]){
    for(let i=0;i<=22;i++){
     const z=high+.5+(low-high-1)*i/22;
     drum(s*(rim+.024),.403,z,.044,.031,.03,'f2c376',7,7);
    }
    for(const z of [high+.4,low-.4]){
     const x=s*(rim-.31);
     drum(x,.426,z,.232,.2,.041,brass,8,7);drum(x,.464,z,.162,.148,.02,ink,12);
     drum(x,.484,z,.095,.089,.024,brass,10,7);drum(x,.508,z,.067,.032,.04,night?light:p.shallows,8,3);
     for(let j=0;j<4;j++){
      const a=Math.PI*j/2,v=(l,t)=>[x+l*cos(a)-t*sin(a),.489,z+l*sin(a)+t*cos(a)];
      tri(v(.067,-.031),v(.15,0),v(.067,.031),light,7);
     }
     mote(x,.567,z,.55,night?light:p.shallows);
    }
   }
  }
  const shoals=[];
  const anchor=(nx,nz,k,fn)=>{
   const z=floorZ(nz),x=floorX(nx,z);
   shoals.push(x,z,k);
   place(x,0,z,0,k,fn);
  };
  const plant=(x,h,z,k)=>{
   if(snow||id==='falls')return pine(x,h,z,k);
   if(['sand','reef','wreck'].includes(id))return palm(x,h,z,k);
   if(['cinder','stars'].includes(id)){
    const crystal=id==='stars';
    for(let i=0;i<5;i++)drum(x+between(-.2,.2),h,z+between(-.2,.2),.14*k,crystal?.02:.09*k,k*between(.22,1.16),crystal?pick(['b375ff','46a2c7','6953cb']):tint(rock),6,crystal?11:0);
   }else tree(x,h,z,k);
  };
  function terrace(r,h){
   const land=id==='reef'||id==='sand'?'efd6a0':id==='ice'?'dce7f2':id==='cinder'?rock:mix(stone,leaf,.25);
   drum(0,-.23,0,r*1.08,r*.92,h+.14,stone,12);
   drum(0,h-.09,0,.95*r,.915*r,.11,land,12);
   for(let i=0;i<20;i++){
    const t=i*tau/20,d=r*between(.9,1.12);
    globe(cos(t)*d,.02,sin(t)*d,between(.14,.31)*r,h*between(.42,.92),between(.13,.24)*r,tint(stone,.23),6,4,.45);
   }
  }
  // Each location is composed as three groups on either side of the channel. The gallery opens up
  // the channel for ships, and play moves those same groups past the edges of the chart.
  const outer=stage?(wide?.84:.904):.68,inner=stage?(wide?.748:.836):.413;
  for(const side of [-1,1]){
   const left=side<0,variation=left?.04:0;
   const k=stage?(wide?1.09:1):wide?1.18:1.38;
   // High land on the far shore.
   for(let j=0;j<(stage?5:8);j++){
    const z=between(-.06,.15),r=between(.77,1.71);
    const nx=side*(stage?between(.73,1.15):between(.17,1.24));
    anchor(nx,z,r,()=>{
     const high=between(.71,1.38);
     ridge(0,0,1,high);
     if(snow){drum(0,high,0,.79,.18,1.1,stone,7);drum(0,high+.44,0,.61,.035,.97,'f6faff',7);}
     else if(pink||id==='falls'||id==='reef')plant(0,high,0,.72);
     else if(id==='cinder')drum(0,high,0,.69,.35,1.14,mul(rock,.65),8);
     else house(0,high,0,.73,between(-.5,.5),id==='sand'?2:0);
    });
   }
   // A full little harbor at the mouth of each channel.
   anchor(side*(outer+.025),.241+variation,k*1.29,()=>{
    const h=.57;terrace(1.39,h);
    if(['beacon','mills','brass','sand'].includes(id)){
     for(let j=0;j<6;j++){
      const near=j>2;
      house((j%3-1)*.799,h+(near?0:.32),near?.35:-.54,between(.55,.73),-side*.26+(j%3-1)*.085,id==='sand'?2:near?1:0);
     }
     for(let i=0;i<9;i++){
      const x=(i-4)*.254;
      box(x,h-.13,.996,.25,.35,.33,tint(stone));
      box(x,h+.076,1.01,.255,.089,.35,tint(wall,.06));
     }
     if(id==='brass'){bastion(-.41,h,-.36,.87,'pipe');bastion(.35,h,-.77,.69,'pipe');}
     else plant(side*.83,h,.58,.67);
    }else if(pink){
     pagoda(.06,h,-.5,.91);for(const s of [-1,1])tree(s*.77,h,.29,.69);
     gate(0,h,.86,.69,0);
    }else if(id==='ice'){
     bastion(0,h,-.49,.90);bastion(-.69,h,.23,.54);bastion(.74,h,.2,.54);
     box(0,h+.33,.57,1.62,.77,.28,stone);box(0,h+.73,.56,1.68,.07,.33,wall);
     for(let i=-3;i<=3;i++)box(i*.23,h+.87,.56,.13,.18,.24,wall);
     for(let i=0;i<3;i++)pine(i*.44-.54,h,.87,between(.39,.63));
    }else if(id==='falls'||id==='cinder'){
     ridge(.08,-.38,.94,2.46);ridge(-.73,.25,.47,1.1);ridge(.77,.30,.48,1.55);
     falls(.08,0,.32,2.54,id==='cinder');plant(.45,2.48,-.5,.72);plant(-.69,1.13,.21,.54);
    }else if(id==='stars'){scope(0,h,-.1,.86);plant(-.74,h,.32,.81);plant(.85,h,.34,.79);}
    else{
     if(id==='reef')ruin(.33,h,-.3,.78);
     else sailboat(.28,.23,.74,-.66,ivory,false,true);
     for(let i=0;i<4;i++)plant(i*.43-.84,h,between(-.85,.6),between(.55,.82));
    }
    for(const s of [-1,1])lamp(s*.93,h, .93,.63);
   });
   const az=stage&&wide?(left?.593:.557):left?.6:.47;
   const center=stage&&wide?.805:id==='beacon'&&left?(stage?.843:.585):outer;
   anchor(side*center,az,k*(stage?.893:1.17),()=>{
    const h=id==='reef'?.19:.5;terrace(1.14,h);
    switch(id){
     case 'beacon':
      if(left)beacon(0,h,-.1,stage?.79:.815);
      else{house(.06,h,-.1,.81,-.58,1);tree(.6,h,-.3,.76);tree(-.47,h,.41,.53);}
      break;
     case 'mills':mill(0,h,0,left?.96:.78);tree(.53,h,-.34,.72);break;
     case 'brass':
      bastion(.23,h,-.25,.83,'pipe');bastion(-.44,h,.1,.62,'pipe');
      wheel(-.07,.97,.86,.85);break;
     case 'blossom':case 'festival':
      if(!left)pagoda(.02,h,-.26,.84,4);
      else gate(0,h,.22,1.11,.39);
      for(const s of [-1,1])tree(.68*s,h,-.35,.74);
      break;
     case 'ice':
      bastion(0,h,-.21,.86);pine(.76,h,.015,.85);pine(-.67,h,.43,.66);break;
     case 'stars':scope(0,h,-.015,.9);plant(-.76,h,.5,.91);break;
     case 'sand':
      bastion(.14,h,0,.81,'dome');house(-.56,h,.33,.63,.22,2);plant(.77,h,.36,.78);break;
     case 'cinder':case 'falls':
      ridge(-.27,-.02,.76,1.44);ridge(.51,-.18,.5,2.2);
      falls(-.24,0,.45,1.53,id==='cinder');plant(-.11,1.52,-.11,.77);plant(.5,2.26,-.23,.54);break;
     case 'wreck':
      for(let j=-1;j<=1;j++)crate(j*.43,h,.1,.43);
      crate(-.05,h+.43,.14,.41);plant(-.51,h,-.34,1.13);post(.45,h,0,2,.051);flag(.45,h+1.94,0,1.03,'2f222a');break;
     default:
      for(let i=0;i<4;i++)palm(i*.39-.58,h,between(-.48,.23),between(.9,1.35));
      for(let i=0;i<6;i++)globe(between(-.6,.6),h+.21,between(.21,.65),.3,.33,.27,tint(leaf,.21),7,3,.4);
    }
    if(!['cinder','falls','reef'].includes(id))pier(-side*.43,.73,1.47,side*.22);
   });
   anchor(side*(outer+.034),.93,1.35*k,()=>{
    terrace(1.28,.33);
    if(pink||id==='stars')pagoda(-side*.08,.33,.03,.84,2);
    else if(['ice','cinder'].includes(id))bastion(.28,.33,.22,.82);
    else if(id==='brass'){bastion(0,.33,0,.79,'pipe');wheel(.1,1.05,.58,.69);}
    else if(id==='beacon'||id==='sand'||id==='mills')house(0,.36,-.13,.89,side*.45,id==='sand'?2:1);
    for(let j=0;j<5;j++)plant(sin(j*1.32)*.91,.36,cos(j*1.32)*.83,between(.51,1.07));
    if(!snow)lamp(-side*.93,.39,-.34,.95);
   });
   const z=floorZ(left?.361:.709),x=floorX(side*inner,z);
   if(stage&&wide){
    const canal=floorZ(left?.75:.399);
    sailboat(floorX(side*(left?.704:.676),canal),canal,.35,-side*.13,pink?red:ivory,false);
   }
   if(pink)walkway(x,z,.79,-.44*side);
   else if(id==='reef'||id==='falls'||id==='cinder'){
    for(let m=0;m<3;m++)anchor(side*between(inner,.948), (left?.38:.687)+m*.026,.37,()=>{
     terrace(.89,.38);plant(.1,.42,.1,.78);
    });
   }else if(id==='ice'){
    for(let j=0;j<9;j++)globe(x+between(-.71,.71),0,z+between(-.71,.85),.36,between(.08,.35),.42,tint('b9efff'),5,3,.51);
   }else if(id==='brass')walkway(x,z,.68,0);
   else sailboat(x,z,stage?.49:.81,side*(left?.84:.35),id==='wreck'?ink:ivory,!left,id==='wreck'&&left);
   if(!stage){
    anchor(side*.30,left?.08:.23,1.42,()=>{
     terrace(1.14,.57);
     if(id==='stars')scope(0,.54,0,.92);
     else if(id==='ice'||id==='sand')bastion(0,.57,0,.92,id==='ice'?'tower':'dome');
     else if(id==='falls'||id==='cinder'){ridge(0,0,1,1.76);falls(.12,0,.81,1.78,id==='cinder');}
     else if(pink)pagoda(0,.57,-.1,.84,3);
     else if(id==='mills')mill(0,.57,0,.91);
     else if(id==='reef')ruin(.04,.57,0,1);
     else house(0,.57,-.11,.97,-.44);
     plant(.74*side,.57,.11,.86);pier(-side*.44,.66,2.11,.35*side);
    });
    if(id==='beacon'||id==='sand'||id==='brass'||pink)walkway(side*3.93,-2.49,1.22,Math.PI/2+.33*side);
    else sailboat(side*3.62,2.79,.75,-side*.41,ivory);
   }
  }
  // Small foam disks break up the water beside the rocks. Harbors come alive after dark.
  if(night||pink){
   for(let j=0;j<56;j++){
    const z=between(-6,5),x=(j%2?1:-1)*between(stage?5.8:.28,8.4),y=id==='festival'&&j%4===0?between(.9,3.7):.055;
    const k=between(.05,.115);
    drum(x,y,z,k*.94,k,k*1.72,'ffb15d',7,3);
    drum(x,y+k*1.7,z,k,k*.92,k*.14,'c36138',7);
    mote(x,y+k,z+.07,k*(night?12:5),'ff932c');
   }
  }
  if(stage)plate();
  else sailboat(.16,1.3,1.52,-.8,id==='wreck'?'653634':pink?'d54d48':id==='stars'?'b9a7f6':ivory,true);
  for(let i=0;i<9;i++){
   const x=between(-9,9),y=between(1.3,3.6),z=between(-6,5);
   if(stage&&Math.abs(x)<5.8)continue;
   for(const s of [-1,1]){
    const a=[x+s*.112,y+.047,z-.017,.52],b=[x+s*.103,y+.041,z+.052,.52];
    quad([x,y,z-.04,0],[x,y,z+.045,0],b,a,ivory,14);
    tri(a,b,[x+s*.254,y+.015,z+.118,1],ivory,14);
   }
   tri([x-.034,y,z+.115],[x,y,z-.112],[x+.036,y,z+.106],ivory,14);
  }
  const winter=snow||pink,ember=id==='cinder',stars=id==='stars';
  for(let i=0;i<(winter||ember||stars?214:54);i++){
   const x=between(-9.5,9.5),z=between(-7.5,6.4),y=between(.15,3.9);
   if(stage&&Math.abs(x)<5.57)continue;
   if(winter)mote(x,y,z,between(.033,.115),snow?'eeffff':pick(['ff9ca6','fff0d7','ffcedf']),21);
   else if(ember||stars)mote(x,y,z,between(.035,.18),ember?'ff9730':'9bd4ff',22);
   else mote(x,.055,z,between(.04,.109),'fffbd2',24);
  }
  // The water is the last surface. Depth testing keeps the costly waves off opaque surfaces.
  quad([-125,0,-125],[-125,0,125],[125,0,125],[125,0,-125],p.sea,5);
  const count=used/14;
  reserve(lights.length+flecks.length);
  values.set(lights,used);values.set(flecks,used+lights.length);
  return {storage:values,vertices:values.subarray(0,used+lights.length+flecks.length),count,lights:lights.length/14,flecks:flecks.length/14,
   shoals:new Float32Array(shoals),eye,theta,half,middle,rim,high,low};
 }
 return {ports,rgb,build,tilt};
})();
