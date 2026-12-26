from lib import *
def piston(R=.5,mt='alu'):
    r=R-.008;P=[(0,.30),(R*.55,.30),(R*.6,.33),(r-.02,.33),(r,.31)]
    for z in (.27,.21,.14):P+=[(r,z),(r-.035,z),(r-.035,z-.028),(r,z-.028)]
    P+=[(r,-.25),(r-.05,-.25),(r-.05,.02),(R*.5,.12),(0,.12)]
    b=lathe(P,mt=mt,seg=96);L=[b]
    for z in (.256,.196,.126):L.append(ring(r-.04,r+.004,.024,'dark',96,.003)) ;L[-1].location.z=z
    bb=[]
    for s in(-1,1):
        q=cyl(.13,.2,'alu','Y');q.location=(0,s*.27,0);L.append(q)
    w=cyl(.09,R*1.7,'chrome','Y');L.append(w)
    return join(L)
def rod(Ln=1.5,mt='steel'):
    a=ring(.105,.165,.16,mt,48,.012,'Y');b=ring(.2,.3,.18,mt,64,.012,'Y');b.location.z=-Ln
    H=[];z0,z1=-.13,-Ln+.25
    for sx,sy,t in((0,0,.05),(1,0,.14),(-1,0,.14)):
        w0=.10;w1=.17
        def X(u):return (w0+(w1-w0)*u)
        R=[]
        for u in(0,1):
            z=z0+(z1-z0)*u;x=X(u);c=sx*(x-.02);hw=.022 if sx else x-.02
            R.append([(c-hw,-t/2,z),(c+hw,-t/2,z),(c+hw,t/2,z),(c-hw,t/2,z)])
        H.append(mk(loft(R),mt,30,.006))
    bl=[]
    for s in(-1,1):
        q=cyl(.045,.34,'dark');q.location=(s*.265,0,-Ln);bl.append(q)
    return join([a,b]+H+bl)
def webpoly(r=.45,cw=.62):
    P=[]
    for i in range(9):a=rad(20+140*i/8);P.append((.27*math.cos(a),r+.27*math.sin(a)))
    P+=[(-.3,.12)]
    for i in range(13):a=rad(192+156*i/12);P.append((cw*math.cos(a),cw*math.sin(a)))
    P+=[(.3,.12)];return P
def web(r=.45,t=.16,mt='cast'):
    o=extr(webpoly(r),t,mt,smooth=30,bev=.02);o.data.transform(Matrix.Rotation(pi/2,4,'X'));return o   # throw up +Z, axis Y
def camlobe(b=.13,l=.16,w=.18,mt='steel'):
    P=[]
    for i in range(96):
        a=tau*i/96;d=abs((a-1.5*pi+pi)%tau-pi);r=b+lift(math.degrees(d),l);P.append((r*math.cos(a),r*math.sin(a)))
    o=extr(P,w,mt,smooth=50,bev=.006);o.data.transform(Matrix.Rotation(pi/2,4,'X'));return o  # nose down -Z, axis Y
def lift(d,l=.16):
    d=abs((d+180)%360-180);return l*math.cos(rad(d*1.5))**2 if d<60 else 0
def valve(mt='chrome',Ln=1.15,R=.19):
    return lathe([(0,0),(R-.01,0),(R,.012),(R,.03),(R-.035,.06),(R*.5,.1),(.05,.2),(.033,.32),(.033,Ln),(0,Ln)],seg=48,mt=mt,smooth=50)
def tyre(R=1.0,W=.62,rim=.68,mt='rubber'):
    h=W/2;return lathe([(rim,-h*.82),(rim+.05,-h*.95),(rim+.16,-h*1.02),(R-.09,-h*.98),(R-.03,-h*.9),(R,-h*.72),(R,h*.72),(R-.03,h*.9),(R-.09,h*.98),(rim+.16,h*1.02),(rim+.05,h*.95),(rim,h*.82)],seg=120,mt=mt,smooth=40)
def rimw(R=.68,W=.55,n=6,mt='dark',sp=.10):
    h=W/2;L=[lathe([(R-.03,-h),(R+.02,-h),(R+.02,-h+.04),(R-.05,-h+.1),(R-.05,h-.1),(R+.02,h-.04),(R+.02,h),(R-.03,h),(R-.09,h-.1),(R-.09,-h+.1)],seg=96,mt=mt)]
    L.append(cyl(.17,.16,mt,bev=.02));L[-1].location.z=h-.12
    for i in range(n):
        for s in(-1,1):
            a0=tau*i/n+s*.09;a1=tau*i/n+s*.17
            A=[];
            for u in(0,.5,1):
                r=.13+(R-.2)*u;a=a0+(a1-a0)*u;c=Vector((r*math.cos(a),r*math.sin(a),h-.12+.05*math.sin(u*pi)));t=Vector((-math.sin(a),math.cos(a),0))*(sp/2*(1-.25*u));A.append([c-t+Vector((0,0,-.05)),c+t+Vector((0,0,-.05)),c+t*.7+Vector((0,0,.045)),c-t*.7+Vector((0,0,.045))])
            L.append(mk(loft(A),mt,40,.008))
    for i in range(5):
        a=tau*i/5;q=cyl(.025,.06,'chrome',seg=6);q.location=(.1*math.cos(a),.1*math.sin(a),h-.03);L.append(q)
    return join(L)
