// Wix backend file: backend/place.js. Same rules as the pitch embed: copied from place.js, change both together.
/* Turns 11 picked names into a formation and places on the pitch.
   Everything is decided from each man's real roles (book), never from his Fantrax position.
   picks: [{name, pos (Fantrax, shown only), role? (typed in Airtable), slot?}]   club: 'ARS'   fixed: a formation typed in by the editor
   book: {players:{ARS:{"declan rice":{name, roles:[["DM",0.8],["CM",0.2]], side:0.4}}}, shapes:{ARS:["4-2-3-1"]}}
   Returns {formation, xi:[pick in slot order], roles:[slot role], unknown:[names not in the book]} */
const SHAPES=['4-2-3-1','4-3-3','4-4-2','4-1-4-1','4-1-2-1-2','3-4-2-1','3-4-3','3-4-1-2','3-5-2','3-1-4-2','5-3-2','5-4-1'];
const FOLD={'ß':'ss','ø':'o','Ø':'O','æ':'ae','Æ':'AE','œ':'oe','ł':'l','Ł':'L','đ':'d','Đ':'D','ı':'i','þ':'th','ð':'d'};
const norm=s=>String(s||'').replace(/[ßøØæÆœłŁđĐıþð]/g,c=>FOLD[c]).normalize('NFKD').replace(/[^\x00-\x7f]/g,'').toLowerCase().replace(/-/g,' ').replace(/['.]/g,'').trim().split(/\s+/).join(' ');
const linesOf=f=>[1,...String(f).split('-').map(Number)];
/* roles a slot suits, the natural one first */
function rolesAt(L,r,k){const n=L[r],last=L.length-1,back=L[1],end=k===0?'L':k===n-1?'R':'';
  if(!r)return['GK'];
  if(r===1)return n===3||!end?['CB']:[end+(n===5?'WB':'B')];
  if(r===last)return n===3&&end?[end+'W']:['ST'];
  if(n===1)return r===2?['DM']:['AM'];
  if(n===2)return r===2?['DM','CM']:r===last-1?['AM',(k?'R':'L')+'W']:['CM','DM'];
  if(n===3)return r===2?(k===1?['DM','CM']:['CM','DM']):end?[end+'W']:['AM'];
  if(n===4)return end?[back===3?end+'WB':end+'W']:r===3?['CM','AM']:['CM','DM'];
  return end?[end+(back===3?'WB':'W')]:k===2?['DM','CM']:['CM','AM']}
/* x: 0 left to 100 right, y: 0 opponent's goal to 100 own goal */
function spotsOf(f){const L=linesOf(f),out=[];
  L.forEach((n,r)=>{const y=r?75-(r-1)*(63/(L.length-2)):91,gap=n>1?Math.min(27,78/(n-1)):0;
    for(let k=0;k<n;k++)out.push({x:50+(k-(n-1)/2)*gap,y:y-(r&&n>3&&(k===0||k===n-1)?3:0),row:r,gk:!r,side:n>1?(k/(n-1))*2-1:0,roles:rolesAt(L,r,k)})});
  return out}
/* how far apart two roles are; mirrored pairs are read both ways, anything unlisted is 45 */
const APART={'LB LWB':3,'LB CB':14,'LB RB':14,'LB LW':20,'LB RWB':17,'LWB LW':10,'LWB CB':22,'LWB RWB':12,'LWB RW':20,'CB DM':20,'CB CM':28,
  'DM CM':4,'DM AM':18,'CM AM':9,'CM LW':18,'DM LB':24,'CM LB':26,'CM LWB':22,'AM LW':9,'AM ST':13,'LW RW':7,'LW ST':13,'CM ST':28,'DM LW':28};
const GAP={};for(const k in APART){const[a,b]=k.split(' '),m=s=>s.replace(/^[LR](?=W|B)/,c=>c==='L'?'R':'L');for(const[x,y]of[[a,b],[m(a),m(b)]])GAP[x+' '+y]=GAP[y+' '+x]=APART[k]}
const apart=(a,b)=>a===b?0:GAP[a+' '+b]??45;
/* the same man under two spellings: full name, one name inside the other, or a surname only he has */
function findMan(name,men){const n=norm(name),keys=Object.keys(men||{});if(!keys.length)return null;
  if(men[n])return n;
  const w=n.split(' '),inside=keys.filter(k=>{const v=k.split(' ');return w.every(x=>v.includes(x))||v.every(x=>w.includes(x))});
  if(inside.length===1)return inside[0];
  const last=keys.filter(k=>k.split(' ').pop()===w[w.length-1]);
  return last.length===1?last[0]:null}
/* a position typed in by the editor (LB, RCB, CDM, "right wing"...): [roles, side] or null when it is empty or not understood */
/* Evan types LB and RB for wing-backs too: the formation decides which of the two it is */
const TYPED={LB:'LB LWB',RB:'RB RWB',LWB:'LWB',RWB:'RWB',CB:'CB',DM:'DM',CM:'CM',AM:'AM',LW:'LW',RW:'RW',ST:'ST',LCB:'CB',RCB:'CB',LDM:'DM',RDM:'DM',LCM:'CM',RCM:'CM',LAM:'AM',RAM:'AM',LST:'ST',RST:'ST',CDM:'DM',CAM:'AM',CF:'ST',FW:'ST',SS:'AM',
  LM:'LW LWB',RM:'RW RWB',LF:'LW',RF:'RW',LEFTBACK:'LB LWB',RIGHTBACK:'RB RWB',LEFTWINGBACK:'LWB',RIGHTWINGBACK:'RWB',CENTREBACK:'CB',CENTERBACK:'CB',LEFTWING:'LW',RIGHTWING:'RW',LEFTWINGER:'LW',RIGHTWINGER:'RW',STRIKER:'ST',DEFENSIVEMIDFIELDER:'DM',CENTRALMIDFIELDER:'CM',ATTACKINGMIDFIELDER:'AM'};
function typed(p){const k=String(p.role||'').split(/[\/,;&+(]/)[0].toUpperCase().replace(/[^A-Z]/g,''),r=TYPED[k];
  return r?[r.split(' '),/^L/.test(k)?-.6:/^R/.test(k)?.6:null]:null}
/* does this spot match what the editor typed? DM and CM count as the same job, so do full-back and wing-back */
const fits=(t,s)=>!s.gk&&Math.min(...t[0].map(r=>apart(r,s.roles[0])))<7&&!(/W$/.test(t[0][0])&&/^[LR]B$/.test(s.roles[0]));
function cost(p,man,s,last,f){
  if(p.slot)return p.slot===s.i+1?0:1e4;
  if((p.pos==='G')!==s.gk)return 1e4;
  if(s.gk)return 0;
  /* typed positions win. One is only broken when no formation can hold them all or two men claim one spot (the less natural
     one moves); between several CBs or CMs his usual side and role decide */
  const t=typed(p),own=man?natural(man,s,last,f):25;
  if(!t)return own;
  if(!fits(t,s))return 1000+own;
  return 2*Math.min(...t[0].map(r=>apart(r,s.roles[0])))+(t[1]===null?0:6*Math.abs(t[1]-s.side))+.3*own}
function natural(man,s,last,f){
  const top=man.roles[0][1],at=(r,w)=>7*(1-w/top)+Math.min(...s.roles.map((q,i)=>apart(r,q)+i));
  const done=man.roles.some(([r])=>s.roles.some(q=>apart(r,q)<=4));   // a job he has really done beats one he never has
  return(done?0:10)+Math.min(...man.roles.map(([r,w])=>at(r,w)))+2.5*Math.abs((man.side||0)-s.side)-tie(last,s,f)}
/* his locked roles, plus whatever he played in his last three starts */
function withRecent(man,last){if(!man||!last)return man;const roles=man.roles.map(x=>[...x]);
  last.forEach(([f,n],i)=>{const s=spotsOf(f)[n-1];if(!s||s.gk)return;const r=s.roles[0],w=[.15,.1,.07][i],h=roles.find(x=>x[0]===r);h?h[1]+=w:roles.push([r,w])});
  return{...man,roles:roles.sort((a,b)=>b[1]-a[1])}}
/* where he stood lately settles near-ties only */
function tie(last,s,f){let t=0;(last||[]).forEach(([g,n],i)=>{const o=g===f?s.i===n-1:(q=>q&&q.roles[0]===s.roles[0]&&Math.sign(q.side)===Math.sign(s.side))(spotsOf(g)[n-1]);if(o)t+=[2,1.5,1][i]});return t}
/* cheapest way to hand 11 players 11 slots (exact, over subsets) */
function assign(C){const N=C.length,best=new Float64Array(1<<N).fill(Infinity),from=new Int8Array(1<<N);best[0]=0;
  for(let m=0;m<1<<N;m++){if(best[m]===Infinity)continue;let i=0;for(let b=m;b;b&=b-1)i++;
    if(i<N)for(let j=0;j<N;j++)if(!(m>>j&1)&&best[m]+C[i][j]<best[m|1<<j]-1e-6){best[m|1<<j]=best[m]+C[i][j];from[m|1<<j]=j}}
  const at=[];for(let m=(1<<N)-1,i=N-1;i>=0;i--){at[i]=from[m];m^=1<<from[m]}
  return{total:best[(1<<N)-1],at}}
function place(picks,book,club,fixed){
  if(picks.length!==11)return null;
  const men=book.players[club]||{},rest=Object.values(book.players),used=(book.shapes||{})[club]||[];
  const who=picks.map(p=>men[findMan(p.name,men)]||(rest.find(m=>m[norm(p.name)])||{})[norm(p.name)]);   // or he has just changed clubs
  const L=(book.last||{})[club]||{},lasts=picks.map(p=>{const k=findMan(p.name,men);return k&&L[k]||null});
  who.forEach((m,a)=>{who[a]=withRecent(m,lasts[a])});
  let win=null;
  for(const f of fixed?[fixed]:[...new Set([...used,...SHAPES])]){
    const S=spotsOf(f).map((s,i)=>({...s,i}));if(S.length!==11)continue;
    const r=assign(picks.map((p,a)=>S.map(s=>cost(p,who[a],s,lasts[a],f)))),n=used.indexOf(f);
    const total=r.total+(n<0?16:Math.min(n,3)*4);             // between equal fits, the shape the club has used
    if(!win||total<win.total)win={total,f,S,at:r.at}}
  if(!win||win.total>=1e5||picks.some((p,a)=>(p.pos==='G')!==win.S[win.at[a]].gk))return null;
  const xi=[],roles=[];picks.forEach((p,a)=>{xi[win.at[a]]=p;roles[win.at[a]]=win.S[win.at[a]].roles[0]});
  const odd=picks.filter((p,a)=>who[a]&&!win.S[win.at[a]].gk&&Math.min(...who[a].roles.flatMap(([r])=>win.S[win.at[a]].roles.map(q=>apart(r,q))))>=13).map(p=>p.name);
  const broken=picks.filter((p,a)=>{const t=typed(p);return t&&!win.S[win.at[a]].gk&&!fits(t,win.S[win.at[a]])}).map(p=>p.name);   // typed positions it could not keep
  return{formation:win.f,broken,total:win.total,xi,roles,odd,unknown:picks.filter((p,a)=>!who[a]).map(p=>p.name)}}
export { place, linesOf };
