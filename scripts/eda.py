"""Local EasyEDA Pro 4.1 adapter. Inspect a fresh .eprj2 copy, optionally try an additive proposal there."""
import argparse
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time

READY = """
const env=eda.sys_Environment;
if (!env.isClient() || env.isOnlineMode() || !(env.isOfflineMode() || env.isHalfOfflineMode()))
  throw Error("local client mode required");
return await eda.dmt_Project.waitForReady(undefined,3000);
"""
ACTIVATE = """
const pcbs=await eda.dmt_Pcb.getAllPcbsInfo();
if (pcbs.length!==1) throw Error("Exactly one PCB required");
async function selectDoc(id){
 const tab=await eda.dmt_EditorControl.openDocument(id);
 if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error("Open failed");
}
await selectDoc(pcbs[0].uuid);
"""
SCAN = """
const mm=n=>{if(!Number.isFinite(n)) throw Error("Missing geometry"); return Number((n*.0254).toFixed(6))};
const tracks=[],vias=[],holes=[],components=[],pours=[];
let noNet=0;
for (const t of await eda.pcb_PrimitiveLine.getAll()){
 if (!t.net){noNet++;continue}
 tracks.push({net:t.net,layer:t.layer,width:mm(t.lineWidth),points:[[mm(t.startX),mm(t.startY)],[mm(t.endX),mm(t.endY)]]});
}
for(const v of await eda.pcb_PrimitiveVia.getAll()){
 if(!v.net) throw Error("Via with no net");
 vias.push([v.net,mm(v.x),mm(v.y)]);holes.push(mm(v.holeDiameter));
}
const C=eda.pcb_PrimitiveComponent;
for(const id of await C.getAllPrimitiveId()){
 const c=await C.get(id), pins=await C.getAllPinsByPrimitiveId(id);
 components.push({ref:c.designator,x:mm(c.x),y:mm(c.y),layer:c.layer,rotation:c.rotation,
    locked:c.primitiveLock,pads:(pins||[]).map(p=>[p.padNumber,p.net,mm(p.x),mm(p.y)])});
}
for (const p of await eda.pcb_PrimitivePour.getAll()) pours.push([p.layer,p.net]);
const arcs=(await eda.pcb_PrimitiveArc.getAllPrimitiveId()).length;
const pcb=await eda.pcb_Drc.checkDetailed({includeGroups:true});
const pcbNet=await eda.pcb_Net.getNetlist("Allegro");
const schs=await eda.dmt_Schematic.getAllSchematicPagesInfo();
let schNet=null,sch=null;
if(schs.length===1){
 await selectDoc(schs[0].uuid);
 schNet=await eda.sch_Netlist.getNetlist("Allegro");
 sch=await eda.sch_Drc.check(true,false,true);
}
return {tracks,vias,holes,components,pours,noNet,arcs,pcb,pcbNet,schNet,sch,schematicPages:schs.length};
"""
ADD = """
for(const t of plan){
 for(let i=1;i<t.points.length;i++){
   const [a,b]=t.points[i-1], [x,y]=t.points[i];
   const newLine=await eda.pcb_PrimitiveLine.create(t.net,t.layer,a/.0254,b/.0254,x/.0254,y/.0254,t.width/.0254,false);
   if(!newLine || newLine.net!==t.net)throw Error("Line creation failed");
 }
}
if((await eda.pcb_PrimitivePour.getAllPrimitiveId()).length)
 await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
if(await eda.pcb_Document.save()!==true)throw Error("Save failed");
return true;
"""
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def save(p,obj):
    with p.open('x',encoding='utf8') as f:
        json.dump(obj,f,indent=2,ensure_ascii=False,allow_nan=False)

def client(exe,folder):
    def call(*args,code=None):
        cmd=[str(exe),*args]
        if code is not None:
            cmd+=['--code-file','-']
        r=subprocess.run(cmd,input=code,encoding='utf8',cwd=folder,timeout=220,capture_output=True,
                         creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if not r.stdout.strip():
            raise RuntimeError('Empty EDA reply '+r.stderr[:300])
        data=json.loads(r.stdout)
        if r.returncode or data.get('ok') is not True:
            raise RuntimeError(str(data.get('error','EDA command failed'))[:500])
        return data['value']
    return call

@contextmanager
def session(call,p):
    if call('mode','query')['mode'] not in {'HALF_OFFLINE','OFFLINE'}:
        raise ValueError('Local desktop mode required')
    r=call('open','--headless','true','--path',p.as_posix())
    sid=r['sessionId']
    if not r.get('headless') or Path(r['path']).resolve()!=p:
        raise RuntimeError('Session identity mismatch. No edits or close attempted.')
    def invoke(code):
        return call('invoke','--session',sid,'--timeout','180000',code=code)
    try:
        for _ in range(10):
            if invoke(READY) is True: break
            time.sleep(.4)
        else: raise RuntimeError('Editor not ready')
        yield invoke
    finally:
        end=call('session','close','--session',sid,'--destroy','true')
        if end.get('status')!='closed' or end.get('sessionId')!=sid:
            raise RuntimeError('Verify closure of scratch session '+sid)

def scan(invoke,folder,digest):
    folder.mkdir()
    r=invoke(ACTIVATE+SCAN)
    if not r['pcbNet'] or not r['components'] or not r['pcb'].get('state'):
        raise ValueError('Incomplete snapshot')
    for doc in ('sch','pcb'):
        net=r.pop(doc+'Net')
        if net:
            (folder/(doc+'.tel')).write_bytes(net.encode('utf8'))
    snapshot={k:r.pop(k) for k in ('tracks','vias','holes','components','pours','noNet','arcs')}
    snapshot.update(source_sha256=digest,units='mm',frame='eda-api-mm')
    save(folder/'routes.json',snapshot)
    save(folder/'checks.json',r)
    return snapshot,r

def num(n):
    return type(n) in (float,int) and math.isfinite(n)

def proposal(plan,base):
    if not isinstance(plan,dict) or plan.get('status')!='candidate':
        raise ValueError('Expected a pathfinder candidate')
    if not isinstance(plan.get('source_sha256'),str) or plan['source_sha256'].lower()!=base['source_sha256'] or plan.get('frame')!='eda-api-mm':
        raise ValueError('Expected matching source_sha256 and frame=eda-api-mm')
    tracks=plan.get('tracks')
    if not isinstance(tracks,list) or not tracks or plan.get('vias')!=[]:
        raise ValueError('Only nonempty, additive, no-via proposals are supported')
    nets={p[1] for c in base['components'] for p in c['pads'] if p[1]}
    if len({t['net'] for t in tracks})!=1: raise ValueError('One net per proposal')
    for t in tracks:
        if t['net'] not in nets or type(t['layer']) is not int or t['layer'] not in (1,2):
            raise ValueError('Unknown net or unsupported layer')
        if not num(t['width']) or t['width']<=0 or not isinstance(t['points'],list) or len(t['points'])<2:
            raise ValueError('Invalid trace')
        for x,y in t['points']:
            if not num(x) or not num(y): raise ValueError('Invalid coordinate')
        for a,b in zip(t['points'],t['points'][1:]):
            if math.dist(a,b)<1e-6: raise ValueError('Degenerate line')
    if any(len(point)!=2 or not isinstance(point,list) for t in tracks for point in t['points']):
        raise ValueError('Expected coordinate lists')
    return [{k:t[k] for k in ('net','layer','width','points')} for t in tracks]

def segments(tracks):
    rows=Counter()
    for t in tracks:
        for a,b in zip(t['points'],t['points'][1:]):
            pts=tuple(sorted(tuple(round(x,4) for x in p) for p in [a,b]))
            rows[(t['net'],t['layer'],round(t['width'],4),pts)]+=1
    return rows

def inspect(src,out,exe,plan=None):
    src=src.resolve(strict=True)
    out=out.resolve()
    if not src.is_file() or src.suffix.lower()!='.eprj2' or any(Path(str(src)+s).exists() for s in ('-wal','-journal','-shm')):
        raise ValueError('Provide a closed, standalone .eprj2')
    digest=sha(src)
    out.mkdir(parents=True,exist_ok=False)
    scratch=out/src.name
    shutil.copyfile(src,scratch)
    if sha(scratch)!=digest: raise ValueError('Source changed during copy')
    call=client(exe,out)
    with session(call,scratch) as invoke:
        base,report=scan(invoke,out/'before',digest)
        if plan is not None:
            lines=proposal(plan,base)
            if invoke(ACTIVATE+'const plan='+json.dumps(lines,allow_nan=False)+';\n'+ADD) is not True:
                raise RuntimeError('Unconfirmed edit')
    checks={}
    if plan is not None:
        with session(call,scratch) as invoke:
            after,report=scan(invoke,out/'reopened',sha(scratch))
        checks['expected_copper_segments']=segments(base['tracks'])+segments(lines)==segments(after['tracks'])
        checks['other_geometry_unchanged']=all(base[k]==after[k] for k in ('components','vias','holes','pours','noNet','arcs'))
        checks['same_pcb_netlist']=(out/'before/pcb.tel').read_bytes()==(out/'reopened/pcb.tel').read_bytes()
    if sha(src)!=digest: raise RuntimeError('Source changed independently. Discard the result.')
    pcb=report['pcb']
    clean=(pcb['state']=='passed' and pcb.get('totalCount')==0 and pcb.get('failedItems')==0
           and pcb.get('violations')==[] and all(g.get('count')==0 for g in pcb.get('groups',[])))
    info=dict(workspace=str(out),source_sha256=digest,edited_copy=plan is not None,comparison=checks,
              pcb_drc=pcb['state'],pcb_items=pcb.get('totalCount'),schematic_review=report.get('sch')!=[],
              baseline_lines=len(base['tracks']),baseline_vias=len(base['vias']),skipped_arcs=base['arcs'],
              pours=base['pours'],original_unchanged=True)
    save(out/'session.json',info)
    print(json.dumps(info,ensure_ascii=False))
    return int(not(clean and all(checks.values())))

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path)
    p.add_argument('new_folder',type=Path)
    p.add_argument('--exe',type=Path,default=Path(os.getenv('ProgramFiles','C:/Program Files'))/'lceda-pro/lceda-pro.exe')
    p.add_argument('--try-plan',type=Path,help='Add named lines to the fresh copy only. Otherwise inspect only.')
    a=p.parse_args()
    sys.stdout.reconfigure(encoding='utf8')
    try:
        sys.exit(inspect(a.source,a.new_folder,a.exe.resolve(strict=True),
                         json.loads(a.try_plan.read_text('utf-8-sig')) if a.try_plan else None))
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,subprocess.SubprocessError) as e:
        sys.exit('EDA incomplete. Inspect scratch copy before retrying. '+str(e)[:550])
