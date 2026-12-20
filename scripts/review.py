"""Combine a local EDA scan with optional NavCard release evidence. No application launch or network."""
from pathlib import Path
from html import escape
import argparse, hashlib, json, sys
import routes
import release_check

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def load(p):
    return json.loads(p.read_bytes())

def netlist(p):
    return release_check.parse_tel(p.read_text(encoding="utf-8-sig"))

def verify_snapshot(data,pcb,tel,revd6):
    """Cross-check independent representations, including contradictory 'passed' summaries."""
    warnings=[]
    if (pcb.get('state')!='passed' or pcb.get('totalCount')!=0 or pcb.get('failedItems')!=0
            or pcb.get('violations')!=[] or any(g.get('count')!=0 for g in pcb.get('groups',[]))):
        warnings.append('原生 PCB DRC 未通过、明细矛盾或数据不完整')
    refs=[c['ref'] for c in data['components']]
    if len(set(refs))!=len(refs) or set(refs)!=set(tel[1]):
        warnings.append('PCB 网表与快照的位号不一致或重复')
    pins={}
    for c in data['components']:
        for pad in c['pads']:
            if not pad[1]: continue
            name=c['ref']+'.'+str(pad[0])
            if name in pins and pins[name]!=pad[1]: warnings.append('同号焊盘网络冲突 '+name)
            pins[name]=pad[1]
    release_check.compare('快照焊盘',tel[0],pins,warnings)
    other=({t['net'] for t in data['tracks']}|{v[0] for v in data['vias']})-set(tel[0].values())
    if other: warnings.append('有网铜线或过孔未在网表中找到 '+', '.join(sorted(other)))
    holes=data.get('holes',[])
    if len(holes)!=len(data['vias']) or not all(routes.number(x) and x>0 for x in holes):
        warnings.append('过孔直径记录缺失或不完整')
    elif revd6 and any(abs(x-.30)>.0005 for x in holes):
        warnings.append('过孔直径与 RevD6 的 0.30 mm 钻表不符')
    return warnings

def check(scan,board=None,cam=None,planes=False):
    scan=scan.resolve(strict=True)
    raw=scan/'routes.json'
    data=load(raw)
    log=load(scan/'checks.json')
    routes.need(data.get('frame')=='eda-api-mm' and data.get('units')=='mm','expected eda.py scan')
    routes.need(bool(board)==bool(cam),'provide both --board and --cam for NavCard RevD6')
    routes.need(not planes or cam,'--planes requires --board and --cam')
    problems=[]
    unverified=[]
    if data.get("example") or log.get("example"):
        unverified.append("合成示例，未运行真实 EDA 或 DRC，不能用于制板")
    if log.get('sch') is None:
        unverified.append('未取得单页原理图检查记录')
    elif log['sch']:
        problems.append('请处理原理图检查项')
    tel=netlist(scan/'pcb.tel')
    problems.extend(verify_snapshot(data,log['pcb'],tel,bool(board)))
    match=None
    if (scan/'sch.tel').is_file():
        match=netlist(scan/'sch.tel')==tel
        if not match: problems.append('原理图与 PCB 网表或封装不一致')
    else: unverified.append('缺少原理图网表')
    hashes={p.name:digest(p) for p in [raw,scan/'checks.json',scan/'pcb.tel',scan/'sch.tel'] if p.is_file()}
    rel=projection=None
    if board:
        routes.need(board.name.lower()=='revd6','--board requires the RevD6 folder. Use --scan alone for other projects.')
        sources=list(board.glob('*.eprj2'))
        routes.need(len(sources)==1 and digest(sources[0])==data['source_sha256'],'snapshot/source mismatch')
        for k in ['pcb.tel','sch.tel']:
            routes.need(netlist(scan/k)==netlist(board/'Validation'/k),'snapshot/archived netlist mismatch '+k)
        rel=release_check.audit(board,cam)
        if rel['status']!='consistent': problems.append('导出材料不全或不一致，详见 results.json')
        if planes:
            import planes as engine
            projection=engine.analyze(board,cam,raw,('SPI_CLK','SPI_MOSI','SPI_MISO','USB_DP','USB_DM','RF50'))
            if projection['centerlines']['differences']: problems.append('原生与导入的走线覆盖范围不同')
    else:
        unverified.append('当前使用快照审查，未校验原生工程文件及制板包')
    if not projection: unverified.append('本轮没有复核相邻参考面')
    metrics=routes.run(raw,other=board/'routes.json' if board else None,cam=cam,profile='revd6' if board else 'generic')
    if cam and not metrics['cam']['positions_match']: problems.append('镀孔坐标与工程不一致')
    if data.get('arcs'): unverified.append('存在弧线，线长统计未包含弧线')
    if metrics['duplicate_or_zero']: problems.append('检测到重复或零长度线段，详见 results.json')
    return dict(snapshot_hashes=hashes,input_dir=str(scan),checks=log,netlist_match=match,endpoint_count=len(tel[0]),
                native_holes_mm=sorted(set(data.get('holes',[]))),
                component_count=len(data['components']),problems=problems,unverified=unverified,
                routes=metrics,planes=projection,release=rel)

def table(headers,rows):
    def cells(tag,items):
        return ''.join(f'<{tag}>'+escape(str(x))+f'</{tag}>' for x in items)
    return '<div class="scroll"><table><thead><tr>'+cells('th',headers)+'</tr></thead><tbody>'+''.join(
        '<tr>'+cells('td',r)+'</tr>' for r in rows)+'</tbody></table></div>'

def render(out):
    r=out['routes']
    rel=out['release']
    pl=out['planes']
    log=out['checks']
    warnings=''.join('<li>'+escape(t)+'</li>' for t in out['problems']+out['unverified'])
    for item in log.get('sch') or []:
        refs=[p.get('name','').split('(')[0] for p in item.get('primitives',[])]
        warnings+='<li>'+escape(str(item.get('rule',''))+' · '+', '.join(refs))+'</li>'
    flag='待复核' if warnings else '已完成所选检查'
    title='NavCard · RevD6 R7' if pl else ('NavCard · RevD6' if rel else 'PCB 设计审查')
    head='''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PCB 设计审查</title><style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f3;color:#183434;font:15px/1.65 "Microsoft YaHei",sans-serif}
main{max-width:1060px;margin:auto;padding:32px 18px 56px}header,section{background:white;border:1px solid #dae6e3;padding:24px 28px;border-radius:15px;margin-bottom:16px}
header{background:#113c3b;color:#f6fffc}h1{font-size:32px;margin:8px 0 14px}h2{margin:0 0 7px;font-size:20px}
small{color:#9cd8cb;letter-spacing:1.5px}em{font-style:normal;color:#ffd99f;float:right}
p{color:#526a67;margin:8px 0 14px}.stats{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;color:#c0e1da}
b{display:block;font-size:27px;color:white}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;white-space:nowrap}
td,th{text-align:right;padding:9px 12px;border-bottom:1px solid #e3ebe7}td:first-child,th:first-child{text-align:left}
th{color:#406762;background:#edf5f1;font-size:13px}tbody tr:hover{background:#f4f9f6}li::marker{color:#bc7130}
details{margin:12px 0}summary{cursor:pointer;color:#17665d;font-weight:bold}code{display:block;overflow-wrap:anywhere;color:#536563}
@media(max-width:600px){.stats{grid-template-columns:1fr 1fr}header,section{padding:16px}h1{font-size:24px}em{float:none;display:block}}
</style></head><body><main>'''
    stats=[('PCB 违规',log['pcb'].get('totalCount','?')),('网表端点',out['endpoint_count']),('有网直线段',r['segments']),('过孔',r['vias'])]
    h=head+'<header><em>'+flag+'</em><small>HARDWARE / LOCAL REVIEW</small><h1>'+title+'</h1><div class="stats">'
    h+=''.join('<div><b>'+escape(str(v))+'</b>'+k+'</div>' for k,v in stats)+'</div></header>'
    if warnings: h+='<section><h2>需要复核</h2><ul>'+warnings+'</ul></section>'
    tel={True:'一致',False:'不一致',None:'未核对'}[out['netlist_match']]
    h+=f'<section><h2>设计与导出</h2><p>快照含 {out["component_count"]} 个器件。原理图与 PCB 的端点和封装{tel}。</p>'
    if rel:
        s=rel['summary']
        h+=table(['制板核对','实装位','焊盘','同批文件数','镀孔位置'],[[
            {'consistent':'资料一致','incomplete':'资料不全','inconsistent':'存在差异'}[rel['status']],
            s.get('assembly',{}).get('FIT','—'),s.get('pads','—'),s.get('original_files_matched','—'),
            '一致' if r['cam']['positions_match'] else '不同']])
        h+='<p>原生过孔孔径 '+escape(', '.join(map(str,out['native_holes_mm'])))+' mm，钻表 0.30 mm。文件一致性只覆盖导出数据。仍需核实板厂工艺、贴装方向与首件。</p>'
    h+='</section><section><h2>关键网络</h2><p>按有网直线段累加，含分支。不可作为端到端延时或差分偏斜。</p>'
    def lines(names):
        return table(['网络','总长 mm','过孔','层号','线宽 mm'],[
            (n,format(x['total_mm'],'.3f'),x['vias'],', '.join(map(str,x['layers'])),', '.join(map(str,x['widths_mm'])))
            for n in names if (x:=r['nets'].get(n))])
    h+=lines(r['focus'])+'<details><summary>查看全部走线网络</summary>'+lines(r['nets'])+'</details></section>'
    if pl:
        h+='<section><h2>参考层投影</h2><p>顶层相邻 GND，底层相邻 3V3。信号换层要检查电源与地之间的交流回流、去耦和实际层距。单独补地孔无法证明问题已解决。</p>'
        h+=table(['信号','布线层','相邻参考','投影长度 mm','缺铜 mm','孔邻域外缺铜 mm'],
            [(n,l,x['reference'],round(x['projected_mm'],3),round(x['missing_reference_mm'],3),round(x['outside_via_zones_mm'],3))
            for n,rows in pl['nets'].items() for l,x in rows.items()])
        h+='<p>先计算中心线投影落在参考铜区外的长度，再以孔心周围 0.56 mm 归类。反焊盘开口也计入，不能直接推断故障。</p></section>'
    if r['return_screen']:
        h+='<section><h2>换层位置</h2><p>最近地孔距离是几何筛选线索。坐标单位为 mm，优先显示 CAM 坐标。电容按两端焊盘的较远距离排序，需另查走线和装配。</p>'
        h+=table(['网络','X','Y','最近地孔 mm','最近候选电容','较远焊盘 mm'],[
            [x['net'],*x.get('cam_xy_mm',x['xy_mm']),round(x['nearest_ground_mm'],3) if x['nearest_ground_mm'] is not None else '未知',x.get('nearby_cap','—'),x.get('farther_pad_mm','—')]
            for x in sorted(r['return_screen'],key=lambda x:-(x['nearest_ground_mm'] or 0))])
        h+='</section>'
    if r['longest_parallel_segments']:
        h+='<section><h2>同层近平行段</h2><p>列出边缘间距不超过 0.5 mm 的最长 8 对异网平行直线。应结合信号功能和边沿判断，差分对可能是有意耦合。</p>'
        h+=table(['网络 A','网络 B','层号','间距 mm','平行长度 mm'],[[*x['nets'],x['layer'],x['edge_gap_mm'],x['parallel_mm']] for x in r['longest_parallel_segments'][:8]])+'</section>'
    if 'comparison' in r:
        cmp=r['comparison']
        h+='<section><h2>原生快照与导入记录的差异</h2><p>以原生值减去导入值。层、线宽或过孔变化也会列出。应以原生工程和本轮 CAM 核实最终几何。</p>'
        h+=table(['网络','原生 mm','导入 mm','累计长度差 mm','过孔差'],[(k,x['new']['total_mm'],x['old']['total_mm'],x['total_delta_mm'],x['via_delta']) for k,x in cmp['changed'].items()])
        if pl and (center:=pl.get('centerlines')):
            h+=f'<p>将同网、同层、同宽线段合并，按 {center["tolerance_mm"]} mm 容差双向复核 {center["groups"]} 组中心线。'
            h+=('覆盖范围有差异，见 results.json。' if center['differences'] else '未见覆盖范围差异。累计长度受重叠线段重复计数影响。')+'</p>'
        h+='<p>新增网络 '+escape(', '.join(cmp['added']) or '无')+'　移除网络 '+escape(', '.join(cmp['removed']) or '无')+'</p></section>'
    h+='<section><h2>证据与限制</h2><p>报告来自已采集的原生快照。未执行物理测量、阻抗验证或 EMC 认证。端点、文件差异与具体数值见同目录 results.json。</p>'
    h+='<code>工程 SHA-256　'+escape(str(r['source_sha256'] or '无源文件摘要'))+'</code>'
    if r['cam']: h+='<code>CAM SHA-256　'+escape(r['cam']['sha256'])+'</code>'
    return h+'</section></main></body></html>'

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--scan',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--board',type=Path)
    p.add_argument('--cam',type=Path)
    p.add_argument('--planes',action='store_true')
    args=p.parse_args()
    try:
        result=check(args.scan,args.board,args.cam,args.planes)
        page=render(result)
        args.out.mkdir(parents=True,exist_ok=False)
        (args.out/'results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf8')
        (args.out/'Review.html').write_text(page,encoding='utf8')
        print(args.out/'Review.html')
        if result['problems']:
            print('Review required: '+' / '.join(result['problems']),file=sys.stderr)
        sys.exit(int(bool(result['problems'])))
    except (OSError,KeyError,ValueError,TypeError,IndexError,routes.BadZipFile) as e:
        p.error(str(e))
