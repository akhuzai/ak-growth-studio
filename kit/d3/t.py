import bpy,time
s=bpy.context.scene; s.render.engine='CYCLES'; print(bpy.app.version_string)
s.cycles.samples=32; s.cycles.use_denoising=True; print('denoiser',s.cycles.denoiser)
s.render.resolution_x=720; s.render.resolution_y=1280; s.render.filepath='/tmp/t.png'
print([e.identifier for e in bpy.types.RenderSettings.bl_rna.properties['engine'].enum_items])
t=time.time(); bpy.ops.render.render(write_still=True); print('sec',time.time()-t)
