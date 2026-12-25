// Team of the Week and Ghosters of the Week, one picture each. D (data.js) is written by week_posts.py
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;'),num=v=>String(Math.round(v*100)/100);
const kit=(b,s)=>`<path fill="${s}" d="M12 2 5 5 1 15 8 18 11 12ZM28 2 35 5 39 15 32 18 29 12Z"/><path fill="${b}" d="M12 2Q20 9 28 2L30 7V34H10V7Z"/>`;
const shirt=(p,k)=>G(`<g stroke="${INK}" stroke-width="${8/k}" stroke-linejoin="round">${G(`<path fill="${INK}" d="M12 2 5 5 1 15 8 18 10 14V34H30V14L32 18 39 15 35 5 28 2Q20 9 12 2Z"/>`,1.6,1.9)}${kit(p.b,p.s)}</g>`,-20*k,-18*k,k);
const LOGO=`<circle r="409" cx="14" cy="18" fill="${INK}"/><circle r="409" fill="${INK}" stroke="#fff" stroke-width="10"/>`+['bridge','ribbg','rib','ball','quill','mic'].map(n=>`<image href="l_${n}.png" x="-400" y="-400" width="800" height="800"/>`).join('')+`<circle r="390" fill="none" stroke="#e8be6c" stroke-width="12"/>`;
const flat=(c1,c2,x,y)=>rays(c1,c2,.1,x,y).replace(/1920/g,'1350');
const bar=(s,x,y,z,max,r=0,bg=INK,fg=GOLD)=>{z=fit(s,z,max,'OS');const w=wid(s,z,'"OS"')*1.09+44;return G(`<rect x="${-w/2}" y="${-z*1.02}" width="${w}" height="${z*1.5}" fill="${bg}"/>`+P(esc(s),0,0,z,{a:'middle',fill:fg}),x,y,1,r)};
function team(){const best=Math.max(...D.lines.flat().map(p=>p.pts)),rows=[...D.lines].reverse(),Y=[362,606,850,1094];
 const line=`fill="none" stroke="#fff" stroke-width="7" opacity=".5"`;
 let s=flat('#1f9a50','#178343',540,700)+`<g ${line}><path d="M-10 1262H1090M250 1262V1040H830V1262M405 1262V1172H675V1262"/><path d="M425 1040A130 130 0 0 1 655 1040"/><circle cx="540" cy="484" r="170"/><path d="M-10 484H1090"/></g>`
 +`<path d="M-10-10H1090V206L-10 252Z" fill="${INK}"/><path d="M-10-10H1090V190L-10 232Z" fill="${GOLD}"/><path d="M-10-10H1090V190L-10 232Z" fill="url(#dots)" opacity=".1"/>`
 +G(T('Team of the Week',0,0,fit('Team of the Week',132,720),{fill:'#fff'}),44,150,1,-2.3)+`<path d="M-10 182L474 163V214L-10 234Z" fill="${INK}"/>`+G(P(`Gameweek ${D.gw} on Fantrax`,0,0,33,{fill:GOLD}),44,212,1,-2.3)+G(LOGO,955,122,.245);
 rows.forEach((l,i)=>{const n=l.length,step=n==5?208:n==4?250:290;l.forEach((p,j)=>{const x=540+(j-(n-1)/2)*step,y=Y[i],top=p.pts==best;
  const nm=p.n,z=fit(nm.toUpperCase(),34,172),W=198;
  s+=(top?G(burst(98,GOLD,3),x,y+2):'')+G(shirt(p,3.7),x,y)+T(num(p.pts),x-2,y+36,fit(num(p.pts),62,112),{a:'middle',st:.2,sh:.05,fill:top?GOLD:'#fff'})
  +`<rect x="${x-W/2+5}" y="${y+77}" width="${W}" height="70" rx="10" fill="${INK}"/><rect x="${x-W/2}" y="${y+71}" width="${W}" height="70" rx="10" fill="${top?GOLD:PAPER}" stroke="${INK}" stroke-width="6"/>`
  +P(esc(nm.toUpperCase()),x,y+107,z,{a:'middle',f:'Anton',w:400,fill:INK})+P(esc(p.c),x,y+131,fit(p.c,20,172,'OS'),{a:'middle',fill:'#4c4650'})})});
 return s+`<rect x="-10" y="1262" width="1100" height="100" fill="${INK}"/>`+P(`${num(D.sum)} points`,44,1325,52,{f:'Anton',w:400,fill:GOLD})+P(`Best possible XI (${D.shape}), default scoring`,1036,1318,29,{a:'end'})}
function ghosters(){
 let s=flat('#5a2ca6','#48208a',800,200)+G(LOGO,925,190,.3);
 s+=G(T('Ghosters',0,0,fit('Ghosters',172,560),{fill:GOLD}),44,178,1,-3)+G(T('of the Week',0,0,fit('of the Week',116,520)),50,302,1,-3)
 +bar('No goal, assist or clean sheet',318,374,33,560,-3);
 D.lines[0].forEach((p,i)=>{const y=432+i*166,h=146,W=992;
  const txt=p.st.join('  ·  '),z=fit(txt,27,590,'OS');
  s+=G(`<rect x="8" y="9" width="${W}" height="${h}" rx="18" fill="${INK}"/><rect width="${W}" height="${h}" rx="18" fill="${i?PAPER:GOLD}" stroke="${INK}" stroke-width="8"/>`+shirt2(p)
  +P(esc(p.n.toUpperCase()),168,68,fit(p.n.toUpperCase(),56,360),{f:'Anton',w:400,fill:INK})+P(esc(p.c),186+wid(p.n.toUpperCase(),fit(p.n.toUpperCase(),56,360)),66,25,{fill:'#4c4650'})+P(esc(txt),168,114,z,{fill:INK})
  +T(num(p.pts),W-28,104,fit(num(p.pts),88,170),{a:'end',fill:i?'#fff':RED,st:.13,sh:.05}),44,y)});
 return s+`<rect x="-10" y="1272" width="1100" height="90" fill="${INK}"/>`+P(`Gameweek ${D.gw} on Fantrax, default scoring`,44,1322,30,{fill:GOLD})+P('Outfield players',1036,1322,27,{a:'end'})}
const shirt2=p=>G(shirt(p,2.9),84,74);
document.fonts.ready.then(async()=>{for(const f of['9px Anton','700 9px OS'])await document.fonts.load(f);paint(D.kind=='team'?team():ghosters())});
