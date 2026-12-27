<p align="center"><strong>简体中文</strong> &nbsp;·&nbsp; <a href="README.en.md">English</a></p>

<h1 align="center">NavCard PCB Skill</h1>

<p align="center">面向 Codex 和嘉立创 EDA 专业版的中文 PCB 设计与审板工具</p>

<p align="center">
  <a href="https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip"><img src=".github/download-v1.1.svg" width="260" height="52" alt="直接下载 NavCard PCB Skill V1.1 安装包（ZIP）"></a>
</p>

<p align="center">
  <a href="#安装教程">安装教程</a> · <a href="#使用示例">使用示例</a> · <a href="#离线体验">离线体验</a> · <a href="https://github.com/yagao1788-ui/navcard-pcb/releases/tag/v1.1">发行说明</a> · <a href="LICENSE">MIT 许可证</a>
</p>

让 Codex 核对原理图与 PCB 网表、比较布局走线方案，或在制板前检查交付资料。没有工程也能用 Python 3.12 运行[离线示例](#离线体验)。

## V1.1 新增功能

- **过孔与焊盘**　计算名义孔边净距。有配套轮廓模型时，可找出偏心孔、与焊盘相切的孔，以及需要复查的阻焊和锡膏开窗。
- **电气估算**　比较两条路径的传播时延，并估算去耦网络在指定频段内的阻抗峰值。
- **交付前复核**　报告标出未纳入走线统计的图元，并列出七类人工复核项，涵盖实装功能、天线共存、信号与电源完整性等。

## 安装教程

**1. 下载并解压**　点击 [navcard-pcb-v1.1.zip](https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip)，找到直接包含 `SKILL.md`、`scripts/` 和 `examples/` 的 `navcard-pcb` 文件夹。需要核对下载内容时，可一并下载 [SHA-256 校验文件](https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip.sha256)。

**2. 放入技能目录**　将整个 `navcard-pcb` 文件夹复制到下表中的一个位置。目录不存在时先创建。

**升级旧版**　先把原有技能文件夹备份到技能目录以外，再将新版完整文件夹放在原位置。重新打开 Codex，运行下面的离线示例确认能看到“过孔与焊盘”。

| 使用范围 | 将文件夹放入 |
| --- | --- |
| Windows 当前用户 | 在文件资源管理器地址栏输入 `%USERPROFILE%\.agents\skills\` |
| macOS 或 Linux 当前用户 | `~/.agents/skills/` |
| 仅当前项目 | 项目根目录下的 `.agents/skills/` |

**3. 在 Codex 中调用**　新建会话，输入 `$navcard-pcb` 并选择该技能。可以直接复制下方第一个示例。

> [!TIP]
> 如果找不到技能，检查安装路径是否为 `.agents/skills/navcard-pcb/SKILL.md`。解压工具有时会多套一层目录。修正后重启 Codex，或查看 [Codex 技能目录说明](https://developers.openai.com/codex/skills/)。

<details>
<summary>也可以用 Git 安装 V1.1</summary>

已用 ZIP 安装的用户可跳过此步。

**Windows PowerShell**

```powershell
git clone --branch v1.1 --depth 1 https://github.com/yagao1788-ui/navcard-pcb.git (Join-Path $HOME '.agents\skills\navcard-pcb')
```

**macOS / Linux**

```sh
git clone --branch v1.1 --depth 1 https://github.com/yagao1788-ui/navcard-pcb.git "$HOME/.agents/skills/navcard-pcb"
```

</details>

## 使用示例

### 第一次试用 · 生成审板报告

只需 Python 3.12 和随包示例，无需安装 EDA。将下面这段话发给 Codex。

```text
用 $navcard-pcb 审查自带的 examples/scan 和配套的 examples/physical-model.json。
检查网表、SCK 换层和最近地孔，找出偏心孔与焊盘相交的位置，说明为什么只比中心坐标会漏掉它。
将报告保存到当前工作区的新目录，并给出 HTML 文件路径。
```

### 审查自己的 PCB · 保留原工程

在 Codex 中打开工程所在目录，指定要审查的文件。读取原生 `.eprj2` 工程需要本机安装嘉立创 EDA 专业版，请先关闭该工程。

```text
用 $navcard-pcb 只读审查这份工程。核对原理图和 PCB 的引脚连接，检查电源走线与信号回流。
按影响程度列出问题，每项写明位号或网络、所在层、位置和复核方法。缺少的资料单独列出。
```

### 制板前终审 · 核实待办事项

```text
用 $navcard-pcb 复核最终版工程与同版制板资料。对照实装清单核查上电路径、天线类型和开关电源回路。
分别列出已验证项、发现的问题、待验证项和不适用的理由。注明证据来源，标出需要板厂确认的工艺。
```

### 优化布局与走线 · 比较改版前后

```text
用 $navcard-pcb 为共享 SPI 总线提出两种局部布局或走线方案，保留原版、板框、接口和射频区域。
用表格比较 SCK、MOSI、MISO 的线长、过孔数和回流路径，标出每个方案的代价。先给方案，暂不改板。
```

## 离线体验

也可以直接运行脚本。用终端进入解压后的 `navcard-pcb` 目录，使用 Python 3.12 执行以下命令。若系统使用 `python3`，请替换命令中的 `python`。

```sh
python -B scripts/review.py --scan examples/scan --physical-model examples/physical-model.json --out ../pcb-demo-report
```

打开与 `navcard-pcb` 同级的 `pcb-demo-report/Review.html`。同一目录中的 `results.json` 可用于后续对比。再次运行请给 `--out` 指定一个尚不存在的目录。

| 在报告里看什么 | 本例结果 |
| --- | --- |
| 设计与导出 | 原理图和 PCB 的 4 个有网端点一致 |
| 过孔与焊盘 | 1 个偏心孔与焊盘投影相交，仅比较中心坐标会漏掉它 |
| 关键网络 | SCK 总长 10 mm，经过 1 个过孔 |
| 换层位置 | 按快照坐标，SCK 在 (4, 0) mm 换层，距最近地孔 (4, 2) mm 有 2 mm |

这处地孔距离超过示例设定的 1 mm 初筛阈值。实际审板时，还要结合相邻参考面判断回流路径。报告里显示“待复核”是正常的，示例中的检查记录来自合成数据。

## 工具与适用范围

| 任务 | 入口 | 输出与限制 |
|---|---|---|
| 电路和 PCB 改版 | [设计流程](references/design.md) | 约束、接口、供电和验证计划 |
| 局部摆件 | [placement.py](references/placement.md) | 搜索单器件的可行位置和朝向 |
| 局部布线 | [pathfinder.py](references/pathfinder.md) | 指定通道中的单层单网候选，需复核实际铜形与禁布区 |
| 电气估算 | [electrical.py](references/electrical.md) | 估算走线阻抗、传播偏斜、压降、瞬态余量和电源阻抗峰值 |
| 专业版读写 | [eda.py](references/native.md) | 在新副本提取单 PCB 快照，显式提供已核对的方案后可试加单网直线 |
| 走线对照 | [routes.py](references/native.md#走线审查) | 线长、过孔、近邻并行、地孔距离和改版差异 |
| 过孔与开窗 | [过孔核查](references/vias.md) | `via_screen.py` 比较名义孔边距，`review.py` 可载入轮廓模型检查偏心相交、相切及开窗候选 |
| 交付前终审 | [终审清单](references/signoff.md) | 逐项记录验证条件、证据、余量和待办事项 |
| 快照审查 | [review.py](references/navcard.md) | 对照网表和已有检查记录，输出离线 HTML 与 JSON |
| 制板资料 | [release_check.py](references/release.md) | 按指定 CSV、TEL、CAM 和钻表约定核对装配清单及同批导出 |
| 参考面投影 | [planes.py](references/planes.md) | 仅匹配 NavCard RevD6 R7 历史归档，强制核对摘要与坐标 |

核心工具只依赖 Python 标准库。`eda.py` 还需本机嘉立创专业版，已在 Windows 客户端 4.1.128 验证。它只处理关闭的单 PCB `.eprj2` 工程，在离线或半离线模式下操作独立副本。审查时不传 `--try-plan`。电气估算使用简化模型，不能替代场求解、实测或板厂 DFM。脚本不提供整板多层自动布线。

通用快照评审使用 `--scan` 和 `--out`。可选的 `--physical-model` 只支持[规定格式](references/vias.md)的同版直通孔模型。请用实际 Gerber、钻表和钢网核实开窗候选。`--board`、`--cam` 的联合模式以及 `--profile revd6` 有特定工程约束。新板需要核实自己的文件结构、坐标、层序与制造工艺。仓库不含原生硬件工程、真实生产文件、客户凭证或第三方源码归档。

## 更多离线示例和测试

在同一目录依次运行走线分析、过孔筛查、摆件搜索、局部布线、电气估算和单元测试。前五条命令在终端输出 JSON。

```sh
python -B scripts/routes.py examples/scan/routes.json
python -B scripts/via_screen.py examples/scan/routes.json
python -B scripts/placement.py examples/placement.json
python -B scripts/pathfinder.py examples/pathfinder.json
python -B scripts/electrical.py examples/electrical.json
python -B -m unittest discover -s scripts -p "test_*.py"
```

可选的参考面几何测试需要 Shapely 2 和 NumPy，在独立 Python 环境中运行 `python -m pip install -r requirements-planes.txt`。未安装时几何模块会跳过。两项真实归档测试仅在本地具备相应资料时运行。示例参数仅用于演示，制造前仍需原生 DRC、板厂工艺确认和实物验证。

[技能入口](SKILL.md) · [十项上游方法和版本记录](references/sources.md)

## 许可证

本项目采用 [MIT 许可证](LICENSE)。[参考资料](references/sources.md)中列出的第三方项目各自遵循原有许可。
