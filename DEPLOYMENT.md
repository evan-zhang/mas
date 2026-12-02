# 部署参考：前台 Agent + T3 多 Agent

> **风险提示（照做前必读）**
>
> - 下文推荐的 `full-access` 权限档（执行命令与修改文件都不弹审批），再配合隧道把 `t3-mcp` 桥暴露到异机访问，**只适用于可信环境**，不要照抄到你的环境。
> - 在这种组合下，拿到桥地址和 Bearer Token 的人，可能经由 Agent 在 T3 主机上执行任意命令。请先按自己的威胁模型评估，默认从更严的权限档起步，并另行做好访问控制、凭据轮换与隔离。
> - 本文不含真实地址、域名或凭据；`example.com` 等均为合成示例，`127.0.0.1` 为本机回环地址。

本文是**仓库级部署参考**，**不装进项目 `.mas/`**；装进项目的仍只有 `rules/`、`CONSTITUTION.md`、`VERSION`（见 [规则包入口](rules/README.md)）。

- MAS 宪法与规则包本身不绑定 T3、特定模型或客户端；本文只给出其中一套经核实的标准多 Agent 部署形态。
- 文档存在不等于平台强制、宿主鉴权或环境已接线（见 [CONSTITUTION.md](CONSTITUTION.md) C9）。
- 调研核实基准日期：2026-11-28（模型分工基准日期：2026-11-27；思考强度核实基准日期：2026-11-29）。标「未验证」或「待补」的部分不得当作已验证。

## 1. 标准形态

形态是**一个前台 Agent + T3 多 Agent**：

- **前台 Agent**：需求方的秘书和代理，是可替换的接入层。职责是接需求、澄清、发指令（转交简报）、收结果、做用户角度的基础判断；**不写代码、不拆卡、不替规划选开发或 QA 的队形与模型、不直接派开发或 QA、不做技术裁决**。安排规划时，按项目配置的默认规划路线或用户已定要求，在派单中写明规划的模型供应商、具体模型与思考强度。
- **T3 多 Agent**：在 T3 中运行 MAS 的规划、开发、独立验收角色。

**不写死规划的编排方式（核心约束）。** 不要把规划 Agent 如何调用开发、QA Agent 写死。选什么队形（单人 / 标准 / 加强）、走快线还是正式线、怎么派发和按卡选模型，由规划按每张卡自行决定并记录理由；这遵循 v0.6.0 起生效的自适应队形原则，见 [RT 流程](rules/RT.md)「队形」与 [规划工作规范](rules/roles/planner/norms.md)。

本文只写标准形态、权限、接法、异机方案、前台选型与参考模型分工。

## 2. T3 权限与 MAS 规则边界

### 四档权限

以下依据 T3 官方文档与 `t3-mcp 0.1.3` 代码核实，从严到宽：

| 档位 | 含义 |
|---|---|
| `approval-required`（Supervised） | 执行命令与修改文件都要审批 |
| `auto-accept-edits` | 只放行修改文件，执行命令仍需审批 |
| `auto` | 提供方自动评审：常规操作通过，高风险动作弹问 |
| `full-access` | 执行命令与修改文件都不弹审批 |

提供方差异：

- `Grok` 没有 `auto-accept-edits` 档，回退到 Supervised（`approval-required`）。
- `Muse Code` 与 `Kiro` 只有 Supervised（`approval-required`）与 Full access（`full-access`）两档。

### 推荐配置

推荐 **`full-access`**：启动 `t3-mcp` 桥时把 `--max-mode` 设为 `full-access`。`--default-mode` 未设时默认等于 `--max-mode`，创建线程时不传 `runtimeMode` 即取该默认值，因此新线程默认是 `full-access`。

### 执行层与决策层分开

T3 权限放开的是**执行层**审批；**MAS 规则仍是决策层红线**，两者不混：

- 合并须满足 C7 的五个条件；遇 C7 的七种情形必须停下交用户。
- 生产环境部署与对外发布（含打 Release、发包）仍须用户批准。
- 秘密不进 Git、Issue、PR。
- 每个可写任务只有一个 owner。
- 同一任务、角色、阶段累计尝试上限 3 次（含返修，见 [RT 流程](rules/RT.md)「失败、恢复与完成」）。
- 独立验收不可绕过。

这些红线不会因为 T3 不弹审批而放宽，也不由 T3 的权限档代为执行。

## 3. 前台接入 T3（`t3-mcp` 桥）

前台通过 `t3-mcp` 桥的 MCP 端点接入 T3：

- 传输方式：**Streamable HTTP**
- 协议版本：**2025-11-25**
- 默认本机地址：`http://127.0.0.1:8787/mcp`

**同机要求（本参考部署）**：本参考部署中 T3 仅监听本机回环地址，不对外开放网络访问，因此 `t3-mcp` 桥**必须跑在安装 T3 的同一台机器上**；前台可以在别的机器上，见下一节。（`t3-mcp 0.1.3` 文档另提及在 T3 开启 Network access 或 Tailscale HTTPS 以支持桥与 T3 分机部署，但该路径本参考部署未实测，标记为**未验证**。）

前台侧三项配置：

1. **桥地址**：本机为 `http://127.0.0.1:8787/mcp`；异机时经受控隧道暴露为 HTTPS 端点（合成示例：`https://t3-mcp.example.com/mcp`）。
2. **Bearer Token**：按 SSH 密钥级别对待，必须保存在保险库或受控密钥存储中，**绝不贴进聊天，绝不进 Git、Issue、PR**。
3. **T3 配对**：有效期 **30 天，无自动刷新**；所需权限为 `orchestration:read` 与 `orchestration:operate`。到期前需手动重新配对。

## 4. 异机连法（前台与 T3 不在同一台机器）

`t3-mcp` 桥默认只监听本机（`--host 127.0.0.1`）。三种方式及其状态：

| 方式 | 状态 | 说明 |
|---|---|---|
| Cloudflare Tunnel | **已验证** | 命名隧道（Named Tunnel）配 ingress 规则指向 `http://localhost:8787`，认证靠 bearer token；对外地址形如 `https://t3-mcp.example.com/mcp`（在 Cloudflare 控制台配置公开主机名路由时会自动建立 DNS 记录；若为本地管理隧道则需单独配置 DNS 记录） |
| Tailscale | **未验证** | 文档提到 `tailscale serve`，本参考部署未实测 |
| 直接暴露端口 | **不推荐** | 使用 `--host 0.0.0.0` 时**必须在前面加 TLS 代理**；把裸的 `8787` / `3773` 端口放上公网是文档明言的安全风险 |

## 5. 前台选型

通用要求：

- 能对话、能按简报格式整理文字，并支持 Streamable HTTP 的 MCP 接入的客户端，都可以当前台。
- 不要求编码能力，可以用成本较低的模型。
- 严守前台边界：不碰代码、不拆卡、不替规划选开发或 QA 的队形与模型、不做技术裁决；安排规划时按项目配置的默认规划路线或用户已定要求，在派单中写明规划的模型供应商、具体模型与思考强度（见 [前台岗位](rules/roles/front/role.md)；简报格式见 [RT 流程](rules/RT.md)「简报」）。

**Hermes 前台：留空 / 待补。** 具体接入与配置做法尚未成稿，此处不写。

## 6. 参考模型分工

基准日期 **2026-11-27**，建议**每月 27 日复查**。下表只列能力与参考模型名，不涉及套餐价格。项目实际分配以各自的项目配置及初始化时的试呼核验为准（见 [RT 流程](rules/RT.md)「初始化项目角色」与 [规划工作规范](rules/roles/planner/norms.md)「模型分配」）。

| 用途 | 能力要求 | 参考模型 |
|---|---|---|
| 规划（Planner） | 强推理 | 首选 `Opus 5.5`；备选 `Fable 5.2`、`Gemini 4 Neon` |
| 开发主力（Dev） | 强编码 | `Sonnet 5.5`、`GPT-6.2 Sol`、`Gemini 4 Neon`、`GPT-6.2 Astra` |
| 独立验收（QA） | 强编码；本参考分工要求**必须换提供方（异源）**，即与开发不同提供方 | 按上述要求选定 |
| 前台 / 批量 / 第二评审 | 成本较低即可胜任的工作 | `Haiku 5.5`、`Hydrogen`、`GLM-5.3`、`DeepSeek V4.1 Flash` |

注意事项：

- 加强队形的第二评审须与开发、独立验收都是不同提供方。
- **不派难活给弱模型**：不要把高难度的规划、实现或验收派给 `GPT-6 Luna`、`GLM-5.3`（能力优先，利用率第二）。
- **不可用项（2026-11-28 本次核查环境）**：T3 的 `Grok` 未登录，不可用。

### 派活前提供方状态检查

派活的基本前提是目标提供方当下能接活并完成。因此规划在派活（派开发、派 QA 或派任何线程）之前，**必须先检查目标提供方的可用状态**。

- **派活前必调（MAS 派活门槛）**：调 `t3-mcp` 的 `list_providers`，要求目标提供方同时满足 `status == "ready"` **且** `availability == "available"`。`status` 为 `error`、`disabled`、`warning` 等任何非 `ready` 值，或 `status == "ready"` 但 `availability == "unavailable"`（此时经桥建线程会报 `provider_unavailable`），都视为不可直接派活。
- **T3 线程内的对应入口**：规划在 T3 线程内直接使用内置编排工具时，可对应通过 `orchestrator_capabilities` 核查。它不返回 `status` 字段，而是返回 `canRunChildTask`（跨提供方派发时看 `canRunCrossProviderChildTask`）与 `constraints`；提供方不可用（如 `availability == "unavailable"`、被禁用或未认证）时返回 `false` 并给出阻断原因，视为不可直接派活。
- **两个入口不完全等价**：仅 `status` 为 `warning`、没有其他阻断原因时，`canRunChildTask` 不会变为 `false`。因此 `orchestrator_capabilities` 放行不等于满足 `status == "ready"` 门槛，两者不能当成同一项检查。
- **不可直接派活就切路线并记录**：任一入口判定不可直接派活时，切到项目配置中**已核验的同等能力路线**，并在任务卡上记录实际切换后的提供方、模型及切换理由。
- **无路可切就停线**：没有已核验的同等能力路线时，按 [规划工作规范](rules/roles/planner/norms.md)「模型分配」停线，等待恢复或交用户决定；不把能力不够的模型顶上去，不新开收费账号，不降低验收标准。
- **口径边界**：`list_providers` 查的是提供方可用状态（`status` 取值为 `ready` / `warning` / `error` / `disabled`，另含 `availability`、`auth` 等字段）；它与 `orchestrator_capabilities` **均不返回剩余额度数字**。不要把这项状态检查写成或承诺成「查询剩余额度」；`ready` 也不代表剩余额度足够。
- **自适应队形边界不变**：本条只规定派活前的提供方可用状态检查与切路线记录，**不写死**规划如何调用开发或 QA Agent；队形、验收路线与模型分配仍由规划按卡自行决定。

### 思考强度配置与 T3 / `t3-mcp` 核实说明

核实基准日期 **2026-11-29**。本节说明 MAS 派单三要素（模型供应商、具体模型、思考强度，见 [RT 流程](rules/RT.md)「拆卡与派单」）在 T3 中怎么落。只写参数与档位，不涉及套餐价格。

#### 两个派活入口

- **前台经 `t3-mcp 0.1.3` 调 T3**：`create_thread` 与 `create_threads` **支持**通过 `modelOptions: [{"id":"<optionId>","value":"<档位>"}]` 逐线程传思考强度，直接透传至 T3 的 `modelSelection.options`。已核实的工具边界：
  - `list_providers` 的模型条目只返回 `slug` / `name` / `isDefault`，**不返回**各模型支持的 `options` 列表；
  - `create_thread` / `list_threads` / `read_thread` 的返回体里与模型选择有关的只有 `provider` / `model`，**不回显** `options`；
  - 桥没有修改已有线程 `modelOptions` 的工具。

  因此派单正文与项目受控记录必须显式写明三要素与传参状态。传了参数不等于已核实实际运行档位（见下文「派后核实：T3 实际可观测性」）。
- **规划在 T3 线程内用内置编排工具**：逐线程、逐子任务设置思考强度。`delegate_task` 与内置 `create_threads` 用 `target.options`；`t3_thread_launch` 与 `t3_thread_configure` 用 `modelSelection.options`。各提供方各模型的 option `id`、合法 `values` 与 `default` 通过 `orchestrator_capabilities` 实时查询（默认只返回短列表，未列出的模型用 `search` 查）。

#### 各提供方的参数与档位

以下为 2026-11-29 核查环境中 `orchestrator_capabilities` 的实测结果，括号内是提供方实例 ID。版本与环境不同时，以实时查询为准。

- **Claude**（`claudeAgent`）：option `id` = `effort`。`claude-opus-5-5`、`claude-sonnet-5-5`、`claude-fable-5-2`、`claude-haiku-5-5` 支持 `low` / `medium` / `high` / `xhigh` / `max` / `ultrathink`。默认：`claude-sonnet-5-5` 为 `high`，其余三个为 `medium`。
- **Codex**（`codex`）：option `id` = `reasoningEffort`。`gpt-6.2-sol`、`gpt-6.2-astra`、`gpt-6.1-terra`、`gpt-6.1-sol`、`gpt-6-astra` 支持 `low` / `medium` / `high` / `xhigh` / `max` / `ultra`；`gpt-6-luna` 支持 `low` / `medium` / `high` / `xhigh` / `max`（无 `ultra`）。默认：`gpt-6.2-*` / `gpt-6.1-*` 为 `low`，`gpt-6-*` 为 `medium`。
- **Antigravity**（`antigravity`）：option `id` = `thought_level`。`gemini-4-neon`、`gemini-4-hydrogen`、`gemini-pro-orchestrator*` 支持 `low` / `medium` / `high` / `xhigh`；`gemini-4-carbon`、`gemini-4-argon`、`gemini-3.8-flash`、`claude-opus-5-5`、`claude-sonnet-5-5` 支持 `low` / `medium` / `high`。
- **Cursor**（`cursor`）：option `id` **因底层模型而异**，传参前逐个查。例如：
  - `effort`：`claude-opus-5-5`、`claude-fable-5-2`（`low` / `medium` / `high` / `xhigh` / `max`），`grok-4.6`（`low` / `medium` / `high` / `xhigh`）；
  - `reasoning_effort`：`claude-sonnet-5-5`（`low` / `medium` / `high` / `xhigh` / `max`），`gemini-4-neon`、`grok-4.7`（`low` / `medium` / `high` / `xhigh`）；
  - `reasoning`：`gpt-5.3-codex`（`low` / `medium` / `high` / `extra-high`）；
  - `default`（Auto）与 `composer-2.5` 没有思考强度选项。
- **Grok**（`grok`，当前未登录，不可用）：option `id` = `reasoningEffort`。`grok-4.6` 支持 `low` / `medium` / `high` / `xhigh`，`grok-4.5` 支持 `low` / `medium` / `high`，`grok-build` 没有思考强度选项。

#### 派后核实：T3 实际可观测性

核实基准日期 **2026-11-29**，环境为 T3 服务端 `0.1.12-nightly.20261125.5230` 与 `t3-mcp 0.1.3`。规则见 [RT 流程](rules/RT.md)「派后核实」。版本变化后重新核实。

| 入口 | 能读到什么 | 读不到什么 | 核实方式 |
|---|---|---|---|
| `t3-mcp` 的 `create_thread` / `create_threads` 创建响应 | `provider` / `model`，是桥按请求解析出的值原样回填 | `options`；实际执行的模型与思考强度 | 读已安装的桥源码（`dist/t3/service.js`），未新建线程实调 |
| `t3-mcp` 的 `list_threads` / `read_thread` | 线程或运行登记的 `provider` / `model` | `options`；实际执行的模型与思考强度 | 同上 |
| T3 内置 `t3_thread_read`（默认视图） | `recentRuns[].executedModel`：抽查 `codex`、`claudeAgent` 线程有值，`antigravity` 线程为 `null` | 该值的来源；`options`；实际生效的思考强度 | 实读已有线程；查同版服务端打包代码 |
| T3 内置 `t3_thread_read`（`view: "activity"`，读派发方线程） | 该次派单工具调用项记录的**调用输入**，含 `target.options` | 提供方是否按此运行 | 实读一次 `delegate_task` 调用项（派发方为 `antigravity` 线程） |
| T3 内置 `t3_thread_configure`（不传 `modelSelection` 即只读；不传 `threadId` 读本线程） | 线程**当前**登记的 `modelSelection`，含 `options`（可被同一工具改写）；抽查中建线程时没传强度的线程读回没有该项 | 实际生效的思考强度；历次运行各自的取值 | 实读已有线程 |
| T3 内置 `orchestrator_capabilities` | 本线程登记的 `inheritedModel` / `inheritedOptions` | 同上；别的线程 | 实读本线程 |

按规则落到记录上：

- **实际模型（`actual_model`）**：一律记「未验证」。`executedModel` 读回时不带来源：同版服务端代码中，`codex` 的值（`reportedTurnModel`）优先取当轮改派事件 `model/rerouted`，没有时回退到线程级模型选择，后者会随 `thread/settings/updated` 更新；`claudeAgent` 的值取自本轮 assistant 消息。读回方分不清是哪一种，非空不足以证明本轮实际运行的模型。桥返回的 `model` 同样不是实测值。
- **实际思考强度（`actual_reasoning_effort`）**：本次核查的所有入口都观测不到，一律记「未验证」。
- **传参证据（T3 线程内派发）**：用该次派单调用的输入记录（派发方线程 `view: "activity"` 里对应的调用项，内容被截断时按 `itemId` 续读）或该 attempt 的 START 记录，且输入里须显式带有思考强度（`delegate_task` / `create_threads` 的 `target.options`，`t3_thread_launch` 的 `modelSelection.options`）。响应里的 `options` 不能单独作证（见下文「继承与默认值」）。本次只实读过 `delegate_task` 调用项；`t3_thread_launch`、内置 `create_threads` 及其他宿主线程的调用项未实测，读不到就靠 START 记录。
- **传参证据（前台经桥派规划）**：`create_thread` 创建响应不含 `options`，不能单独证明传了思考强度。前台须保存这次调用实际带出的输入（显式含 `model` 与 `modelOptions`，由前台宿主的调用记录或 START 记录留存），并与返回的 `threadId` 对应；拿不出就不得标「已实际传参」。
- **事后读回不是传参证据**：`t3_thread_configure` 与 `orchestrator_capabilities` 读到的是当前配置（宿主登记值），漏传后可补设、传后可清除。它既不证明当次传了什么，也不证明实际运行值，只作对账线索。

#### 继承与默认值：响应带值不等于传了参

以下来自读同版打包代码与已安装桥源码。**T3 各派发工具的继承行为与响应内容本次均未实测（未新建线程或子任务），记「未验证」**；代码阅读只用来说明为什么响应里的值不能单独作证。

| 派发入口 | 代码中调用没带思考强度时 | 响应里与选项有关的字段（代码中的结构定义） | 实测 |
|---|---|---|---|
| `delegate_task` | 目标实例与模型和父线程相同且没带 `target.options` 时，沿用父线程的 `options` | 有 `options` 字段 | 未验证 |
| 内置 `create_threads` | 与 `delegate_task` 走同一段目标解析，同样沿用 | 每条只有 `providerInstanceId` / `model`，无 `options` | 未验证 |
| `t3_thread_launch` | 不传 `modelSelection` 时沿用调用线程的整个 `modelSelection`（含 `options`） | 未查 | 未验证 |
| `t3-mcp` 的 `create_thread` | 没传 `model` 且默认选择属于同一提供方时，从默认选择补 `options`（`dist/t3/service.js`） | 不含 `options` | 未实调 |

例：父线程为 `effort=high`，用同一提供方和模型调 `delegate_task` 而不带 `target.options`，按上述代码，响应仍可能带 `high`。这是缺项，不是已实际传参。

#### 重派与去重键

`t3-mcp 0.1.3` 从 `clientRequestId` 确定性地派生 `commandId` 与 `threadId`（`dist/t3/ids.js`、`dist/t3/service.js`）。离线调用已安装的派生函数核实：同一个 `clientRequestId` 即使改正了档位，生成的 `commandId` 与 `threadId` 仍相同，不能当作新的规划派发；换新键才得到新的 ID。落到做法：旧键只用于旧调用对账；获准的新 attempt 用新的 `clientRequestId`；同一次请求重试才复用该次的键。服务端收到重复 `commandId` 时的行为本次未实测。T3 内置派发工具的去重键行为未实测。

#### 不支持时的写法

- 模型没有思考强度选项（如 `composer-2.5`、`grok-build`）：派单显式写「不支持（无该选项）」，不传强度参数。
- 使用不支持逐线程传思考强度的外部宿主或接口：`reasoning_effort` 写「宿主不支持指定」，标「仅记录（宿主不支持传参）」，并注明「沿用默认：<档位或未核实>」。期望或默认档位只作附加记录，不单独占据字段。
- 宿主只接受调度、不接受指定某项（供应商、模型或思考强度）：该项写「宿主不支持指定」，不填没指定过的值；思考强度此时标「仅记录（宿主不支持传参）」（确知模型没有该选项时写「不支持（无该选项）」）。例如三项都不能指定：`provider=宿主不支持指定；model=宿主不支持指定；reasoning_effort=宿主不支持指定；effort_passing=仅记录（宿主不支持传参）；沿用默认：未核实`。

#### T3 场景派单示例

任务内容均为合成占位；提供方与模型只作示意，实际按项目配置中已核验的路线，派活前先过上一节的提供方状态检查。

前台 → 规划（`t3-mcp` 的 `create_thread`）：

```json
{
  "project": "<项目名>",
  "title": "RT-<Issue号> 规划",
  "provider": "antigravity",
  "model": "gemini-4-neon",
  "modelOptions": [{"id": "thought_level", "value": "high"}],
  "prompt": "派单三要素：provider=antigravity；model=gemini-4-neon；reasoning_effort=high（参数 thought_level）；effort_passing=已实际传参。\n先读 .mas/rules/roles/planner/ 的 role.md 与 norms.md，再按下面的简报立项拆卡：<合成简报 JSON>"
}
```

规划 → 开发（`delegate_task`）：

```json
{
  "title": "RT-<Issue号>/C01 开发",
  "role": "implementation",
  "isolation": "worktree",
  "target": {
    "providerInstanceId": "claudeAgent",
    "model": "claude-sonnet-5-5",
    "options": [{"id": "effort", "value": "high"}]
  },
  "task": "派单三要素（开发席位）：provider=claudeAgent；model=claude-sonnet-5-5；reasoning_effort=high（参数 effort）；effort_passing=已实际传参。\n<合成标准任务卡>"
}
```

规划 → 异源独立验收（`delegate_task`）：

```json
{
  "title": "RT-<Issue号>/C01 独立验收",
  "role": "review",
  "target": {
    "providerInstanceId": "codex",
    "model": "gpt-6.2-sol",
    "options": [{"id": "reasoningEffort", "value": "high"}]
  },
  "task": "派单三要素（独立验收席位）：provider=codex；model=gpt-6.2-sol；reasoning_effort=high（参数 reasoningEffort）；effort_passing=已实际传参。\n开发席位：provider=claudeAgent；model=claude-sonnet-5-5；reasoning_effort=high（参数 effort）；effort_passing=已实际传参（传参证据：开发派单「RT-<Issue号>/C01 开发」的 delegate_task 调用输入记录 target.options，不以本次调用为证）。\n<合成验收请求与任务卡引用>"
}
```
