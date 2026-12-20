# 嘉立创专业版交接与试写

## 选择来源

- `.eprj2` 是专业版客户端保存的工程。仅在本机处理已关闭、无旁路日志的单 PCB 文件。不要直接改 SQLite。若工作中有未保存更改，用客户端另存副本再提取。首选用户指定的版次，不能据文件时间推断要覆盖谁。
- `.eprj3` 是目录工程。复制整个目录并保留资源与关联，核实当前客户端支持的增量工具。`eda.py` 仅接受 `.eprj2`，不能靠改扩展名或重建工程做转换。`.epro2` 归档、标准版导入 ZIP 和制板包各有用途。
- 参考 [官方工程格式](https://github.com/easyeda/easyeda-client-cli/blob/main/easyeda-format.md)、[命令行](https://github.com/easyeda/easyeda-client-cli)、[线段读取](https://prodocs.lceda.cn/en/api/reference/pro-api.pcb_primitiveline.getall.html) 与 [线段创建](https://prodocs.lceda.cn/cn/api/reference/pro-api.pcb_primitiveline.create.html)。客户端 API 有版本差异。脚本已针对 Windows 4.1.128 实测读取，其他版本先核实模式、数据形状和单位。

## 提取

以下例子使用技能入口中的 `$py` 和 `$skill`。输出位置每次新建。需要本机客户端处于离线或半离线模式，脚本不替用户切换模式或上传工程。

```powershell
$board = Resolve-Path '.\board'
$src = Join-Path $board 'example.eprj2'
$job = Join-Path $PWD ('build\pcb-' + [guid]::NewGuid())
& $py -B "$skill\scripts\eda.py" $src $job
```

客户端路径默认为 `C:\Program Files\lceda-pro\lceda-pro.exe`，其他安装位置传 `--exe`。脚本复制源文件，仅打开本次创建的无窗口副本，校验会话、文件路径和源哈希。输出目录已存在时拒绝覆盖。`before/routes.json` 包含有网名的直线、通孔中心、元件和焊盘中心、铺铜层与网名。`before/checks.json` 记录 DRC 与原理图检查，网表为 `pcb.tel` 与单页时的 `sch.tel`。多页工程需另行核对所有页面。查 `session.json` 确认运行完整，退出码 0 仅涵盖 PCB DRC 和本次启用的副本对比。原理图警告单列。若原生接口失败，保留本轮材料，核实会话关闭后在新目录重试。切勿在别的编辑窗口盲点保存。

## 试写局部直线

仅在任务包含实际设计或修改时使用。确定目标层和现有网络，查看焊盘真实外形、过孔环、其他铜区、机械禁布区和图元锁定状态。快照只列中心点，不能自行推导封装边界。选用 [走线候选](pathfinder.md)，将本次源文件的 `source_sha256` 和 `frame` 传给走线器。只接受 `status=candidate` 的输出。确认添加的线段有用途和合法接入点，不重复压在已有线上。4.1.128 的写入试验仅验证了一条 0.2 mm 测试线的增画、存盘和重开，未验证任意网络重布。

```powershell
$trial = Join-Path $PWD ('build\trial-' + [guid]::NewGuid())
& $py -B "$skill\scripts\eda.py" $src $trial --try-plan $plan
```

`$plan` 指向已复核的路径 JSON。仅接受同一源哈希、`eda-api-mm`、已存在的一个网络、外层直线、无过孔。输入均为 API 绝对坐标毫米值，脚本换回 mil。只对新副本增画，不能删除、移动、自动更换网络、设置规则或替代整板布线。若铺铜存在则重建，保存后销毁本次会话并重开，比较预期线段与实际线段、过孔和元件摘要、PCB 网表，重跑检查。自动合并、端点取整等也可能产生差异，逐个解释。异常副本不得进入发布流程。`reopened` 只代表重开后数据，源文件不变。未导出的图元不在比较范围。

## 走线审查

```powershell
& $py -B "$skill\scripts\routes.py" "$job\before\routes.json"
```

有上一版快照时可加 `--other <上一版快照路径>`。使用 `--focus` 指定项目中实际存在的网名。

通用输入可直接用 `routes.py snapshot.json`。最小格式 `{"tracks":[{"net":"A","layer":1,"width":0.2,"points":[[0,0],[1,1]]}],"vias":[["A",1,1]]}`。全程 mm，按同一坐标系计算。`--other` 比较网长总和、宽度、层集合、孔数和增删网名。`--via-mm 1` 和 `--parallel-mm 0.5` 是可换的几何筛选参数。平行筛查只看同层异网、近似平行的直线段对，列最长 30 对，不合并碎段。地孔网名可传 `--ground`。无同网地孔会报空值，不能视作满足。过孔不自带信号方向或回流路径。候选跨平面电容只按两焊盘到信号孔距离的较大值排序，未判断容值、走线、有效频段或是否装配。弧线与无网名图元不计入长度，对照 `excluded_arcs`、`excluded_unnamed_lines` 和实物铜层。

`--profile revd6` 仅在确认坐标定义时使用。RevD6 屏侧正视坐标转 CAM 为 `(70−x,−y)`，API 毫米坐标转 CAM 为 `(x−101.6,y+76.2)`。未声明 frame 的 RevD6 原始 routes.json 默认按屏侧坐标。传 `--cam` 时核对 R7 格式、单刀 0.30 mm 的全部 PTH 孔位与数量。核对坐标一致不推断孔网络、镀层或孔壁质量。缺指定网络或孔位不符返回 1，输入不能解析返回 2。版本间差异和几何提示要另外读结果。

平行段结果的 `from_mm` 和 `to_mm` 在第一条线的原始 frame 中，换层列表另给 CAM 坐标。联合评审另比对原生快照中每个孔的直径。R7 原生值为 0.29972 mm，钻表为 0.30000 mm，本工具按 0.001 mm 数值舍入的一半取 0.0005 mm 作为本版文件差异筛查阈值，不能用作实际加工公差。
