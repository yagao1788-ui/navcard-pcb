"""Read-only, mm-based trace and via statistics. No inference of plane continuity or circuit performance."""
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from zipfile import ZipFile, BadZipFile
import argparse, hashlib, json, math, re, sys

def need(test,msg):
    if not test: raise ValueError(msg)

def number(x):
    return type(x) in (float,int) and math.isfinite(x)

def pair(p):
    need(len(p)==2 and all(number(n) for n in p),'expected finite millimetre pair')
    return tuple(p)

def key(v):
    return tuple(round(x,5) for x in v)

def cam_xy(p,frame):
    x,y=p
    if frame=='eda-api-mm': return key((x-101.6,y+76.2))
    if frame=='revd6-front': return key((70-x,-y))
    raise ValueError('Unknown RevD6 coordinate frame')

def plated(text):
    """Strict subset emitted by EasyEDA 4.1 for R7. Explicit decimal points, absolute metric, one tool."""
    lines=text.strip().splitlines()
    need(lines and lines[0]==';TYPE=PLATED' and lines[-1]=='M30','expected complete PTH file')
    head=[s for s in lines if s and not s.startswith(';')]
    need(head[:7]==['M48','METRIC,LZ,0000.00000','T01C0.30000','%','G05','G90','T01'],
         'expected RevD6 metric 0.30 mm PTH format')
    hits=Counter()
    for line in head[7:-1]:
        m=re.fullmatch(r'X(-?\d+\.\d{1,5})Y(-?\d+\.\d{1,5})',line)
        need(m,'unsupported PTH command '+line[:40])
        hits[key(map(float,m.groups()))]+=1
    need(hits and max(hits.values())==1,'empty or duplicate PTH')
    return hits

def pth_audit(archive,frame,vias):
    with ZipFile(archive) as z:
        member='Drill_PTH_Through.DRL'
        need(z.namelist().count(member)==1 and z.getinfo(member).file_size<4_000_000,'PTH file missing/ambiguous/oversized')
        hits=plated(z.read(member).decode('ascii'))
    expected=Counter(cam_xy(p,frame) for n,p in vias)
    return {'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'positions_match':hits==expected,
            'diameter_mm':.30,'count':hits.total(),'missing':list((expected-hits).elements()),
            'extra':list((hits-expected).elements())}

def near_parallel(a,b,limit):
    n,l,w,p,q=a
    m,k,u,r,s=b
    if n==m or l!=k: return
    length=math.dist(p,q)
    if length<1e-6 or math.dist(r,s)<1e-6: return
    dx,dy=(q[0]-p[0])/length,(q[1]-p[1])/length
    def project(t):
        x,y=t[0]-p[0],t[1]-p[1]
        return dx*x+dy*y,dx*y-dy*x
    (lo,h),(hi,j)=sorted((project(r),project(s)))
    gap=abs(h)-(w+u)/2
    if abs(h-j)>.00001 or gap>limit+.00001: return
    start,end=max(lo,0),min(length,hi)
    if end-start<1e-5: return
    return dict(nets=[n,m],layer=l,edge_gap_mm=round(gap,4),parallel_mm=round(end-start,4),
                from_mm=key((p[0]+dx*start,p[1]+dy*start)),to_mm=key((p[0]+dx*end,p[1]+dy*end)))

def read(data,profile):
    need(isinstance(data,dict) and data.get('units','mm')=='mm','millimetre input required')
    frame=data.get('frame','revd6-front' if profile=='revd6' else 'input-mm')
    need(isinstance(data['tracks'],list) and data['tracks'] and isinstance(data['vias'],list),'missing tracks or vias')
    segments=[]
    vias=[]
    def name(n):
        need(isinstance(n,str) and n.strip(),'empty net')
        return n
    for t in data['tracks']:
        n,l,w,pts=name(t['net']),t['layer'],t['width'],list(map(pair,t['points']))
        need(number(w) and w>0 and type(l) is int and l>0 and len(pts)>=2,'invalid track')
        segments.extend((n,l,w,p,q) for p,q in zip(pts,pts[1:]))
    for n,x,y in data['vias']: vias.append((name(n),pair([x,y])))
    return frame,segments,vias

def audit(data,profile='generic',focus=None,via_mm=1.0,parallel_mm=.5,ground='GND',cam=None):
    need(all(number(v) and v>0 for v in (via_mm,parallel_mm)),'invalid thresholds')
    frame,segments,vias=read(data,profile)
    tracks=defaultdict(list)
    for s in segments: tracks[s[0]].append(s)
    holes=defaultdict(list)
    for n,p in vias: holes[n].append(p)
    nets=sorted(set(tracks)|set(holes))
    if not focus:
        focus=[n for n in nets if re.search(r'CLK|SCK|USB_|RF50|MOSI|MISO',n,re.I)] or [n for n in nets if n!=ground]
    counts=Counter()
    rows={}
    dup=[]
    for n in nets:
        length=0.
        off=0
        for _,l,w,p,q in tracks[n]:
            norm=(n,l,round(w,5),*sorted((key(p),key(q))))
            counts[norm]+=1
            if counts[norm]==2 or p==q: dup.append(norm)
            x,y=abs(q[0]-p[0]),abs(q[1]-p[1])
            length+=math.dist(p,q)
            off+=min(x,y,abs(x-y))>.00001
        rows[n]=dict(total_mm=round(length,5),segments=len(tracks[n]),vias=len(holes[n]),
                     widths_mm=sorted({round(s[2],5) for s in tracks[n]}),
                     layers=sorted({s[1] for s in tracks[n]}),non_45_segments=off)
    caps=[]
    if profile=='revd6':
        for c in data.get('components',[]):
            pads=c['pads']
            if re.fullmatch('C[0-9]+',str(c['ref'])) and len(pads)==2 and {p[1] for p in pads}=={ground,'3V3'}:
                caps.append((c['ref'],[pair(p[2:]) for p in pads]))
    screen=[]
    for n,p in vias:
        if n==ground or n not in focus: continue
        row=dict(net=n,xy_mm=p,nearest_ground_mm=None,beyond_screen=None)
        if profile=='revd6': row['cam_xy_mm']=cam_xy(p,frame)
        if holes[ground]:
            d,g=min((math.dist(p,g),g) for g in holes[ground])
            row.update(nearest_ground_mm=round(d,5),ground_xy_mm=g,beyond_screen=d>via_mm+1e-5)
        if caps:
            d,c=min((max(math.dist(p,pad) for pad in pp),ref) for ref,pp in caps)
            row.update(nearby_cap=c,farther_pad_mm=round(d,4))
        screen.append(row)
    parallels=[]
    for a,b in combinations(segments,2):
        if a[0] not in focus and b[0] not in focus: continue
        candidate=near_parallel(a,b,parallel_mm)
        if candidate: parallels.append(candidate)
    parallels.sort(key=lambda c:-c['parallel_mm'])
    need(cam is None or profile=='revd6','CAM needs --profile revd6 and known frame')
    return dict(frame=frame,profile=profile,units='mm',source_sha256=data.get('source_sha256'),
                segments=len(segments),vias=len(vias),nets=rows,focus=focus,
                absent_focus=[n for n in focus if n not in nets],ground_net=ground,via_screen_mm=via_mm,
                return_screen=screen,duplicate_or_zero=dup,parallel_gap_screen_mm=parallel_mm,
                longest_parallel_segments=parallels[:30],excluded_arcs=data.get('arcs'),excluded_unnamed_lines=data.get('noNet'),
                cam=pth_audit(cam,frame,vias) if cam else None,
                scope='几何初筛。网长是所有直线段之和，含分支。地孔和跨平面电容仅按几何距离定位，不能证明回路或阻抗。')

def compare(now,prior,tol=.001):
    a,b=now['nets'],prior['nets']
    delta={}
    for n in sorted(set(a)&set(b)):
        dl=round(a[n]['total_mm']-b[n]['total_mm'],5)
        dv=a[n]['vias']-b[n]['vias']
        if abs(dl)>tol or dv or any(a[n][k]!=b[n][k] for k in ('layers','widths_mm')):
            delta[n]=dict(total_delta_mm=dl,via_delta=dv,new=a[n],old=b[n])
    return dict(added=sorted(set(a)-set(b)),removed=sorted(set(b)-set(a)),changed=delta,
                note='当前减对照。仅比较总长度、过孔数、层集合和线宽集合，不能证明所有坐标相同。')

def run(path,other=None,**kwargs):
    def load(p): return json.loads(Path(p).read_bytes())
    r=audit(load(path),**kwargs)
    if other:
        r['comparison']=compare(r,audit(load(other),**{**kwargs,'cam':None}))
    return r

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('path',type=Path)
    p.add_argument('--profile',choices=['generic','revd6'],default='generic')
    p.add_argument('--cam',type=Path)
    p.add_argument('--other',type=Path)
    p.add_argument('--focus',nargs='+')
    p.add_argument('--ground',default='GND')
    p.add_argument('--via-mm',type=float,default=1.)
    p.add_argument('--parallel-mm',type=float,default=.5)
    sys.stdout.reconfigure(encoding='utf8')
    try:
        r=run(**vars(p.parse_args()))
        print(json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False))
        sys.exit(int(bool(r['absent_focus']) or bool(r['cam'] and not r['cam']['positions_match'])))
    except (ValueError,KeyError,TypeError,OSError,BadZipFile) as e:
        p.error(str(e))
