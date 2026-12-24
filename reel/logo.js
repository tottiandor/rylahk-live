// our logo in moving parts, drawn around (0,0), 800 wide. l = seconds since it starts, beat = keeps the ball bouncing
const im=(n,extra='')=>`<image href="l_${n}.png" x="-400" y="-400" width="800" height="800" ${extra}/>`;
for(const n of['rib','ribbg','ball','bridge','mic','quill'])(new Image()).src=`l_${n}.png`;
const LAND=.55,LG='#e8be6c';
// the ring is redrawn from the logo's own measurements, so it can turn behind the ribbon
const ring=a=>`<g fill="none" stroke="${LG}"><circle r="390" stroke-width="8.5"/><circle r="316.5" stroke-width="3"/><g transform="rotate(${a})"><circle r="364.7" stroke-width="7" stroke-linecap="round" pathLength="117" stroke-dasharray=".12 .88"/><circle r="341" stroke-width="11" pathLength="62" stroke-dasharray=".08 .92"/></g></g>`;
function logo(l,t,idle=0){
 const br=back(pr(l,.12,.3),1.6),rb=eo(pr(l,.75,.3)),q=back(pr(l,1.05,.3),2),m=back(pr(l,1.15,.3),2);
 let by=0,sq=1;if(l<LAND){by=-1500*(1-(l/LAND)**2)}else{const u=l-LAND;for(const [a,b,h] of[[0,.34,150],[.34,.56,50],[.56,.7,14]])if(u>=a&&u<b){const z=(u-a)/(b-a);by=-h*4*z*(1-z)}if(u<.1)sq=1-.28*(1-u/.1)}
 if(idle){const z=(t%.8)/.8;by=-idle*4*z*(1-z);sq=z<.08?.9:1}
 const w=pr(l,LAND,.45),wave=w>0&&w<1?`<circle r="${400+w*420}" fill="none" stroke="${GOLD}" stroke-width="${46*(1-w)}"/>`:'';
 const spin=l<1.2?-200*(1-eo(l/1.2)):0,bspin=l<LAND?-300*(1-l/LAND):0;
 return `<circle r="409" cx="14" cy="18" fill="${INK}"/><circle r="409" fill="${INK}" stroke="#fff" stroke-width="10"/>${wave}`
 +`<clipPath id="lc"><circle r="318"/></clipPath>${ring(spin+t*12)}`
 +`<g clip-path="url(#lc)"><g transform="translate(0 ${(1-br)*360})">${im('bridge')}</g></g>`
 +G(`<circle r="107" fill="${INK}"/>`+`<g transform="translate(0 199)">${im('ball')}</g>`,0,-199+by+(1-sq)*107,2-sq,bspin,sq)
 +(q>0?G(`<g transform="translate(-20 -290)">${im('quill')}</g>`,20,290,Math.max(.01,q),-70*(1-q)):'')+(m>0?G(`<g transform="translate(-20 -290)">${im('mic')}</g>`,20,290,Math.max(.01,m),70*(1-m)):'')
 +`<clipPath id="rc"><rect x="-420" y="-420" width="${rb*840}" height="840"/></clipPath><g clip-path="url(#rc)">${im('ribbg')}${im('rib')}</g>`
 +(rb>0&&rb<1?`<rect x="${-430+rb*840}" y="-90" width="26" height="230" rx="13" fill="#e8be6c" stroke="${INK}" stroke-width="6" transform="rotate(-3)"/>`:'')}
