# STD-015: Playwright Acceptance Standard (Playwright 界面与端到端验收规范)

```text
STANDARD_ID=STD-015
VERSION=2.12.0
STATUS=ACTIVE
SCOPE=所有 Web UI 控制台、前端脚本与端到端用户旅程的自动化回归与真实验收
OWNER=AI Platform Governance Committee
LAST_UPDATED=2026-12-20
RELATED_STANDARDS=STD-014, STD-016, STD-018, STD-019, STD-031, STD-032, STD-034, STD-035
```

> **PERSONAL_LOCAL 日常发布优先适用** [STD-032 §1.3](../13-git-release/STD-032-release-engineering-contract.md#personal-local)（云锚点远端发布同步适用 [§1.3.3](../13-git-release/STD-032-release-engineering-contract.md#personal-local-cloud-anchor-remote-release)）。本机日常前端变更在隔离环境执行真实浏览器冒烟，生产验收遵循安全低风险约束（见本文 [§6](#discovery-driven-real-user-journey)），不得污染正式知识或真实用户业务数据。 其他模式保持原要求。

### 规范性关键词说明 (Normative Keywords)
本文档严格遵循 RFC 2119 规范性用词：
- **MUST / 必须**：绝对强制要求，违反即判定为不合规。
- **MUST NOT / 严禁**：绝对禁止项，绝不允许出现。
- **SHOULD / 应当**：在有充分合理理由的前提下可以例外，但常规情况下必须遵守。
- **SHOULD NOT / 不宜**：不推荐的做法，存在隐患或更优实践。
- **MAY / 可以**：完全可选功能或扩展实现。

---

## 1. 运行模式与分层定位 (Execution Modes & Layering)

Playwright 测试统一归属于 **L3 - DEEP（深度端到端验收）** 及两阶段发布验收（`PRE_RELEASE` 候选验证与 `POST_DEPLOY` 真实生产验证）。**MUST NOT** 将浏览器测试混入 L2 CORE 快速单元回归中。

测试 **MUST** 明确声明运行模式，三种模式各有约束：

| 模式 | 说明 | Headless | 截图 | 视频 | 触发时机 |
|------|------|----------|------|------|----------|
| **AUTOMATED_TEST** | 变更自动化验证（L3 DEEP） | **MUST** Headless | 失败时或关键节点 | 可选 | 涉及 UI / 端到端变更或候选验证 |
| **ACCEPTANCE** | 正式里程碑验收（L3 DEEP） | **MUST** Headless | **MUST** 关键状态截图 | **MUST** 完整交互录制 | 发布前候选与部署后验收 |
| **DEMO** | 演示 / 人机展示（有界面） | **MUST NOT** Headless | **SHOULD** 截图 | **SHOULD** 录制 | 按需人工审阅 |

---

## 2. 界面业务结果强断言准则 (Strong Business Outcome Assertions)

为彻底杜绝“页面点击了就当成功”、“前端有按钮但后端未闭环”、“存在截图但页面显示 Error”等虚假验收现象，Playwright 测试 **MUST** 遵循强断言闭环：

### 2.1 五步操作闭环断言 (Five-Step Action-to-State Assertion)
对页面上的所有关键操作、配置修改与业务触发按钮，测试用例 **MUST** 覆盖：
```text
用户操作 (Click/Input) ──► 触发 API 请求 (Network Hook) ──► 等待持久化状态响应 ──► 页面重载或二次查询 ──► 提取权威证据
```
1. **禁止表面级断言**：仅仅断言元素可见 (`is_visible`)、元素被点击 (`click`) 或页面加载成功，**MUST NOT** 视为业务功能通过。
2. **状态与异常严格捕获**：
   - **加载中状态 (Loading)**：必须断言从加载动画平滑转为最终渲染内容，超时未结束判定为 FAIL。
   - **空状态与异常状态 (Empty & Error)**：严格区分数据为空 (`empty-state`) 与系统错误 (`error-state`)；页面出现未捕获的报错提示、失败徽标（`badge-danger`）或 Toast 异常信息时，**MUST** 判定为 FAIL。
   - **浏览器控制台与网络故障**：Playwright 监听器 **MUST** 捕获 `pageerror`（未捕获的 JS 异常）与 `requestfailed`（非预期的网络请求失败），任一严重报错均阻断验收。
3. **截图有效性核验**：
   - 截图存在不代表业务成功；测试判定逻辑 **MUST NOT** 仅凭截图文件哈希无重复即判定 PASS。
   - 截图必须与对应阶段绑定的 Commit、测试 Case ID 及真实输出状态相互印证。

---

## 3. 环境隔离与真实端点约束 (Environment & Endpoint Invariants)

### 3.1 候选环境测试 (PRE_RELEASE Candidate Verification)
- 在发布前候选构建与 CI 环境中，允许使用隔离的临时服务端口（如 `http://127.0.0.1:8000`）或受控的网络 Mock（如 `route.fulfill`），用于确定性检验前端渲染、CSS 布局与数据交互逻辑。
- 候选环境测试结论仅能标示为 `PRE_RELEASE_STATUS=PASS`，**严禁声称其为生产已验收**。

### 3.2 部署后生产验收 (POST_DEPLOY LIVE_BROWSER)
- 部署目标版本后执行的端到端浏览器验收，**MUST** 使用 `LIVE_BROWSER` 模式。
- **MUST** 指向实际生产暴露的正式入口与端口（如 Hub 的 `80`，Sidecar 的 `8799`，VTIP 的 `8787`，或生产 HTTPS 域名）。
- **MUST NOT** 使用临时开发端口（如 8000、8080、3000、5000）或模拟 Mock 冒充生产端点。
- 必须通过接口核验当前运行态身份（`LIVE_COMMIT`）与发布目标 Commit 严格一致。

---

## 4. 多主题与关键业务矩阵覆盖

1. **多主题无闪烁验证**：
   - **MUST** 验证明亮模式（Light）与暗黑模式（Dark）切换，校验背景色、文字对比度及图标适配，切换过程无 FOUC（样式未加载闪烁）。
2. **核心业务场景矩阵**：
   - 验证服务实例健康呈现（常驻服务与按需服务状态准确区分）；
   - 验证冷启动 / 0 调用状态下成功率与延迟规范展示「暂无数据」，而非显示 `NaN` 或空白崩溃；
   - 验证所有系统状态枚举完全标准化、中文化呈现；
   - 验证 KPI 卡片数值与点击筛选联动行为；
   - 验证输入校验（超长 Prompt、非法字符、格式错误等）在界面的优雅降级与用户友好提示。

---

## 5. 证据存储与打包规范

1. 每次 Playwright 验收运行 **MUST** 输出至 `.artifacts/acceptance/<TASK-ID>/<VERSION>/`：
   - 截图目录：`screenshots/`
   - 录屏目录：`videos/`
   - 跟踪链路：`traces/`（按需开启）
2. 运行完成后生成 `manifest.json`，详细记录运行时间戳、Playwright 与 Chromium 版本、屏幕分辨率、测试 Case ID 清单与执行结果。
3. 过程媒体文件受 `.gitignore` 严格排除，**严禁将测试截图与视频提交到 Git**。正式验收 ZIP 必须通过 `scripts/package_acceptance.py` 打包至 `.artifacts/packages/`。

---

<a id="discovery-driven-real-user-journey"></a>
## 6. 探索式真实用户旅程验收契约 (Discovery-Driven Real User Journey Playwright Acceptance)

针对具备 Web 控制台、跨终端管理界面或交互式任务/额度流转的服务（尤其在 [`STD-032 §1.3.3`](../13-git-release/STD-032-release-engineering-contract.md#personal-local-cloud-anchor-remote-release) 云锚点远端发布及 [`STD-031`](STD-031-runtime-acceptance-contract.md) 部署后生产验收中），Playwright 端到端验收 **MUST** 从“静态脚本点检”升级为**探索式真实用户旅程验收**，并同时满足以下七项核心准则（纯后端/无 Web UI 工程允许凭可复核架构证据显式声明 `NOT_APPLICABLE` 及理由）：

### 6.1 真实用户入口导航（严禁绕过 UI 伪造核心旅程）
1. **真实可见控件驱动**：核心用户旅程 **MUST** 从真实用户可见的浏览器入口进入，通过可见菜单、按钮、输入框、搜索框、筛选器、浏览器刷新（Reload）、后退（Back）与确认弹窗完成完整交互路径。
2. **严禁后端捷径代跑 UI 旅程**：核心旅程执行期间 **MUST NOT** 通过直接调用内部私有 API、直接写数据库或向浏览器注入伪造前端内存状态（如篡改 `window` 全局状态、注入未经过登录/授权流的伪造业务存储）来绕过真实界面交互。
3. **API 辅助边界显式隔离**：仅允许在**前置测试数据准备 (`setup_actions`)** 与**后置独立权威复核 (`independent_post_verifications`)** 两个阶段调用受控 API，且验收证据中 **MUST** 将其与核心 UI 操作（`core_actions`）显式分离记录。

### 6.2 终端用户目标达成强核验（拒绝表面存活假绿）
1. **表面信号不构成通过**：仅凭 `HTTP 200`、网页 `<title>` 匹配、按钮存在（`is_visible`）或已保存截图文件，**MUST NOT** 判定用户旅程 `PASS`。
2. **五维目标闭环核验**：每条核心旅程 **MUST** 核验：
   - **业务对象准确呈现**：关键业务字段、关联状态与数值完整渲染，无 `NaN`、`undefined`、空白崩溃或原始模板占位符；
   - **动作真实完成**：触发的业务操作已完成预期后端与界面状态流转；
   - **刷新与重入持久性**：执行浏览器硬刷新（Reload）或后退再重入目标页面后，已完成状态依然持久一致，不发生内存假态回退；
   - **可操作失败原因与恢复路径**：负向或异常场景下界面必须展示用户可理解的失败原因及明确的恢复/重试路径，严禁卡死在无限 Loading 或白屏；
   - **重复点击与重试幂等性**：快速双击提交按钮或网络波动重试时，界面与后端必须保持防重与幂等，不产生重复记录、状态撕裂或重复扣费。

### 6.3 零假离线状态卡准则 (`ZERO_FALSE_OFFLINE_CARDS`)
1. **观测三要素强制携带**：凡展示依赖服务、Worker 节点、网关或数据源状态的 UI 状态卡，**MUST** 同时携带或可追溯展示观测主体（`observer`）、观测时间戳/新鲜度（`observed_at`）与探测来源（`source`）。
2. **五类语义状态严格区分**：界面与契约 **MUST** 显式区分 `ONLINE`、`OFFLINE`、`UNKNOWN`、`STALE`、`UNAUTHORIZED`（或工程文档登记的等价状态枚举映射）。
3. **双向防失真红线**：
   - **禁止将探测受阻误判为真离线**：鉴权失败（`401`/`403`）、跨域阻断（CORS）、缓存过期（Stale）、探针自身异常/超时或浏览器侧无法直连受保护私网后端时，**MUST NOT** 无条件渲染为确定性的真实服务离线（`OFFLINE`），而必须如实渲染为 `UNAUTHORIZED`、`STALE` 或 `UNKNOWN` 并附可诊断原因；
   - **禁止陈旧历史成功冒充当前在线**：超出心跳/探测有效期的历史成功缓存（`is_stale = true`）**MUST NEVER** 继续伪装渲染为当前实时 `ONLINE`。

### 6.4 零跨机回环死链准则 (`ZERO_CROSS_MACHINE_LOOPBACK_DEAD_LINKS`)
1. **远端可访问页面全表面扫描**：当 Web 页面面向远端浏览器访问（如部署于私网云锚点、跨终端或跨子网访问，`access_topology = REMOTE_PRIVATE_OR_CLOUD`）时，Playwright 验收 **MUST** 扫描主导航（`nav`）、超链接（`links`）、文件下载（`downloads`）、静态资源（`assets`）、前端 API 请求（`apis`）、WebSocket 连接（`websockets`）与重定向目标（`redirects`），确保**零任何面向远端客户端的服务端地址指向 `127.0.0.1`、`localhost` 或 `::1`（`[::1]`）**。
2. **合法本地语义豁免边界**：判定死链时 **MUST** 结合部署拓扑与访问语义，显式允许以下四类合法本地回环用法，严禁一刀切误杀：
   - **纯本机单机服务 (`LEGITIMATE_LOCAL_SERVICE`)**：部署并仅在同一开发机/WSL 本机浏览器访问的本地控制台；
   - **服务端同机回环 mTLS (`LOOPBACK_MTLS`)**：服务端内部组件之间的同机回环安全通信（如 Hub 后端访问同机 `127.0.0.1:8443` `hub-vault-owner`），前提是不作为远端浏览器直连 URL 下发；
   - **浏览器配套本地代理 (`BROWSER_LOCAL_AGENT`)**：明确设计为用户终端本机伴生客户端/本地 Agent 的回环交互端点（须在缺失时提供清晰提示而非静默崩溃）；
   - **受控本地集成回调 (`CONTROLLED_LOCAL_INTEGRATION`)**：显式声明的本地 CLI / OAuth 环回回调或受控开发者本地联调入口。

### 6.5 零未闭环悬空额度准则 (`ZERO_UNCLOSED_DANGLING_QUOTA`)
对涉及配额预占（Reservation）、令牌/流量额度、计费扣减或异步任务派发租约的消费工程（无额度/派发子系统的工程可声明 `NOT_APPLICABLE` 及理由），端到端验收 **MUST** 覆盖并证实以下六项账本闭环不变量：
1. **正常结算闭环 (`normal_settlement_verified`)**：预占 → 执行 → 结算全链路准确扣减一次实际消耗并释放多余预占；
2. **失败与取消即时释放 (`fail_or_cancel_release_verified`)**：任务校验失败、下游报错或用户主动取消后，已预占额度按契约完整释放；
3. **超时自动回收 (`timeout_reclamation_verified`)**：预占或执行超时后由权威控制面自动回收悬空预占；
4. **重试与重复回调幂等 (`duplicate_callback_idempotent`)**：同一任务运行标识或结算键重复提交/回调时严格幂等，零重复扣减、零负值漂移；
5. **Worker 离线租约恢复 (`worker_offline_lease_recovered`)**：无状态算力 Worker 断连或租约到期后，任务与额度预占受控恢复或安全释放，不永久挂死；
6. **界面与权威账本最终一致且零孤儿预占**：在结算/回收窗口收敛后，UI 展示余额/已用/预占 **MUST** 与权威账本严格一致（`ui_matches_authoritative_ledger = true`），且未闭环孤儿待决预占数为 **`0`**（`orphaned_pending_reservations == 0`）。**MUST NOT** 通过清空账本表、手工改库删行或重置计数器伪造账平通过（`manual_ledger_wipe_or_db_edit_used = false`）。

### 6.6 风险驱动探索反例矩阵 (Risk-Driven Discovery Counterexamples)
端到端验收套件 **MUST** 针对以下 12 类真实用户高频风险场景开展探索式反例检验；当目标系统确无对应业务能力（如纯单机无多 Worker、纯无状态只读目录页）时，允许单列 `NOT_APPLICABLE` 并填写具体可复核理由，严禁无理由漏测或将真实失败标为不适用：
- `first_visit`（首次访问/冷缓存初始化）、`empty_state`（空数据集/零记录展示）、`slow_response`（慢响应/加载态与超时反馈）、`unauthorized`（未登录/无权限/凭证失效拦截）、`refresh`（关键流程中刷新页面）、`back`（浏览器后退与前进历史一致性）、`duplicate_submit`（连续重复点击提交）、`error_recovery`（报错后修改重试恢复）、`cross_device_access`（跨设备/远端私网视口与地址可达）、`worker_offline`（算力 Worker 离线时的排队/降级提示）、`service_recovery`（依赖服务恢复后的状态卡与功能自愈）、`network_change`（网络切换/断网重连或热点受限提示）。

### 6.7 安全生产线上验收与最小脱敏证据契约 (Safe Production Acceptance & Minimal Desensitized Evidence)
1. **生产环境安全边界**：线上生产入口执行 Playwright 验收时，**MUST** 仅使用只读查询或专用的隔离可恢复低风险测试数据（`isolated_recoverable_test_data = true`）；**MUST NOT** 审批晋升正式知识条目（`formal_knowledge_approved = false`），**MUST NOT** 修改或删除真实用户业务记录（`real_user_records_mutated = false`），**MUST NOT** 触发未经授权的真实付费模型消耗（`unauthorized_paid_model_calls == 0`），且 **MUST** 显式区分并标注受控模拟推理与已授权真实推理（`inference_mode` 为 `MOCK_DECLARED`、`LIVE_AUTHORIZED` 或 `READ_ONLY_NO_INFERENCE`，严禁拿 Mock 推理冒充线上真实模型推理已验证）。
2. **八字段最小脱敏场景证据**：每条执行的探索式用户旅程场景 **MUST** 记录以下 8 项最小脱敏结构化证据（不得包含明文密钥、会话 Cookie、Token 或私人原件正文）：
   - `scenario_id`：场景唯一标识；
   - `user_goal`：真实终端用户意图描述；
   - `entry_and_runtime_identity`：实际访问的正式入口 URL 与核验到的运行态身份（`LIVE_COMMIT` / 制品摘要）；
   - `core_actions`：通过真实浏览器 UI 执行的核心交互步骤序列（与前置/后置 API 显式分离）；
   - `assertions`：业务目标、状态卡、回环链接、持久性或账本一致性强断言清单；
   - `actual_result`：实测观测结果与最终判定状态；
   - `failure_or_trace_ref`：失败诊断、截图或 Playwright Trace 脱敏引用（通过时记录关键截图/日志引用或 `NONE`）；
   - `cleanup_result`：隔离测试数据清理/回滚结果（纯只读场景显式记录 `READ_ONLY_NO_CLEANUP_REQUIRED`）。
