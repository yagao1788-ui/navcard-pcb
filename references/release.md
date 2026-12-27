# 原理图、PCB、装配与制板文件核对

适用于嘉立创 EDA 专业版导出的 NavCard 格式文件。只读运行，无需启动 EDA。命令假设当前目录是工程仓库根目录，`$skill` 指向含 `SKILL.md` 的技能目录，`$py` 是 Python 3.12 可执行文件路径。

```powershell
$board = Resolve-Path '.\board'
& $py -B "$skill\scripts\release_check.py" $board --export-dir .\Export
```

可以加 `--cam <拟核制板包.zip>` 检查手上的副本。为避免把旧版当成当前版，始终先用工程所在版本的清单。用 `--export-dir <目录>` 指定同批原始导出。默认四层，双层或更多铜层要传实际 `--layers N`。

## 如何判断结果

完成文件核对后，按[设计约束与终审项](signoff.md)复核实装配置、真实铜形和功能证据。按[过孔与焊盘](vias.md)另查钻带、阻焊、锡膏和盘中孔清单的一致性。缺少的实测或厂商签核单列待验证。

- 退出码 0 的 `consistent` 表示支持的文件之间相符。先读 `historical` 和 `not_verified`，再决定能否进入下一环节。既有 DRC 报告按原样归入历史记录，报告中的报错和警告仍需单独处理。文件一致性不证明电路正确、工艺通过或可量产。
- 退出码 1 的 `inconsistent` 表示发现差异、损坏或格式不适用。按 `errors` 的位号、引脚、网名和文件名定位。遇到重复端点先修正导出或源图。不要按网络名称批量替换来消除差异。
- 退出码 2 的 `incomplete` 表示关键输入缺失。错误和缺项并存时优先返回 1，同时读 `missing`。同一阶段遇到坏输入会提前停止，该阶段后续项目尚未核对。命令参数错误同样返回 2，错误写到标准错误流。

## 支持的目录与判据

| 输入 | 实际重算内容 |
|---|---|
| 板目录唯一的 `Import/<工程名>/Nets.csv`、`Parts.csv` | 每个 `位号.引脚` 所属网络，位号与封装、料号、型号、装配状态和正反面。拒绝重复位号或端点 |
| `Validation/sch.tel`、`pcb.tel` | 读取 EasyEDA 的 `$PACKAGES`、`$NETS` 与逗号续行，分别逐引脚和逐位号对照设计表。两个网表端点总数相等也可能存在接错 |
| `Validation/pad-centers.csv` | 对照有网焊盘与端点，按 NavCard 的正面 FRONT 对 GBL、背面 REAR 对 GTL 检查板面 |
| `Procurement/Board-BOM.csv`、`SMT-parts.csv`、`Do-not-fit.csv` | 按位号展开单板数量、LCSC、型号与封装，复核正反面分组。FIT 进入两张实装表，CONTACT 与 DNP 仅列入免装表。另对照本版设计要求检查关键免装位，即使多张表一致也要确认装配意图 |
| 制板包与 `CAM.json` | 比对制板包 SHA-256、内外铜层、板框、两面阻焊、锡膏、丝印，检查层名、单位、绘图及文件结束标记。核 PTH 与 NPTH 标志、数量，拒绝额外文件 |
| 同批原始导出目录 | 比对 `Review-CAM.zip` 与 `source` 摘要，逐字节核制板包中每个文件，对照唯一的同名 `.eprj2` 和 `Validation` 下两份 TEL、`checks.json` 的摘要。只验证副本相同，不能从该摘要推断导出过程无误 |
| 原始包内的 `FlyingProbeTesting.json` | 把 mil 换成 mm，对照器件和焊盘的位置及板面。坐标容差 0.001 mm 用于识别导出舍入差异。按焊盘集合比对网络分组，容许导出器将网络改名为 NET_n。无网焊盘各自独立计组，因此分组数可以高于有名网络数 |

在 NavCard 工程树中，脚本按 `02_Hardware/<阶段>/<板目录>` 定位 `06_Testing/DFM/<板目录>-JLC/CAM.json`，在 `build/<板目录小写>/*/Review-CAM.zip` 按摘要找同批导出。独立工程可把清单和制板包放到板目录内的 `CAM/`，再明确提供 `--export-dir`。若没有默认清单，也可随 `--cam` 指定的包放置清单。`CAM.json` 需含 `archive`、`source`、`dfm`、`files`、`plated`、`nonplated`。其中 source 是原始 CAM ZIP 的 SHA-256，dfm 是精简 ZIP 的 SHA-256。

## 适配与复核

该检查器支持本项目 UTF-8 表头、两面贴装、独立金属化与非金属化圆孔钻表、EasyEDA 的公制 Gerber 与固定文件命名。仅在这个约定中，Parts 的 `PCB_X_rear`、`-PCB_Y_rear` 与飞针导出的物理坐标对应。两种 ZIP 分别限制未压缩内容总量 128 MiB。新设计如使用不同朝向、槽孔、盲埋孔、合并钻表、单面工艺或工程格式，先核对导出方言与坐标基准，再调整解析器和测试夹具。不能靠改包名、改清单或填空文件获得一致结果。

飞针文件提供导出时的设计分组，实物通断和 Gerber 真实铜形状仍要另验。最终还应单独复核贴装厂坐标表、吸取中心、旋转与极性、专用封装和原理图警告。制板包与含工程和飞针数据的原始包分开保存。

方法参考 [EasyEDA 原理图审查](https://github.com/easyeda/easyeda-schematic-review-skill) 的逐项证据记录与 [PCB layout skill](https://github.com/studio-edul/pcb-layout-skill) 的多文件对照。这里的脚本直接处理上述本地格式。
