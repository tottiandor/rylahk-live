// two halves in club colours: poster first, then both lineups drop in and stay
const Q=new URLSearchParams(location.search);
// background colours: family, then the two ray colours. In a clash the away club takes its family's second look
const BG={'Arsenal':['red','#e5222b','#b5121a'],'Aston Villa':['claret','#8a1b45','#5f0f2e'],'Bournemouth':['red','#d11a21','#3a0c10'],'Brentford':['red','#e8343a','#b01820'],
'Brighton':['blue','#1a6fe0','#1158b5'],'Chelsea':['blue','#1f4fc4','#153a96'],'Coventry City':['sky','#8fd0fa','#5fb4ea'],'Crystal Palace':['blue','#2455ad','#1a3d80'],
'Everton':['blue','#1d4bb5','#143684'],'Fulham':['white','#ece8dd','#bdb7a8'],'Hull City':['orange','#ff9f1c','#f27d0c'],'Ipswich Town':['blue','#2e63d9','#1d46a8'],
'Leeds United':['yellow','#ffd02e','#f0ae00'],'Liverpool':['red','#d3122c','#98081c'],'Man City':['sky','#8fd0fa','#4ea6e2'],'Man United':['red','#d81e26','#8f0d14'],
'Newcastle':['white','#e9e6dd','#b0aca2'],"Nott'm Forest":['red','#dd0f22','#a30715'],'Sunderland':['red','#f0525a','#c9222b'],'Tottenham':['navy','#22387f','#152450']};
const ALT={red:['#fff6f0','#f3aeb1'],blue:['#e6f0ff','#a9c5f2'],sky:['#1c3f6e','#132c50'],white:['#4a4a52','#2f2e36'],navy:['#f4f1e8','#c9c5da'],yellow:['#2a5bd0','#1d46a8'],claret:['#8fc3ea','#63a5d6'],orange:['#3a3530','#221e1b']};
const looks=(h,a)=>{const H=BG[h.n],A=BG[a.n];return[H.slice(1),H[0]==A[0]?ALT[A[0]]:A.slice(1)]};
const shirt=(b,s)=>`<path fill="${s}" d="M12 2 5 5 1 15 8 18 11 12ZM28 2 35 5 39 15 32 18 29 12Z"/><path fill="${b}" d="M12 2Q20 9 28 2L30 7V34H10V7Z"/>`;
const EDGE=[1000,880]; // the slanted line between the halves
window.DUR=7.5;
function xi(c,y0,t,a,dir){const rows=[1,...c.f.split('-').map(Number)],gap=622/rows.length;let i=0,o='';
 rows.forEach((n,r)=>{for(let k=0;k<n;k++){const nm=c.xi[i++].toUpperCase(),w=n>1?(n>4?204:n>3?250:n>2?310:390):400,x=540+((n-1)/2-k)*w+(r==0?0:0),y=y0+r*gap;
  const sl=(x-540)*(EDGE[1]-EDGE[0])/1080,u=t-a-r*.16-k*.04;
  o+=pop(`<circle cx="5" cy="-6" r="44" fill="${INK}"/><circle r="42" cy="-12" fill="${PAPER}" stroke="${INK}" stroke-width="7"/><g stroke="${INK}" stroke-width="3" stroke-linejoin="round" transform="translate(-33 -42) scale(1.65)">${shirt(r?c.b:GOLD,r?c.s:GOLD)}</g>`+T(nm,0,56,fit(nm,44,w-12),{a:'middle',st:.2,sh:.05}),x,y+sl*.7+Math.sin(t*3+i)*2.5,u,0,0,.3)}});return o}
function frame([h,a],t,solo=true){const [ch,ca]=looks(h,a),go=ei(pr(t,1.8,.3)),[sx,sy]=shake(t,[.55,2.1],24);
 const clip=`<clipPath id="top"><path d="M-80-80H1160V${EDGE[1]-9}L-80 ${EDGE[0]+9}Z"/></clipPath><clipPath id="bot"><path d="M-80 ${EDGE[0]+9}L1160 ${EDGE[1]-9}V2000H-80Z"/></clipPath>`;
 // the logo builds up in the middle, then flies off to stamp itself beside the second team
 const f=pr(t,1.8,.36),e=f*f*(3-2*f),lx=540+400*e,ly=940+68*e-Math.sin(f*Math.PI)*170,ls=(.94+.03*Math.sin(t*7.85))*(1-e)+.27*e*(1+.25*(1-eo(pr(t,2.16,.22)))*(f>=1?1:0));
 const poster=go>=1?'':G(T(h.n,0,0,fit(h.n,240,940)),60-go*1200,420,1+.2*(1-eo(pr(t,0,.2))),-6)+G(T(a.n,0,0,fit(a.n,240,940),{a:'end'}),1020+go*1200,1650,1+.2*(1-eo(pr(t,0,.2))),-6);
 const badge=!solo?'':G(logo(t,t,f>=1?70:0),lx,ly,ls,-5.5-e*354.5);
 const line=G(strip(EDGE[0]-46,EDGE[1]-46,92,INK)+G(P(`Predicted XIs, Gameweek ${GW}`,0,0,60,{a:'middle',f:'Anton',w:400,fill:GOLD}),430,973,1,-5.55));
 const lin=t<2?'':slam(T(h.n,0,0,fit(h.n,100,330)),50,345,t,2,-5.5)+slam(T(a.n,0,0,fit(a.n,100,330)),50,1185,t,2.1,-5.5)+xi(h,318,t,2.05)+xi(a,1146,t,2.25);
 return clip+G(`<g clip-path="url(#top)">${rays(ch[0],ch[1],t,540,500)}</g><g clip-path="url(#bot)">${rays(ca[0],ca[1],-t,540,1400)}</g>`+(t>1.9?G(line,(1-eo(pr(t,1.9,.25)))*-1200):`<path d="M-80 ${EDGE[0]+9}L1160 ${EDGE[1]-9}" stroke="${INK}" stroke-width="22"/>`)+poster+lin+badge,sx,sy)}
if(!window.MONTAGE)window.renderAt=t=>paint(frame(GAMES[+(Q.get('m')||0)],t));

