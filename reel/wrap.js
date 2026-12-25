// the weekly waiver wrap: logo and title, then one board per list in LISTS (data.js, written by waiver_wrap.py)
// WHO: the leagues, under the title. LISTS: [{title, sub, c: [ray colours], rows: [{n: name, s: small line, v: number, pre, post, b, sl: shirt colours}]}]
const WIN=2.2,WEACH=4.4;window.DUR=WIN+WEACH*LISTS.length;
const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;');
const kit=(b,s)=>`<path fill="${s}" d="M12 2 5 5 1 15 8 18 11 12ZM28 2 35 5 39 15 32 18 29 12Z"/><path fill="${b}" d="M12 2Q20 9 28 2L30 7V34H10V7Z"/>`;
function row(r,i,l,col){const a=.35+i*.17,p=pr(l,a,.3);if(p<=0)return'';
 const v=r.pre+Math.round(r.v*eo(pr(l,a+.1,.55)))+r.post,x=(1-back(p,1.4))*(i%2?1150:-1150),k=1+.12*Math.sin(cl(pr(l,a+.6,.25))*Math.PI),name=esc(r.n.toUpperCase());
 return G(`<rect x="12" y="14" width="960" height="176" rx="22" fill="${INK}"/><rect width="960" height="176" rx="22" fill="${PAPER}" stroke="${INK}" stroke-width="9"/>
 <circle cx="98" cy="88" r="62" fill="#fff" stroke="${INK}" stroke-width="7"/><g stroke="${INK}" stroke-width="2.6" stroke-linejoin="round" transform="translate(52 44) scale(2.3)">${kit(r.b,r.sl)}</g>`
 +P(name,186,92,fit(name,62,480,'Anton'),{f:'Anton',w:400,fill:INK})+P(esc(r.s),188,140,fit(r.s,31,500,'OS'),{fill:'#4c4650'})
 +G(T(v,0,0,fit(v,100,205),{a:'end',fill:col,st:.12,sh:.05}),936,124,k),x+60,560+i*204)}
// a league's own logo, or its letters while there is no file
const crest=L=>L.logo?`<image href="${L.logo}" x="-105" y="-105" width="210" height="210"/>`:`<circle cx="6" cy="8" r="88" fill="${INK}"/><circle r="88" fill="${GOLD}" stroke="${INK}" stroke-width="9"/>`+P(L.badge,0,28,78,{a:'middle',f:'Anton',w:400,fill:INK});
for(const L of LISTS)if(L.logo)(new Image()).src=L.logo;
function board(L,l,t){const [sx,sy]=shake(l,[.12],20);
 return G(rays(L.c[0],L.c[1],t,540,1000)+slam(T(L.title,0,0,fit(L.title,190,L.badge?610:900),{a:'middle'}),L.badge?655:540,L.badge?375:385,l,.02,-3)
 +slam(G(`<rect x="-440" y="-44" width="880" height="64" fill="${INK}"/>`+P(esc(L.sub),0,1,fit(L.sub,36,840,'OS'),{a:'middle',fill:GOLD})),540,478,l,.18,-3)
 +(L.badge?pop(crest(L),195,310,l,.1,-3):'')
 +L.rows.map((r,i)=>row(r,i,l,L.c[2])).join(''),sx,sy)}
window.renderAt=t=>{const i=Math.min(LISTS.length-1,Math.floor((t-WIN)/WEACH)),f=pr(t,1.82,.36),e=f*f*(3-2*f);let s,w='';
 if(t<WIN)s=rays(GOLD,'#ff9d14',t,540,940)+G(T('Waiver Wrap',0,0,fit('Waiver Wrap',205,850),{a:'middle',fill:RED}),540,400,1+.2*(1-eo(pr(t,0,.2))),-6)+pop(`<rect x="-400" y="-46" width="800" height="66" fill="${INK}"/>`+P(esc(WHO),0,1,fit(WHO,38,760,'OS'),{a:'middle',fill:GOLD}),540,1735,t,.35,-6)+G(T(`Gameweek ${GW}`,0,0,fit(`Gameweek ${GW}`,185,850),{a:'middle'}),540,1610,1+.2*(1-eo(pr(t,0,.2))),-6);
 else s=board(LISTS[i],t-WIN-i*WEACH,t);
 for(let k=0;k<LISTS.length;k++){const d=t-WIN-k*WEACH;if(d>-.16&&d<.2){const o=d<0?1400*(1-ei((d+.16)/.16)):-2400*eo(d/.2);w=`<g transform="translate(${o} 0)"><path d="M-300-60H1500L1300 1980H-500Z" fill="${INK}"/><path d="M-200-60H1400L1200 1980H-400Z" fill="${GOLD}"/><path d="M-100-60H1300L1100 1980H-300Z" fill="${RED}"/></g>`}}
 paint(s+w+G(logo(t,t,f>=1?60:0),540,940+760*e,(.94+.03*Math.sin(t*7.85))*(1-e)+.27*e,-5.5*(1-e)))};
