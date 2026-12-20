# 上游资料与使用范围

下面列出设计参考和本次调研所用的固定版本。仓库不包含第三方源码、下载归档或安装脚本，运行时无需访问这些上游项目。许可栏按调研时的顶层文件记录。

| 来源 | 版本 | 顶层许可 | 在本技能中的用法 |
|---|---|---|---|
| [staystrongluo-eng/lceda-layout-skill](https://github.com/staystrongluo-eng/lceda-layout-skill/blob/8ae211422cc296a98d94315be5f0fe1424819390/SKILL.md) | 8ae211422 | 未找到顶层 LICENSE | 地孔距离按网络列示，阈值可调，保留换层位置。几何筛查与电磁判断分开。 |
| [studio-edul/pcb-layout-skill](https://github.com/studio-edul/pcb-layout-skill/blob/62921624db3dffdb0afa097f6b270f68acde3c4d/skills/pcb-layout-design/SKILL.md) | 62921624d | MIT | 阻抗与供电分段估算、量化摆放距离、核对生产文件。电磁场求解未移植。 |
| [nengjiazhi-stack/jlc-pcb-layout-skill](https://github.com/nengjiazhi-stack/jlc-pcb-layout-skill/blob/b633962856c870414288d87383fccd080e18ee28/jlc-pcb-layout/SKILL.md) | b63396285 | MIT | 网长、异常角度、重复段与改版前后对比。项目规则优先于示例。 |
| [zhoushoujianwork/easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent/blob/add9e801a3351d8d56f85c3bb6a3749bca8f22c3/.agents/skills/easyeda-agent/SKILL.md) | add9e801a | MIT | 版图写入前后核对工程标识、对象、存盘与重开结果。使用本机原生接口。 |
| [aklofas/kicad-happy](https://github.com/aklofas/kicad-happy/blob/84dd153ff6bb4f9489d8d2d1876bdc94b338bda1/skills/emc/SKILL.md) | 84dd153ff | MIT | 按参考面连续性、换层、串扰、ESD 与供电噪声分开诊断。未接入 KiCad 后端。 |
| [v0id-byte/lceda-pcb-automation](https://github.com/v0id-byte/lceda-pcb-automation/blob/8edf100a2abbc4928f33e6a9d5257c7d7bd1c307/SKILL.md) | 8edf100a2 | MIT | 分离候选摆位、路径搜索、铺铜重建和独立生产复核。受支持的局部走线才生成候选。 |
| [zhbi98/pcb-layout-design](https://github.com/zhbi98/pcb-layout-design/blob/f316a68016443b4a43d8813d4ab1062eeff29243/SKILL.md) | f316a6801 | 未找到顶层 LICENSE | 结合结构、网类与叠层评审，局部改线要回查相邻网络与制造规则。 |
| [drandyhaas/KiCadRoutingTools](https://github.com/drandyhaas/KiCadRoutingTools/blob/c630261d53651f3d93b3f9a1195ac34b72a590c9/.claude/skills/plan-pcb-routing/SKILL.md) | c630261d5 | MIT | 规划扇出顺序，区别网络总线长与端到端路径，差分对按耦合区分析。未移植 KiCad 路由器。 |
| [easyeda/easyeda-eprj3-skill](https://github.com/easyeda/easyeda-eprj3-skill/blob/93c2598e19ca433f833a32ad727aaaf3543c37ac/SKILL.md) | 93c2598e1 | MIT | 显式几何及增量改板，区分 eprj2 与 eprj3，保留既有底层和铺铜。 |
| [easyeda/easyeda-schematic-review-skill](https://github.com/easyeda/easyeda-schematic-review-skill/blob/e025efc9dae1bd7018b4184426a0ee234ba2f811/SKILL.md) | e025efc9d | Apache-2.0 | 原理图基于引脚与网表举证，区分确定性冲突、待核对和器件手册要求。 |

许可列仅记录顶层文件。研究代码保留在本机，不随技能包分发。若需移植特定实现或分发素材，先核对各文件和第三方依赖的授权。上游示例数值不自动成为项目规则。
