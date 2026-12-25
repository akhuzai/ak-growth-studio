const W=1080,H=1920,FPS=30,cv=document.querySelector('canvas'),x=cv.getContext('2d');cv.width=W;cv.height=H;
const cl=(v,a=0,b=1)=>Math.max(a,Math.min(b,v)),p=(t,a,b)=>cl((t-a)/(b-a)),lerp=(a,b,k)=>a+(b-a)*k;
const io=k=>k<.5?4*k*k*k:1-Math.pow(-2*k+2,3)/2,out=k=>1-Math.pow(1-k,3),back=k=>1+2.2*Math.pow(k-1,3)+1.2*Math.pow(k-1,2);
const h=(a,b=0)=>{let n=Math.sin(a*127.1+b*311.7)*43758.5453;return n-Math.floor(n)},ns=(a,b=0)=>{const i=Math.floor(a),f=a-i,u=f*f*(3-2*f);return lerp(h(i,b),h(i+1,b),u)*2-1};
const poly=(a,c,close=true)=>{x.beginPath();a.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));if(close)x.closePath();x.fillStyle=c;x.fill()};
const line=(a,c,w,o={})=>{x.save();x.beginPath();a.forEach((q,i)=>i?x.lineTo(...q):x.moveTo(...q));x.strokeStyle=c;x.lineWidth=w;x.lineJoin=x.lineCap=o.cap||'round';if(o.cap==='butt')x.lineJoin='round';if(o.dash){x.setLineDash(o.dash);x.lineDashOffset=o.off||0}x.stroke();x.restore()};
const circ=(cx,cy,r,c)=>{x.beginPath();x.arc(cx,cy,Math.max(0,r),0,7);x.fillStyle=c;x.fill()};
const rr=(a,b,w,hh,r,c)=>{x.beginPath();x.roundRect(a,b,w,hh,r);x.fillStyle=c;x.fill()};
// smooth path from control points
function smooth(pts,n=24){const o=[];for(let i=0;i<pts.length-1;i++){const a=pts[Math.max(0,i-1)],b=pts[i],c=pts[i+1],d=pts[Math.min(pts.length-1,i+2)];for(let j=0;j<n;j++){const t=j/n,t2=t*t,t3=t2*t;o.push([0,1].map(k=>.5*((2*b[k])+(-a[k]+c[k])*t+(2*a[k]-5*b[k]+4*c[k]-d[k])*t2+(-a[k]+3*b[k]-3*c[k]+d[k])*t3)))}}o.push(pts[pts.length-1]);
 let L=0;o.L=[0];for(let i=1;i<o.length;i++){L+=Math.hypot(o[i][0]-o[i-1][0],o[i][1]-o[i-1][1]);o.L.push(L)}return o}
function at(P,s){const d=cl(s)*P.L[P.L.length-1];let i=1;while(i<P.L.length-1&&P.L[i]<d)i++;const k=(d-P.L[i-1])/(P.L[i]-P.L[i-1]||1),a=P[i-1],b=P[i];return[lerp(a[0],b[0],k),lerp(a[1],b[1],k),Math.atan2(b[1]-a[1],b[0]-a[0])]}
// camera keys: [t,cx,cy,k]
function cam(K,t){let i=0;while(i<K.length-1&&K[i+1][0]<=t)i++;const a=K[i],b=K[i+1]||a,u=io(p(t,a[0],b[0]||1));return[1,2,3].map(j=>j==3?a[3]*Math.pow(b[3]/a[3],u):lerp(a[j],b[j],u))}
function world(c,fn,sh=0,t=0){x.save();x.translate(W/2+ns(t*22,1)*sh,1060+ns(t*22,2)*sh);x.scale(c[2],c[2]);x.translate(-c[0],-c[1]);fn();x.restore()}
// captions: words appear one after another; *word* = key colour
function say(t,a,b,rows,o={}){if(t<a||t>b)return;const sz=o.sz||124,y0=o.y||300,q=p(t,b-.18,b);let n=0;x.save();x.globalAlpha=1-q;x.font=`400 ${sz}px Anton`;x.textBaseline='alphabetic';
 rows.forEach((r,ri)=>{const ws=r.split(' '),sp=sz*.24,wd=ws.map(w=>x.measureText(w.replace(/\*/g,'')).width),tw=wd.reduce((s,v)=>s+v,0)+sp*(ws.length-1);let X=(W-tw)/2;const Y=y0+ri*sz*1.2;
 ws.forEach((w,i)=>{const k=p(t,a+n*.1,a+n*.1+.22);n++;const key=w.includes('*');if(k>0){x.save();x.translate(X+wd[i]/2,Y-sz*.4);const s=lerp(.72,1,back(k));x.scale(s,s);x.globalAlpha*=cl(k*2.5);x.textAlign='center';if(o.edge){x.lineJoin='round';x.lineWidth=sz*.16;x.strokeStyle=o.edge;x.strokeText(w.replace(/\*/g,''),0,sz*.4)}x.fillStyle=key?o.key:o.col;x.fillText(w.replace(/\*/g,''),0,sz*.4);x.restore()}X+=wd[i]+sp})});x.restore()}
function flame(X,Y,ang,len,wid,t,cols,seed=0){if(len<3)return;x.save();x.translate(X,Y);x.rotate(ang);x.globalCompositeOperation='lighter';cols.forEach(([c,l,w],j)=>{const L=len*l*(1+.13*ns(t*17,seed+j)),V=wid*w,up=[],dn=[];for(let i=0;i<=14;i++){const u=i/14,e=Math.sin(Math.PI*Math.pow(u*.93+.07,.55))*(1-u*.35)+.18*(1-u),wob=ns(u*4-t*13,seed+j*7)*V*.55*u,r=V*e*(1+.35*ns(u*6-t*16,seed+9+j)*u);up.push([L*u,wob-r]);dn.unshift([L*u,wob+r])}
 poly([...up,[L*1.06,ns(t*13,seed+j)*V*.4],...dn],c)});x.restore()}
function glow(X,Y,r,c,a){const g=x.createRadialGradient(X,Y,0,X,Y,r);g.addColorStop(0,`rgba(${c},${a})`);g.addColorStop(1,`rgba(${c},0)`);x.fillStyle=g;x.fillRect(X-r,Y-r,2*r,2*r)}
// sound helpers
function nb(ac,s=2){const b=ac.createBuffer(1,ac.sampleRate*s,ac.sampleRate),d=b.getChannelData(0);for(let i=0;i<d.length;i++)d[i]=h(i*.731,3)*2-1;return b}
function hit(ac,T,B,{g=1,f=900,d=.5,sub=70}={}){const n=ac.createBufferSource();n.buffer=B;const l=ac.createBiquadFilter();l.type='lowpass';l.frequency.setValueAtTime(f*4,T);l.frequency.exponentialRampToValueAtTime(f*.2,T+d);const a=ac.createGain();a.gain.setValueAtTime(g,T);a.gain.exponentialRampToValueAtTime(.001,T+d);n.connect(l).connect(a).connect(ac.destination);n.start(T);n.stop(T+d);
 const o=ac.createOscillator(),q=ac.createGain();o.frequency.setValueAtTime(sub*2.2,T);o.frequency.exponentialRampToValueAtTime(sub*.6,T+.25);q.gain.setValueAtTime(g*.9,T);q.gain.exponentialRampToValueAtTime(.001,T+.4);o.connect(q).connect(ac.destination);o.start(T);o.stop(T+.45)}
function whoosh(ac,T,B,g=.2,d=.7,f=1400){const n=ac.createBufferSource();n.buffer=B;const l=ac.createBiquadFilter();l.type='bandpass';l.Q.value=.9;l.frequency.setValueAtTime(f*.3,T);l.frequency.exponentialRampToValueAtTime(f*2,T+d*.6);l.frequency.exponentialRampToValueAtTime(f*.4,T+d);const a=ac.createGain();a.gain.setValueAtTime(.001,T);a.gain.exponentialRampToValueAtTime(g,T+d*.55);a.gain.exponentialRampToValueAtTime(.001,T+d);n.connect(l).connect(a).connect(ac.destination);n.start(T);n.stop(T+d)}
function note(ac,T,f,d,g,type='triangle',cut=1800){const o=ac.createOscillator(),l=ac.createBiquadFilter(),a=ac.createGain();o.type=type;o.frequency.value=f;l.frequency.value=cut;a.gain.setValueAtTime(.0001,T);a.gain.linearRampToValueAtTime(g,T+.012);a.gain.exponentialRampToValueAtTime(.0006,T+d);o.connect(l).connect(a).connect(ac.destination);o.start(T);o.stop(T+d)}
