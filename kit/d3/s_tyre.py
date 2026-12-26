from parts import *
st=reset(rim=(.35,.6,1),bg=(.012,.014,.018));SC=bpy.context.scene;lights(st,(0,0,-.1),1.0,1.0)
R=1.0;W=.62;GZ=-.958;NP=40;n=int(os.environ.get('N',36))
SL=os.environ.get('K')=='slick';core=tyre(R if SL else R-.055,W,.68)
ribs=[(-.255,-.165,1),(-.135,-.055,-1),(-.025,.025,0),(.055,.135,1),(.165,.255,-1)]
B=[]
for i in range(0 if SL else NP):
    for a_,b_,sl in ribs:
        ga=.030 if sl else .012;seg=5;w=tau/NP
        r0=R-.05
        rr=[]
        for k in range(seg+1):
            u=k/seg;rg=[]
            for z,r in((a_,r0),(b_,r0),(b_,R),(a_,R)):
                sh=sl*(z-(a_+b_)/2)*.75;an=w*i+ga/2+(w-ga)*u+sh;rr_=r-(.018 if abs(z)>.24 and r>r0 else 0);rg.append((rr_*math.cos(an),rr_*math.sin(an),z))
            rr.append(rg)
        B.append(mk(loft(rr),'rubber',30))
T=join([core]+B);me=T.data
# finer mesh near the ground is not needed: clamp blocks
nv=len(me.vertices);co=np.empty(nv*3);me.vertices.foreach_get('co',co);co=co.reshape(-1,3)
co=np.stack([co[:,0],co[:,2],co[:,1]],1)   # wheel axis along Y, X-Z plane rolls
rm=rimw(.68,.5,10,'dark',.085);rm.data.transform(Matrix.Rotation(pi/2,4,'X'))
q=[]
cal=lathe([(.38,-.1),(.6,-.1),(.6,.1),(.38,.1)],rad(20),rad(75),20,'yellow',bev=.02);cal.data.transform(Matrix.Rotation(pi/2,4,'X'));cal.location.y=-.02
ds=ring(.2,.58,.05,'steel',96,.006,'Y');ds.location.y=0
# contact glow material
m=M['rubber'];nt=m.node_tree;b=nt.nodes['Principled BSDF'];g=nt.nodes.new('ShaderNodeNewGeometry');sx=nt.nodes.new('ShaderNodeSeparateXYZ');lt=nt.nodes.new('ShaderNodeMath');lt.operation='LESS_THAN';lt.inputs[1].default_value=GZ+.004;mu=nt.nodes.new('ShaderNodeMath');mu.operation='MULTIPLY';mu.inputs[1].default_value=0
nt.links.new(g.outputs['Position'],sx.inputs[0]);nt.links.new(sx.outputs['Z'],lt.inputs[0]);nt.links.new(lt.outputs[0],mu.inputs[0]);nt.links.new(mu.outputs[0],b.inputs['Emission Strength']);b.inputs['Emission Color'].default_value=(1,.10,.004,1)
road=box((16,14,.1),None,at=(0,-1,GZ-.05));rm_=mat('asph',(.035,.036,.04),0,.75);t=rm_.node_tree;tc=t.nodes.new('ShaderNodeTexCoord');vo=t.nodes.new('ShaderNodeTexVoronoi');vo.inputs['Scale'].default_value=32;mp=t.nodes.new('ShaderNodeMapping');bp=t.nodes.new('ShaderNodeBump');bp.inputs['Strength'].default_value=.7;bp.inputs['Distance'].default_value=.02
t.links.new(tc.outputs['Object'],mp.inputs[0]);t.links.new(mp.outputs[0],vo.inputs['Vector']);t.links.new(vo.outputs[0],bp.inputs['Height']);t.links.new(bp.outputs[0],t.nodes['Principled BSDF'].inputs['Normal']);road.data.materials.append(rm_)
def cb(f):
    a=tau/10*f/n;c,s=math.cos(a),math.sin(a);p=co.copy();x=co[:,0]*c+co[:,2]*s;z=-co[:,0]*s+co[:,2]*c
    under=np.clip(GZ-z,0,1);k=under>0
    near=np.clip(1-(z-GZ)/.35,0,1)*(z<0);y=co[:,1]*(1+.07*near**2)
    p[:,0]=x;p[:,1]=y;p[:,2]=np.maximum(z,GZ);me.vertices.foreach_set('co',p.astype('f').ravel());me.update()
    rm.rotation_euler=ds.rotation_euler=(0,a,0)
    mp.inputs['Location'].default_value=(a*.958,0,0)
SC.render.use_motion_blur=False
S=sys.argv[1:] or['a','b'];X='_slick' if SL else ''
if 'a' in S:cam((2.6,-4.9,.35),(-.05,0,-.12),50);shoot('tyre_a'+X,n,cb)
if 'c' in S:mu.inputs[1].default_value=5;cam((1.7,-2.5,-.35),(0,-.1,-.72),45,5,(0,-.3,-.9));shoot('tyre_c',n,cb)
road.hide_render=True
area((0,-1.5,-3.2),(0,0,-.9),2.5,55,(1,1,1));area((2.2,1.5,-2.0),(0,0,-.9),1,60,(.35,.6,1))
if 'b' in S:mu.inputs[1].default_value=1.5;cam((1.3,-2.6,-3.3),(0,0,-.55),50);shoot('tyre_b'+X,n,cb)
