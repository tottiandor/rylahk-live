// one player's match in order: each stat arrives at its minute, shots and chances land on the pitch, the total climbs
// D comes from top_player.py: heat, xx (XXPts) and season may each be missing, and the video then leaves that part out
const IN=1.1,STEP=D.step,EV=D.ev,END=IN+STEP*EV.length,TEASE=D.season.length>0,BEATS=D.beats,SEASON=D.season,TS=END+2.3,TC=TS+(D.xx?1.35:0),TB=TC+(TEASE?2.1:0),TE=TB+(TEASE?BEATS.length*1.75||2.4:0);window.DUR=TE+3.7;
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;'),SUR=D.sur,SOFT='#cfc6b4';
const PX=50,PY=390,PH=880,K=PH/105,PW=68*K,X=y=>PX+y*K,Y=x=>PY+PH-x*K,LX=PX+PW+46,LW=1030-LX;
const num=v=>{v=Math.round(v*100)/100;return String(v)},sg=v=>(v>0?'+':'')+num(v);
let z=0;EV.forEach((e,i)=>{e.mt=e.at;e.t=IN+STEP*i;e.p=e.st.reduce((a,s)=>a+s[1],0);e.a=z;z+=e.p;e.b=z});
const sm=x=>{x=cl(x);return x*x*(3-2*x)};
const PITCH=(()=>{const r=(x0,y0,x1,y1)=>`<rect x="${X(y0)}" y="${Y(x1)}" width="${(y1-y0)*K}" height="${(x1-x0)*K}"/>`,
 arc=(cx,s)=>{const x=cx+s*5.5;return `<path d="M${X(26.69)} ${Y(x)}A${9.15*K} ${9.15*K} 0 0 ${s<0?0:1} ${X(41.31)} ${Y(x)}"/>`};
 return `<g fill="none" stroke="#a99f8a" stroke-width="2.5" opacity=".75">${r(0,0,105,68)}${r(0,13.84,16.5,54.16)}${r(88.5,13.84,105,54.16)}${r(0,24.84,5.5,43.16)}${r(99.5,24.84,105,43.16)}<path d="M${X(0)} ${Y(52.5)}H${X(68)}"/><circle cx="${X(34)}" cy="${Y(52.5)}" r="${9.15*K}"/>${arc(11,1)}${arc(94,-1)}</g><rect x="${X(30.34)}" y="${Y(105)-13}" width="${7.32*K}" height="13" fill="none" stroke="#fff" stroke-width="4"/>`})();
const HEAT=!D.heat?'':(()=>{const c=document.createElement('canvas');c.width=68;c.height=105;const q=c.getContext('2d'),im=q.createImageData(68,105),v=[];let m=0;
 for(let r=0;r<105;r++)for(let k=0;k<68;k++){let s=0;for(const[a,b,n]of D.heat){const dx=104.5-r-(a+.5)*105/16,dy=k+.5-(b+.5)*68/12;s+=n*Math.exp(-(dx*dx+dy*dy)/42.3)}v.push(s);m=Math.max(m,s)}
 v.forEach((s,i)=>{const p=s/m;im.data.set([210+45*p,70+110*p,30,255*Math.min(.8,p*.85)],i*4)});q.putImageData(im,0,0);
 return `<image href="${c.toDataURL()}" x="${PX}" y="${PY}" width="${PW}" height="${PH}" preserveAspectRatio="none"/>`})();
const XG=EV.some(e=>e.xg!=null),R=xg=>XG?13+22*Math.sqrt(xg||0):20;
const mark=(k,r)=>k=='goal'?`<circle r="${r}" fill="${GOLD}" stroke="${INK}" stroke-width="4"/><circle r="${r*.38}" fill="${INK}"/>`:k=='saved'?`<circle r="${r}" fill="#fff" stroke="${INK}" stroke-width="4"/>`:k=='save'?`<rect x="${-r}" y="${-r}" width="${2*r}" height="${2*r}" rx="5" fill="${GOLD}" stroke="${INK}" stroke-width="4"/>`
 :k=='made'||k=='assist'?`<path d="M0 ${-r}L${r} 0L0 ${r}L${-r} 0Z" fill="${k=='assist'?GOLD:'#fff'}" stroke="${INK}" stroke-width="4"/>`
 :`<circle r="${r}" fill="${INK}" stroke="#fff" stroke-width="4"/>`+(k=='blocked'?`<path d="M${-r*.42} ${-r*.42}L${r*.42} ${r*.42}M${r*.42} ${-r*.42}L${-r*.42} ${r*.42}" stroke="#fff" stroke-width="4"/>`:'');
const PTS=EV.filter(e=>e.mark).map(e=>({e,x:X(e.y),y:Y(e.x),r:/made|assist|save$/.test(e.mark)?17:R(e.xg),k:e.mark,cross:e.cross!=null?X(e.cross):null}));
// each minute label goes to the free side of its mark
const boxes=[];PTS.forEach(p=>{const w=wid(p.e.mt,23,'OS')+6;let best;for(const[dx,dy,a]of[[p.r+7,8,'start'],[-p.r-7,8,'end'],[0,-p.r-9,'middle'],[0,p.r+25,'middle']]){
  const x0=p.x+dx-(a=='end'?w:a=='middle'?w/2:0),b=[x0,p.y+dy-20,x0+w,p.y+dy+4];let c=(b[0]<PX||b[2]>PX+PW||b[1]<PY?9:0)+(p.cross!=null&&a==(p.cross>p.x?'start':'end')?2:0)+(p.cross!=null&&dy<0?3:0);
  for(const o of PTS)if(o!==p&&b[0]<o.x+o.r&&b[2]>o.x-o.r&&b[1]<o.y+o.r&&b[3]>o.y-o.r)c+=5;
  for(const q of PTS)if(q!==p&&q.cross!=null)for(let u=0;u<=1;u+=.04){const lx=q.x+(q.cross-q.x)*u,ly=q.y+(PY-q.y)*u;if(lx>b[0]-4&&lx<b[2]+4&&ly>b[1]&&ly<b[3]){c+=2;break}}
  for(const o of boxes)if(b[0]<o[2]&&b[2]>o[0]&&b[1]<o[3]&&b[3]>o[1])c+=5;if(!best||c<best.c)best={c,dx,dy,a,b}}p.l=best;boxes.push(best.b)});
function land(p,t){const l=t-p.e.t;if(l<0)return'';let s='';
 if(p.cross!=null){const f=eo(pr(l,.25,.4)),x=p.x+(p.cross-p.x)*f,y=p.y+(PY-p.y)*f;s+=`<path d="M${p.x} ${p.y}L${x} ${y}" stroke="${GOLD}" stroke-width="5" stroke-dasharray="2 9" stroke-linecap="round"/>`;if(l>.25&&l<.85)s+=ball(x,y,.34,l*700)}
 const w=pr(l,.02,.5);if(w>0&&w<1)s+=`<circle cx="${p.x}" cy="${p.y}" r="${p.r+w*70}" fill="none" stroke="${p.k=='goal'||p.k=='assist'?GOLD:'#fff'}" stroke-width="${10*(1-w)}"/>`;
 return s+pop(mark(p.k,p.r),p.x,p.y,t,p.e.t)}
function label(p,t){const l=t-p.e.t;return(l>.15?`<text x="${p.x+p.l.dx}" y="${p.y+p.l.dy}" font-family="OS" font-weight="700" font-size="23" text-anchor="${p.l.a}" fill="#fff" stroke="${INK}" stroke-width="7" stroke-linejoin="round" paint-order="stroke" opacity="${cl((l-.15)/.2)}">${p.e.mt}</text>`:'')}
const RH=(PH-44)/D.rows.length,MAX=Math.max(...D.rows.map(r=>r[3])),RS=Math.min(1,RH/64);
function rows(t){return P('Points by stat',LX,PY+20,27,{fill:GOLD})+D.rows.map(([one,many],i)=>{let c=0,p=0,hot=0;for(const e of EV)for(const s of e.st)if(s[0]==i&&t>=e.t){c++;p+=s[1]*eo(pr(t,e.t,.35));hot=Math.max(hot,1-pr(t,e.t+.3,.7))}
  const y=PY+56+i*RH,o=c?1:.32,tt=c==1?one:many,v=c?sg(Math.round(p*4)/4):'0',neg=p<0;
  return `<g opacity="${o}">`+(hot?`<rect x="${LX-14}" y="${y-6*RS}" width="${LW+28}" height="${66*RS}" rx="10" fill="${GOLD}" opacity="${.28*hot}"/>`:'')+P(`${c} ${esc(tt)}`,LX,y+24*RS,fit(`${c} ${tt}`,25*Math.max(.8,RS),LW-88,'OS'),{fill:'#fff'})+P(v,LX+LW,y+28*RS,34*RS,{f:'Anton',w:400,a:'end',fill:neg?'#ff8a80':'#fff'})
  +`<rect x="${LX}" y="${y+40*RS}" width="${LW}" height="${10*RS}" rx="4" fill="#fff" opacity=".13"/>`+(c?`<rect x="${LX}" y="${y+40*RS}" width="${Math.max(5,Math.abs(p)/MAX*LW)}" height="${10*RS}" rx="4" fill="${neg?RED:GOLD}"/>`:'')+'</g>'}).join('')}
const total=t=>EV.reduce((a,e)=>t>=e.t?e.a+e.p*eo(pr(t,e.t+.05,.45)):a,0);
function clock(t){let i=-1;EV.forEach((e,k)=>{if(t>=e.t)i=k});const a=i<0?0:EV[i].c,b=i+1<EV.length?EV[i+1].c:EV[i].c,s=i<0?.1:EV[i].t+.75,e=i+1<EV.length?EV[i+1].t:s+.1;return a+(b-a)*sm((t-s)/(e-s))}
const GX=50,GW_=980,GY=1424,GH=120,gx=m=>GX+m/93*GW_,gy=v=>GY+GH-v/Math.max(...EV.map(e=>e.b))*GH;
function graph(t){const m=clock(t);let d=`M${gx(0)} ${gy(0)}`,v=0;for(const e of EV)if(t>=e.t){d+=`H${gx(e.c)}V${gy(e.a+e.p*eo(pr(t,e.t,.35)))}`;v=e.b}
 const x=gx(m),y=gy(total(t));d+=`H${x}`;
 return `<path d="M${GX} ${GY+GH}H${GX+GW_}" stroke="#fff" opacity=".35" stroke-width="3"/><path d="${d}V${gy(0)}H${gx(0)}Z" fill="${GOLD}" opacity=".18"/><path d="${d}" fill="none" stroke="${GOLD}" stroke-width="6" stroke-linejoin="round"/>`
 +[[0,"0'",'start'],[45.9,'HT','middle'],[93,'FT','end']].map(([q,l,a])=>`<path d="M${gx(q)} ${GY+GH}v10" stroke="#fff" opacity=".5" stroke-width="3"/>`+P(l,gx(q),GY+GH+36,24,{a,fill:SOFT})).join('')+(D.xx?`<path d="M${GX} ${gy(+D.xx)}H${GX+GW_}" stroke="#fff" stroke-width="3" stroke-dasharray="9 8"/>`+P(`XXPts ${D.xx}`,GX,gy(+D.xx)-10,23,{fill:'#fff'}):'')+`<circle cx="${x}" cy="${y}" r="11" fill="#fff" stroke="${INK}" stroke-width="4"/>`}
function banner(t){let i=-1;EV.forEach((e,k)=>{if(t>=e.t)i=k});if(i<0)return'';let e=EV[i],l=t-e.t,fin=t>END+.5;
 const big=!fin&&e.p>=6,h=88,y=1300,box=(fill)=>`<rect x="58" y="${y+8}" width="980" height="${h}" rx="16" fill="#000"/><rect x="50" y="${y}" width="980" height="${h}" rx="16" fill="${fill}" stroke="${INK}" stroke-width="5"/>`;
 if(fin)return box(GOLD)+P(D.xx?`${num(EV[EV.length-1].b)} Fantrax points, ${D.xx} XXPts`:`${num(EV[EV.length-1].b)} Fantrax points`,540,y+60,44,{f:'Anton',w:400,a:'middle',fill:INK});
 const title=e.at=='FT'?e.title+' (minute not logged)':e.title,k=big?1+.05*Math.sin(cl(l/.3)*Math.PI):1;
 return G(box(big?GOLD:PAPER)+P(e.mt,78,y+59,42,{f:'Anton',w:400,fill:RED})+P(esc(title),78+wid(e.mt,42)+22,y+57,fit(title,36,650-wid(e.mt,42),'OS'),{fill:INK})+P(e.p?sg(e.p):'0',1004,y+62,52,{f:'Anton',w:400,a:'end',fill:e.p<0?RED:INK}),540*(1-k),(y+44)*(1-k),k,0,undefined,cl(l/.12))}
function foot(){let x=PX+14,s='';const y=1632,kinds=[['goal','Goal'],['saved','Shot saved'],['blocked','Shot blocked'],['off','Off target'],['assist','Assist'],['made','Key pass'],['save','Save']].filter(q=>PTS.some(p=>p.k==q[0]));
 for(const[k,l]of kinds){s+=G(mark(k,14),x,y)+P(l,x+24,y+8,24,{fill:'#fff'});x+=wid(l,24,'OS')+66}
 const L=[...(D.xx?[`XXPts: the score you'd expect from what ${SUR} tried and the chances involved.`]:[]),...(PTS.some(p=>/made|assist/.test(p.k))?["Passes are marked where the team-mate's shot was taken."]:[]),(XG&&PTS.some(p=>p.e.xg!=null)?'Bigger circle = better chance (xG, from PitchAPI). ':'')+(EV.some(e=>e.at[0]=='~')?'~ means the minute is approximate.':'')].filter(q=>q),f=Math.min(23,...L.map(q=>fit(q,23,980,'OS')));
 return s+L.map((q,i)=>P(q,PX,1682+i*32,f,{fill:SOFT})).join('')}
const LOGO=`<circle r="409" fill="${INK}"/>`+['bridge','ribbg','rib','ball','quill','mic'].map(n=>`<image href="l_${n}.png" x="-400" y="-400" width="800" height="800"/>`).join('')+`<circle r="390" fill="none" stroke="#e8be6c" stroke-width="12"/>`;
for(const n of['rib','ribbg','ball','bridge','mic','quill'])(new Image()).src=`l_${n}.png`;
const match=t=>{const v=total(t),last=EV.filter(e=>t>=e.t).pop(),k=last&&last.p?1+.13*Math.sin(cl((t-last.t)/.35)*Math.PI):1,[sx,sy]=shake(t,EV.filter(e=>e.p>=6).map(e=>e.t+.02),10),nm=D.name.toUpperCase();
 return(`<rect width="1080" height="1920" fill="${INK}"/><path d="M0 0H1080V306L0 340Z" fill="${GOLD}"/><path d="M0 0H1080V306L0 340Z" fill="url(#dots)" opacity=".1"/>`
 +P(`GW${D.gw} ${D.top} scorer`,52,82,34,{fill:INK})+T(esc(nm),50,216,fit(nm,104,D.xx?525:620))+P(esc(D.score),52,272,fit(D.score,30,D.xx?525:620,'OS'),{fill:INK})
 +(D.xx?G(T(num(Math.round(v*4)/4),0,0,Math.min(...EV.map(e=>fit(num(e.b),112,228))),{a:'end',fill:RED}),868,216,k)+P('Fantrax points',868,272,27,{a:'end',fill:INK})+T(D.xx,1030,216,fit(D.xx,78,130),{a:'end'})+P('XXPts',1030,272,27,{a:'end',fill:INK})
  :G(T(num(Math.round(v*4)/4),0,0,fit(num(z),124,280),{a:'end',fill:RED}),1030,216,k)+P('Fantrax points',1030,272,30,{a:'end',fill:INK}))
 +G(`<g opacity="${eo(pr(t,END+.2,.9))}">${HEAT}</g>`+PITCH+PTS.map(p=>land(p,t)).join('')+PTS.map(p=>label(p,t)).join(''),sx,sy)
 +(D.heat&&t>END+.5?`<g opacity="${pr(t,END+.5,.4)}">`+P(`Glow: where ${esc(SUR)} was most active`,PX+PW/2,PY+PH-22,22,{a:'middle',fill:'#fff'})+'</g>':'')
 +rows(t)+banner(t)+graph(t)+foot()+G(LOGO,540,1838,.17))};

// the ending: his XXPts number leaves the header, becomes the last bar of his season, then the Scouting Tool card
const CB=1330,CH=760,CW=TEASE?960/SEASON.length:1,cxx=i=>60+CW*(i+.5),cy=v=>CB-v/Math.max(...SEASON.map(q=>Math.max(q[1],q[2])))*CH;
function season(t){const n=SEASON.length,b=Math.min(BEATS.length-1,Math.floor((t-TB)/1.75)),hot=b>=0?BEATS[b][0]:null,o=pr(t,TC+.1,.4);
 let s=`<g opacity="${o}">`+T(`${esc(SUR.toUpperCase())}'S XXPTS, WEEK BY WEEK`,540,300,fit(`${SUR.toUpperCase()}'S XXPTS, WEEK BY WEEK`,92,940),{a:'middle',fill:GOLD})
 +`<rect x="292" y="360" width="26" height="26" rx="5" fill="${GOLD}"/>`+P('XXPts',330,383,30)+`<circle cx="570" cy="373" r="14" fill="${RED}" stroke="#fff" stroke-width="4"/>`+P('Fantrax points',596,383,30)+`<path d="M60 ${CB}H1020" stroke="#fff" opacity=".4" stroke-width="3"/></g>`;
 SEASON.forEach(([g,p,x],i)=>{const a=TC+(n-1-i)*.085,k=i==n-1?1:back(pr(t,a,.4),1.3);if(t<a)return;const h=(CB-cy(x))*k,on=!hot||hot.includes(g),q=pr(t,a+.35,.3);
  s+=`<g opacity="${on?1:.28}"><rect x="${cxx(i)-CW*.36}" y="${CB-h}" width="${CW*.72}" height="${h}" rx="7" fill="${GOLD}"/>`+(q>0?P(num(x),cxx(i),CB-14-(CB-14-cy(p)<34&&cy(p)<CB+40?46:0),24,{a:'middle',fill:INK})+`<circle cx="${cxx(i)}" cy="${cy(p)}" r="${15*back(q,3)}" fill="${RED}" stroke="#fff" stroke-width="4"/>`:'')
  +P(g,cxx(i),CB+38,26,{a:'middle',fill:SOFT})+(hot&&on?T(num(p),cxx(i),cy(p)-28,34,{a:'middle',st:.2,sh:0}):'')+'</g>'});
 s+=`<g opacity="${o}">`+P('Gameweek',540,CB+80,26,{a:'middle',fill:SOFT})+'</g>';
 if(b>=0){const l=t-TB-b*1.75,m=BEATS[b][1];s+=pop(`<rect x="-472" y="-52" width="960" height="112" rx="18" fill="#000"/><rect x="-480" y="-60" width="960" height="112" rx="18" fill="${PAPER}" stroke="${INK}" stroke-width="5"/>`+P(esc(m),0,14,fit(m,42,900,'OS'),{a:'middle',fill:INK}),540,1530,l,0)}
 return s}
function card(l,t){return rays(GOLD,'#ff9d14',t,540,700)+G(logo(l+.35,t,0),540,560,.74)
 +slam(T('SCOUTING TOOL',0,0,fit('SCOUTING TOOL',190,900),{a:'middle',fill:RED}),540,1130,l,.15,-3)
 +pop(`<rect x="-470" y="-62" width="940" height="178" rx="18" fill="${INK}"/>`+P('XXPts for every player, every gameweek',0,2,fit('XXPts for every player, every gameweek',44,880,'OS'),{a:'middle'})+P('The By Match view is free',0,74,42,{a:'middle',fill:GOLD}),540,1290,l,.5)
 +pop(T('thedraftsociety.com/scouting-tool',0,0,fit('thedraftsociety.com/scouting-tool',74,920),{a:'middle'}),540,1530,l,.8)}
window.renderAt=t=>{if(t<TS)return paint(match(t)+(D.xx?'':wipe(t-TE)));
 if(t>=TE){const l=t-TE;return paint(card(l,t)+wipe(l))}
 if(!D.xx)return paint(match(t)+wipe(t-TE));
 const l=t-TS,f=sm(l/.55),d=TEASE?sm((t-TC)/.45):0,n=SEASON.length-1,q=1-cl(l/.4);
 let s=(q>0?`<g opacity="1">${match(t)}</g><rect width="1080" height="1920" fill="${INK}" opacity="${1-q}"/>`:`<rect width="1080" height="1920" fill="${INK}"/>`);
 if(!TEASE||t<TC+.45){const x0=978,y0=216,x=x0+(540-x0)*f+(TEASE?cxx(n)-540:0)*d,y=y0+(900-y0)*f+(TEASE?cy(SEASON[n][2])-900:0)*d,z=78+342*f-390*d;
  s+=T(D.xx,x,y,z,{a:'middle'})+(f>=1&&d<=0?slam(T('XXPTS',0,0,150,{a:'middle',fill:GOLD}),540,1080,l,.55):'')}
 if(TEASE&&t>=TC)s+=season(t);
 paint(s+wipe(t-TE))};
function wipe(d){if(d<-.18||d>.2)return'';const o=d<0?1400*(1-ei((d+.18)/.18)):-2400*eo(d/.2);return`<g transform="translate(${o} 0)"><path d="M-300-60H1500L1300 1980H-500Z" fill="${INK}"/><path d="M-200-60H1400L1200 1980H-400Z" fill="${GOLD}"/><path d="M-100-60H1300L1100 1980H-300Z" fill="${RED}"/></g>`}
