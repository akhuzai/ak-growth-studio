import json,bpy,bmesh,math,random,os,sys,time
import numpy as np
from mathutils import Vector,Matrix,Euler,noise
pi=math.pi;tau=2*pi
def rad(d):return d*pi/180
SC=None;M={}
def reset(rim=(.25,.5,1),key=(1,.93,.85),bg=(.012,.014,.02),floor=None,back=4.5):
    global SC
    bpy.ops.wm.read_factory_settings(use_empty=True);M.clear();SC=bpy.context.scene;s=SC
    s.render.engine='CYCLES';c=s.cycles;c.device='CPU';c.samples=int(os.environ.get('SPP',8));c.use_adaptive_sampling=True;c.adaptive_threshold=.04
    c.use_denoising=True;c.denoiser='OPENIMAGEDENOISE';c.denoising_prefilter='FAST';c.denoising_quality='FAST';c.denoising_input_passes='RGB_ALBEDO_NORMAL';c.max_bounces=3;c.diffuse_bounces=2;c.glossy_bounces=4;c.transparent_max_bounces=8;c.volume_bounces=0;c.use_light_tree=False;c.volume_biased=True;c.volume_step_rate=3;c.volume_max_steps=24
    c.caustics_reflective=False;c.caustics_refractive=False;c.sample_clamp_indirect=4;c.sample_clamp_direct=12;s.render.use_persistent_data=True
    k=float(os.environ.get('RS',.75));s.render.resolution_x=int(720*k);s.render.resolution_y=int(1280*k)
    s.view_settings.view_transform='AgX';s.view_settings.look='AgX - Medium High Contrast';s.render.image_settings.file_format='JPEG';s.render.image_settings.quality=95
    s.render.use_motion_blur=True;s.render.motion_blur_shutter=.5
    w=bpy.data.worlds.new('w');s.world=w;w.use_nodes=True;w.node_tree.nodes['Background'].inputs[0].default_value=(*bg,1);w.node_tree.nodes['Background'].inputs[1].default_value=1.6
    mat('steel',(.62,.63,.65),1,.22);mat('dark',(.10,.105,.115),1,.33);mat('alu',(.72,.73,.75),1,.34,bump=.0);mat('cast',(.42,.43,.45),1,.5,bump=.25)
    mat('red',(.55,.015,.01),0,.5);mat('blue',(.01,.09,.5),0,.32,coat=.6);mat('yellow',(.85,.42,.0),0,.3,coat=.7);mat('brass',(.85,.55,.2),1,.25);mat('rubber',(.018,.018,.019),0,.62);mat('black',(.01,.01,.011),0,.25,coat=.5);mat('white',(.8,.8,.78),0,.35)
    mat('chrome',(.9,.9,.92),1,.07)
    mat('back',(.035,.04,.05),0,.7);mat('floor',(.03,.032,.037),0,.22)
    return key,rim,back,floor
def lights(st,c=(0,0,0),S=1.0,e=1.0):
    key,rim,back,floor=st;c=Vector(c)
    area(c+Vector((-2.6,-3.2,3.6))*S,c,2.6*S,420*S*S*e,key);area(c+Vector((3.4,1.4,1.8))*S,c,2.2*S,520*S*S*e,rim,1.0*S)
    area(c+Vector((2.4,-4,-.2))*S,c,1.2*S,70*S*S*e,(1,1,1),4*S);area(c+Vector((-3.2,1.6,.4))*S,c,1*S,260*S*S*e,rim,3.5*S)
    area(c+Vector((0,.6,4.6))*S,c,2.5*S,260*S*S*e,(1,1,1))
    b=box((90*S,.1,60*S),mt='back');b.location=c+Vector((0,back*S,0))
    area(c+Vector((0,back*S-1.2*S,-2*S)),c+Vector((0,back*S,.8*S)),2*S,130*S*S*e,rim)
    if floor is not None:
        f=box((30*S,30*S,.1),mt='floor');f.location=(c.x,c.y,floor-.05)
def area(p,t,size,W,col,size2=None):
    l=bpy.data.lights.new('a','AREA');l.energy=W;l.color=col;l.size=size
    if size2:l.shape='RECTANGLE';l.size_y=size2
    o=bpy.data.objects.new('a',l);SC.collection.objects.link(o);o.location=p;o.rotation_euler=(Vector(t)-Vector(p)).to_track_quat('-Z','Y').to_euler();return o
def mat(n,col,metal=0,rough=.4,emit=None,es=0,coat=0,bump=0,alpha=1):
    m=bpy.data.materials.new(n);m.use_nodes=True;b=m.node_tree.nodes['Principled BSDF'];i=b.inputs
    i['Base Color'].default_value=(*col,1);i['Metallic'].default_value=metal;i['Roughness'].default_value=rough;i['Coat Weight'].default_value=coat;i['Coat Roughness'].default_value=.06;i['Alpha'].default_value=alpha
    if emit:i['Emission Color'].default_value=(*emit,1);i['Emission Strength'].default_value=es
    if bump:
        nt=m.node_tree;t=nt.nodes.new('ShaderNodeTexNoise');t.inputs['Scale'].default_value=60;bp=nt.nodes.new('ShaderNodeBump');bp.inputs['Strength'].default_value=bump;bp.inputs['Distance'].default_value=.02;nt.links.new(t.outputs[0],bp.inputs['Height']);nt.links.new(bp.outputs[0],i['Normal'])
    M[n]=m;return m
def glow(n,col,es):
    m=bpy.data.materials.new(n);m.use_nodes=True;nt=m.node_tree;nt.nodes.clear();e=nt.nodes.new('ShaderNodeEmission');e.inputs[0].default_value=(*col,1);e.inputs[1].default_value=es;o=nt.nodes.new('ShaderNodeOutputMaterial');nt.links.new(e.outputs[0],o.inputs[0]);M[n]=m;return m
def setglow(n,col=None,es=None):
    e=next(x for x in M[n].node_tree.nodes if x.type=='EMISSION')
    if col:e.inputs[0].default_value=(*col,1)
    if es is not None:e.inputs[1].default_value=es
def mk(bm,mt='steel',smooth=40,bev=0,name='o'):
    bmesh.ops.recalc_face_normals(bm,faces=bm.faces);me=bpy.data.meshes.new(name);bm.to_mesh(me);bm.free();return wrap(me,mt,smooth,bev)
def wrap(me,mt,smooth=40,bev=0):
    o=bpy.data.objects.new(me.name,me);SC.collection.objects.link(o)
    if mt:me.materials.append(M[mt])
    if smooth:
        me.polygons.foreach_set('use_smooth',[True]*len(me.polygons));me.set_sharp_from_angle(angle=rad(smooth))
    if bev:
        b=o.modifiers.new('b','BEVEL');b.width=bev;b.segments=2;b.limit_method='ANGLE';b.angle_limit=rad(50);b.harden_normals=True
    return o
def loft(rings,closed_ends=True,loop=False):
    bm=bmesh.new();R=[[bm.verts.new(p) for p in r] for r in rings];n=len(R[0])
    pairs=list(zip(R,R[1:]))+([(R[-1],R[0])] if loop else [])
    for a,b in pairs:
        for i in range(n):bm.faces.new((a[i],a[(i+1)%n],b[(i+1)%n],b[i]))
    if closed_ends and not loop:bm.faces.new(R[0]);bm.faces.new(R[-1])
    return bm
def lathe(prof,a0=0,a1=tau,seg=72,mt='steel',smooth=35,bev=0):
    """closed profile [(r,z)] round Z"""
    full=abs(a1-a0-tau)<1e-6;n=seg if full else seg+1
    rings=[[(max(r,1e-4)*math.cos(a),max(r,1e-4)*math.sin(a),z) for r,z in prof] for a in [a0+(a1-a0)*i/seg for i in range(n)]]
    return mk(loft(rings,True,full),mt,smooth,bev)
def extr(poly,h,mt='steel',z=0,twist=0,layers=1,smooth=35,bev=0,scale=None):
    R=[]
    for k in range(layers+1):
        u=k/layers;a=twist*u;c,s=math.cos(a),math.sin(a);q=scale(u) if scale else 1
        R.append([((x*c-y*s)*q,(x*s+y*c)*q,z-h/2+h*u) for x,y in poly])
    return mk(loft(R),mt,smooth,bev)
def cyl(r,h,mt='steel',axis='Z',seg=48,bev=0):
    o=lathe([(0,-h/2),(r,-h/2),(r,h/2),(0,h/2)],seg=seg,mt=mt,bev=0) if not bev else lathe([(0,-h/2),(r-bev,-h/2),(r,-h/2+bev),(r,h/2-bev),(r-bev,h/2),(0,h/2)],seg=seg,mt=mt)
    if axis!='Z':o.data.transform(Matrix.Rotation(pi/2,4,'Y' if axis=='X' else 'X'))
    return o
def ring(r0,r1,h,mt='steel',seg=64,b=.012,axis='Z'):
    o=lathe([(r0,-h/2),(r1-b,-h/2),(r1,-h/2+b),(r1,h/2-b),(r1-b,h/2),(r0,h/2)],seg=seg,mt=mt)
    if axis!='Z':o.data.transform(Matrix.Rotation(pi/2,4,'Y' if axis=='X' else 'X'))
    return o
def box(sz,mt='steel',bev=0,at=(0,0,0)):
    bm=bmesh.new();bmesh.ops.create_cube(bm,size=1);bmesh.ops.scale(bm,vec=sz,verts=bm.verts);bmesh.ops.translate(bm,vec=at,verts=bm.verts);return mk(bm,mt,0 if not bev else 40,bev)
def ball(r,mt,sub=2):
    bm=bmesh.new();bmesh.ops.create_icosphere(bm,subdivisions=sub,radius=r);return mk(bm,mt,180)
def cat(P,n=8):
    P=[Vector(p) for p in P];Q=[2*P[0]-P[1]]+P+[2*P[-1]-P[-2]];o=[]
    for i in range(1,len(Q)-2):
        a,b,c,d=Q[i-1:i+3]
        for k in range(n):
            t=k/n;o.append(.5*((2*b)+(c-a)*t+(2*a-5*b+4*c-d)*t*t+(3*b-a-3*c+d)*t**3))
    return o+[P[-1]]
def tube(P,r,mt='steel',seg=16):
    P=[Vector(p) for p in P];R=[];up=None
    for i,p in enumerate(P):
        d=(P[min(i+1,len(P)-1)]-P[max(i-1,0)]).normalized()
        if up is None:up=d.orthogonal().normalized()
        up=(up-d*up.dot(d)).normalized();s=d.cross(up);rr=r(i/(len(P)-1)) if callable(r) else r
        R.append([p+rr*(math.cos(a)*up+math.sin(a)*s) for a in [tau*k/seg for k in range(seg)]])
    return mk(loft(R),mt,60)
def spring(R,h,turns,r,mt='steel'):
    N=int(turns*20);return tube([(R*math.cos(tau*turns*i/N),R*math.sin(tau*turns*i/N),h*i/N) for i in range(N+1)],r,mt,10)
def join(L):
    L=[o for o in L if o];bpy.ops.object.select_all(action='DESELECT')
    for o in L:o.select_set(True)
    bpy.context.view_layer.objects.active=L[0]
    for o in L:
        if o.modifiers:
            bpy.context.view_layer.objects.active=o
            for m in list(o.modifiers):bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.context.view_layer.objects.active=L[0];bpy.ops.object.join();return L[0]
def cut(o,L,keep=False):
    for c in L:
        m=o.modifiers.new('x','BOOLEAN');m.operation='DIFFERENCE';m.solver='EXACT';m.object=c
    bpy.context.view_layer.update();d=bpy.context.evaluated_depsgraph_get();me=bpy.data.meshes.new_from_object(o.evaluated_get(d));o.modifiers.clear();mt=o.data.materials[0];o.data=me;me.materials.clear();me.materials.append(mt)
    me.polygons.foreach_set('material_index',[0]*len(me.polygons));me.polygons.foreach_set('use_smooth',[True]*len(me.polygons));me.set_sharp_from_angle(angle=rad(35))
    if not keep:
        for c in L:bpy.data.objects.remove(c)
    return o
def section(o,mt,axis=1,v=0):
    o.data.materials.append(M[mt]);k=len(o.data.materials)-1
    for p in o.data.polygons:
        if abs(p.center[axis]-v)<1e-3 and abs(p.normal[axis])>.99:p.material_index=k
def gear(n,rp,w,mt='steel',bore=.1,twist=0,mod=None,flat=False,hub=True,web=0):
    m=mod or 2*rp/n;ro=rp+.95*m;rr=rp-1.15*m;P=[]
    for i in range(n):
        a=tau*i/n;p=tau/n
        for da,r in ((-.27,rr),(-.235,rp-.4*m),(-.17,rp+.45*m),(-.10,ro),(.10,ro),(.17,rp+.45*m),(.235,rp-.4*m),(.27,rr)):P.append((r*math.cos(a+da*p),r*math.sin(a+da*p)))
    o=extr(P,w,mt,twist=twist,layers=6 if twist else 1,smooth=30);L=[cyl(bore,w*2)]
    if web:
        for s in (-1,1):
            t=lathe([(bore*1.7,-web/2),(rr*.86,-web/2),(rr*.82,web/2),(bore*1.8,web/2)],seg=64);t.location.z=s*w/2;L.append(t)
    return cut(o,L)
def empty():
    o=bpy.data.objects.new('e',None);SC.collection.objects.link(o);return o
def par(L,p):
    for o in L:o.parent=p
def key(o,f,loc=None,rot=None,sc=None):
    if loc is not None:o.location=loc;o.keyframe_insert('location',frame=f)
    if rot is not None:o.rotation_euler=rot;o.keyframe_insert('rotation_euler',frame=f)
    if sc is not None:o.scale=(sc,)*3 if not hasattr(sc,'__len__') else sc;o.keyframe_insert('scale',frame=f)
def linear():
    for a in bpy.data.actions:
        for fc in (a.fcurves if hasattr(a,'fcurves') else [c for l in a.layers for st in l.strips for b in st.channelbags for c in b.fcurves]):
            for k in fc.keyframe_points:k.interpolation='LINEAR'
def cam(p,t,lens=60,fs=None,focus=None):
    c=bpy.data.cameras.new('c');o=bpy.data.objects.new('c',c);SC.collection.objects.link(o);o.location=p;o.rotation_euler=(Vector(t)-Vector(p)).to_track_quat('-Z','Y').to_euler();c.lens=lens;c.sensor_fit='VERTICAL';c.sensor_height=36
    if fs:c.dof.use_dof=True;c.dof.aperture_fstop=fs;c.dof.focus_distance=(Vector(focus or t)-Vector(p)).length
    SC.camera=o;return o
OUT='/home/claude/d3/out'
def shoot(name,n,cb=None):
    linear();t=os.environ.get('TEST');d=f'{OUT}/{"t_" if t else ""}{name}';os.makedirs(d,exist_ok=True);T=time.time()
    fr=[int(n*float(x)) for x in t.split(',')] if t else range(n)
    for f in fr:
        p=f'{d}/{f:04d}.jpg'
        if not t and os.path.exists(p):continue
        SC.frame_set(f)
        if cb:cb(f)
        for kk,vv in json.loads(os.environ.get('CY','{}')).items():
            o_=SC.render if kk[0]=='R' else SC.cycles;setattr(o_,kk[1:],vv)
        t1=time.time()
        SC.render.filepath=p;bpy.ops.render.render(write_still=True);print('  f',f,round(time.time()-t1,2),flush=True)
    print('SHOT',name,len(fr),round((time.time()-T)/len(fr),2),'s/frame',flush=True)
