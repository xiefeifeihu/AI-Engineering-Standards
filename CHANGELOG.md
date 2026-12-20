# AI Engineering Standards - Changelog

All notable changes to the AI Engineering Standards baseline are documented in this file.

## [Unreleased]

_No unreleased changes._

## [3.3.0] - 2026-12-20

> RELEASE_STATUS=RELEASED | VERSION=3.3.0 | TAG=v3.3.0 | PEELED_COMMIT=a15506eebc20f828a8d11d5a278806c729791641 | TAG_OBJECT_SHA=2bc9479fe21ad57e82aab62fe2dd1afa12543afc | MAIN_CI=PASS (Run 50629065020, 474 tests per platform, Tag Publish Job 156228675086 PASS) | RELEASE_PROFILE=PERSONAL_LOCAL | TASK_ID=Std-033-CONSOLIDATE-V330-COLLAB-AND-CLOUD-ANCHOR-RELEASE

### Consolidated Minor Non-Breaking Release (`v3.3.0`)

- **Std-030 切换认证完整性补强 (`F04`–`F11`，来源 `876cdfa` + `9303b51` 完整保留并加固)**：
  - **监听观测完整性与网桥分类 (`F04` / `F07`, `tools/check-shared-inference.py`, `tools/validate_shared_infra_cutover.py`, `STD-002` §3–§4)**：强制校验 `collected_at`、`collector`、覆盖 `18317`/`18318` 的 `scan_scope`、`collection_status=COMPLETE` 与 `listeners`，严格区分 8 种观测状态（含 `VERIFIED_ZERO_LISTENERS`、`NOT_COLLECTED`、`UNPROVEN_EMPTY_LIST`、`PARTIAL_COLLECTION`、`COLLECTION_FAILED`、`VERIFIED_LEGACY_DOCKER_BRIDGE`、`CONFIRMED_SSH_TUNNEL`、`UNVERIFIED_OR_INVALID_TARGET`）；部分采集中若已观测到 `18317` SSH 隧道或非法转发保持 `FAIL` 不降级；拦截已退役 `18318 -> 18317` 转发，兼容无监听清退终态。
  - **跨仓 `8+2` 追加式联合证据与多子目录受控边界 (`F05` / `F06` / `F08` / `F10`)**：支持 Hub 8 项与 AI-KB `T02`/`T04` 独立来源只读汇总（`merge-joint`），允许跨仓不同 Commit 与执行时间，保留原始 `NOT_FOUND` 且强制 `retroactive_backfill_claimed=false`，禁止重复 `case_id` 覆盖或 `result`/`status` 矛盾，强制受控任务级用例归属清单、`runtime_config` 纪元兼容性、规范化 SHA-256 摘要分类、防符号链接/NTFS Junction 逃逸及 Owner 批准实体核验。
  - **正式组件不变量级别与精简无 Git 容器运行身份 (`F09` / `F11`, `tools/standards_sync/core.py`, `STD-012` §3, `STD-031` §5.2)**：严格区分 `BASIC_REACHABILITY`（如 TCP 连通、`systemd active`、CPA `401`、Ollama `/api/tags 200`）与 `FORMAL_INVARIANT_VERIFICATION`（Vault `mtls` + `monotonic_revocation` + `audit_append_only` 正向证明，零生产秘密入库）；在无 `git` CLI 的精简容器中诚实区分 Git 已验证、受信任构建制品摘要/构建元数据验证、`UNVERIFIABLE_NO_GIT`（`CONTAINER_GIT_UNAVAILABLE`，`release_gate_satisfied=false`）、提交不匹配与元数据缺失/冲突；AI-KB 候选提案继续保持 `CANDIDATE` / `PROPOSED` 状态。
- **Std-031 多 AI 协作治理、单写者规则与分级预授权发布 (`c4ecf11`, `STD-032` §1.3.1, `STD-034` §17, `AGENTS.md`/`CLAUDE.md`/`GEMINI.md`)**：
  - 固化 Owner 唯一正式批准权、多智能体并行协调器单写者规则（`@coordinator` / `COORDINATOR_SINGLE_WRITER`）、标准 8 行会话任务头（`TASK_ID`、`CHANGE_TIER`、`AUTO_RELEASE_ON_VERIFY_PASS`、`WORK_SCOPE`、`FORBIDDEN_TOUCH`、`RECEIPT_REQUIRED`、`RECEIPT_FORMAT`、`RETURN_TO_MAINLINE`）与自然语言缺省安全兜底（默认 `AUTO_RELEASE_ON_VERIFY_PASS=false`，涉基础设施/跨仓/破坏性/付费/正式 Tag 自动升档 `TIER_2_INFRA_OR_COST`）。
  - 区分 `TIER_1_APP_PATCH` 条件预授权连续发布与 `TIER_2_INFRA_OR_COST` 强制两步制；统一 `COMPACT_5_FACTS` 五事实回执；严格隔离 `D2` 独立评审与 Owner 批准（禁止测试合成夹具冒充正式审批）；明确 `STD-032` §1.3 日常 `PERSONAL_LOCAL` 优先免除 12 阶段与七组重仪式。
- **Std-032 分布式云控制锚点、Local CPA 默认拓扑退役、十进制 `500 MB/天` 热点硬熔断与 3-2-1 加密备份 (`bed6265` 整合补强, `STD-002` §7, `STD-012` §4, `STD-032` §1.3.2, `tools/hotspot_traffic_guard.py`)**：
  - **正交解耦与双 PC Local CPA 默认退役**：`release_profile=PERSONAL_LOCAL` 与 `deployment_target`（`LOCAL_WSL` | `CLOUD_CONTROL_ANCHOR`）、`compute_role`（`CONTROL_PLANE` | `STATELESS_WORKER`）及 `network_cost_mode`（`UNMETERED` | `METERED_HOTSPOT`）正交解耦；记录 Owner `2026-12-20` 拓扑交接中 `OCI-161` 为当前部署实例及双 PC `cpa-local` 默认退役（`desired_state: RETIRED`，统一由 7×24 Cloud CPA 当前实例 `https://cpa.in.ecarx.eu.org/v1` 服务，保留四层拓扑兼容与 `v3.2.0`–`v3.2.2` 历史事实，不硬编码为唯一合法地址；保持 Hub/AI-KB `hub_override_forbidden=true` 与独立 Vault `127.0.0.1:8443` 回环 mTLS）。
  - **十进制 `500 MB/天` 热点硬熔断与单位口径说明 (`524288000 -> 500000000`)**：将早期未发布候选分支 `bed6265` 中的二进制 `500 * 1024 * 1024 = 524,288,000` 字节（`500 MiB`）统一收紧为十进制 **`HOTSPOT_DAILY_CAP_BYTES = 500,000,000` 字节（`500 MB/天`）** 与 **`80%` 预警 `400,000,000` 字节**（不触碰历史已发布定义）；保留 `HOTSPOT_VETO_OVERRIDES_SSID=true` 与四重识别规则（未知网络/缺失遥测 Fail-Closed），实现北京时间（`UTC+8`）双向流量、原子并发预算预留、分块中途重检暂停、SHA-256 快照重启持久化、负值/回退/跨日/网络切换零误放行及 `REFERENCE_POLICY_EVALUATOR` 职责边界说明。
  - **3-2-1 公钥加密备份与恢复 11 项不变量**：补齐 3 副本、2 独立介质/故障域、`>= 1` 异地副本、离线/隔离副本适用性、受控公钥加密、私钥零同域无保护存放且零云端常驻、摘要/时间/范围/恢复身份记录、隔离恢复演练验证（`backup_generation_status=PASS != restore_verification_status=PASS`）及热点 `0 B` 护栏。
- **Std-033 `PERSONAL_LOCAL` 云锚点远端发布回滚、探索式真实用户旅程验收与 `v3.2.x` 兼容保障 (`STD-032` §1.3.3, `STD-015` §6, `STD-031` §5.3, `tools/validate_personal_local.py`)**：
  - **云锚点八步远端发布与五态终态 (`STD-032` §1.3.3)**：定义 8 步最小发布链、7 字段不可变发布身份（拒绝裸 `:latest`/`:prev`）、单写者发布互斥锁、受控私网与强制主机身份校验（禁止 `StrictHostKeyChecking=no`）、诚实切流影响声明、5 要素可核验回滚点、数据库不可逆迁移护栏、线上真实入口验收铁律及 5 类终态严格区分（`RELEASE_FAILED_ROLLED_BACK` 回滚成功严禁冒充 `RELEASE_SUCCEEDED`）。
  - **探索式真实用户旅程 Playwright 验收 (`STD-015` §6)**：要求从真实可见 UI 入口出发（API 仅限前置准备与独立复核）、验证业务终态与刷新持久化/幂等、**零假离线卡片**（`ONLINE`/`OFFLINE`/`UNKNOWN`/`STALE`/`UNAUTHORIZED` 附观测主体/时间/来源）、**零跨机回环死链**（区分远程服务端错误 `127.0.0.1`/`localhost`/`::1` 与本机回环 mTLS/本地 Agent 合法语义）、**零未收口挂起配额**、12 类风险探索反例（无相关能力可附据标记 `NOT_APPLICABLE`）、零未授权付费安全生产验收及 8 字段最小脱敏证据。
  - **`v3.3.0` Minor 非破坏性兼容与向后兼容验证**：`v3.2.x` 既有合法记录 100% 原样通过（`deep_diff_schema` 相对 `v3.2.2` `breaking_changes=[]`），同时拦截省略版本字段或切换部署目标枚举的门禁降级绕过，保留 `v3.2.0`、`v3.2.1`、`v3.2.2` 历史不可变附注 Tag 原样不变。
- **Std-033 候选 D2 独立评审发现项全量闭环 (`D2-F01`–`D2-F05`)**：
  - **`D2-F01`（P0 双平台 CI 自锁测试隔离）**：在 `tests/test_baseline_sync_and_approval_governance.py` 使用隔离合成 Git bare remote + 无本地 `refs/heads/main` 功能分支及 `detached HEAD` 夹具复现并闭环自仓先序 Tag CI 失败自愈逻辑，严格保留消费端 `BLOCK`、Tag 漂移 `BLOCK`、`main` 缺失 `NOT_VERIFIABLE` 与离线不伪造 `self_ci_deadlock_bypass`。
  - **`D2-F02`（P0 Windows 8.3 短长路径规范化与重解析点防逃逸）**：在 `tools/validate_shared_infra_cutover.py` 分离词法校验与 Win32 `GetLongPathNameW` 无跟随长路径归一化，解决 `RUNNER~1` vs `runneradmin` 误判 `OUTSIDE_EVIDENCE_ROOT`，同时完整保留逐段 Symlink/NTFS Junction/Reparse Point 拦截、兄弟前缀防护、跨盘/`..` 越界阻断与未创建输出目标父目录核验。
  - **`D2-F03`（P1 热点并发分块预算原子占用与双向去重）**：在 `tools/hotspot_traffic_guard.py` 同一受控临界区与文件锁事务内完成 `next_chunk_bytes` 预算复核与分块占用（阻断并发越过十进制 `500,000,000 B` 上限及同流零进展重复授权），消除分块未发送预留泄漏、NIC 累计增量与任务结算重复计费，以及北京时间零点跨日、快照重启与 `METERED_HOTSPOT <-> UNMETERED` 切换失真。
  - **`D2-F04` & `D2-F05`（P1/P2 云锚点发布证据贯穿一致性、3-2-1 物理故障域剥离与结构化步骤角色）**：同步加固 `tools/validate_personal_local.py`、`schemas/release-engineering.schema.json` 与 `STD-032` §1.3.2–§1.3.3，阻断 `deployment_target` 跨层静默降级与显式 `LOCAL_WSL` 绕过远程部署门禁（兼容 `v3.2.x` 纯本地及辅助 SSH Git/备份流程），强制 `CLOUD_CONTROL_ANCHOR` 四项连接安全常量，拦截提交链冲突、扩展浮动标签、回滚镜像碰撞、非成功终态标 `PASS` 及候选/回环环境冒充线上终验，并在 `evaluate_encrypted_backup_321_contract()` 严格剥离物理存储介质、独立故障域、逻辑存储层、独立主机与异地隔离。
  - **发版前终审加固 (`D2-NEW-01`–`D2-NEW-11` & CI 瞬时错误容错)**：为 `TaskBudgetTracker` 增加任务级因果 `nic_attributed_ceiling_tx/rx_bytes` 阻断跨任务与空闲检查点后的 OS 网卡增量补贴；统一本地目标（含 `LINUX_CONTAINER`）与远程目标（`CLOUD_CONTROL_ANCHOR` / `CONTROLLED_REMOTE_DEPLOYMENT`）防降级门禁；强制所有自动升档 `TIER_2_INFRA_OR_COST` 触发项校验 `owner_step2_approval` 并拒绝 AI 审阅者替代 Owner 签批；对齐 `schemas/runtime-acceptance.schema.json` 与 Python 校验器（`environment_tier`、`live_inference_claimed`、非零摘要、12 类唯一反例与场景 `PASS`）；加固 `resolve_runtime_standards_identity` 损坏 `trusted_artifact_manifest` 阻断、`validate_shared_infra_cutover.py` 自签批与异常 CLI JSON 拦截、`check-shared-inference.py` `--cpa-local-desired-state RETIRED` 与受控自定义私有 HTTPS 选项、`release_evidence.py` GitHub API 瞬时 `HTTP 502/503/504/429` 有界重试，以及 `AGENTS.md`/`CLAUDE.md`/`GEMINI.md` 薄引用和规范头部同步。

## [3.2.2] - 2026-12-17

> RELEASE_STATUS=RELEASED | VERSION=3.2.2 | TAG=v3.2.2 | PEELED_COMMIT=badff33154eab0c3ad32f6fe5f83aff3c3c79624 | TAG_OBJECT_SHA=2586c2f2a7eced61d52f03f5084c8a616b5da5ee | MAIN_CI=PASS (Run 50064246139, 406 tests per platform, Tag Publish Job 154349853782 PASS) | RELEASE_PROFILE=PERSONAL_LOCAL

- **突破 Standards main CI 循环自锁并签发全绿 `v3.2.2` 官方附注 Tag**：
  - 修复 `tools/standards_sync/core.py` 的 `verify_project_lock` 与 `.github/workflows/standards-ci.yml`：当且仅当校验 Standards 仓库自身且本地/远端锁定四元组一致时，防止前序历史 Tag 失败的 `main` CI 阻塞当前修复提交的自我恢复；下游消费仓继续严格校验官方 `main` CI 绿灯，远端 Tag 漂移时自身仍严格阻断。
  - 保留历史不可变 `v3.2.0` 与 `v3.2.1` 附注 Tag 原样不变，通过 `main` 双平台 CI 全绿后由官方工作流签发 `v3.2.2` 附注 Tag，正式恢复下游 `AI-KB` 与 `AI-Engineering-Hub` 的 `verify-lock` 及 Hub `standards_resolver` 校验通行。

## [3.2.1] - 2026-12-17

> RELEASE_STATUS=RELEASED | VERSION=3.2.1 | TAG=v3.2.1 | RELEASE_PROFILE=PERSONAL_LOCAL | MAIN_CI=NOT_VERIFIABLE (local full verification PASS; remote dual-OS CI not executed in PERSONAL_LOCAL mode)

- **Std-030 独立评审修复与补丁签发 (`STD-002 v2.0.0` / `STD-033` / `v3.2.1`)**：
  - **F01 严格生效门禁与三层实体证据校验**：保持 `schemas/shared-infra-ownership-transition.schema.json` 根 Schema 历史兼容；在 `#/$defs/effective_gate` 引入 `#/$defs/durable_evidence_ref` 拒绝空串、纯空白、路径穿越、绝对路径与临时 `.artifacts/` 引用；新增官方复用校验器 `tools/validate_shared_infra_cutover.py`，独立输出 `root_schema_status`、`strict_gate_status`、`physical_evidence_status` 与 `listener_classification_status`，执行受控证据根目录校验、防穿越/防符号链接逃逸、文件 SHA-256 一致性、`T01`–`T10` 逐项追溯与 `cpa`/`ollama`/`vault` 独立冒烟校验。
  - **F02 `18317`/`18318` 端口与转发目标严格分类**：重构 `tools/check-shared-inference.py` 的 `classify_port_18318_binding` 与回环地址/端口/进程/脚本解析逻辑，禁止字符串前缀或文件名子串放行，区分 `18317` 非 SSH 占用（`FORBIDDEN_RESERVED_LEGACY_PORT`）与已确认 SSH 隧道（`FORBIDDEN_LEGACY_SSH_TUNNEL`），并将分类逻辑接入 `tools/validate_shared_infra_cutover.py`。
  - **M5 追加式长期证据契约与 `PERSONAL_LOCAL` 候选登记**：在 `STD-002` §3.1、`STD-033` §10.5 与 `docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md` §3.1 固化原始 M5 不可变 + 独立补充记录 SHA-256 关联契约；在 `docs/DECISION-RECORD.md` §2.1 登记后续候选提案 `CAND-PL-001`（`PROPOSED`）。
  - **工程规则纳入受控跟踪与下游解锁**：将 `GEMINI.md` 纳入 Git 管理并接入薄引用边界回归检查，签发正式附注 Tag `v3.2.1`（保留历史不可变 `v3.2.0` Tag `dc4d2e088a539a057113d6f11de50cbb867c265c` / `837a2f00756905aceb902afb47dc36e248578bc3` 不变），解除下游消费端保持锁定 `v3.2.0` 时的 `UNAUTHORIZED_POST_TAG_COMMIT_BLOCKED` 阻断。

## [3.2.0] - 2026-12-16

> RELEASE_STATUS=RELEASED | VERSION=3.2.0 | TAG=v3.2.0 | PEELED_COMMIT=837a2f00756905aceb902afb47dc36e248578bc3 | TAG_OBJECT_SHA=dc4d2e088a539a057113d6f11de50cbb867c265c | RELEASE_PROFILE=PERSONAL_LOCAL | MAIN_CI=NOT_VERIFIABLE

- **Std-030 共享 AI 基础设施所有权单版本双态契约 (`STD-002 v2.0.0`)**：定义 `TRANSITION` 与 `EFFECTIVE` 双态契约、`schemas/shared-infra-ownership-transition.schema.json`、Cloud CPA 官方私有直连入口 `https://cpa.in.ecarx.eu.org/v1`、永久废弃 `18317`/`18318` SSH 隧道与 `cloud-cpa-tunnel.cmd`、独立回环 Vault Owner（`127.0.0.1:8443`）隔离及六项迁移红线。

## [3.1.0] - 2026-12-14

> RELEASE_STATUS=RELEASED | VERSION=3.1.0 | TAG=v3.1.0 | PEELED_COMMIT=a7fbbb90507519ac089ca9a805113e583d149249 | TAG_OBJECT_SHA=fae1ecb5a2d992acaedae2eccd3b175966d5966c | MAIN_CI=PASS (Run 49231914822, 382 tests per platform)

- Std-027 实现个人本机四步发布。Std-028 已核验本机发布身份。Std-029 更新自锁、[正式凭证](docs/release-evidence/v3.1.0.json)和交接，保留无 PR 快进合入事实。

- STD-032 与 STD-034 为单人本机服务增加四步默认流程，取消远端 CI、Runner、PR、云端制品与日常 ZIP 依赖。STD-014/015/016/017/031/033 同步适用范围。
- 新增 tools/validate_personal_local.py，供单脚本核对本地服务自动化记录。原审批、两阶段证据及团队校验仍可用。
- 迁移时先核对各自锁和授权，再按 STD-032 §1.3 切换入口。回退可恢复旧脚本与策略，旧版标签、锁和发布记录不变。

## [3.0.2] - 2026-11-25

> RELEASE_STATUS=RELEASED | VERSION=3.0.2 | TAG=v3.0.2 | PEELED_COMMIT=0c1b48a1a6ac2f205ca77b2c34665704f44044f6 | TAG_OBJECT_SHA=56578f1b790ea4356cb671cdf1e3348cbd85f9ca | MAIN_CI=PASS (Run 45559795518, 359 tests)
>
> **v3.0.2 正式发布 (PR #16 已由 Owner 合入 `main`，Main CI 双平台全绿，Annotated Tag `v3.0.2` 成功发布)**：
> - **PR #16 (`fix/std-024-consumer-ci-provenance-hardening`) — 候选实现与发布合并来源 (`Std-024` / `Std-025`)**：最终候选 HEAD `ba39c93b4818e54b95b27e2c6565e36b3d676f0e`（Push Run `45556424416` [Ubuntu `139009455513` / Windows `139009455910`] PASS，PR Run `45556433037` [Ubuntu `139009481738` / Windows `139009481907`] PASS，359 tests PASS），已由 Owner (`xiefeifeihu`) 于 `2026-11-25T06:19:53Z` 合入 `main`（Merge Commit: `0c1b48a1a6ac2f205ca77b2c34665704f44044f6`）。原草稿 PR #15 (`docs/std-023-v3-0-1-post-release-closeout`, HEAD `a0b2de23d007754c5551c17de4c77872e1d8212a`) 在完成 13/13 路径覆盖与语义核对后已按 `CLOSED / SUPERSEDED / NOT_MERGED` 关闭。
> - **Main CI 与官方 Tag 签发**：Main CI Run `45559795518` 双平台全绿（Ubuntu Job `139020496211` PASS, Windows Job `139020496643` PASS, 359/359 测试全量通过，0 failed, 0 skipped），Tag Publish Job `139026054533` 于 `2026-11-25T06:33:43Z` 成功签发不可变 Annotated Tag `v3.0.2`（Tag Object SHA: `56578f1b790ea4356cb671cdf1e3348cbd85f9ca`，Peeled Commit: `0c1b48a1a6ac2f205ca77b2c34665704f44044f6`）；历史 `v3.0.0` 与 `v3.0.1` Annotated Tag 及发布凭证保持不可变。
> - **Std-026 发布后资料与证据收口**：新增独立正式发布凭证 [`docs/release-evidence/v3.0.2.json`](./docs/release-evidence/v3.0.2.json)，将 Standards 自身锁定（`standards.lock.json` 与 `engineering-manifest.yaml`）同步推进至已正式发布的 `v3.0.2`（在 `previous_locks` 完整保留 `v2.10.0` / `v2.11.0` / `v3.0.0` / `v3.0.1`），并刷新 `README.md`、`CHANGELOG.md`、`docs/DOCUMENT-INDEX.md`、`docs/当前权威基线.md`、`docs/CROSS-SESSION-HANDOFF.md` 及 `Std-025`/`Std-026` 任务交接快照（保留全部 14 份受控文档 `IN_REVIEW` 状态不变）。

### Fixed & Hardened (`Std-024` / F19–F22)
- **F20 六维真实 Hub CI 回归与门禁契约补齐 (`tools/standards_sync/core.py`)**：补齐 Hub Run `45310932802` 第 6 维 `release_gates`（Job `138166184132`, `python scripts/ci/verify_delivery_contract.py --mode DEVELOPMENT --run-pytest`）真实重放与结构化 `G01–G12` 校验（10 `PASS` + 2 合法 `NOT_APPLICABLE`），确保六维证据分别使用真实 `test_execution` / `scan_execution` / `release_execution` 类型并严格对账实际执行数。
- **F21 源码身份 Fail-Closed 与 Scan/Release 指标严格对账 (`tools/standards_sync/core.py`)**：
  - 严格隔离 `checkout_requests`、`expected_sha_env_declarations` 与 `authoritative_source_commits`，禁止仅凭 `with.ref` 或 `EXPECTED_SHA` 环境变量自证源码检出成功；缺失 GitHub API 必要身份字段（`run.id`、`run.event`、`job.run_id`、`job.head_sha`、`job.steps`）或检出仓库/路径越界/不匹配时强制拒绝。
  - 增加通用命令作用域提取（`_extract_step_exec_text_for_command`）与 JSON 花括号深度追踪，禁止无关 `pytest`、`OVERALL=PASS` 或跳过用例冒充 `scan_execution` / `release_execution` 通过。
- **F22 验收包覆盖审计原因校验与事务恢复闭环 (`scripts/package_acceptance.py`)**：授权覆盖（`--allow-overwrite`）强制要求非空、非占位真实 `--overwrite-reason`（预检失败零写入）；将 `overwrite_audit.jsonl` 的备份、暂存（支持失败注入测试）、原子替换、回滚与崩溃恢复前后文件身份校验（`previous_*_sha256` / `new_*_sha256`）完整纳入可恢复事务边界，确保审计写入或替换失败时历史 ZIP/Sidecar/Manifest/Audit 零损坏。
- **F19 协调 `Std-023` (PR #15) 收口与 v3.0.2 发布候选准备**：在保留不可变 `v3.0.0` / `v3.0.1` Tag、`v3.0.1` 正式发布凭证与锁同步、以及全库 14 份受治理文档 `IN_REVIEW` 审批状态（附修正分类勘误：`PROTOTYPE-UX.md=AI_APPROVABLE`、`Standards消费端接入与工具使用协议.md=OWNER_MANDATORY`）的前提下，将 `VERSION` 推进至 `3.0.2` 发布候选，确保合入 `main` 并通过 Main CI 后可按原契约自动签发 `v3.0.2` Tag。

## [3.0.1] - 2026-11-23

> RELEASE_STATUS=RELEASED | VERSION=3.0.1 | TAG=v3.0.1 | PEELED_COMMIT=4facfdcd17a3003f04e7deaa3dbdcb320ff82afa | TAG_OBJECT_SHA=a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4 | MAIN_CI=PASS (Run 45099701154, 336 tests)
>
> **v3.0.1 正式发布 (PR #13 候选合并 + PR #14 最终修复合并，Main CI 双平台全绿，Annotated Tag v3.0.1 成功发布)**：
> - **PR #13 (`release/std-020-v3.0.1`) — v3.0.1 发布候选来源 (`Std-020`)**：`candidate_commit=beac5acd7f3cdb86478c4eb733353dde9bf27f58`，HEAD `b373ca0d11b7a2ec6753d256db83f2ed3acf2fb0`（Push Run `44502018815` / PR Run `44502034034` PASS），已由 Owner (`xiefeifeihu`) 于 `2026-11-20T01:35:25Z` 合入 `main`（Merge Commit: `b1a2e55a1612b5f9833d844479116c2ddb8e2d1c`），合并 PR #12 (`c94e4f2fc8b72717f0c72f879584119a020c94e2`, Main CI Run `44259959029` PASS) 后推进 F13–F16 候选契约闭环。
> - **PR #14 (`fix/std-021-mainline-snapshot-first-parent`) — 最终修复与合并来源 (`Std-021` / `Std-022`)**：HEAD `4bffd3b280002e54c15ba2731fc2a3e144962319`（Push Run `45095143704` / PR Run `45095147625` Windows & Ubuntu PASS, 336 tests PASS），已由 Owner (`xiefeifeihu`) 于 `2026-11-23T02:21:03Z` 合入 `main`（Merge Commit: `4facfdcd17a3003f04e7deaa3dbdcb320ff82afa`）。
> - **Main CI 与官方 Tag 签发**：Main CI Run `45099701154` 双平台全绿（Windows Job `137447449532` PASS, Ubuntu Job `137447449908` PASS, 336 项测试全量通过），Tag Publish Job `137451350401` 于 `2026-11-23T02:33:54Z` 成功签发不可变 Annotated Tag `v3.0.1`（Tag Object SHA: `a712e1689dbd62dc87ecb166e60cc17b6c7fa1c4`，Peeled Commit: `4facfdcd17a3003f04e7deaa3dbdcb320ff82afa`）；历史 `v3.0.0` Tag（`8256bb384e62894219db0992a2cb57e16d4fa8cd` -> `8b223019c254e0edeb94576b94af46c1e48b0316`）保持不可变。
> - **Std-023 发布后资料与证据收口**：新增独立正式发布凭证 [`docs/release-evidence/v3.0.1.json`](./docs/release-evidence/v3.0.1.json)，将 Standards 自身锁定（`standards.lock.json` 与 `engineering-manifest.yaml`）同步至已正式发布的 `v3.0.1`（保留 `v2.10.0` / `v2.11.0` / `v3.0.0` 于 `previous_locks`），完成 `Std-020` R7/R8 发布后证据收口并刷新当前权威基线与跨会话交接文档。

### Added
- **F17 / F18 主干 Merge Commit 第一父链快照核验与 PR 合并后身份一致性修复 (Std-021 / STD-034 / STD-035)**:
  - **Main Merge Commit 第一父链快照验证修复**：在 `tools/generate_engineering_baseline.py` 与 `tools/generate_handoff.py` 的 `verify_git_snapshot_facts()` 中对 `remote_main_head` 历史快照查询补充 `--first-parent`，避免遍历 PR 第二父链而将特性分支提交误判为历史 `origin/main`；同时保持当前功能分支 `expected_capture_head` 语义不变。
  - **Baseline / Handoff 合并后 PR 身份一致性修复**：在 `tools/generate_handoff.py` 中补齐与 Baseline 对齐的 `MERGED` PR 身份校验与渲染逻辑，强制校验 `verify_candidate_pr_merge_event()` 并输出 `candidate_pr_merge_commit`、`candidate_pr_merged_by` 与 `RELEASE_STATUS=MERGED_PENDING_TAG`；同步更新权威基线与跨会话交接文档以真实反映 PR #13 已合并状态。
  - **真实 Merge Event 与后续 PR 事件验证**：在 `tools/release_evidence.py` 的 `resolve_and_verify_candidate_pr_merge_event()`、`verify_candidate_pr_merge_event()`、`verify_live_pr_identity()` 与 `verify_candidate_pr_section()` 中完善 `MERGED` 状态下的真实 GitHub PR API Merge Event 核验：当 `allow_offline=False` 时强制实时查询 GitHub PR API 并 fail-closed（静态 `candidate_pr_merge_event` 不得替代在线核验，若同时提供则必须与实时 API 返回值逐项一致）；强制校验 `number` 存在且精确匹配、`base.repo.full_name` 与目标仓库完全一致、`merged=true`、`merged_by=owner`、`base.ref=main`、`head.sha>=candidate_commit`、`merge_commit_sha` 合法且非历史污染；严禁未创建 `v3.0.1` Tag 前输出 `RELEASED`，并在后续 `pull_request` CI 事件中继续严格拦截仍记录为 `OPEN` 的 `LIVE_PR_STATE_MISMATCH`。
  - **新增回归测试**：在 `tests/test_consumer_integration_contract.py` 新增基于真实临时 Git 仓库与合并提交图（`M^1=A, M^2=B`）的 F17 正负向回归测试；在 `tests/test_baseline_sync_and_approval_governance.py` 新增覆盖 Baseline 与 Handoff 合并后 PR #13 身份、真实 Merge Event 实时可信链（含 `number` 缺失/错误、`base.repo.full_name` 错误、API 不可用传伪造 JSON、JSON 与实时 API 不一致等全部负向场景）、后续 `pull_request` 事件、API 不可用降级/阻断及 `RELEASED` 禁令的 F18 回归测试。
- **F12 回滚 Commit 级内容绑定与打包器路径安全/崩溃恢复/跨进程并发锁加固**:
  - `rollback_lock`、`promote_upgrade` 与 `verify_approval_event_provenance` 对 `STANDARDS_LOCK_PROMOTION` / `LOCK_ROLLBACK` 强制基于 `commit_bindings.consumer.candidate_commit`（`prefer_git=True`，严禁静默回退工作区未提交文件）重算并双边校验 `content_bindings`，同时核验 `consumer.repository == engineering-manifest.yaml project.repository` 与消费端 Commit 可读性（缺失或不可读返回 `NOT_VERIFIABLE`）。
  - `scripts/package_acceptance.py` 强制执行 `task_id` 白名单（`^[A-Za-z0-9_-]+$`）、严格 SemVer、解析后路径边界包含校验（`.artifacts/acceptance/` 与 `.artifacts/packages/`）与全链路符号链接拒绝（预检失败零写入）；新增按 `(task_id, version)` 隔离的跨进程 OS 互斥锁（`msvcrt.locking`/`fcntl.flock`）、持久化 `flush`+`os.fsync` 备份与仅含受控相对路径的原子事务日志，以及启动/独立恢复入口 `recover_incomplete_package_transactions()`（覆盖 8 类事务状态、真实子进程崩溃恢复、`RECOVERY_FAILED`/损坏/篡改日志 fail-closed 阻断与重复恢复幂等性）。
- **基线生成器 Scope 彻底解耦 (F10 / STD-035)**:
  - 增加 `--scope {consumer,standards-release}` 参数（默认 `consumer`）。消费端工程仅校验自身 source_commit、文档完整性、SHA256、Git 快照及消费端真实 CI 证据，无需 Standards 发布证据；Standards 自身 CI 显式调用 `--scope standards-release` 执行全量语义事实校验。
  - 针对真实消费端工程夹具增加正向与反向作用域测试覆盖。
- **历史基线 Lock 回滚契约与官方 Tag 校验加固 (F11 / STD-034)**:
  - `schemas/standards-lock.schema.json` 允许历史 bootstrap lock 的 `approval_evidence_ref: null`；CLI `rollback` 强制要求 `--rollback-authorization-ref`，核心 API `rollback_lock` 彻底移除 `require_authorization=False` 安全旁路（传入 `False` 与无授权均直接拒绝），授权检查与摘要核验在任何远端查询或文件写入前完成。
  - 加固 `verify_official_historical_tag`：强制校验官方 Tag Object、Peeled Commit、`main` 祖先关系与 `VERSION` 文件真实可读；`standards_root` 缺失、Git 对象缺失或远端不可达返回 `NOT_VERIFIABLE`，`VERSION` 或 Tag 不匹配返回 `FAIL`（不得跳过必要验证）。
  - 历史 Lock 缺失 CI 记录时默认标记为 `NOT_VERIFIABLE`，严禁假定或自动回退为 PASS；`promote_upgrade` 保存历史 Lock 至 `previous_locks` 时同样严格继承或默认 `NOT_VERIFIABLE`。
- **单 Owner 双 Commit PR Merge Event 审批契约方案 C (F12 / STD-034)**:
  - 修复 `promote_upgrade` 双 Commit 语义混淆：强制消费端 `consumer.candidate_commit` 与规范端 `standards.peeled_commit` 严格独立（禁止 `consumer.candidate_commit == standards.peeled_commit`，分别校验 Consumer PR HEAD 与 Standards Tag/Peeled Commit）。
  - 实现 `content_bindings`（`ci_job_mapping_sha256`、`lock_manifest_sha256`）从实际工作区文件或受控 Git Commit 的规范化重算与双边比对；任一内容修改导致审批失效，文件或提交不可读返回 `NOT_VERIFIABLE` 或阻断。
  - 强制要求审批记录与 `approval_event` 内部的 `commit_bindings` 与 `content_bindings` 逐字段匹配、`event_timestamp == merged_at`，严禁智能体自批/合并与单 Commit 遗留旁路绕过。
  - 彻底废除未实现的 `SIGNED_OWNER_EVENT` 伪枚举。
- **验收打包器可恢复多文件事务与事务日志加固**:
  - `scripts/package_acceptance.py` 彻底移除对 `task_id` 和 `version` 的静默回填逻辑，缺失必需字段时立即显式报错；强制要求 `run_id`、`task_id`、`version` 参数一致性并持久化写入 `manifest.json`。
  - 从 Manifest 临时写入开始，将 Manifest、ZIP、Sidecar (`.sha256`) 临时写入及解压 SHA-256 验证全部纳入同一可恢复多文件事务（显式采用前置备份、`.tx_journal_*.json` 事务日志与临时还原文件+原子替换回滚）；覆盖 Manifest 替换失败、ZIP 写入失败、ZIP 成功/Sidecar 失败恢复、原文件恢复失败与清理失败场景，杜绝新 ZIP + 旧 Sidecar 混合状态。
- Standards consumer impact now reports separate Standards input/target commits and consumer HEAD/worktree identity, with line-addressable guidance findings.
- Added regression coverage for local-clone discovery provenance, missing Git ancestry objects, dirty consumer worktrees, multiline HTML comments, absolute paths, and historical snapshot ancestry.

### Changed
- Historical baseline/handoff snapshots only bypass the 24-hour freshness window after Git ancestry is proven; unknown or non-ancestor history remains non-verifiable or blocked.
- Consumer guidance scanning now handles multiline HTML comments and Windows/UNC absolute paths without suppressing non-historical current pins.
- Fixed Windows CI 8.3 short-path (`RUNNER~1` vs `runneradmin`) vs resolved boundary equivalence inside `scripts/package_acceptance.py` without relaxing symlink rejection across `.artifacts/acceptance/` and `.artifacts/packages/`.

## [3.0.0] - 2026-11-11

> RELEASE_STATUS=RELEASED | VERSION=3.0.0 | TAG=v3.0.0 | PEELED_COMMIT=8b223019c254e0edeb94576b94af46c1e48b0316 | TAG_OBJECT_SHA=8256bb384e62894219db0992a2cb57e16d4fa8cd | MAIN_CI=PASS (222 tests)
>
> **v3.0.0 正式发布 (PR #10 已由 Owner 合入 main，main CI 双平台全绿，Annotated Tag v3.0.0 成功发布)**：
> - PR #10 (`fix/std-016-merged-pr-run-evidence`) 已由 Owner (`xiefeifeihu`) 合入 official main（Merge Commit: `8b223019c254e0edeb94576b94af46c1e48b0316`），状态：`PR10=MERGED`。
> - main CI Run 42996232217 双平台全绿（Windows Job 130440909118 PASS, Ubuntu Job 130440909397 PASS, 222 项测试全量通过）。
> - Tag Publish Job 130442482801 成功发布不可变 Annotated Tag `v3.0.0`（Tag Object SHA: `8256bb384e62894219db0992a2cb57e16d4fa8cd`，Peeled Commit: `8b223019c254e0edeb94576b94af46c1e48b0316`）。
> - Standards 自身版本锁定已同步至正式已发布的 v3.0.0（`standards.lock.json` 与 `engineering-manifest.yaml`）。
> - Std-019 正式完成发布后工程资料收口与版本锁定对齐。

### Added
- **基线与交接作用域/字段唯一性校验与防绕过门禁强化 (STD-020 / STD-034 / STD-035 / Std-018)**:
  - 彻底消除 `generate_engineering_baseline.py` 与 `generate_handoff.py` 的首匹配绕过隐患：实现作用域标题唯一性提取器 (`extract_scope_content`)，规范作用域标题出现 0 次报错 `SCOPE_SECTION_MISSING`，>1 次报错 `DUPLICATE_SCOPE_SECTION`。
  - 实现基于行匹配集合的字段唯一性校验器 (`extract_line_field_matches` / `verify_scoped_field`)：规范字段出现 0 次报错 `MISSING_FIELD`，>1 次（无论是相同值还是冲突值）报错 `DUPLICATE_FIELD`，恰好 1 次时执行值校验。
  - 同行多次出现同一字段时逐个扫描捕获值，并仅对字段别名的重叠捕获去重；所有独立期望字段必须有显式校验规则，未配置时 fail-closed。
  - 整理 `docs/当前权威基线.md` 与 `docs/CROSS-SESSION-HANDOFF.md` 结构，确保机器校验标记 `(PR9_HISTORICAL_RELEASE_EVIDENCE)` 与 `(STD018_CURRENT_SNAPSHOT)` 全文各仅出现一次。
  - 新增双生成器 12 类负向测试用例 `test_b17`，严格覆盖重复作用域、重复字段、冲突字段、后置追加字段、字段缺失及文件篡改等拦截场景。
- **权威基线与交接事实对齐及核心 Commit 边界明确 (STD-020 / STD-034 / STD-035 / Std-018)**:
  - 记录 Std-018 源快照验证点：`STD018_SOURCE_COMMIT=94faab425899f7b3ade85112c8405679df46dfe3`，Push Run `42953706511` (Windows/Ubuntu PASS)，PR Run `42953714846` (Windows/Ubuntu PASS)，TEST_COUNT=220。
  - 标记任务最终完成：`Std018=COMPLETED`，记录最终文档输出 `STD018_FINAL_OUTPUT_COMMIT=f4cee41306cff68be2743036d64bb37d5b8c1b25`，Push Run `42969139490` (Windows/Ubuntu PASS)，PR Run `42969143389` (Windows/Ubuntu PASS)，全量测试 `TEST_COUNT=220` (PASS 220, FAILED 0, SKIPPED 0)，`PR9=MERGED`，`PR10=OPEN/DRAFT`。
  - 保持整体发布状态：`RELEASE_STATUS=CANDIDATE`，`MAIN_MERGED=true`，`RELEASE_TAG_NOT_CREATED=true`，`REISSUE_IN_PROGRESS=true`，未合入 main 并经 main CI 成功前严禁标记 RELEASED。
  - 纠正 `handoff/Std-016-V3-0-0-REISSUE-MERGED-PR-RUN-FALLBACK-v3.0.0-handoff.md` 历史交接快照 Commit 归属，准确记录 `OUTPUT_COMMIT=fd9dd6e0de9e5e1b00c5bfa1d0e213401fa90eb7` 与 220 项测试事实，消除将 PR9 候选 Commit `3361148` 误作为 Std-016 输出的矛盾。
  - 归档 Std-017 验收证据历史快照 `handoff/Std-017-V3-0-0-REISSUE-ACCEPTANCE-EVIDENCE-CLOSEOUT-v3.0.0-handoff.md`。
  - 修正 Std-018 跨会话交接快照 `handoff/Std-018-V3-0-0-REISSUE-CURRENT-BASELINE-HANDOFF-ALIGNMENT-v3.0.0-handoff.md`，准确记录 `OUTPUT_COMMIT=94faab425899f7b3ade85112c8405679df46dfe3`、`FINAL_OUTPUT_COMMIT=f4cee41306cff68be2743036d64bb37d5b8c1b25`、Push Run `42953706511` / `42969139490`、PR Run `42953714846` / `42969143389` 与 220 项测试事实，清除 PLACEHOLDER。
  - 更新权威基线 `docs/当前权威基线.md`，严格区分核心 Commit 事实边界（PR9 候选 `3361148`、Std-016 输出 `fd9dd6e`、Std-017 输出 `d00821e`、Std-018 输入 `d00821e`、Std-018 源快照 `94faab4`、Std-018 最终输出 `f4cee41`、当前 main HEAD `3cd42b6`、当前功能分支 HEAD `f4cee41`），并记录 `MAIN_CI_STATUS=WAITING_FOR_PR10_MERGE`。
  - 严格保护 `docs/release-evidence/v3.0.0-reissue.json` 中的 PR9 历史发布凭证，刷新活跃交接入口 `docs/CROSS-SESSION-HANDOFF.md` 为 Std-018 最新状态。
- **验收证据收口与纯净测试日志归档 (STD-016 / STD-020 / STD-034 / Std-017)**:
  - 纠正过程测试日志与独立诊断分离，提供 clean git status 与 220 项全量真实测试日志 `test_results.txt`。
  - 提交快照 `d00821e251bfe3c1495163b6af8af6c01210d5f4`，触发并通过 GitHub Actions 双平台真实 CI：Push Run `42942640853` (Windows/Ubuntu PASS, 220 tests PASS)，PR Run `42942649996` (Windows/Ubuntu PASS, 220 tests PASS)。
  - 生成 Std-017 验收交付包 `Acceptance-Std-017-V3-0-0-REISSUE-ACCEPTANCE-EVIDENCE-CLOSEOUT-v3.0.0.zip` (SHA256: `97d90be32a5dad6a5fa415eaea8c941248c2cecdae45491263f433cc6d40a0bd`) 并标记 `STATUS=COMPLETED`。
- **合并后历史 PR Run 关联信息丢失修复与 PR API Fallback 真实性核验 (STD-016 / STD-034 / STD-035 / Std-016)**:
  - 修复 `tools/release_evidence.py` 中的 `verify_single_github_run()`：当 PR 合并后 GitHub Actions 历史 Run 的 `pull_requests` 返回空列表时，使用独立发布证据中的 `pr_number`，通过 GitHub REST API 查询 `GET /repos/{owner}/{repo}/pulls/{pr_number}` 触发严格身份回退核验 (P1-A)。
  - 严格校验 6 大契约项：PR number 与 `expected_pr_number` 一致、PR `base.ref=main`、PR `head.ref` 与历史 Run `head_branch` 一致、PR `head.sha` 与历史 Run `head_sha` 一致、当 `pr_status=MERGED` 时 `merged=true` 且 `merged_at` 非空；网络异常或不可达时记录 `NOT_VERIFIABLE`，身份不一致判定 `FAIL`，严禁伪造 PASS (P1-B)。
  - 在 `.github/workflows/standards-ci.yml` 的 `validate-standards` Job 中补充最小必要只读权限 `pull-requests: read`，保留 `actions: read` 与 `contents: read`，保持零密钥安全与最小权限原则 (P1-C)。
  - 刷新独立发布证据、权威基线与跨会话交接中的历史 CI 事实至已验证 Commit `336114861b2c720106a6076956eef08c9cd6ded7`（Push Run 42843755347，PR Run 42843964061，全量 219 项测试双平台全绿），记录 PR #9 已合并事实与 Merge Commit `3cd42b69` 并保留 Std-015 历史快照 (P1-D)。
  - 新增单元与集成测试 `test_b15`，覆盖 9 大正负向场景，并在 `GITHUB_REF_NAME=main` 模拟环境中真实直连核验已合并 PR #9 历史 Run 通过 (P1-E)。
- **主干 CI 分支误判修复与发布证据分支严格绑定 (STD-015 / STD-034 / STD-035 / Std-015)**:
  - 在 `schemas/release-evidence.schema.json` 中新增必填字段 `push_head_branch`（类型 `string`，`minLength=1`），严格绑定历史 Push Run 真实所属分支，从契约层面防止环境分支覆盖 (P1-A)。
  - 修复 `tools/release_evidence.py` 中的 `verify_github_ci_runs()`：Push Run 的 `expected_head_branch` 必须且直接取自 `evidence["push_head_branch"]`，彻底消除 `effective_target_branch` 从 `GITHUB_REF_NAME` 错误推断导致 main Push CI 误判功能分支的历史缺陷；禁止缺少字段时回退默认分支；禁止模拟绕过生产验证 (P1-B)。
  - 补充关键回归测试用例 `test_b14`，在 `GITHUB_REF_NAME=main` 模拟环境中验证历史功能分支 Push Run（`head_branch=feat/standards-baseline-sync-governance`）验证通过，并覆盖 11 类分支缺失、分支不一致、PR 错误、base 非 main、workflow path 错误、repo 不匹配、未完成、Job 失败及 API 不可达等负向拦截与离线降级场景 (P1-C)。
  - 刷新独立发布证据、权威基线与跨会话交接中的历史 CI 事实至已验证 Commit `18a71b920c0dc162ae4f4c1ce35aad901bdba9d2`（Push Run 42835602231，PR Run 42835611644，全量 218 项测试双平台全绿），保留 Std-014 历史快照并生成 Std-015 新快照 (P1-D)。
- **GitHub Actions 实时 CI 真实性门禁接入与身份绑定强化 (STD-014 / STD-034 / STD-035 / Std-014)**:
  - 将实时 GitHub CI 真实性验证正式接入 `.github/workflows/standards-ci.yml` 核心门禁（`python tools/release_evidence.py --project-root . --check-ci`），执行于 Schema 校验之后、Baseline/Handoff verify-only 之前 (P1-A)。
  - 在 CI 中配置最小只读权限 (`actions: read`、`contents: read`) 并通过 `GITHUB_TOKEN` 鉴权，严禁泄露 Token，在网络不可达时返回 `NOT_VERIFIABLE` 并阻断发布门禁。
  - 完善 `tools/release_evidence.py` 中的 `verify_single_github_run()`，实现 9 大核心项严格核验：Repository full_name、Run ID、Event 类型、Workflow path (`.github/workflows/standards-ci.yml`)、被测 Commit head_sha、status=completed、conclusion=success、Ubuntu Job completed/success、Windows Job completed/success；Push Run 额外核验目标功能分支 `head_branch`；PR Run 额外核验 PR number=9、`base.ref=main` 与 `event=pull_request` (P1-B)。
  - 消除 `tools/validate-schemas.py` 内部重复执行完整 unittest 的性能瓶颈，严格遵循职责分离原则，仅验证 JSON Schema 结构与样本有效性，由 `standards-ci.yml` 保留一次完整 unittest discover (P2)。
  - 新增 12 项真实性负向测试用例（覆盖 Repository 不匹配、Run ID 不匹配、Workflow path 不匹配、Event 不匹配、head_sha 不匹配、PR number 不匹配、base branch 不匹配、Run 未完成、Run conclusion 失败、Ubuntu Job 缺失/失败、Windows Job 缺失/失败、API 不可达），严格证明所有身份不匹配与故障场景均不能返回 PASS。
  - 对齐发布证据、权威基线与跨会话交接中的历史 CI 事实至已通过 Commit `70f7554`（Push Run 42800374434，PR Run 42800383714，全量 217 项测试双平台全绿）。
- **单一发布证据源与 verify-only 真实性强化 (STD-020 / STD-034 / STD-035 / Std-013)**:
  - 确立 `docs/release-evidence/v3.0.0-reissue.json` 为单一发布证据源，定义 `schemas/release-evidence.schema.json` 契约，收敛 20 项关键发布、Tag 与 CI 事实。
  - 实现通用发布证据加载与 GitHub CI 真实性校验器（`tools/release_evidence.py`），支持 gh CLI 与 API 只读鉴权双通道，严禁泄露 Token，在网络离线或无权限时客观标记 `NOT_VERIFIABLE`，严禁伪造 PASS。
  - 彻底重构 `tools/generate_engineering_baseline.py` 与 `tools/generate_handoff.py` 的 `--verify-only` 门禁机制：所有期望语义事实直接且仅来自独立发布证据文件，彻底废除从待验证 Markdown 文件内容正则回填的“自证循环”（彻底解决 P1-B 漏洞）。
  - 对齐权威基线与交接文档中的最新 CI 事实至已验证 Commit `4538b8ba`（Push Run 42783497089，PR Run 42783504258，全量 216 项测试在 Windows 与 Ubuntu 双平台全绿），解决交接与基线事实过期（解决 P1-A）。
  - 修复 FINAL_RETURN Commit SHA 逻辑，区分输入快照 Commit（`4538b8ba`）与输出提交 Commit，严禁制造自引用或虚构提交（解决 P1-C）。
  - 增加 12 类真实 CLI 负向门禁测试，并严格证明：仅修改待验证 Markdown 中的 Commit 或 Run ID，即使重新计算 Frontmatter `content_sha256`，`verify-only` 仍然失败。
- **交接与基线生成器事实对齐与语义门禁强化 (STD-020 / STD-035 / Std-012)**:
  - 修复 `tools/generate_engineering_baseline.py` 与 `tools/generate_handoff.py`，清晰分离并准确呈现四类关键 Commit：`source_commit`（基线源）、`code_candidate_commit`（代码候选）、`snapshot_commit`（文档快照）与 `last_verified_ci_commit`（CI 验证）。
  - 支持 CLI 传入真实 CI 状态、Run ID（包含 Push Run 42772211734 与 PR Run 42772217074）、CI Commit 与摘要，不再将 NOT_VERIFIABLE 固定作为默认事实。
  - 大幅增强 `--verify-only` 门禁真实性：除 Frontmatter 与摘要哈希外，增加 11 项关键事实语义一致性核查（TASK_ID、candidate_commit、snapshot_commit、last_verified_ci_commit、CI Run ID、CI Commit、CI verification_status、TEST_COUNT、PR 状态、release_flow_status、OLD_TAG_DELETED）。
  - 补充 6 类负向拦截测试覆盖（旧 CI Run ID 失败、错误 CI Commit 失败、PASS 改 NOT_VERIFIABLE 失败、216 tests 改 215 tests 失败、旧候选 Commit 失败、旧 Tag 未删除失败）。
  - 规范时间戳字段继承与防抖，避免无意义的时间抖动导致无限提交循环。
- **个人工程单人 Owner 治理机制与 PR 合并审批契约 (STD-034 §16.5 / D2=APPROVED / Std-009)**:
  - 确立个人工程单一 Owner 治理模式（实际仓库所有者 `xiefeifeihu`），无需第二名 Reviewer、第二 GitHub 账号或团队审批。
  - 明确职责边界与权限分离：ChatGPT 负责独立技术审查并提出建议结论（`READY_FOR_OWNER_MERGE`、`CHANGES_REQUESTED` 或 `BLOCK`），不得代替 Owner 批准发布；编程智能体（VibeCoding）负责工程代码与门禁执行，严禁自行批准；Owner 作为最终审批者。
  - 确立 PR 合并审批模式 (`GITHUB_PR_MERGE_EVENT`)：候选阶段审批状态保持为 `OWNER_APPROVAL_REQUIRED`；PR 作者与仓库 Owner 为同一人时允许 Owner 直接合并，以 GitHub 界面合并候选 PR 入 `main` 作为最终批准动作。
  - 建立 PR 合并溯源机器校验（`tools/validate_approval_contract.py`）：调用 GitHub PR API 校验 `merged=true`、`merged_by.login == Owner`、`base.ref == "main"`、`head.sha == candidate_commit` 且 `merged_at` 存在有效时间戳。未真实合入前严禁标记 `OWNER_APPROVED`。
  - 更新 `schemas/documentation-approval.schema.json` 与 `schemas/documentation-metadata.schema.json` 支持 PR 合并审批模型。
- **事务日志路径安全与符号链接阻断 (STD-034 §4 / Std-010)**:
  - `tools/standards_sync/core.py` 中的 Journal 目标路径校验严格拒绝所有符号链接（包括工程内部指向 `README.md` 等普通文件的符号链接），防止利用事务回滚机制覆盖篡改工程核心文件。
- **12 类正式文档分类与 ENGINEERING_BASELINE 规范 (STD-035 v3.0.0 / D1=APPROVED)**:
  - 正式 document_type 调整为 12 类：PROJECT_BLUEPRINT、PRODUCT_BASELINE、SYSTEM_ARCHITECTURE、TECHNICAL_DESIGN、API_CONTRACT、PROTOTYPE_UX、TEST_ACCEPTANCE、RELEASE_OPERATIONS、DECISION_RECORD、CROSS_SESSION_HANDOFF、DOCUMENT_INDEX、ENGINEERING_BASELINE。
  - 新增 docs/当前权威基线.md (ENGINEERING_BASELINE) 确定性综合视图，汇聚 11 类正式文档与 10 类实时工程事实，强制记录 18 项核心内容与 6 项动态溯源字段 (repository, source_path, source_commit, evidence_ref, observed_at, verification_status)。
  - 新增 schemas/engineering-baseline.schema.json、templates/documentation/ENGINEERING-BASELINE.template.md 与 tools/generate_engineering_baseline.py。
- **文档审核与晋升双层审批契约 (STD-035 §4 / STD-034 §16 / D2=APPROVED)**:
  - 解耦文档生命周期状态 (CANDIDATE, IN_REVIEW, ACTIVE, SUPERSEDED, ARCHIVED) 与审批状态 (NOT_SUBMITTED, IN_REVIEW, AI_APPROVED, OWNER_APPROVAL_REQUIRED, OWNER_APPROVED, REJECTED, BLOCKED)。
  - 新增 schemas/documentation-approval.schema.json 与 tools/validate_approval_contract.py，严格分离 ChatGPT 独立审核记录与 Owner 批准记录，严禁编程智能体伪造 AI_APPROVED、OWNER_APPROVED、HUMAN_ACCEPTED。
- **跨会话交接自动化 (STD-020 v2.0.0)**:
  - 确立唯一当前入口 docs/CROSS-SESSION-HANDOFF.md、任务级不可变快照 handoff/<TASK-ID>-<VERSION>-handoff.md 与临时交接 .artifacts/handoff/temporary/。
  - 新增 schemas/cross-session-handoff.schema.json 与 tools/generate_handoff.py，自动采集 11 项实时工程事实并强制新会话启动重验。
- **Standards 官方同步工具与四元组锁定契约 (STD-034 §4 / D3-D5=APPROVED)**:
  - 新增 schemas/standards-lock.schema.json 与 templates/standards.lock.template.json，强制锁定 version、tag、tag_object_sha、peeled_commit 并保留 previous_locks 历史栈。
  - 新增 schemas/consumer-validation-evidence.schema.json，绑定消费工程 Commit、目标 Standards 四元组与 GitHub Actions 六类 CI Job；`validate-upgrade` 通过 GitHub Actions API 核验真实 Run/Job。
  - 新增 tools/standards_sync/ 官方共享工具 (discover, verify-lock, compare, impact, prepare-upgrade, validate-upgrade, promote, rollback)。
- **跨工程迁移指南 (docs/migration/MIGRATION-GUIDE-BASELINE-SYNC-GOVERNANCE-v3.0.0.md)**:
  - 提供以 AI-Engineering-Hub 为首个消费端试点的接入与验证方案；其他工程不在本次迁移范围内。

### Changed (BREAKING)
- **移除 HISTORICAL_ARCHIVE 正式文档类型枚举 (D1=APPROVED)**:
  - HISTORICAL_ARCHIVE 不再作为 schemas/documentation-metadata.schema.json 的 document_type 枚举值；历史归档回归文档生命周期 (status=ARCHIVED 或 SUPERSEDED, primary_entrypoint=false) 及目录存储分类，保留文档原始语义类型。
- **统一 Engineering Manifest Schema (STD-001)**:
  - 确立 schemas/engineering-manifest.schema.json 为唯一权威 Schema，同步 governance/engineering-manifest-schema.json 为精确兼容镜像。
- **升级 tools/validate-documentation-collection.py 至 v3.0.0**:
  - 移除硬编码本地绝对路径，完整实现 17 项跨平台文档集合校验（含 Markdown 相对链接与标题锚点校验、source_commit 真实性与跨文档一致性校验）。

## [2.11.0] - 2026-10-30

### Added
- **AI 智能体自主测试设计契约与闭环流程 (STD-014 / STD-034)**:
  - 编码前自动读取 8 项核心事实源（蓝图、产品基线、架构、接口契约、测试基线、Diff、缺陷历史、上次验收报告）。
  - 自主执行 13 阶段测试闭环，从需求影响分析到自动化测试、缺陷修复、回归与测试基线同步演进。
  - 建立强断言严格度准则：正向业务强制验证真实业务成功终态，严禁将 BLOCK/CONFIGURED/MOCK_ONLY/HTTP 200 视为 PASS；负向用例强制验证预期阻断与降级。
- **持续测试用例基线规范 (STD-035 / docs/TEST-ACCEPTANCE.md)**:
  - 统一测试基线模板 (	emplates/documentation/TEST-ACCEPTANCE.template.md)，覆盖分层策略、产品需求映射、稳定 Case ID、断言严格度与历史缺陷复现回归矩阵。
- **十项反造假机器门禁与覆盖验证契约**:
  - 提供 schemas/test-coverage-verification.schema.json 覆盖报告机器契约。
  - 提供校验器 	ools/validate_test_coverage.py，并在 	ests/test_ai_driven_test_governance.py 中完整覆盖 10 项反向欺诈场景校验。
  - 模板与迁移指南：	emplates/test-coverage-verification.template.json 与 docs/migration/MIGRATION-GUIDE-AI-DRIVEN-TEST-GOVERNANCE-v2.11.0.md。

### Changed
- **STD-014**: 修正历史 9 个 Schema 旧文案为动态扫描所有在册 Schema；补充自主测试设计方法论与持续用例门禁。
- **STD-015**: 消除 L2 CORE 混用冲突，锁定 Playwright 归属于 L3 DEEP 及两阶段验收；将 PR 触发变更为 UI/端到端变更或候选验证；增加前端操作五步闭环强断言。
- **STD-031**: 运行时验收 PRODUCTION_READY 终态对齐 P0 关键用例与覆盖契约，严禁 Mock 或开发端口冒充生产。
- **STD-032**: 完善 10 项全绿门禁中 Gate 3 (AUTOMATED_TESTS_PASS) 与 Gate 4 (PLAYWRIGHT_PASS) 的持续覆盖要求；SMOKE_TEST 阶段对齐 POST_DEPLOY P0 用例执行。
- **STD-033**: 平台统一验证大盘纳管持续测试用例覆盖与业务强断言验证。
- **STD-034**: 更新 Rule G、H、K、O 治理铁律，纳入 AI 自主测试职责与 10 项反向测试门禁。
- **STD-035**: 完善 TEST_ACCEPTANCE 文档生命周期演进机制。

## [2.10.0] - 2026-10-29

### Added
- **无强制 PR 与两阶段真实发布工程架构 (STD-014 / STD-032 / STD-034)**:
  - 在 PERSONAL_LOCAL 声明下遵循 STD-034 Rule C，免除强制 PR 要求，以目标 main Commit 的 GitHub Actions 真实远端 CI 为准。
  - 确立 Stage 1 (PRE_RELEASE_QUALIFICATION) 与 Stage 2 (POST_DEPLOY_REAL_ACCEPTANCE) 严格发布前后因果律。
  - 提供 schemas/two-stage-release-acceptance.schema.json 与 	ools/validate_two_stage_release.py。
  - AUTO_AFTER_GREEN 第 1 门禁更名为 MAIN_COMMIT_VERIFIED。

## [2.9.0] - 2026-10-27

### Added
- **STD-035: Documentation Lifecycle & Project Baseline Contract (全生命周期工程文档与产品基线契约规范)**:
  - 规范 11 种正式工程文档类型（蓝图、产品基线、架构、技术方案、API契约、原型UX、测试验收、发布运维、决策记录、跨会话交接、历史归档）。
  - 确立最新全量与历史演进双重保证：每个项目始终保持一份最新全量文档集合，同时保留不可篡改的历史演进。
  - 单一权威入口规则 (`PRIMARY_ENTRYPOINT=true`)，杜绝多份互相矛盾的最新版本。
  - 提供 `schemas/documentation-metadata.schema.json` 结构化元数据契约与校验器。
  - 提供 11 种正式文档模板 (`templates/documentation/`) 与受管工程迁移指南 (`docs/migration/MIGRATION-GUIDE-STD-035.md`)。
- **Coding Gateway 统一自动上下文与治理契约 (`STD-021` / `schemas/coding-gateway.schema.json`)**:
  - 新增统一上下文字段：`consumer_id`, `target_project`, `task_family`, `task_type`, `task_id`, `run_id`, `session_id`, `turn_id`, `attempt_id`, `decision_id`, `route_id`, `trace_id`, `context_origin`。
  - 严格分离 `consumer_id` (调用客户端如 Claude Code) 与 `target_project` (被操作工程如 Sidecar)。
  - 自动分配 TaskId / RunId 与会话保持规则（`EXPLICIT`, `CLIENT_SESSION`, `GATEWAY_GENERATED`, `CLIENT_ADAPTER`），禁止从自然语言 Prompt 文本推测或虚构 TaskId。

### Changed
- **STD-020 Cross-Session Handoff**: 增加与 STD-035 协同契约，规定新启动会话必须按序优先读取主索引、蓝图、产品基线、架构与接口契约。
- **Tools & Tests**: `validate-schemas.py` 扩充 STD-035 元数据与 Coding Gateway 自动上下文样本校验，新增 `tests/test_std035_and_coding_context.py` 单元测试套件。

## [2.6.0] - 2026-10-25

### Added
- STD-032 explicit, mutually exclusive GitHub Environment and protected local-key approval profiles; no automatic fallback.
- Strict signed-envelope and approval-policy schemas; identity separation, human interaction, revocation, expiry and durable one-time consumption requirements.
- Schema contract tests and CI execution. Structural validation never establishes a human approval.

### Changed
- Resolve unconditional Required Reviewers wording while retaining the strict GitHub profile.
- Candidate workflows cannot claim approval merely because an environment job ran.
- Correct README release metadata; published v2.5.0/v2.5.1 tags remain immutable.

## [2.5.0] - 2026-10-23

### Added
- **STD-034: Coding Agent Execution Governance & Machine Gate Contract (跨工程编程智能体执行治理与强制机器门禁规范)**:
  - 确立 15 项跨工程智能体执行治理标准：`AGENTS.md` 项目级规则契约（Rules A–O）、`CLAUDE.md` 客户端适配规则、Thin Reference 薄引用模式、Standards 版本与 Commit 锁定（不可读取时阻断，禁止静默降级）、Agent 任务启动 Preflight（`scripts/agent/preflight.py`）、结构化任务 Context 与 Git 分支关联、修改文件授权范围、测试与证据真实性、唯一 Acceptance 打包器（`scripts/package_acceptance.py`）、CI/CD 12 项强制门禁、五态 Commit 身份、`STD-023` 编码交付 8 阶段状态、未通过门禁禁止 `OVERALL_STATUS=PASS`、跨 Windows/WSL Git 安全规则、非法制品路径与 `docs/` 污染自动检测。

### Changed
- **STD-016 v1.1.0 / STD-019 v1.2.0 / STD-032 / STD-033**:
  - 消除规范间冲突：明确正式架构图与正式项目设计图片（`.png`, `.jpg`, `.jpeg`, `.svg`）允许在 `docs/01-架构设计/` 与 `docs/**/assets/` 中由 Git 追踪，而测试截图、录像、日志仍必须严格归档至 `.artifacts/`。
  - 锁定正式 Acceptance ZIP 的唯一合法输出路径为 `.artifacts/packages/`，严禁在 `.artifacts/acceptance/` 或仓库根目录存放正式 ZIP，严禁项目复制 Standards 全文。

---
## [2.4.0] - 2026-10-13

### Added
- **STD-033: Platform Verification Governance (平台统一验证治理规范)**:
  - 确立三大标准递进协同体系：STD-031 原子探针基底、STD-032 交付流水线门禁、STD-033 全域验证治理中枢。
  - 建立 **统一 14 阶段工程生命周期契约 (Unified Engineering Lifecycle Contract)**：PLAN -> DESIGN -> CODE -> DEV_TEST -> SECURITY_SCAN -> BUILD -> PACKAGE -> PUBLISH -> DEPLOY -> RUNTIME_VERIFY -> SMOKE_TEST -> PRODUCTION_READY -> OPERATE -> FEEDBACK。
  - 确立 **五维运行时验收矩阵 (5-Dimension Runtime Acceptance Matrix)**：Identity Check、Runtime Check、Dependency Check、Network Topology Check、Business Smoke Check。
  - 确立 schemas/platform-verification.schema.json 机器可读证据模式，支持 20/20 规范模式全量校验。
  - 统一四大项目 scripts/release/ 模板规范（补齐 
ollback_check.py，统一输出 
untime_acceptance.json、
elease_report.json、rtifact_manifest.json）。
  - 制定 Git 发布治理六大铁律与 .artifacts/ 四目录（cceptance/, packages/, screenshots/, 
eports/）治理规范。

---

## [2.3.0] - 2026-10-13

### Added
- **STD-032: AI Platform Release Engineering Contract (AI 平台发布工程契约规范)**:
  - 定义 12 阶段标准发布生命周期：`PLAN -> CODE -> DEV_TEST -> SECURITY_SCAN -> BUILD -> PACKAGE -> PUBLISH -> DEPLOY -> RUNTIME_VERIFY -> SMOKE_TEST -> PRODUCTION_RELEASE -> TAG`。
  - 定义六大强制自动化门禁：`SOURCE` (`git clean` + `secret scan`)、`DEV_TEST` (`unit`/`contract`/`integration`/`e2e`)、`BUILD` (`build_metadata`)、`PACKAGE` (`artifact sha256`)、`DEPLOY` (`runtime probe`)、`SMOKE` (`minimal business verification`)。
  - 统一四项目 `scripts/release/` 目录模板：`release_pipeline.py`、`build_metadata.py`、`runtime_acceptance.py`、`artifact_manifest.py`。
  - 制定 Git 发布四步铁律 (`commit -> push remote -> create tag -> push tag`) 与五态 Commit 一致性校验 (`LOCAL_HEAD == REMOTE_HEAD == TAG_COMMIT == BUILD_COMMIT == LIVE_COMMIT`)。
  - 制定 `.artifacts/{acceptance,packages,screenshots,evidence}` 目录规范、`docs/` 6 分类治理与技术中立回滚契约。
- **schemas/release-engineering.schema.json**: 发布工程契约 JSON Schema 校验规范及合规样例。

---

## [2.2.0] - 2026-10-12

### Added
- **STD-031: Runtime Acceptance Contract (运行时验收契约规范)**:
  - 确立统一多阶段验收生命周期：SOURCE -> BUILD -> PACKAGE -> DEPLOY -> RUNTIME_VERIFY -> SMOKE_TEST -> PRODUCTION_READY。
  - 强制技术中立性要求（Technology-Agnostic）：严禁强绑定 Docker 守护进程或容器特异性探针，全面支持原生 Windows、WSL2、Linux 裸金属与容器化运行环境。
  - 覆盖四大核心工程系统：AI-Hub、AI-KB、vtip-ai-sidecar、vtip-platform-catalog。
  - 制定统一运行时验收返回报文规范 (
untime_acceptance, service, ersion, commit, uild_commit, checks_total, checks_pass, checks_fail, ailed_components)。
- **schemas/runtime-acceptance.schema.json**: 运行时验收契约 JSON Schema 校验规范及合规样例。

---

## [2.1.1] - 2026-10-10

### Added
- **STD-009 v2.1.1**: 通用任务契约（Generic Task Contract）落地，正式引入 consumer_id, 	ask_family, 	ask_type, capability_profile, output_contract 字段。
- **STD-009 v2.1.1**: 同义字段冲突硬检验契约（HTTP 422 SYNONYMOUS_FIELD_CONFLICT）与未注册消费端鉴权拒绝（HTTP 403）。
- **STD-010 v1.3.1**: 多阶段反馈契约支持通用任务字段，明确 BULLET_LIMIT_EXCEEDED 软告警隔离与 HTTP200_EMPTY_STRUCTURE 真实归因。
- **STD-030 v2.1.1**: 明确 Sidecar 标准语义 (consumer_id=sidecar, 	ask_family=document_transformation, 	ask_type=report_polishing, capability_profile=faithful_summarization, output_contract=markdown_structured_bullets)，锁定 capability_profile 为命名字符串。

### Changed
- schemas/model-routing-request.schema.json: 支持 nyOf 兼容旧 	ask 与规范 	ask_type，新增通用契约可选字段。
- schemas/model-feedback.schema.json: 新增通用契约可选字段，继续保持 dditionalProperties: false。
- schemas/model-routing-response.schema.json: 增补候选执行方案增量元数据定义。
- schemas/unified-ai-capability-platform.schema.json: 升级 contract_version 至 2.1.1，补齐消费端契约字段。

---

## [2.1.0] - 2026-10-09

### Added
- **STD-030: Unified AI Capability Platform Contract**: 四库分离架构、模型部署智能、推理引擎能力目录、只读硬件画像、多模态调度与多消费端隔离治理。
- schemas/unified-ai-capability-platform.schema.json: 统一平台契约元数据 Schema。

---

## [2.0.0] - 2026-10-08

### Added
- **STD-028 Model Supply Autopilot and Champion Management Contract**: Canonical standard for external model supply discovery, free/trial pricing classification, zero-secret availability probing, CPA transactional onboarding, quota health backoff, cost-aware multi-objective routing with Free Capacity Lane, and 5-stage autonomous Champion management.
- **model-supply-autopilot.schema.json**: JSON Schema validating Model Supply Sources, Discovered Items, Probe Results, Quota Events, CPA Onboarding Events, and Champion Rollout Events.
- **STD-025 Extension**: Added `CPA_REGISTER_MODEL_ROUTE`, `CPA_DISABLE_MODEL_ROUTE`, and `CPA_REFRESH_MODEL_CATALOG` canonical action types, alongside `POLICY_PREAUTHORIZED` execution mode for approved low-risk non-destructive route registrations.

---

## [1.9.0] - 2026-10-08

### Added
- **STD-027: Safe Autonomous Promotion and Canary Routing Contract** (`standards/08-model-governance/STD-027-safe-autonomous-promotion-contract.md`)
  - Canonical contract for Model Ops Autopilot R4 bounded production routing autonomy:
    - Scoped `SAFE_AUTONOMOUS` mode while retaining global `SHADOW_ONLY` default.
    - Orthogonal rollout state machine (`NOT_ELIGIBLE`, `ELIGIBLE`, `CANARY_PENDING`, `CANARY_ACTIVE`, `CANARY_HOLD`, `ROLLBACK_PENDING`, `ROLLED_BACK`, `PROMOTION_READY`, `FULL_PROMOTION_BLOCKED`).
    - 19 mandatory hard evidence gates (sample_count >= 10, confidence >= 0.90, agent compatible, health, circuit breaker, etc.).
    - Strict bounded canary stages (0% -> 5% -> 10% maximum).
    - Deterministic non-sensitive hash bucketing and frozen plan preservation.
    - Dual-condition observation windows (dwell time + eligible samples).
    - Autonomous rollback with relative Champion degradation budgets.
    - Anti-flapping hysteresis cooldown (>= 60 minutes).
    - Champion preservation snapshot and versioned Compare-and-Swap (CAS) routing policy update.
    - Operator override precedence and restart-persistent global Autonomy Kill Switch.
    - Explainable governance audit and zero metrics double-counting invariants.
- **Canonical Schema**: `schemas/safe-autonomous-promotion.schema.json` supporting all 9 canonical R4 autonomy record types.

## [1.8.0] - 2026-10-07

### Added
- **STD-026: Model Scout and Challenger Contract (AI-Hub-014-R3-MODEL-SCOUT-AND-CHALLENGER-AUTOMATION)**:
  - Established canonical Model Scout Source Registry supporting 4 classes (`ACTIVE_RUNTIME_CATALOG`, `OWNER_CANDIDATE_CATALOG`, `PROVIDER_DECLARED_CATALOG`, `OPTIONAL_PUBLIC_METADATA_CATALOG`).
  - Defined 3 candidate physical availability classes (`AVAILABLE_NOW`, `OWNER_ACTION_REQUIRED`, `METADATA_ONLY`).
  - Enforced zero-trust model provenance (no provider inference from model names).
  - Defined Scoped Scout Campaign with frozen Champion semantics (`PRODUCTION_ROUTE_WINNER`, `HISTORICAL_LEADER`, `PLATFORM_PINNED_BASELINE`) and hard eligibility gates (`AGENT_COMPATIBLE` required for coding agent challenges).
  - Codified separation of production routing preferences from challenge fairness (`RAW_CHALLENGE_CAPABILITY` vs `PLATFORM_PRODUCTION_POLICY`).
  - Defined Frozen Fairness Specification with `fairness_spec_hash`.
  - Defined Challenge Suite Registry (`TECHNICAL_MICROBENCH`, `AGENT_MICROBENCH`, `CONSUMER_BUSINESS_EVALUATION`) with isolated coding sandboxes and zero prompt/code leakage.
  - Defined Dedicated Challenge Result Memory, exponential time decay (`ALL_TIME` vs `EFFECTIVE` views), memory epochs, and conservative exploration budget governance.
  - Defined multi-dimensional Pareto comparison conclusions and explainable promotion recommendations (`PROMOTION_RECOMMENDED != PRODUCTION_PROMOTED`).
  - Integrated STD-025 Owner Action requests in `APPROVAL_REQUIRED` and Ollama resource preflight; strictly disabled automatic model removal (`OLLAMA_REMOVE_MODEL`).
  - Codified four-layer zero double-counting invariants (`SCOUT_L1_DOUBLE_COUNT=false`, `SCOUT_CODING_OUTCOME_DOUBLE_COUNT=false`, `SCOUT_AIKB_QUALITY_DOUBLE_COUNT=false`, `SCOUT_SIDECAR_BUSINESS_DOUBLE_COUNT=false`).
  - Published machine-readable `schemas/model-scout-challenger.schema.json`.

## [1.7.0] - 2026-10-07

### Added
- **STD-025: Owner Action Execution Contract (AI-Hub-014-R2-OWNER-ACTION-EXECUTOR)**:
  - Formally established the execution plane boundary: Hub = Control Plane (decision, approval, lease, verification, close-loop), AI-KB = Resource Owner (local validation, exclusive lock, canonical lifecycle execution, non-sensitive fact results).
  - Defined canonical end-to-end flow: OBSERVE -> RECOMMEND -> OWNER_ACTION_REQUEST -> APPROVAL -> OWNER_ACK -> EXECUTION_LEASE -> OWNER_EXECUTION -> OWNER_RESULT -> HUB_REDISCOVERY -> HUB_CAPABILITY_PROBE -> VERIFY -> ACTION_COMPLETED | ACTION_FAILED -> LIFECYCLE_REEVALUATION.
  - Defined 14 canonical execution states (`REQUESTED`, `APPROVAL_REQUIRED`, `APPROVED`, `ACKNOWLEDGED`, `LEASED`, `EXECUTING`, `EXECUTION_SUCCEEDED`, `EXECUTION_FAILED`, `VERIFYING`, `VERIFIED`, `COMPLETED`, `REJECTED`, `EXPIRED`, `CANCELLED`).
  - Codified the non-equivalence invariant: `OWNER_EXECUTION_SUCCEEDED != ACTION_COMPLETED` (execution exit code 0 requires independent Hub verification).
  - Codified `ONE_REQUEST_ID_ONE_EFFECT=true`, exclusive execution leases, and resource concurrency guards.
  - Published machine-readable `schemas/owner-action-execution.schema.json`.

## [1.6.1] - 2026-10-06

### Changed
- Hardened STD-024 Model Ops Autopilot parameter allowlists and recursive zero-secret scanning.
- Normalized dual-layer capability states: Aggregate Capability State vs Per-Dimension Capability Verification State.

## [1.6.0] - 2026-10-06

### Added
- **STD-024: Model Ops Autopilot Governance Contract (AI-Hub-014-R1-MODEL-OPS-AUTOPILOT-FOUNDATION)**:
  - Background asynchronous discovery across Local CPA, Cloud CPA, and Ollama.
  - Tiered capability probes (L0-L3) with critical-path routing isolation (P95 <= 50ms).
  - Deterministic lifecycle state machine (DISCOVERED, PROBE_VERIFIED, CHALLENGER, SHADOW, PRODUCTION_ELIGIBLE, TEMP_UNAVAILABLE, QUARANTINED, REJECTED).
  - Shadow-only governance mode and explainable recommendations.

## [1.5.0] - 2026-09-30

### Added
- **STD-023: Coding Agent Outcome Contract & Persistent Coding Task Memory (AI-Hub-013-R1-CODING-OUTCOME-CONTRACT)**:
  - Strictly separated Layer 1 Model Invocation Feedback (`POST /api/model/feedback`) from Layer 2 Coding Agent Outcome (`POST /api/coding/outcome`).
  - Defined canonical two-stage outcome lifecycle (`ATTEMPT_COMPLETED`, `INTEGRATION_DECISION`) and the core invariant: one `coding_attempt_id` equals exactly one Coding Memory sample.
  - Defined Frozen Coding Candidate Plan contract (`POST /api/coding/candidate-plan`, `GET /api/coding/candidate-plan/{decision_id}`) and First Bake-Off fairness mode (`CODING_OUTCOME_RANKING_MODE=SHADOW_ONLY`).
  - Enforced single-primary-model attribution (`SINGLE_PRIMARY_MODEL`) per independent coding attempt, authentic provenance (prohibiting fake strings such as `unknown`/`未验证`/`N/A`/`not_verified`), and zero raw source/patch/diff storage (`additionalProperties: false` in `schemas/coding-agent-outcome.schema.json`).
  - Codified non-penalizing integration semantics (`task_outcome=COMPLETED` with `integration_selected=false` is valid and never penalizes completion capability or L1 health).
  - Guaranteed strict isolation between Coding Outcome failures (`FAILED`/`PARTIAL`/`BLOCKED`), L1 technical health/circuit breakers, and non-coding L2 domain quality memories (`ai-kb`, `vtip-ai-sidecar`).
  - Published durable handoff `handoff/SIDECAR-CODING-BAKEOFF-INTEGRATION-HANDOFF.md` for `SIDECAR-DEV-022`.

## [1.4.0] - 2026-09-30

### Added
- **STD-022: Model Runtime Memory & Decay Governance (AI-Hub-012-R2-LONG-TERM-MODEL-MEMORY)**:
  - Defined separation of **Raw Historical Facts (All-Time Memory)** and **Recent Effective Routing Memory**.
  - Specified `observed_at` canonical exponential time decay ($w = 0.5^{\text{age}/\text{half\_life}}$) with configurable defaults (`technical_half_life_days = 7`, `business_quality_half_life_days = 30`) and out-of-order arrival safety.
  - Defined strict 5-tuple L2 business quality isolation (`consumer`, `task`, `metric_namespace`, `logical_model_id`, `channel`) and namespace-internal aggregation (`namespace_specific_weighted` vs `neutral_mean_normalized`).
  - Defined `effective_sample_weight` and effective governance confidence (`历史样本数`, `当前有效样本权重`, `当前治理置信度`).
  - Defined `model_fingerprint`, `fingerprint_status` (`VERIFIED`/`已确认`, `PARTIAL`/`部分可识别`, `UNKNOWN`/`未知`), and `memory_epoch` with false-epoch prevention and cold-start neutral priors.
  - Defined idempotent historical L2 memory rebuild from persisted L3 `model_invocations` without downstream consumer replay or L1 counter mutation.

## [1.3.0] - 2026-09-29

### Added
- **STD-010: Model Feedback Contract v1.3.0 (AI-Hub-012-R1-FEEDBACK-CONTRACT-FREEZE)**:
  - Codified multi-stage feedback lifecycle: `execution`, `business_evaluation`, and `human_review` stages.
  - Formally established domain judgment ownership: consumers own business evaluation, Hub owns technical health memory and multi-tenant persistence.
  - Added canonical `review_decision` enum (`approved`, `approved_with_note`, `rejected`, `revise`, `discard`, `execution_failed`, `not_reviewed`) and structured `review_reason_code`.
  - Added `evaluation_method` enum (`deterministic`, `llm_judge`, `human`, `combined`, `unknown`).
  - Added `metric_namespace` specification to isolate cross-consumer metric comparability.
  - Decoupled `evaluation_confidence` (consumer single-event confidence) from Hub-computed `sample_confidence_level`.
  - Aligned Hub and STD-009 sample confidence thresholds: 0=NONE, 1-9=LOW, 10-49=MEDIUM, 50+=HIGH.
  - Added `source_unit_id`, `source_unit_hash` (content only), and `execution_spec_hash` (params only).
  - Clarified model identities: `logical_model_id`, `selected_model_id`, `upstream_model_id`, `resource_id`.
  - Fixed multi-stage idempotency collisions with stage-aware deduplication identity.
  - Added `observed_at` (ISO-8601 UTC) for asynchronous evaluation and out-of-order tolerance.
  - Enforced zero raw business content guardrail via `additionalProperties: false` in `schemas/model-feedback.schema.json`.
  - Guaranteed business rejections never mutate technical failure counters or trigger circuit breakers.

## [1.2.0] - 2026-09-28

### Added
- **STD-021: Coding Agent Gateway Contract (AI-Hub-010-CODING-GATEWAY)**:
  - Formally established AI-Hub execution plane capabilities for professional coding agents.
  - Defined 4 canonical virtual models: `hub-code-auto`, `hub-code-fast`, `hub-code-deep`, and `hub-code-local`.
  - Standardized dual-protocol support: Anthropic Messages API (`/v1/messages`) for Claude Code, and OpenAI Chat Completions API (`/v1/chat/completions`) for OpenCode, Cline, Continue, Aider, and generic agents.
  - Codified failover semantics: transparent candidate-plan failover strictly before first streamed token; strictly prohibited cross-model output concatenation after stream start.
  - Established soft session stickiness based on `session_id` and diagnostic header metadata (`X-Hub-Decision-Id`, `X-Hub-Selected-Model`, `X-Hub-Channel`, `X-Hub-Attempts`).
  - Standardized coding-specific feedback metrics (`ttft_ms`, `tool_call_success`, `retry_count`, `fallback_count`, and reserved quality fields in `schemas/model-feedback.schema.json`).
  - Added `schemas/coding-gateway.schema.json` with full automated validation in `tools/validate-schemas.py`.

## [1.1.3] - 2026-09-25

### Added
- **Engineering Manifest Docker Consumer Endpoint & SOT Convergence (AI-HUB-V1-008)**:
  - Extended `schemas/engineering-manifest.schema.json` and `governance/engineering-manifest-schema.json` with `endpoints.docker_consumer`.
  - Added support for `schema_version` `"1.1"`, `"1.1.0"`, and `"1.1.3"` while maintaining 100% backward compatibility with `"1.0"` / `"1.0.0"`.
  - Defined explicit semantics: `docker_internal` for in-network container communication vs `docker_consumer` for bridge container access via host gateway relay.
  - Aligned STD-001 (v1.1.3), STD-003 (v1.1.3), and STD-012 (v1.1.3) with single source of truth resolution.

## [1.1.2] - 2026-09-24

### Added
- **Docker / Host Dual-Profile Runtime Topology (AI-ENGINEERING-PLATFORM-V1-005)**:
  - Formally established `HUB_HOST_ENDPOINT` (`http://127.0.0.1:80`, loopback only) and `HUB_DOCKER_ENDPOINT` (`http://host.docker.internal:18000`, dedicated bridge ingress).
  - Extended `schemas/endpoint.schema.json` with `runtime_profiles` (host, docker) and `canonical_paths` (`health`, `model_select`, `model_feedback`).
  - Allocated Port `18000` in `STD-006` Port Governance for Hub Docker Consumer Ingress.
  - Published official durable handoff `handoff/SIDECAR-FULL-ADOPTION-HANDOFF.md`.

### Changed
- **STD-003 v1.1.2**: Decoupled Canonical Paths from Base URL; defined Runtime Profiles to drive dynamic endpoint resolution.
- **STD-011 v1.1.2**: Explicitly prohibited Docker consumers from assuming `127.0.0.1` represents host; required consumers to prioritize `docker_endpoint`.
- **STD-012 v1.1.2**: Codified 3-tier boundary isolation rules, requiring Hub to bind dedicated listeners strictly on Docker bridge gateways while keeping loopback intact and physical LAN completely unexposed.

## [1.1.1] - 2026-09-23

### Changed
- **Contract Freeze (AI-ENGINEERING-PLATFORM-V1-004)**:
  - Unified Canonical Model Router API (POST /api/model/select) and Model Feedback API (POST /api/model/feedback).
  - Formally deprecated /api/router/* as compatibility aliases (/api/router/candidate-plan, /api/router/feedback, /api/router/match).
  - Fixed request enum typo across documentation and templates (quality strictly [high, medium, low]; latency strictly [low, normal, batch]; eliminated quality=normal).
  - Eliminated dual error taxonomies: unified on the 7 canonical classes in model-feedback.schema.json (QUOTA_EXHAUSTED, RATE_LIMITED, AUTH_FAILED, MODEL_UNAVAILABLE, NETWORK_ERROR, TIMEOUT, PROVIDER_ERROR).
  - Standardized Candidate Plan response schema conformance (rank, logical_model_id, endpoint_reference, governance_state, metrics, reason).
  - Aligned Durable Handoff baselines in handoff/ to Standards v1.1.1 and Hub v0.5.8.
  - Added contract regression assertions to tools/validate-schemas.py.

## [1.1.0] - 2026-09-23

### Added
- **STD-019: Artifact & Workspace Hygiene Standard** – Six-category artifact taxonomy (SOURCE, GENERATED, ACCEPTANCE, DEMO, TEMPORARY, ARCHIVE), `.artifacts/` directory layout, and workspace cleanup policy.
- **STD-020: Cross-Session Handoff Standard** – DURABLE vs TEMPORARY handoff types, mandatory fields, lifecycle constraints, and cross-repo isolation rules.
- **ARTIFACT-GOVERNANCE-V1.1.md** – Architecture overview of artifact governance model, KPI semantic correctness fix rationale, and Playwright mode governance.
- **tools/cleanup_audit.py** – Automated workspace audit tool implementing STD-019 classification.

### Changed
- **STD-014 v1.1**: Extended to four-level testing matrix (L1-SMOKE, L2-CORE, L3-DEEP, L4-DIAGNOSTIC) with explicit per-level constraints on scope, duration, tooling and output location.
- **STD-015 v1.1**: Added three explicit Playwright execution modes (AUTOMATED_TEST, ACCEPTANCE, DEMO) with mandatory headless/headed rules and KPI card verification requirement.
- **`.gitignore`**: Added `.artifacts/`, `playwright-report/`, `test-results/`.

## [1.0.0] - 2026-09-23

### Added
- **Formal Standards Framework (STD-001 to STD-018)**:
  - STD-001: Engineering Manifest Standard
  - STD-002: Resource Ownership Standard
  - STD-003: Endpoint Registry Standard
  - STD-004: Canonical Action Standard
  - STD-005: Health Status & Lifecycle Model Standard
  - STD-006: Port Governance Standard (18000-19999 Convention & Windows Dynamic Port Range)
  - STD-007: Credential Reference & Zero Secret Standard
  - STD-008: Model Registry Standard
  - STD-009: Model Routing Contract
  - STD-010: Model Feedback Contract
  - STD-011: Application Consumer Contract
  - STD-012: Windows / WSL / Docker Runtime Boundary
  - STD-013: Logging & Observability Standard
  - STD-014: Testing Standard
  - STD-015: Playwright Acceptance Standard
  - STD-016: Acceptance Evidence ZIP Standard
  - STD-017: Git Release & Versioning Standard
  - STD-018: UI Diagnostics & Enum Presentation Standard
- **Machine-readable JSON Schemas (`schemas/`)**:
  - `engineering-manifest.schema.json`
  - `resource.schema.json`
  - `endpoint.schema.json`
  - `canonical-action.schema.json`
  - `model-registry.schema.json`
  - `model-routing-request.schema.json`
  - `model-routing-response.schema.json`
  - `model-feedback.schema.json`
  - `audit-event.schema.json`
- **Resource Lifecycle Classification Model**:
  - `ALWAYS_ON` (常驻服务), `ON_DEMAND` (按需服务), `MANUAL` (手动管理), `EXTERNAL` (外部管理)
  - Explicit `desired_state` and `actual_state` contracts.
- **Cross-Session Integration Handoffs (`handoff/`)**:
  - `AI-KB-Model-Governance-Integration-Handoff.md`
  - `Sidecar-Model-Governance-Integration-Handoff.md`
  - `VTIP-Model-Governance-Architecture-Handoff.md`
- **Audit & Architecture Baseline**:
  - `docs/audit/STANDARDS-V1-AUDIT.md`
  - `docs/architecture/STANDARDS-V1-ARCHITECTURE.md`
  - `deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md`
- **Automated Schema Validator**:
  - `tools/validate-schemas.py`

### Changed
- **Local CPA Ground Truth Alignment**:
  - Aligned Host Endpoint to `http://127.0.0.1:18117` and Docker Internal Endpoint to `http://cpa-local:8317`.
  - Affirmed Owner as `ai-kb-infra` (`D:\AI-KB\Repo\ai-kb-infra`).
  - Standardized canonical lifecycle commands to `scripts/cpa/local-cpa.cmd` (`start`, `stop`, `restart`, `status`, `test`).
- **Cloud CPA Alignment**:
  - Standardized script path to `scripts/cpa/cloud-cpa-tunnel.cmd`.
  - Host Endpoint `http://127.0.0.1:18317` with fallback range `18318-18320`.
  - Classified as `ON_DEMAND` with `desired_state: STOPPED`.
- **Cold Start Semantics**:
  - Established contract: 0 invocations must return `success_rate: null` and `latency_p50/p95: null`. UI must display "暂无数据" and never "100%" or "0ms".
  - Introduced `sample_count` and `metric_confidence` (`NONE`, `LOW`, `MEDIUM`, `HIGH`).

### Deprecated
- `scripts/tunnel/cloud-cpa-tunnel.cmd` permanently marked as DEPRECATED in favor of `scripts/cpa/cloud-cpa-tunnel.cmd`.
- Direct Host port `8317` marked as DEPRECATED in favor of governed Host port `18117`.
