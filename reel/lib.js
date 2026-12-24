const INK='#120d14',PAPER='#fbf0d2',GOLD='#ffc21a',RED='#e8232c',NIGHT='#1b3a8c',NIGHT2='#132a69';
const cl=x=>Math.max(0,Math.min(1,x)),eo=x=>1-(1-cl(x))**3,ei=x=>cl(x)**3;
const back=(x,c=2.2)=>{x=cl(x);return 1+(c+1)*(x-1)**3+c*(x-1)**2};
const pr=(t,a,d)=>cl((t-a)/d);
const cx=document.createElement('canvas').getContext('2d');
const wid=(s,z,f='Anton')=>{cx.font=`${z}px ${f}`;return cx.measureText(s).width};
const fit=(s,z,max,f)=>Math.min(z,z*max/wid(s,z,f));
const G=(inner,x=0,y=0,s=1,r=0,sy=s,o=1)=>o<=0?'':`<g transform="translate(${x} ${y}) rotate(${r}) scale(${s} ${sy})" opacity="${o}">${inner}</g>`;
// comic lettering: ink outline and a solid offset shadow
function T(s,x,y,z,{fill='#fff',f='Anton',a='start',st=.13,sh=.07}={}){const c=`x="${x}" y="${y}" font-size="${z}" font-family="${f}" text-anchor="${a}"`;
 return (sh?`<text ${c} fill="${INK}" stroke="${INK}" stroke-width="${z*st}" stroke-linejoin="round" transform="translate(${z*sh} ${z*sh})">${s}</text>`:'')+`<text ${c} fill="${fill}" stroke="${INK}" stroke-width="${z*st}" stroke-linejoin="round" paint-order="stroke">${s}</text>`}
const P=(s,x,y,z,{fill='#fff',f='OS',a='start',w=700}={})=>`<text x="${x}" y="${y}" font-size="${z}" font-family="${f}" font-weight="${w}" text-anchor="${a}" fill="${fill}">${s}</text>`;
// slam: drops in from big to size
const slam=(inner,x,y,t,a,r=0,d=.22)=>{const p=pr(t,a,d);return p<=0?'':G(inner,x,y,1+(1-back(p,1.6))*1.5,r,undefined,cl(p*4))};
const pop=(inner,x,y,t,a,r=0,d=.28)=>{const p=pr(t,a,d);return p<=0?'':G(inner,x,y,Math.max(.01,back(p,3)),r)};
const DEFS=`<defs><pattern id="dots" width="22" height="22" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><circle cx="11" cy="11" r="6.5" fill="#000"/></pattern>
<pattern id="dotsS" width="12" height="12" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><circle cx="6" cy="6" r="3.4" fill="#000"/></pattern>
<linearGradient id="fd" x1="0" y1="0" x2="0" y2="1"><stop offset=".45" stop-color="#000"/><stop offset="1" stop-color="#fff"/></linearGradient>
<linearGradient id="fdr" x1="0" y1="0" x2="1" y2="0"><stop offset=".5" stop-color="#000"/><stop offset=".95" stop-color="#fff"/></linearGradient>
<mask id="md"><rect width="1080" height="1920" fill="url(#fd)"/></mask></defs>`;
function rays(c1,c2,t,x=540,y=760,n=14){let d='';for(let i=0;i<n;i++){const a=(i/n)*Math.PI*2+t*.22,b=a+Math.PI/n;d+=`M${x} ${y}L${x+2300*Math.cos(a)} ${y+2300*Math.sin(a)}L${x+2300*Math.cos(b)} ${y+2300*Math.sin(b)}Z`}
 return `<rect x="-60" y="-60" width="1200" height="2040" fill="${c1}"/><path d="${d}" fill="${c2}"/><g mask="url(#md)"><rect width="1080" height="1920" fill="url(#dots)" opacity=".32"/></g>`}
function star(r,n=14,k=.72,seed=1){let d='';for(let i=0;i<n*2;i++){const a=i*Math.PI/n,q=(i%2?k:1)*r*(1+.09*Math.sin(i*seed*2.3+seed));d+=(i?'L':'M')+(q*1.12*Math.cos(a)).toFixed(1)+' '+(q*.95*Math.sin(a)).toFixed(1)}return d+'Z'}
const burst=(r,fill,seed)=>`<path d="${star(r,14,.74,seed)}" transform="translate(10 12)" fill="${INK}"/><path d="${star(r,14,.74,seed)}" fill="${fill}" stroke="${INK}" stroke-width="9" stroke-linejoin="round"/>`;
const ball=(x,y,s,r=0)=>G(`<circle r="50" fill="#fff" stroke="${INK}" stroke-width="8"/><path d="M0-19L18-6 11 15-11 15-18-6Z" fill="${INK}"/><path d="M0-19V-48M18-6L46-15M11 15L28 40M-11 15L-28 40M-18-6L-46-15" stroke="${INK}" stroke-width="7"/><path d="M-17-47Q0-36 17-47M47-17Q38 2 48 14M30 40Q10 38 0 49M-30 40Q-38 20-49 14" stroke="${INK}" stroke-width="7" fill="none"/>`,x,y,s,r);
const strip=(y1,y2,h,fill)=>`<path d="M-80 ${y1}L1160 ${y2}V${y2+h}L-80 ${y1+h}Z" fill="${fill}"/>`;
const shake=(t,hits,amp=16)=>{let x=0,y=0;for(const h of hits){const k=t-h;if(k>=0&&k<.3){const q=amp*(1-k/.3);x+=q*Math.sin(k*95);y+=q*Math.cos(k*80)}}return[x,y]};
const paint=s=>document.getElementById('s').innerHTML=DEFS+s;
