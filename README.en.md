<p align="center"><a href="README.md">简体中文</a> &nbsp;·&nbsp; <strong>English</strong></p>

<h1 align="center">NavCard PCB Skill</h1>

<p align="center">PCB layout and design review for Codex and EasyEDA Pro</p>

<p align="center">
  <a href="https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip"><img src=".github/download-v1.1-en.svg" width="260" height="52" alt="Download NavCard PCB Skill V1.1 (ZIP)"></a>
</p>

<p align="center">
  <a href="#installation">Installation</a> · <a href="#example-prompts">Example prompts</a> · <a href="#offline-demo">Offline demo</a> · <a href="https://github.com/yagao1788-ui/navcard-pcb/releases/tag/v1.1">Release notes</a> · <a href="LICENSE">MIT license</a>
</p>

Ask Codex to compare schematic and PCB netlists, evaluate placement and routing options, or check fabrication and assembly files. To try it without a board or an EDA installation, run the [offline demo](#offline-demo) with Python 3.12.

Both language editions link to the same V1.1 package. The skill instructions, reference guides, and HTML report are in Chinese. The prompts below ask Codex to explain the findings in English.

## What’s new in V1.1

- **Via and pad checks** measure nominal hole edge clearance. With a matching geometry model, the report also flags off-center overlaps, tangencies, and possible solder mask or stencil opening conflicts.
- **Electrical estimates** compare the propagation delays of two paths and find sampled impedance peaks in a decoupling network.
- **Pre-fabrication review** identifies geometry omitted from the routing analysis and lists seven areas for manual checks, including assembled circuit behavior, antenna coexistence, and signal and power integrity.

## Installation

**1. Download and extract the ZIP**

Download [navcard-pcb-v1.1.zip](https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip). After extracting it, find the `navcard-pcb` folder that directly contains `SKILL.md`, `scripts/`, and `examples/`. A [SHA-256 checksum](https://github.com/yagao1788-ui/navcard-pcb/releases/download/v1.1/navcard-pcb-v1.1.zip.sha256) is available for this ZIP.

**2. Copy the folder into a Codex skills directory**

Choose one destination below. Create the directory if needed.

**Upgrading an existing installation?** Back up the old folder outside the skills directory, then put the complete new folder in its place. Restart Codex and run the [offline demo](#offline-demo). Look for the **过孔与焊盘** (Vias and pads) section in the report.

| Scope | Where to copy the `navcard-pcb` folder |
| --- | --- |
| Windows, current user | Paste `%USERPROFILE%\.agents\skills\` into the File Explorer address bar. |
| macOS or Linux, current user | `~/.agents/skills/` |
| This project only | `.agents/skills/` inside the project root |

**3. Open a new Codex session**

Type `$navcard-pcb` and select the skill. Try the [first example](#generate-your-first-review-report) below.

> [!TIP]
> If the skill is missing, check that the path ends in `.agents/skills/navcard-pcb/SKILL.md`. Some ZIP tools add an extra folder. Remove any duplicate folder level, then restart Codex. See the [Codex skills guide](https://developers.openai.com/codex/skills/) for details.

<details>
<summary>Install V1.1 with Git</summary>

Skip this step if you installed the ZIP.

**Windows PowerShell**

```powershell
git clone --branch v1.1 --depth 1 https://github.com/yagao1788-ui/navcard-pcb.git (Join-Path $HOME '.agents\skills\navcard-pcb')
```

**macOS / Linux**

```sh
git clone --branch v1.1 --depth 1 https://github.com/yagao1788-ui/navcard-pcb.git "$HOME/.agents/skills/navcard-pcb"
```

</details>

## Example prompts

### Generate your first review report

This example uses Python 3.12 and the synthetic board data included in the ZIP.

```text
Use $navcard-pcb to review examples/scan with examples/physical-model.json.
Compare the netlists, locate the SCK layer change, and find the nearest ground via.
Show where an off-center hole overlaps a pad and why matching centers alone would miss it.
Save the report in a new workspace folder. Give me the HTML path and a summary in English.
```

### Review your board without editing the original

Open the project folder in Codex and identify the board file. For a native `.eprj2` project, install the EasyEDA Pro desktop client (嘉立创 EDA 专业版) locally and close the project in the editor before starting.

```text
Use $navcard-pcb for a read-only review of this project.
Compare schematic and PCB pin connections, then check power routing and signal return paths.
Rank findings by impact. For each one, give the component or net, layer, location,
and a way to verify it. List missing inputs separately. Write the review in English.
```

### Check readiness for fabrication

```text
Use $navcard-pcb to review the final design and fabrication files from the same revision.
Check power-up paths against the fitted parts list, antenna type, and switching current loops.
Separate verified results, issues, pending checks, and inapplicable items with reasons.
Cite the evidence and identify process questions for the manufacturer. Respond in English.
```

### Compare two layout or routing options

```text
Use $navcard-pcb to propose two local changes to the shared SPI bus.
Keep the board outline, connectors, and RF area fixed. Leave the original files untouched.
Compare trace lengths, via counts, and return paths for SCK, MOSI, and MISO
against the original in a table. Explain the trade-offs in English before making any edits.
```

## Offline demo

You can run the scripts directly without Codex or EasyEDA Pro. Open a terminal in the extracted `navcard-pcb` folder and run the following command with Python 3.12. Use `python3` if that is the command on your system.

```sh
python -B scripts/review.py --scan examples/scan --physical-model examples/physical-model.json --out ../pcb-demo-report
```

Open `../pcb-demo-report/Review.html` in a browser. The same folder contains `results.json` for comparisons. Each run needs a new output path. Choose a directory that does not yet exist for `--out`.

| Report label | What to look for | Expected result |
| --- | --- | --- |
| 设计与导出 | Design and export checks | All four connected endpoints match between the schematic and PCB. |
| 过孔与焊盘 | Vias and pads | One off-center hole overlaps a pad. Comparing center coordinates alone would miss it. |
| 关键网络 | Key nets | SCK has 10 mm of trace and one via. |
| 换层位置 | Layer transitions | In snapshot coordinates, SCK changes layers at (4, 0) mm. The nearest ground via is at (4, 2) mm, 2 mm away. |

The 2 mm gap exceeds the demo's 1 mm screening threshold. On a real board, inspect the adjacent reference planes to assess the return path. **待复核** means **Review needed**. The demo uses synthetic check records and runs no live design rule check (DRC).

## Tools and limitations

The links in this table open the Chinese reference guides.

| Task | Guide | Scope |
| --- | --- | --- |
| Design and board revisions | [Design workflow](references/design.md) | Capture constraints, interfaces, power requirements, and a verification plan. |
| Component placement | [placement.py](references/placement.md) | Find feasible positions and orientations for one component. |
| Local routing | [pathfinder.py](references/pathfinder.md) | Find a candidate path for one net on one layer within a routing corridor. Check the actual copper and keepouts before applying it. |
| Electrical estimates | [electrical.py](references/electrical.md) | Estimate trace impedance, propagation skew, voltage drop, transient margins, and power distribution network impedance peaks. |
| Native project access | [eda.py](references/native.md) | Extract a snapshot from a separate copy of a single-board project. An explicitly supplied, reviewed plan can also be used to try a straight trace on one net. |
| Routing comparisons | [routes.py](references/native.md#走线审查) | Compare trace lengths, vias, parallel runs, ground via distances, and changes between revisions. |
| Vias and openings | [Via checks](references/vias.md) | `via_screen.py` computes hole edge clearances. With a matching model, `review.py` also flags pad overlaps, tangencies, and potential mask or paste conflicts. |
| Pre-fabrication review | [Review checklist](references/signoff.md) | Document verification conditions, evidence, margins, and open questions. |
| Snapshot review | [review.py](references/navcard.md) | Compare netlists and existing check records, then generate offline HTML and JSON reports. |
| Fabrication and assembly files | [release_check.py](references/release.md) | Cross-check the assembly list and exports from one revision using the documented CSV, TEL, CAM, and drill table formats. |
| Reference plane analysis | [planes.py](references/planes.md) | Check file hashes and coordinates for the specific NavCard RevD6 R7 archive. This tool only supports that archive. |

Core scripts use the Python standard library. Native project access via `eda.py` also requires the local EDA client. The tested configuration used the Chinese Windows client, version 4.1.128. The script works on an independent copy of a closed, single-board `.eprj2` project in offline or semi-offline mode. For a read-only review, omit `--try-plan`.

Use `--scan` and `--out` for a general snapshot review. The optional `--physical-model` input requires a through-hole model in the [documented format](references/vias.md) from the same revision. Verify flagged openings against the actual Gerbers, drill files, and stencil. The combined `--board` and `--cam` mode and the `--profile revd6` option rely on project-specific assumptions. For a different board, check its file structure, coordinate system, layer stack, and fabrication process.

The electrical models provide estimates. Verify results with field solvers and physical measurements as needed. The scripts do not provide full multilayer autorouting or a manufacturer’s design for manufacturability (DFM) review. The repository excludes native board projects, production files, customer credentials, and third-party source archives.

## More examples and tests

Run these commands from the same `navcard-pcb` folder. The first five print JSON for routing analysis, via checks, placement, local routing, and electrical estimates. The last command runs the unit tests.

```sh
python -B scripts/routes.py examples/scan/routes.json
python -B scripts/via_screen.py examples/scan/routes.json
python -B scripts/placement.py examples/placement.json
python -B scripts/pathfinder.py examples/pathfinder.json
python -B scripts/electrical.py examples/electrical.json
python -B -m unittest discover -s scripts -p "test_*.py"
```

Optional reference plane geometry tests require Shapely 2 and NumPy. To enable them, run `python -m pip install -r requirements-planes.txt` in a separate Python environment. The geometry tests are skipped when dependencies are missing. Two additional tests require the original archive files locally.

The sample parameters are for demonstration only. Before fabrication, run DRC in the EDA tool, confirm process limits with the manufacturer, and plan physical validation.

[Skill instructions](SKILL.md) · [Upstream projects and versions](references/sources.md)

## License

NavCard PCB Skill is available under the [MIT license](LICENSE). The [third-party projects](references/sources.md) retain their respective licenses.
