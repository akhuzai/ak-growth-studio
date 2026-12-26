from parts import *
st=reset(rim=(.15,.8,.75),bg=(.01,.014,.015));SC=bpy.context.scene;lights(st,(0,0,.2),1.25,.95)
n=40;mode=os.environ.get('K','turn')
mat('org',(.9,.18,.01),1,.28);mat('teal',(.02,.4,.42),1,.28);glow('gl',(.05,.9,.8),0)
def bevel(nt,rp,face,ang,mt,bore):
    # apex at the origin, teeth face -Z... gear sits at z=rp/tan(ang)
    h=rp/math.tan(ang);m=2*rp/nt;P=[]
    for i in range(nt):
        p=tau/nt;a=tau*i/nt
        for da,r in((-.27,rp-.9*m),(-.19,rp+.1*m),(-.10,rp+.75*m),(.10,rp+.75*m),(.19,rp+.1*m),(.27,rp-.9*m)):P.append((r*math.cos(a+da*p),r*math.sin(a+da*p)))
    R=[]
    for k in range(2):
        s=1-k*face/math.hypot(rp,h);R.append([(x*s,y*s,h*s) for x,y in P])
    q=.72;R.insert(0,[(x*q,y*q,h+.12*rp+.03) for x,y in P])
    o=mk(loft(R),mt,28);c=cyl(bore,4);return cut(o,[c])   # axis +Z, at +h
g=lambda mt:bevel(12,.36,.2,pi/4,mt,.09)
car=empty()
sdL=g('steel');sdR=g('steel')
eL=empty();eR=empty()
sdL.data.transform(Matrix.Rotation(-pi/2,4,'Y'));sdR.data.transform(Matrix.Rotation(pi/2,4,'Y')@Matrix.Rotation(0,4,'Z'))
for s,e_,gg in((-1,eL,sdL),(1,eR,sdR)):
    ax=cyl(.085,1.35,'chrome','X',bev=.01);ax.location.x=s*.98
    par([gg,ax],e_)
s1=g('org');s2=g('org');s1.data.transform(Matrix.Rotation(pi/12,4,'Z'));s2.data.transform(Matrix.Rotation(pi,4,'X')@Matrix.Rotation(pi/12,4,'Z'))
pin=cyl(.075,1.16,'chrome','Z',bev=.01)
# ring gear on the left of the carrier
rg=bevel(40,.98,.26,rad(75),'teal',.42);rg.data.transform(Matrix.Rotation(pi/2,4,'Y'));xr=.98/math.tan(rad(75));rg.location.x=-.62
bl=[]
fr=ring(.40,.74,.08,'dark',96,.01,'X');fr.location.x=-.50;bl.append(fr)
for i in range(10):
    a=tau*i/10;c=cyl(.03,.06,'chrome','X',seg=6);c.location=(-.45,.62*math.cos(a),.62*math.sin(a));bl.append(c)
for s in(-1,1):
    b=box((.95,.26,.07),'dark',at=(-.03,0,s*.60),bev=.015);bl.append(b)
b=ring(.12,.32,.08,'dark',64,.01,'X');b.location.x=.52;bl.append(b)
for s in(-1,1):bl.append(box((.07,.2,.42),'dark',at=(.52,0,s*.44),bev=.012))
cg=join(bl);par([rg,cg,pin,s1,s2],car)
pn=bevel(10,.26,.24,rad(15),'steel',.02)
pn=lathe([(0,0),(.05,0),(.05,.1),(0,.1)]) if False else pn
# pinion with axis Y pointing at the ring gear
pn.data.transform(Matrix.Rotation(pi/2,4,'X'));pe=empty();ps=cyl(.11,1.5,'chrome','Y',bev=.01);pn.location=(0,0,0);par([pn,ps],pe);ps.location.y=-1.75
pe.location=(-.62,0,0)
WL=[]
for s,e_ in((-1,eL),(1,eR)):
    t=tyre(.98,.5,.68);w=rimw(.68,.46,6,'dark');o=join([t,w]);o.data.transform(Matrix.Rotation(s*pi/2,4,'Y'));o.location.x=s*1.62;o.parent=e_;WL.append(o)
    d=ring(.9,.96,.02,'gl',96,.003,'X');d.location.x=s*1.885;d.parent=e_;d.scale=(1,.78,.78)
    mk_=box((.02,.05,.2),'gl',at=(s*2.262,0,.83));
    bpy.data.objects.remove(mk_)
D={'turn':(240,120),'straight':(180,180),'slip':(360,0)}[mode]
for f in range(-1,n+1):
    u=f/n;key(car,f,rot=(rad(180*u),0,0));key(eL,f,rot=(rad(D[1]*u),0,0));key(eR,f,rot=(rad(D[0]*u),0,0));dl=(D[0]-D[1])/2
    key(s1,f,rot=(0,0,rad(dl*u)));key(s2,f,rot=(0,0,rad(dl*u)));key(pe,f,rot=(0,rad(-180*4*u),0))
S=sys.argv[1:] or['a','b']
if 'a' in S:cam((4.9,-6.6,5.0),(.05,-.1,-.25),50);shoot(f'diff_{mode}_a',n)
if 'b' in S:cam((1.35,-2.7,1.25),(-.03,0,.0),42,4,(0,-.3,0));shoot(f'diff_{mode}_b',n)
