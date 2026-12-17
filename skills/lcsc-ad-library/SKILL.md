---
name: lcsc-ad-library
description: 按立创商城/LCSC 的 C 编号下载器件或封装，默认经官方引擎转换后直接生成 AD SchLib、PcbLib，检查六面并清除 LCEDA／EasyEDA 凸标与凹刻、嵌入可用 STEP、清理机械层二维图形、设置规则阻焊并校验贴片锡膏开窗。用于获取和校验已有器件库，不用于新建符号、IPC 封装或整板设计。
---

# 立创器件官方 AD 导出

采用已验证的链路：**npnp Pro API 下载 → 官方网页旧协议升级 → 官方 Chameleon Altium 编码器**。不调用本机嘉立创 EDA，不经过 KiCad 或第三方 AD 编码器。

默认将“下载 Cxxxx 封装库”“下载器件”等请求执行到 AD 库交付：下载 Pro 原始数据和可用 STEP → 立即筛查三维标识 → 官方导出 SchDoc/PcbDoc → 通过 eda-agent 原生提取 `.SchLib`、`.PcbLib` → 删除 STEP 中的 LCEDA／EasyEDA 标识并嵌入清理模型 → 清理机械层二维图形 → 设置规则阻焊及普通顶层贴片端子的 Top Paste → 保存重开校验并打包。无需等待用户追加“生成 AD 库”。默认生成两份库；用户明确只要其中一种时按其范围执行。

**下载 STEP 后立即按 [三维标识清理](references/lceda-logo-cleanup.md) 处理。** 默认清除所有面的 LCEDA／EasyEDA 文字、云形图案、凸标和凹刻，无需追问。原件、修复候选及最终库反向提取件均检查六面和上下斜视，逐一查看面颜色与边界轮廓，单独放大底面。顶面已清、只剩一个实体或模板无命中均不能证明底面干净。保留原厂型号、方向点、结构和引脚。仅将经核验的模型用于交付和嵌入。若无法核验，保留原件并报告三维未完成，继续可完成的二维工作。用户明确只要原件或指定保留标识时尊重其要求。

读取并执行 [AD 原生提取、机械层清理、阻焊与锡膏验证](references/ad-library-extraction.md)。需要运行中的 AD 和桥接；脚本未响应时按参考文档尝试恢复。确实无法连接时保留已下载和转换的文件，明确 AD 库生成未完成，不把 SchDoc/PcbDoc 当作库或通过改扩展名交付。用户明确“仅下载原始数据、不转换/不生成库”时才使用 `--download-only`；明确只要文档时只执行官方导出。用户明确只要 JSON 或不需要 3D 时用 `--skip-3d`。

生成 PcbLib 时，优先通过常用 EDA-AGENT 桥接的 `lib_apply_pad_rules` 预检并处理两面阻焊与普通顶层贴片端子的 Top Paste。按参考文档识别特殊钢网设计，保留工艺意图。保存重开后核验真实开窗形状、规则来源和锡膏启用状态。将回读结果分别写入 `mask-shape-verification.json` 和 `paste-shape-verification.json`。无需生成临时桥接工程。

默认生成 AD 库及校验已有封装时，按 [封装与数据手册校验](references/datasheet-footprint-validation.md) 获取精确型号的原厂数据手册，核对最终文件中的焊盘尺寸、间距、编号、方向及符号引脚映射，并交付逐项报告。仅明确跳过库生成的原始下载/文档导出请求不连接 AD。源文件转换一致、模型哈希一致和库规则检查通过，均不代替数据手册校验；缺失数据或无法读取的项目明确标为未验证，仍交付已生成的可用库。

## 交付 SchLib 的 SVN 风格与参数

- 用户要求重新生成时，用空工作目录重新下载该 C 编号的原始数据和可用 STEP，并在新输出目录用 AD 原生提取两份库。SVN 库仅作为绘图参考，使用工作副本。
- 优先在用户的 SVN 元件库中选同类型、同脚数、同封装的符号，参照其图元、引脚长度与方向、引脚文字可见性，以及 Designator 和 Comment 的字体、颜色、位置。用目标器件的型号、数值及引脚映射替换参考器件的信息。例如 SMD5032 两脚晶振可参照 `Osc.SchLib` 的同封装晶振，使用 `X?`，Comment 显示目标频率。通过原厂资料核对目标编号和封装映射。
- 默认只保留一个自定义参数 `LC`，其值填写本次精确匹配的完整立创商城 C 编号（如 `C112573`）。先将目标数值写入内置 Comment，再按名称清理该符号其余导入参数，包括重复的 Value 和 SupplierPart。保留 Designator、Comment、目标型号、引脚和实际 PCB 模型链接。用户明确指定的额外字段一并保留。
- 保存并按完整路径重新打开最终 SchLib，回读参数、Comment、引脚和模型，确认库中只有目标器件，`LC` 与本次料号一致，符号引脚与最终 PcbLib 焊盘编号对应。运行库规则检查。若 Properties 面板折叠了参数，展开 Parameters 下的 Show More 查看 `LC`。

## 执行

1. 提取 C 编号，多个器件分别运行并使用不同输出目录。下载与模板筛查使用 Python 3.10+ 标准库，官方导出另需 Node.js 20+。三维检查需要 CAD 环境，详见清理参考。可通过工作区依赖工具发现可执行文件，勿硬编码其他聊天的安装路径。
2. 使用 `scripts/export_part.py`，指定新的输出目录和独立的工作目录。官方 JS、解析器与日志只缓存到工作目录，不安装到技能目录。
3. 默认脚本下载 STEP 后自动调用 `scripts/step_logo.py` 筛查并在工作目录生成匹配的候选，有 CAD 依赖时同步生成视图。查看日志中的 `STEP logo preflight` 目录，按清理参考复核并修复漏项。脚本退出后继续通过 eda-agent 执行库提取、已核验 STEP 内嵌、机械层清理、阻焊与锡膏校验。后续“生成 AD 库”可复用已下载的原始文件和官方导出；用户明确“重新生成”时遵循上面的重新下载约定。

```powershell
& <python> <skill-dir>/scripts/export_part.py --id C112573 --output <absolute-output-dir> --work-dir <absolute-work-dir> --node <node-executable>
```

- `--download-only`：只下载搜索响应、符号和封装原始 JSON 及可用 STEP 模型；不下载或运行转换引擎。
- `--source-dir <dir>`：显式复用之前的 Pro 原始数据。目录需有 `search-response.json` 和包含相应 UUID 的详情 JSON，支持本脚本生成的 `sources/` 目录。报告会标注已有数据，不称为本次新下载；默认 STEP 仍从接口获取，独立记录其来源状态。
- `--skip-3d`：仅在用户不需要模型或明确只要原始 JSON 时使用。默认随封装下载 STEP。
- `--reference-zip <zip>`：可选，与用户手动官方导出文件进行字节比较，区分完整相同与仅生成标识符不同。

保留接口响应原始字节。接口未给附件文件名时，按 `display_title`（缺失用 `title`）保存 JSON 并记录命名依据；器件文件使用相同的显示名称，不以 C 编号替换型号。保留官方编码器实际输出的文档文件名及内容，打包名为 `Altium_<器件名>_<日期>.zip`。

## 下载与官方引擎细节

接口调用顺序：

1. `GET https://pro.lceda.cn/api/szlcsc/eda/product/list?wd=<C编号>`，通过 `product_code` 或 `attributes[Supplier Part]` 精确匹配，不能盲取模糊搜索首项。
2. 从 `symbol.uuid`、`footprint.uuid` 取 UUID，缺失时查 `attributes.Symbol`、`attributes.Footprint`。
3. 分别 `GET https://pro.lceda.cn/api/components/<uuid>?uuid=<uuid>` 获取完整详情 JSON。

原始 Pro `dataStr` 可能为 `["DOCTYPE",...]` 旧版行协议，直接输入新版解码器可能得到“success=true”但图元为空的文档。脚本使用固定版本官方 UI 内的 `kga`/`Iga` 函数升级；通过 Acorn AST 提取所需官方模块，不运行浏览器启动代码，也不手写几何转换。

转换输入包装：符号、封装的 `canvas` 传入升级结果，`title` 使用其 `display_title`；器件自身 `title` 保留，搜索结果 `description` 作为器件 `Description` 属性传入。原始 JSON 不修改。解码器为 `easyeda-pro-2`，设置 `librariesPlacing=true`；编码器为 `altium`。官方引擎文件不修改。

脚本固定 UI 4.1.108 和 Chameleon 4.1.73，并校验 JS SHA256。Acorn 只用于语法解析，不参与 EDA 转换。版本与来源记录于 `provenance.json`。如固定资源不再可用或哈希变化，先检查实际官方模块接口，再有依据地更新脚本，不跳过哈希校验。

## 随封装下载 STEP

默认下载，包括 `--download-only` 模式。读取搜索结果 `attributes["3D Model"]` 作为模型组件 UUID，再请求上述组件详情接口，使用 `result.3d_model_uuid` 解析真实模型 UUID；详情正常返回但未提供映射时回退种子 UUID。

模型地址：`GET https://modules.lceda.cn/qAxj6KHrDKw4blvCG8QJPs7Y/<model_uuid>`。下载字节原样保存，检查 `ISO-10303-21;` 文件头和 `END-ISO-10303-21;` 结束标记，拒绝把错误页当作 STEP。

优先采用模型详情 `display_title`，缺失依次用器件 `3D Model Title`、模型 `title`、UUID；仅替换操作系统不支持的文件名字符并添加 `.step`。例如模型标题为 `OSC-SMD_L5.0-W3.2-H1.4` 时保留高度后缀，不以 C 编号或二维封装名覆盖。

原始 STEP 和 SchDoc/PcbDoc 一起进入中间导出包，最终库 ZIP 将该包和下载原件放在 `sources/`。`sources/model/model-detail.json` 保留原始详情，`model-download.json` 记录种子/真实 UUID、URL、文件名、大小、SHA256 和下载状态。无模型或下载失败时继续二维导出，明确报告 `missing`/`failed`，不将整个交付称为完整三维封装。网络受限时保存证据，不反复重试或绕过限制。

下载阶段保留 STEP 原件，筛查和修复在工作目录进行，不向官方 PcbDoc 注入 3D 实体。默认库阶段先检查并清理 LCEDA／EasyEDA 标识，再调用 `lib_link_3d_model` 嵌入 PcbLib，保存后反向提取，与实际嵌入的清理模型核对 SHA256；未发现标识时与原模型核对。分别记录原始和清理模型的哈希，不要求清理模型与原始下载哈希相同。下载文件完整性检查不等于模型尺寸、姿态或装配位置验证。

## 验证与交付

- 同时检查 CLI 日志的 `success: true` 和 ZIP 内文件，退出码 0 本身不能证明转换成功。
- `.schdoc` 必须包含实际引脚记录，`.pcbdoc` 必须包含实际焊盘记录；核对编号集合一致。多单元或特殊器件若触发此检查，检查原始分部和输出，不能删除校验来假定成功。
- 查看 `verification.json` 的图元数量、引脚/焊盘及可选手动包比较结果。未提供参考包时，不宣称与商城输出完全一致。
- 生成库或进行封装校验时，另交付 `datasheet-validation.json` 和可读的 `datasheet-validation.md`，注明数据手册来源、版本、页码、预期值、文件实测值和结论；保留 `verification.json` 作为转换校验，不混写两类结果。
- 官方中间输出为 Altium ASCII 文档，不要求 OLE 签名；最终 SchLib/PcbLib 由 AD 原生保存。程序解析校验不等于已在 AD 界面验证。
- 分别报告官方文档的 `embedded_3d_records` 与最终 PcbLib 的反向提取结果，不能把同目录 STEP 或外链信息描述为已嵌入。
- 默认交付原型号 SchLib、原封装名 PcbLib、可用 STEP、来源与校验报告，最终打包为 `Altium_Libraries_<器件名>_<日期>.zip`。保留原名 SchDoc/PcbDoc、原始响应和官方导出包用于追溯。缓存 JS、临时 PrjPcb、运行日志与备份留在 `work/`；临时提取工程不是下载到的官方工程。
- 机械层清理及后续修改后更新最终库 SHA256、图元回读、阻焊与锡膏回读、STEP 提取、库规则检查与相关报告，再重打 ZIP；旧截图需重拍或移除，避免把旧结果交付为当前状态。

## 网络与失败处理

使用普通 HTTP 请求（npnp/1.0.2 User-Agent），无须安装 npnp 或 Rust。遇到 HTTP 403/418、登录、验证码或其他限制，保存失败响应并报告，不反复请求同一受限接口，也不将旧标准版缓存冒充最新 Pro 数据。脚本不自动绕过访问限制。

## AD 使用范围

默认下载封装库已包含连接 AD、原生提取库、嵌入模型和清理校验。仅原始下载/官方文档转换阶段不需要 AD；用户明确不生成库时尊重该范围。不自动安装到全局库。
