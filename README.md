# NavCard PCB 设计与审板

面向 Codex 和嘉立创 EDA 专业版的中文 PCB Skill。可用于改板前梳理约束、比较摆件和走线、复核原理图与 PCB 的网络、检查制板资料。脚本也可单独运行。

**快速体验**　在解压后的 `navcard-pcb` 目录或仓库根目录用 Python 3.12 运行以下命令。示例完全离线，不需要安装 EDA 或加载真实硬件工程。

```powershell
python -B scripts/routes.py examples/scan/routes.json
python -B scripts/review.py --scan examples/scan --out ../pcb-demo-report
```

打开 `../pcb-demo-report/Review.html`，配套数据在 `results.json`。示例中两只虚构连接器共有 4 个有网端点，SCK 走线总长 10 mm、1 个换层孔，最近地孔距它 2 mm。报告会标记为合成示例。再次运行请换一个新的输出目录。

## 安装到 Codex

1. 在 [GitHub Releases](https://github.com/yagao1788-ui/navcard-pcb/releases) 下载 `navcard-pcb-v1.0.zip`。解压后得到 `navcard-pcb` 文件夹。
2. 将这个文件夹放入用户目录下的 `.agents/skills/`，确认路径为 `~/.agents/skills/navcard-pcb/SKILL.md`。Windows 对应 `%USERPROFILE%\.agents\skills\navcard-pcb\SKILL.md`。仅当前项目使用时，也可以放入项目根目录的 `.agents/skills/`。
3. 在 Codex 新会话中输入 `$navcard-pcb`。如未出现，重启 Codex 后再试。参见 [Codex 技能目录说明](https://developers.openai.com/codex/skills/)。

已有同名技能时，先对比本地改动，避免重复安装。使用 Git 的用户也可直接克隆 V1.0。

```powershell
git clone --branch v1.0 --depth 1 https://github.com/yagao1788-ui/navcard-pcb.git (Join-Path $HOME '.agents\skills\navcard-pcb')
```

**示例提问**

> 用 $navcard-pcb 只读审查这份原理图和 PCB，找出引脚不一致、局部回流和装配风险，逐项给出位置、证据和验证方法。

> 用 $navcard-pcb 优化共享 SPI。保留原版、板框、机械接口和射频走线，比较关键网络的线长、换层与相邻参考面，同时列出变差的指标。

## 工具与适用范围

| 任务 | 入口 | 输出与限制 |
|---|---|---|
| 电路和 PCB 改版 | [设计流程](references/design.md) | 约束、接口、供电和验证计划 |
| 局部摆件 | [placement.py](references/placement.md) | 搜索单器件的可行位置和朝向 |
| 局部布线 | [pathfinder.py](references/pathfinder.md) | 指定通道中的单层单网候选，需复核实际铜形与禁布区 |
| 电气估算 | [electrical.py](references/electrical.md) | 基于所给参数估算阻抗、压降和瞬态预算 |
| 专业版读写 | [eda.py](references/native.md) | 在新副本提取单 PCB 快照，显式提供已核对的方案后可试加单网直线 |
| 走线对照 | [routes.py](references/native.md#走线审查) | 线长、过孔、近邻并行、地孔距离和改版差异 |
| 快照审查 | [review.py](references/navcard.md) | 对照网表和已有检查记录，输出离线 HTML 与 JSON |
| 制板资料 | [release_check.py](references/release.md) | 按指定 CSV、TEL、CAM 和钻表约定核对装配清单及同批导出 |
| 参考面投影 | [planes.py](references/planes.md) | 仅匹配 NavCard RevD6 R7 历史归档，强制核对摘要与坐标 |

核心工具只依赖 Python 标准库。`eda.py` 还需本机嘉立创专业版，已在 Windows 客户端 4.1.128 验证。它只处理关闭的单 PCB `.eprj2` 工程，在离线或半离线模式下操作独立副本。审查时不传 `--try-plan`。完整的多层自动布线、阻抗仿真及工厂 DFM 均不在脚本自动完成的范围内。

通用快照评审使用 `--scan` 和 `--out`。`--board`、`--cam` 的联合模式以及 `--profile revd6` 有特定工程约束。新板需要核实自己的文件结构、坐标、层序与制造工艺。仓库不含原生硬件工程、真实生产文件、客户凭证或第三方源码归档。

## 更多离线示例和测试

```powershell
python -B scripts/placement.py examples/placement.json
python -B scripts/pathfinder.py examples/pathfinder.json
python -B scripts/electrical.py examples/electrical.json
python -B -m unittest discover -s scripts -p "test_*.py"
```

可选的参考面几何测试需要 Shapely 2 和 NumPy，在独立 Python 环境中运行 `python -m pip install -r requirements-planes.txt`。未安装时几何模块会跳过。两项真实归档测试仅在本地具备相应资料时运行。示例参数仅用于演示，制造前仍需原生 DRC、板厂工艺确认和实物验证。

[技能入口](SKILL.md) · [十项上游方法和版本记录](references/sources.md)

## 许可证

本项目采用 [MIT 许可证](LICENSE)。[参考资料](references/sources.md)中列出的第三方项目各自遵循原有许可。
