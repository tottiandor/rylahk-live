// all ten matches in one video: the logo once, then each pair of lineups
const IN=2.4,EACH=4.8;window.DUR=IN+EACH*GAMES.length;
window.renderAt=t=>{const i=Math.floor((t-IN)/EACH),l=t-IN-i*EACH,f=pr(t,2.02,.36),e=f*f*(3-2*f);let s;
 if(t<IN)s=rays(GOLD,'#ff9d14',t,540,940)+G(T('Every lineup',0,0,185,{a:'middle',fill:RED}),540,430,1+.2*(1-eo(pr(t,0,.2))),-6)+G(T(`Gameweek ${GW}`,0,0,185,{a:'middle'}),540,1610,1+.2*(1-eo(pr(t,0,.2))),-6);
 else s=frame(GAMES[i],1.98+l,false);
 let w='';for(let k=0;k<GAMES.length;k++){const d=t-IN-k*EACH;if(d>-.16&&d<.2){const o=d<0?1400*(1-ei((d+.16)/.16)):-2400*eo(d/.2);w=`<g transform="translate(${o} 0)"><path d="M-300-60H1500L1300 1980H-500Z" fill="${INK}"/><path d="M-200-60H1400L1200 1980H-400Z" fill="${GOLD}"/><path d="M-100-60H1300L1100 1980H-300Z" fill="${RED}"/></g>`}}
 paint(s+w+G(logo(t,t,f>=1?70:0),540+400*e,940+68*e-Math.sin(f*Math.PI)*170,(.94+.03*Math.sin(t*7.85))*(1-e)+.27*e,-5.5-e*354.5))};
