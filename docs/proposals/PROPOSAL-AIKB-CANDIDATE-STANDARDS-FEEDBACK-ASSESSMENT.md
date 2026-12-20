---
document_id: "DOC-AIKB-CANDIDATE-STANDARDS-FEEDBACK-ASSESSMENT"
document_version: "0.1.0"
project_id: "ai-engineering-standards"
document_type: "DECISION_RECORD"
status: "CANDIDATE"
approval_status: "NOT_SUBMITTED"
approval_scope: "OWNER_MANDATORY"
approval_evidence_ref: null
source_commit: null
applies_to_release: "v3.2.2"
last_updated: "2026-12-18"
supersedes: null
change_summary: "登记来自 AI-KB 的四项候选规范反馈（主题 A/B/C 与已有 CAND-PL-001 主题 D）并完成跨工程现行条款定位、缺口与兼容性影响评估；严格保持 PROPOSED，不扩大 Std-030 范围，不预占未核验新 TASK_ID。"
history_reference: "docs/DECISION-RECORD.md"
primary_entrypoint: false
content_sha256: null
---

# AI-KB 候选规范反馈登记与跨工程影响评估（PROPOSED）

> **严格治理声明**：本文件全部条目状态严格保持 **`PROPOSED`**，仅作现行规范条款定位、实际缺口核查、跨工程兼容性影响评估与后续独立任务范围建议。本文件**不构成**正式规范修订、**不代表** `AI_APPROVED` 或 `OWNER_APPROVED`、**不在** `Std-030` 分支中同步改动计费/降级/产品验收正式契约、**不预占**未经核验的新 `TASK_ID`。

## 1. 核查基线范围

本评估逐一核查以下仓库现行正式规范文件：
- `standards/00-governance/STD-002-resource-ownership.md`（v2.0.0）
- `standards/11-testing/STD-014-testing-standard.md`（v2.12.0）
- `standards/12-acceptance/STD-015-playwright-acceptance.md`（v2.12.0）
- `standards/08-model-governance/STD-024-model-ops-autopilot-governance-contract.md`（v1.6.1）
- `standards/08-model-governance/STD-028-model-supply-autopilot-contract.md`（v2.0.0）
- `standards/08-model-governance/STD-030-unified-ai-capability-platform-contract.md`（v2.2.0）
- `standards/12-acceptance/STD-031-runtime-acceptance-contract.md`（v2.12.0）
- `standards/13-git-release/STD-032-release-engineering-contract.md`（v2.12.0）
- `standards/12-acceptance/STD-033-platform-verification-governance.md`（v2.12.0）
- `standards/00-governance/STD-034-coding-agent-execution-governance.md`（v3.1.0）

---

## 2. 候选主题 A：本地零外部计费超时与项目级费用 UNKNOWN 冻结解耦（`PROPOSED`）

- **CANDIDATE_STATUS**: `PROPOSED`（非正式决策，不阻断 `Std-030`）
- **CURRENT_CLAUSE**:
  - `STD-002` §2.2 / §2.3：AI-HUB 独占 `shared-quota-governance`（统一项目配额与预算治理）及执行归因，AI-KB 保留单次运行（Single Run）业务迭代保护。
  - `STD-028` §3.1（`pricing_class`：`FREE_NOW`、`ZERO_PRICE_MODEL`、`TRIAL_CREDIT`、`LIMITED_FREE_TIER`、`PAID`、`UNKNOWN`、`EXPIRED`）与 §6.1（`quota_state`）：将定价不可确认默认归为 `UNKNOWN`（非免费），但未区分本地自托管零外部计费（`LOCAL_ZERO_COST`）与上游外部可计费（`UPSTREAM_BILLABLE`）在超时后的项目级费用冻结策略。
  - `STD-030` §5.4（第 4 条 Cost Guard）：明确要求“若预估成本超出单次上限且未经显式授权，或成本未知（`COST_UNKNOWN`），系统 MUST 阻断调用”，该条款未按调用计费归属区分本地零外部成本推理超时与外部付费调用未知成本。
- **ACTUAL_GAP**:
  - 现行规范缺少将**成本计费分类**（`LOCAL_ZERO_COST` vs `UPSTREAM_BILLABLE` vs `BILLING_CLASS_UNKNOWN`）、**执行终态**（`TIMEOUT` / `FAILED` / `SUCCEEDED`）、**本地算力资源占用**（GPU/CPU/并发槽位）与**单 Run 业务迭代保护**四者正交解耦的机器契约。
  - 导致消费端或控制面在已核实的本地 Ollama 等 `LOCAL_ZERO_COST` 调用发生执行超时时，容易错误触发与外部付费调用相同的项目级 `COST_UNKNOWN` 财务冻结，误伤整个项目的正常业务调用。
- **PROPOSED_RULE**:
  1. 显式分离四类独立状态维度：`billing_class`（`LOCAL_ZERO_COST` / `UPSTREAM_BILLABLE` / `FREE_TIER_CONVERTIBLE_TO_PAID` / `UNKNOWN`）、`execution_outcome`（含 `TIMEOUT`）、`resource_utilization`（并发/显存/队列背压）与 `run_iteration_guard`（单次运行业务重试与熔断上限）。
  2. 仅当调用被独立可信目录与端点拓扑证实为本机自托管 `LOCAL_ZERO_COST`（如经核验的本地 `127.0.0.1:11434` Ollama）时，执行超时 **MUST NOT** 触发项目级费用 `COST_UNKNOWN` 财务冻结；超时应归类为执行失败/本地资源背压，由单 Run 迭代保护与并发限流治理。
  3. 对 `UPSTREAM_BILLABLE`（外部付费 API）、`FREE_TIER_CONVERTIBLE_TO_PAID`（免费额度超限可转收费的 `LIMITED_FREE_TIER` / `TRIAL_CREDIT`）与 `UNKNOWN`（未知计费分类）保持现有 fail-closed 费用阻断与 `COST_UNKNOWN` 冻结规则，**MUST NOT** 放宽或自动豁免。
- **AFFECTED_REPOSITORIES**:
  - `AI-Engineering-Standards`（`STD-028`、`STD-030`、相关配额/成本 Schema）
  - `AI-Engineering-Hub`（统一项目配额治理、成本记账与超时终态状态机）
  - `AI-KB`（单 Run 迭代保护、长任务本地推理调用消费端适配）
  - `vtip-ai-sidecar` / `vtip-platform-catalog`（可选消费端状态枚举兼容）
- **COMPATIBILITY_RISK**: `MEDIUM`（新增正交枚举字段可向后兼容，但若未严格校验证实边界，容易被错误配置成绕过外部收费 `COST_UNKNOWN` 防护；必须通过端点与账本双源证明 `LOCAL_ZERO_COST`）。
- **SUGGESTED_TESTS**:
  - 正例：经核验本地 Ollama（`LOCAL_ZERO_COST`）调用超时 -> 记录 `execution_outcome=TIMEOUT`、触发单 Run 迭代计数/背压，但项目级费用状态保持正常、不触发 `COST_UNKNOWN` 冻结。
  - 反例 1：`UPSTREAM_BILLABLE` 调用超时且上游账单未回传 -> 必须保持原有项目级 `COST_UNKNOWN` 冻结/阻断。
  - 反例 2：`LIMITED_FREE_TIER` / `TRIAL_CREDIT`（免费额度可转收费）与 `UNKNOWN` 计费分类超时 -> 严禁豁免，必须按可计费风险阻断。
  - 反例 3：外部域名伪造声明 `billing_class=LOCAL_ZERO_COST` -> 校验与路由层直接阻断。
- **RECOMMENDED_VERSION_LEVEL**: `MINOR`（建议纳入后续独立小版本候选范围，如 `v3.4.0+`，独立于 `Std-030` 与当前基线）。

---

## 3. 候选主题 B：受限收费场景下经授权自动降级至受信任本地模型（`PROPOSED`）

- **CANDIDATE_STATUS**: `PROPOSED`（非正式决策，不阻断 `Std-030`）
- **CURRENT_CLAUSE**:
  - `STD-002` §1 / §2.2：`ai-kb-infra` 的 `external_ai_policy` 始终由 AI-KB 独占治理，Hub 不得越权改写。
  - `STD-024` §2.2 / §5.1：要求模型路由遵守生命周期状态机与能力门槛（`PRODUCTION_ELIGIBLE`），防止未经验证模型进入主路由。
  - `STD-028` §7.1 / §7.2（`FREE_MODEL_ALWAYS_WINS = false`）：定义硬能力/健康/配额门禁优先排序，以及免费容量道回退至 Champion，但未定义“外部付费受限（预算/配额/冻结）时，经策略授权降级至受信任本地模型”的透明披露与审计契约。
  - `STD-030` §6.2 / §8.3：支持消费端定制路由计划和范围限定策略覆盖，未细化自动降级响应载荷中“原选模型、实际模型、降级原因、质量差异提示及既有收费风险保留”的强约束。
- **ACTUAL_GAP**:
  - 当外部付费通道因配额耗尽、预算受限或策略拦截不可用时，现行规范缺少标准化的受控本地降级协议：缺少显式授权开关、缺少强制透明展示字段（原选模型 vs 实际执行模型、降级原因、能力/质量差异）、也缺少“降级不得静默清除既有付费异常/未知费用审计状态”的硬不变量。
- **PROPOSED_RULE**:
  1. 仅在消费端策略显式授权（`authorized_local_fallback_enabled=true`）、请求未指定强绑定单模型（`strict_explicit_model_only=false`）且目标本地模型满足任务硬能力门槛（`STD-024`/`STD-028`）与数据授权边界（`external_ai_policy`）时，允许从受限付费模型自动降级至受信任本地模型。
  2. 每次降级响应与审计记录 **MUST** 显式输出：`requested_model_id`（原选模型）、`actual_model_id`（实际模型）、`fallback_triggered=true`、`fallback_reason_code`、`quality_tier_delta`（质量/能力差异说明）与 `original_billing_risk_preserved=true`。
  3. **MUST NOT** 通过自动降级静默清除或覆盖既有的收费配额耗尽、预算超限或 `COST_UNKNOWN` 告警与审计账本记录。
  4. 当消费端显式锁定模型、目标本地模型能力不足或违反隐私/数据授权策略时，**MUST** 直接拒绝并报告阻断原因，禁止静默替换。
- **AFFECTED_REPOSITORIES**:
  - `AI-Engineering-Standards`（`STD-024`、`STD-028`、`STD-030`、路由响应与审计 Schema）
  - `AI-Engineering-Hub`（模型选择/降级执行器、审计账本与控制台展示）
  - `AI-KB`（消费端降级授权策略配置、UI 差异提示与审核工作台显示）
  - `vtip-ai-sidecar`（消费端严格模型锁定与降级提示适配）
- **COMPATIBILITY_RISK**: `MEDIUM`（需与现有路由响应 Schema 向后兼容，新增字段应保持可选直至主/次版本迁移完成；最大风险为静默降级掩盖质量下降或洗白计费冻结状态）。
- **SUGGESTED_TESTS**:
  - 正例：收费额度受限 + 显式授权降级 + 本地模型满足能力门槛 -> 成功执行本地模型，响应与审计完整返回 `requested_model_id`、`actual_model_id`、`fallback_reason_code`、`quality_tier_delta`，且原计费受限风险状态仍完整保留。
  - 反例 1：请求声明 `strict_explicit_model_only=true` -> 禁止降级，必须返回明确阻断。
  - 反例 2：本地模型未通过该任务能力门槛 -> 禁止降级，必须阻断。
  - 反例 3：尝试以本地降级成功清除既有 `COST_UNKNOWN` 冻结或外部收费异常审计 -> 阻断/失败。
  - 反例 4：未启用降级授权或违反 `external_ai_policy` -> 阻断。
- **RECOMMENDED_VERSION_LEVEL**: `MINOR`（建议与主题 A 合并评估，作为后续独立小版本候选任务，独立于 `Std-030`）。

---

## 4. 候选主题 C：长任务并发响应、零正文目录预览、OneDrive/跨边界挂载安全与真实浏览器旅程（`PROPOSED`）

- **CANDIDATE_STATUS**: `PROPOSED`（非正式决策，不阻断 `Std-030`）
- **CURRENT_CLAUSE**:
  - `STD-012` §1–§2：规定 Windows Host / WSL2 / Docker Bridge 网络边界，但未细化 Windows OneDrive 云端占位符文件（Cloud-Only Placeholder / Reparse Point）经 WSL2/Docker 挂载进入容器时的误触发下载、阻塞或越界防护约束。
  - `STD-014` §2 / §5 / §7（第 7 条并发超时测试）与 `STD-015` §2–§4：要求 L3 Playwright 端到端旅程强断言及两阶段发布前后测试，但未明确“长任务执行期间 `/health` 与常规交互 API 并发响应 SLA”、“真实挂载目录预览零正文读取契约”与“严禁依赖真实个人私密资料完成测试”的可机检标准。
  - `STD-031` §2 / §3 与 `STD-033` §4：定义运行时健康探针与只读业务冒烟，但尚未规定长任务高负载并发下 `/health` 不可被事件循环或工作线程饿死的验收用例规范。
  - `STD-034` Rule F / Rule H：禁止提交真实生产完整正文或敏感配置，要求真实浏览器验收。
- **ACTUAL_GAP**:
  - 针对 AI-KB 等含长任务（文档解析/入库）与宿主本地文件系统挂载（含 OneDrive 同步目录）的应用：
    1. 缺少长任务运行期间对 `/health` 及常规交互 API 并发响应能力的强制验收条款；
    2. 缺少目录扫描/预览阶段“仅读目录元数据、零正文内容读取（Zero-Content Read）、严禁触发 OneDrive 在线占位符水合下载（Hydration）”的安全与测试契约；
    3. 缺少明确禁止“要求使用真实个人资料才能完成 Playwright 关键旅程验收”的合成隔离数据夹具规范。
- **PROPOSED_RULE**:
  1. **长任务并发健康与交互验收**：涉及耗时后台任务的服务，在 `STD-014` / `STD-031` 验收中 **MUST** 包含并发探针用例——在合成长任务执行期间并发请求 `/health` 与关键只读交互 API，验证事件循环与连接池不被阻塞且响应满足既定超时阈值。
  2. **真实挂载目录预览零正文读取**：目录浏览/预览接口 **MUST** 仅读取文件系统元数据（名称、类型、大小、修改时间、占位状态），**MUST NOT** 打开或读取文件正文内容；须在隔离合成挂载目录通过文件系统只读审计/无读字节断言验证。
  3. **OneDrive 占位与 Windows/WSL/Docker 挂载安全**：在 `STD-012` 中明确识别 Windows OneDrive 占位属性/重解析点（`FILE_ATTRIBUTE_OFFLINE` / `FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS` 等），预览与扫描路径 **MUST** 跳过或显式标注云端占位符而不触发隐式水合下载，并继续严格禁止符号链接/Junction 逃逸受控挂载根。
  4. **合成夹具驱动的 Playwright 关键旅程**：`STD-015` 关键浏览器旅程 **MUST** 使用可重复的脱敏合成测试数据与隔离挂载目录完成端到端验收，**MUST NOT** 要求读取真实个人私密知识资料才能通过验收。
- **AFFECTED_REPOSITORIES**:
  - `AI-Engineering-Standards`（`STD-012`、`STD-014`、`STD-015`、`STD-031`、`STD-033`）
  - `AI-KB`（长任务隔离执行、目录预览安全与合成夹具 Playwright 套件）
  - `AI-Engineering-Hub`（长任务异步健康并发验收参考）
  - `vtip-ai-sidecar` / `vtip-platform-catalog`（可选适用长任务并发与 Playwright 合成夹具规则）
- **COMPATIBILITY_RISK**: `LOW_TO_MEDIUM`（以增量测试与挂载安全条款为主，对现有 Schema 无破坏性字段删除，但需给消费端留出适配窗口和独立锁升级路径）。
- **SUGGESTED_TESTS**:
  - 并发验收：启动合成长任务的同时并发轮询 `/health` 与列表/状态 API，断言全部在阈值内返回健康且不超时。
  - 零正文读取测试：在受控合成目录中对文件施加读取计数/权限或监控句柄，调用目录预览接口，断言文件正文读取字节数为 `0`。
  - OneDrive/跨边界安全测试：在合成测试目录验证符号链接/Junction 逃逸被拦截，以及模拟占位符元数据被安全标注且不触发正文打开。
  - Playwright 隔离旅程：在仅包含合成脱敏样本的隔离目录完成完整前端关键旅程并验证零真实个人资料依赖。
- **RECOMMENDED_VERSION_LEVEL**: `MINOR`（建议作为后续独立小版本测试与运行边界增强任务，独立于 `Std-030`）。

---

## 5. 候选主题 D：已有 `CAND-PL-001` — 常规产品发布授权与高敏操作权限解耦（`PROPOSED`）

- **CANDIDATE_STATUS**: `PROPOSED`（已在 `docs/DECISION-RECORD.md` §2.1 登记为 `CAND-PL-001`，未获 `OWNER_APPROVED`，不阻断 `Std-030`）
- **CURRENT_CLAUSE**:
  - `STD-032` §1.3（`PERSONAL_LOCAL`）：允许单人本机自用仓库通过本地四步流程执行常规日常发布，同时保留正式 Standards 标签签发、锁升级和文档晋升的独立边界。
  - `STD-034` Rule C / Rule L / §16：规定 `PERSONAL_LOCAL` 日常发布适用四步入口，同时保留人工决定、文档晋升与锁变更的独立权限，但在策略 Schema 字段层面尚未将 `personal_local_direct_release_enabled` 与“真实资料访问、外部 AI 外发授权、正式知识晋升、生产基础设施切换/运维操作”拆分为显式独立授权位。
  - `STD-002` §1 / §2.2：明确 AI-KB 独占 `personal_knowledge_assets` 与 `external_ai_policy`，共享设施切换需独立 `DECISION-M2..M5` 批准。
- **ACTUAL_GAP**:
  - 现行 `PERSONAL_LOCAL` 授权表述容易被泛化误解为“一旦开启本地日常发布授权，智能体即可同步获得读取真实个人资料、变更外发策略、晋升正式知识库或操作生产共享基础设施的连带权限”。
- **PROPOSED_RULE**:
  1. 显式将 `personal_local_direct_release_enabled`（仅限常规产品代码发布）与以下高敏独立授权边界隔离：
     - `real_personal_data_access_authorized`（真实个人资料访问，默认 `false`）；
     - `external_ai_egress_policy_change_authorized`（资料外发策略变更，默认 `false`）；
     - `formal_knowledge_promotion_authorized`（正式知识晋升/写入，默认 `false`）；
     - `production_shared_infra_ops_authorized`（生产共享基础设施切换与运维操作，默认 `false`）。
  2. 常规产品发布授权 **MUST NOT** 隐式推导或传递上述任一高敏权限；任一高敏操作均须独立显式授权与独立审计留痕。
- **AFFECTED_REPOSITORIES**:
  - `AI-Engineering-Standards`（`STD-032`、`STD-034`、`schemas/personal-local-*.schema.json` 或发布策略 Schema）
  - `AI-KB`、`AI-Engineering-Hub`、`vtip-ai-sidecar`、`vtip-platform-catalog`（所有采用 `PERSONAL_LOCAL` 的消费端工程）
- **COMPATIBILITY_RISK**: `LOW_TO_MEDIUM`（将隐式边界显式化并默认 fail-closed 为 `false`，不破坏现有合法 `PERSONAL_LOCAL` 常规代码发布流程，但要求任何越权请求显式阻断）。
- **SUGGESTED_TESTS**:
  - 正例：`personal_local_direct_release_enabled=true` 且全部高敏权限为 `false` -> 常规产品代码本地四步发布校验通过。
  - 反例：在仅开启 `personal_local_direct_release_enabled=true` 时尝试执行真实资料读取、外发策略修改、正式知识晋升或生产网桥/Vault 切换 -> 策略校验器必须明确阻断。
- **RECOMMENDED_VERSION_LEVEL**: `MINOR`（建议与后续权限治理修订独立推进，待 Owner 明确批准后再立项实施，不预占未核验新 `TASK_ID`）。

---

## 6. 推荐后续任务范围拆分建议（不预占 `TASK_ID`）

为保持每个规范变更范围收敛、可独立审核与低风险迁移，建议 Owner 在完成 `Std-030` 闭环后，按需独立批准以下 3 个后续专题（具体编号待正式立项时分配）：
1. **专题 1（模型计费与受控本地降级，合并主题 A + B）**：修订 `STD-024` / `STD-028` / `STD-030` 及配套路由与成本 Schema，建立 `LOCAL_ZERO_COST` 超时解耦与经授权透明本地降级契约（推荐 `MINOR` 版本）。
2. **专题 2（长任务并发与跨系统挂载安全验收，主题 C）**：修订 `STD-012` / `STD-014` / `STD-015` / `STD-031`，固化长任务并发 `/health` 验收、目录预览零正文读取、OneDrive 占位安全与合成夹具 Playwright 旅程（推荐 `MINOR` 版本）。
3. **专题 3（`CAND-PL-001` 权限边界显式分离，主题 D）**：修订 `STD-032` / `STD-034` 及本地发布策略校验器，机器隔离日常产品发布授权与真实资料/外发/知识晋升/生产设施操作权限（推荐 `MINOR` 版本）。
