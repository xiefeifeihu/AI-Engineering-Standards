# STD-002: Resource Ownership Standard (资源所有权与职责边界规范)

```text
STANDARD_ID=STD-002
VERSION=2.0.0
TARGET_STANDARDS_RELEASE=v3.2.0
RELEASE_STATUS=RELEASED
STATUS=ACTIVE
SCOPE=开发机所有共享 AI 基础设施、推理代理、独立 Vault 凭据属主、个人知识服务与数据存储资源
OWNER=AI Platform Governance Committee
LAST_UPDATED=2026-12-17
SCHEMA_REF=schemas/resource.schema.json, schemas/shared-infra-ownership-transition.schema.json
MIGRATION_GUIDE=docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md
```

### 规范性关键词说明 (Normative Keywords)
本文档严格遵循 RFC 2119 规范性用词：
- **MUST / 必须**：绝对强制要求，违反即判定为不合规。
- **MUST NOT / 严禁**：绝对禁止项，绝不允许出现。
- **SHOULD / 应当**：在有充分合理理由的前提下可以例外，但常规情况下必须遵守。
- **SHOULD NOT / 不宜**：不推荐的做法，存在隐患或更优实践。
- **MAY / 可以**：完全可选功能或扩展实现。

---

## 1. 资源所有权核心原则

在多工程协作环境中，所有物理计算资源、容器实例、推理代理网关、独立凭据服务及个人知识基础设施 **MUST** 归属于唯一的 **Owner Repo**：

1. **Owner 唯一持有 (Strict Ownership)**：
   每个受管资源在任一明确契约状态下仅允许由唯一权威仓库持有写权限、生命周期控制权与配置变更权，严禁双写或隐式接管。
2. **禁止实现跨仓库复制 (No Implementation Duplication)**：
   其他消费方工程（如 `ai-kb-infra`、`vtip-ai-sidecar`、`vtip-platform-catalog` 等）**MUST NOT** 复制 Owner 运维脚本或凭据管理实现，**MUST** 仅通过受控标准契约、标准化网络端点或受控授权引用进行消费。
3. **准入、配额与业务策略隔离 (Governance & Policy Isolation)**：
   - 某共享推理资源在 Hub 控制平面的可用状态，**MUST NOT** 自动覆盖下游业务工程的准入或隐私策略。
   - `ai-kb-infra` 的 `external_ai_policy` 始终由 `ai-kb-infra` 独占治理，`ai-engineering-hub` **MUST NOT** 越权改写或绕过 `ai-kb-infra` 的外发 AI 隐私与数据策略。
4. **独立 Vault 凭据隔离 (Standalone Vault Isolation)**：
   共享 AI 基础设施的敏感凭据必须由独立回环进程 `shared-vault-owner`（`127.0.0.1:8443`）专职守护；`ai-engineering-hub` 主应用容器 **MUST NOT** 直接挂载明文凭据目录。

---

## 2. 单版本双态所有权契约 （`v3.2.0`，`TRANSITION` 与 `EFFECTIVE`）

为避免在共享 AI 基础设施所有权迁移期间产生多次破坏性规范发版，本规范在单一契约版本（`STD-002 v2.0.0` / Standards `v3.2.0`）内显式定义两种受控所有权状态，所有状态快照与迁移评估 **MUST** 通过 [`schemas/shared-infra-ownership-transition.schema.json`](../../schemas/shared-infra-ownership-transition.schema.json) 机器校验：

### 2.1 `TRANSITION`（迁移过渡态 / Migration Window）

- **适用阶段**：自 `DECISION-STD` 与迁移窗口启动起，至全部切换门禁通过并获批进入 `EFFECTIVE` 之前。
- **`ai-engineering-hub` 职责**：
  - 承接共享 AI 基础设施（`cpa-local`、`cpa-cloud`、`ollama`、`shared-vault-owner` 交接准备）的分阶段运维接管（Staged Ops Takeover）与统一项目配额治理（Project Quota Governance）。
  - 通过独立回环服务 `shared-vault-owner`（`127.0.0.1:8443`）受控消费凭据授权，严禁向 Hub 主应用容器挂载明文凭据目录。
- **`ai-kb-infra` 职责**：
  - **MUST** 禁用并停止所有历史共享基础设施写入与运维修改路径（`legacy_aikb_writes_disabled = true`，禁止写入 CPA/Ollama 配置、禁止拉起废弃隧道、禁止与 `shared-vault-owner` 并发双写）。
  - 保留只读回退与兼容适配层（Read-Only Fallback & Compatibility），继续兼容只读环境变量前缀 `AIKB_VAULT_*` 与凭据引用 URI `aikb-vault://`，避免迁移窗口期业务中断。
  - 继续独占个人知识服务（`ai-kb-control`、`ai-kb-ragflow` 及 ES/MinIO/MySQL/Redis、个人知识资产与 `external_ai_policy`）。

### 2.2 `EFFECTIVE`（交接后稳态 / Post-Cutover Steady State）

- **适用阶段**：满足第 3 节全部可机检切换门禁并通过 Owner 审批后的长期稳态。
- **`ai-engineering-hub` 唯一权威属主范围 (`SOLE_AUTHORITATIVE_OWNER`)**：
  - `cpa-local`：本地 CPA 推理网关（`http://127.0.0.1:18117`）。
  - `cpa-cloud`：云端 CPA 官方直连入口（`https://cpa.in.ecarx.eu.org/v1`，私有直连 HTTPS）。
  - `ollama`：本地 Ollama 推理服务（`http://127.0.0.1:11434`）。
  - `shared-vault-owner`：独立回环 Vault Owner 服务（`127.0.0.1:8443`，与 Hub 主应用容器隔离，强制 mTLS、单调吊销保护与只追加审计日志）。
  - `shared-quota-governance`：全平台统一项目配额与预算治理平面。
  - `ai-engineering-hub`：统一 AI 工程控制平面与网关（`compose.yaml`，宿主门户 `http://127.0.0.1:80`，Docker Ingress `18000`）。
- **`ai-kb-infra` 独占个人知识属主范围 (`EXCLUSIVE_PERSONAL_KNOWLEDGE_OWNER`)**：
  - `ai-kb-control`：AI-KB 控制中心与 Web 审核工作台（`apps/aikb-control-center/docker-compose.yml`，`http://127.0.0.1:18090`）。
  - `ai-kb-ragflow`：RAGFlow 知识库引擎及私有数据面（`config/ragflow/v0.26.4/docker-compose.aikb.yml`，`http://127.0.0.1:18080`，含专用 Elasticsearch、MinIO、MySQL、Redis）。
  - `personal_knowledge_assets`：个人原始资料、RAGFlow 卷、控制中心数据库、待审/正式知识资产、Golden 与 Formal Graph 记录。
  - `external_ai_policy`：AI-KB 专属外部 AI 使用与隐私外发策略（Hub 只读遵守，严禁越权改写）。

Thin Reference 按本工程锁定的 STD-002 和已核验的交接状态判断属主。共享设施进入过渡期后 AI-KB 停写，交接生效后由 AI-HUB 独占运维。禁止根据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复旧写权限。

AI-HUB 负责共享模型、项目额度、路由及执行归因，负责独立 Vault 服务源码与运维。Vault 维持独立进程和凭据边界。AI-KB 保留资料外发授权、知识数据面及单次运行的业务迭代保护。

旧版 STD-024、STD-025、STD-028 中指定 AI-KB 执行共享运维的条款仅用于解释历史记录。`model-ops-autopilot.schema.json` 和 `owner-action-execution.schema.json` 根 Schema 保留 `owner="AI-KB"` 以兼容读取历史报文与个人知识域资源，但不得用于授权 AI-KB 执行共享 AI 基础设施运维；共享设施执行授权统一通过 `#/definitions/shared_infra_owner_authorization`（要求 `owner="AI-HUB"` 且拒绝 `cloud-cpa-tunnel`）校验。映射冲突时停止派发，禁止伪填旧属主通过校验。旧资源清单、探测脚本和模板中的隧道示例不得用于当前配置或探测。

### 2.3 关键资源 Ground Truth 所有权对比矩阵

| 资源标识 (`resource_id`) | 资源类别 | `TRANSITION` 归属与权限 | `EFFECTIVE` 唯一属主 (`owner_repo`) | 规范入口 / 运行约束 |
| :--- | :--- | :--- | :--- | :--- |
| `cpa-local` | 共享 AI 推理 | Hub 分阶段运维接管；AI-KB 禁用写路径并保留只读兼容 | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | `http://127.0.0.1:18117`（数据目录保留原址） |
| `cpa-cloud` | 共享 AI 推理 | Hub 托管直连配置与配额；AI-KB 禁用写路径 | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | **`https://cpa.in.ecarx.eu.org/v1`**（私有直连 HTTPS；严禁 `18317`/`18318` SSH 隧道） |
| `ollama` | 共享 AI 推理 | Hub 分阶段运维与健康接管；AI-KB 禁用写路径 | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | `http://127.0.0.1:11434`（模型目录 `D:\AI-KB\Models\` 原址不搬迁） |
| `shared-vault-owner` | 共享凭据属主 | 独立回环服务交接验证；AI-KB 保留 `AIKB_VAULT_*` / `aikb-vault://` 只读回退 | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | 独立回环进程 **`127.0.0.1:8443`**（单调吊销 + 审计保护；禁止 Hub 主容器挂载明文目录） |
| `shared-quota-governance` | 共享配额治理 | Hub 启用统一项目配额治理（含影子/强制核验） | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | Hub 统一项目配额治理接口与审计记录 |
| `ai-engineering-hub` | 控制平面门户 | `ai-engineering-hub` | `ai-engineering-hub` (`D:\Projects\AI-Engineering-Hub`) | `compose.yaml`（`127.0.0.1:80` / Docker Ingress `18000`） |
| `ai-kb-control` | 个人知识服务 | `ai-kb-infra` 独占 | `ai-kb-infra` (`D:\AI-KB\Repo\ai-kb-infra`) | `apps/aikb-control-center/docker-compose.yml` (`127.0.0.1:18090`) |
| `ai-kb-ragflow` | 个人知识服务 | `ai-kb-infra` 独占（含 ES/MinIO/MySQL/Redis） | `ai-kb-infra` (`D:\AI-KB\Repo\ai-kb-infra`) | `config/ragflow/v0.26.4/docker-compose.aikb.yml` (`127.0.0.1:18080`) |
| `personal_knowledge_assets` | 个人知识资产 | `ai-kb-infra` 独占 | `ai-kb-infra` (`D:\AI-KB\Repo\ai-kb-infra`) | `D:\AI-KB\Data\ragflow-volumes` 与 `D:\AI-KB\Data\aikb-control`（Owner 唯一审核） |
| `external_ai_policy` | 个人隐私策略 | `ai-kb-infra` 独占 | `ai-kb-infra` (`D:\AI-KB\Repo\ai-kb-infra`) | AI-KB 控制中心策略配置（Hub 严禁覆盖） |

---

## 3. `TRANSITION -> EFFECTIVE` 可度量、可机检切换门禁

发布标签不触发状态切换。根 Schema 用于兼容读取历史快照。正式切换验收 **MUST** 区分并独立报告三类结果，严禁以 Schema 结构通过替代实体证据通过：
1. **根 Schema 兼容校验 (`root_schema_status`)**：验证快照满足 `schemas/shared-infra-ownership-transition.schema.json` 根结构（允许只读解析历史快照，含历史 `.artifacts/` 引用）。
2. **严格生效门禁 (`strict_gate_status`)**：调用 `#/$defs/effective_gate`，强制校验完整快照、`DECISION-M3-CPA`/`DECISION-M3-OLLAMA`/`DECISION-M4-VAULT` 子项 `OWNER_APPROVED`、`decoupling_tests.evidence_ref` 与 `component_smoke_evidence`（`cpa`/`ollama`/`vault`）均满足 `#/$defs/durable_evidence_ref`（拒绝空串、纯空白、路径穿越、绝对路径与临时 `.artifacts/` 引用）。
3. **实体证据与端口分类核验 (`physical_evidence_status` + `listener_classification_status`)**：调用官方校验器 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py)（内部调用 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) 的 `classify_port_18318_binding`）在受控持久化证据根目录下核验文件存在可读、规范化路径防穿越与防符号链接逃逸、文件 SHA-256 一致、T01–T10 逐项可追溯、CPA/Ollama/Vault 三项独立组件冒烟记录（允许同一受控包内通过 `#<record_id>` 独立定位，禁止无组件区分复用同一结果）及原始 Owner 批准可追溯性；任何本机绝对生产路径不得写死为通用标准。

单凭根 Schema 结构验证、严格门禁 PASS、总项批准或条件批准均不得判定交接生效。

### 3.1 M5 追加式长期证据契约 (`M5_APPEND_ONLY_SUPPLEMENT`)

为在不篡改既有不可变 M5 历史记录（且不向 `additionalProperties: false` 的原始 M5 报文违规增塞新字段）的前提下完成后续补充核验，正式长期验收 **MUST** 遵循以下追加式证据契约（协同 [`STD-033`](../12-acceptance/STD-033-platform-verification-governance.md) 与 [`STD-016`](../12-acceptance/STD-016-acceptance-evidence-zip.md)）：

1. **原始 M5 不可变**：原始 M5 记录一经归档保持只读不可变，严禁原地改写或向原始报文塞入未定义字段。
2. **独立追加补充记录与重新验证快照**：允许追加独立的 `M5_APPEND_ONLY_SUPPLEMENT` 补充记录及一份新的符合 `#/$defs/effective_gate` 的重新验证快照，并在外层通过 `original_m5_sha256` 与 `verification_snapshot_sha256` 建立密码学摘要关联。
3. **真实时间与代码身份**：新执行的测试与重验必须记录真实执行时间（`executed_at` / `reverified_at`）及实际 40 位代码提交身份（`code_identity.commit_sha`）。
4. **禁止事后追认历史缺失**：新测试仅证明当前执行时刻的核验结果，`retroactive_backfill_claimed` **MUST** 为 `false`，严禁以新测试追认历史缺失证据。
5. **受控持久化证据目录**：长期验收证据 **MUST** 保存在受控持久化证据根目录；`.artifacts/` 仅可作为生成中间目录，**MUST NOT** 作为长期唯一证据引用。
6. **逐项与独立组件可追溯**：`T01`–`T10` 须逐项提供测试标识、执行时间与结果；`cpa`、`ollama`、`vault` 须具备独立可核验证据（可为独立文件或同一受控包内带 `#<record_id>` 定位符的独立组件记录）。
7. **原始 Owner 批准可追溯**：补充记录须引用原始 Owner 批准记录且 `auto_generated: false`，严禁自动生成或伪造 Owner 批准。
8. **三类结论独立保留**：校验输出必须独立保留 `root_schema_status`、`strict_gate_status` 与 `physical_evidence_status` 三类结果；不将生产 M5 原始资料或真实敏感数据提交到仓库。

> **历史审批枚举可追溯映射规则**：主线自锁文件 `standards.lock.json` 中记录的 `DECISION-STD=APPROVED_CONDITIONAL`（`PERSONAL_LOCAL` 过渡契约条件批准）在 `TRANSITION` 快照中按原值映射为 `APPROVED_CONDITIONAL`，**MUST NOT** 静默转换为 `OWNER_APPROVED`；`EFFECTIVE` 与 `#/$defs/effective_gate` 仅接受显式 `OWNER_APPROVED`，任何 `APPROVED_CONDITIONAL`、`IN_REVIEW` 或 `PENDING` 均直接阻断切换。`v3.2.0` 标签注记不替代 `docs/DECISION-RECORD.md#D13` 文档审批或运行切换批准。

从 `TRANSITION` 正式切换至 `EFFECTIVE` **MUST NOT** 依靠口头声明或静态手写 JSON，**MUST** 全部满足以下六项可机检门禁（任一失败或缺失一律阻断切换）：

1. **Owner 关键决策显式批准 (`owner_approvals`)**：
   - `DECISION-STD`（Standards 契约发布与归属变更批准）及全部里程碑决策 `DECISION-M2`、`DECISION-M3`、`DECISION-M4`、`DECISION-M5` 均须存在真实 Owner 批准记录（`OWNER_APPROVED`），严禁编码智能体自批。
   - 子项显式映射规则：`DECISION-M3 = DECISION-M3-CPA AND DECISION-M3-OLLAMA`（CPA 与 Ollama 两项组件交接均须独立获批并完成实测冒烟，方可视为 `DECISION-M3` 达成）；`DECISION-M4 = DECISION-M4-VAULT`（独立 Vault 服务运维交接获批并完成实测冒烟）。
2. **`T01`–`T10` 跨仓解耦验收全量通过 (`decoupling_tests`)**：
   - 全部 10 项解耦测试用例（`T01`、`T02`、`T03`、`T04`、`T05`、`T06`、`T07`、`T08`、`T09`、`T10`）须实际执行且全部 `PASS`（`tests_passed == 10`、`tests_failed == 0`、`tests_skipped == 0`），并绑定可核验的证据引用与 Commit SHA。
3. **历史 AI-KB 共享设施写路径已彻底停机 (`legacy_aikb_ops_writers_stopped`)**：
   - 经实测核验 `ai-kb-infra` 内所有针对 `cpa-local`、`cpa-cloud`、`ollama` 与共享 Vault 的运维写进程、定时任务与脚本入口均已停止或禁用写入（`legacy_aikb_ops_writers_stopped == true`）。
4. **独立 Vault Owner 交接与安全不变量核验 (`vault_standalone_handover_verified`)**：
   - `shared-vault-owner` 已作为独立回环进程运行于 `127.0.0.1:8443`（禁止绑定 `0.0.0.0`），并经实测通过：
     - 吊销版本/序号单调递增不可回退保护（`monotonic_revocation_enabled == true`）；
     - 审计日志只追加防篡改保护（`audit_log_append_only == true`）。
5. **Hub 主应用容器零明文凭据挂载核验 (`no_hub_plaintext_credential_mount_verified`)**：
   - 实测核验 `ai-engineering-hub` 主应用容器的挂载清单与符号链接解析结果，确认不存在任何指向 `D:\AI-KB\LocalConfig` 或其他明文凭据目录的 Bind Mount、Volume 或符号链接提权路径（`hub_app_plaintext_credential_mount == false` 且 `symlink_privilege_expansion_detected == false`）。
6. **Cloud CPA 官方直连 HTTPS 合规核验 (`cloud_cpa_direct_https_verified`)**：
   - 实测核验 `cpa-cloud` 仅指向 `https://cpa.in.ecarx.eu.org/v1`，且本机无活跃 `18317` / `18318` SSH 隧道监听与 `cloud-cpa-tunnel.cmd` 进程。

---

## 4. Cloud CPA 官方入口更正与历史 SSH 隧道永久废弃

仅将经真实进程身份、命令行脚本参数和转发目标严格核实的历史 Cloud CPA SSH 隧道计入 `active_tunnel_ports`（由 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) 的 `classify_port_18318_binding` 及 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py) 执行判定）：
- **严格地址与端口解析**：转发目标必须通过严格回环地址与合法数字端口（`1..65535`）解析，且仅允许转发至已授权的本地共享推理端口（`11434` / `18117`）；禁止仅凭字符串前缀放行，拒绝非数字、空端口、`0`、`65536`、非回环地址及任何指向 Cloud CPA 官方域名的伪装目标。
- **18317 端口策略**：`18317` 保持永久禁用/保留端口政策；仅当确认 SSH 进程或历史隧道脚本身份时返回 `FORBIDDEN_LEGACY_SSH_TUNNEL`，非 SSH 进程占用返回 `FORBIDDEN_RESERVED_LEGACY_PORT`，来源未知或证据矛盾返回 `UNVERIFIED_SOURCE`，**MUST NOT** 在未确认 SSH 身份时直接宣称发现历史 SSH 隧道。
- **18318 端口策略**：仅当同时核实 Python 进程身份、实际执行脚本为 `docker-inference-gateway.py`（拒绝文件名子串或无关参数伪装）、无矛盾监听参数、显式 `is_ssh_tunnel=false` 且转发目标为合法本地回环共享推理端口时，方可判定为 `VERIFIED_DOCKER_BRIDGE`；不得将其设为 Cloud CPA 官方入口；来源未知、证据矛盾或无法解析时返回 `UNVERIFIED_SOURCE` 并阻断正式切换通过。

> **历史错误更正说明**：`STD-002 v1.0.0` 曾将 `cpa-cloud` 登记为 `ai-kb-infra` 下的 `scripts/cpa/cloud-cpa-tunnel.cmd`（经本机 `18317` / Docker 中继 `18318` SSH 隧道转发至旧公网域名）。该登记现正式认定为历史过时错误，自本修订起彻底更正。

1. **官方唯一入口 (Official Entrypoint)**：
   - Cloud CPA 的官方正式入口 **MUST** 为私有直连 HTTPS 端点：**`https://cpa.in.ecarx.eu.org/v1`**（`transport_mode = PRIVATE_DIRECT_HTTPS`）。
2. **永久废弃且禁止恢复 (Permanently Deprecated & Forbidden to Restore)**：
   - `scripts/cpa/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.sh`；
   - 本机 SSH 端口转发隧道 `127.0.0.1:18317` 及 Docker 中继端口 `host.docker.internal:18318`；
   - 旧公网域名中转配置。
   - 上述脚本、端口隧道与旧域名统一标记为 **`PERMANENTLY_DEPRECATED`**，任何工程、自动化脚本、容器编排或文档 **MUST NOT** 恢复、重新启用或新增对其的运行时依赖（详见 [`deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md`](../../deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md)）。

---

## 5. 六项不可逾越的迁移红线 (Six Non-Negotiable Migration Red Lines)

在 `TRANSITION` 与 `EFFECTIVE` 全周期内，任何工程或编码智能体 **MUST** 严格遵守以下六项红线，违背任一项立即判定为 `BLOCK` / `FAIL`：

1. **红线 1 — 严禁物理搬迁既定 D 盘数据与配置目录**：
   `MUST NOT` 搬迁、重命名或移动 `D:\AI-KB\Models\`、`D:\AI-KB\Runtime\`、`D:\AI-KB\Backup\` 与 `D:\AI-KB\LocalConfig\`；控制面归属迁移仅转移管理与治理权，不改变物理存储目录。
2. **红线 2 — 严禁新建 `D:\AI-Infra\` 目录**：
   `MUST NOT` 创建 `D:\AI-Infra\` 或任何新顶级基础设施迁移目录来复制、接管或重排上述文件。
3. **红线 3 — 严禁对 `LocalConfig` 制作明文压缩包**：
   `MUST NOT` 对 `D:\AI-KB\LocalConfig`（或其中任何明文凭据文件）执行明文 `.zip` / `.tar` 打包、复制入审核包、验收包、临时目录或备份归档。
4. **红线 4 — 严禁将明文凭据目录挂载进 Hub 主应用容器**：
   `MUST NOT` 将 `D:\AI-KB\LocalConfig` 或其他宿主明文凭据目录挂载到 `ai-engineering-hub` 主应用容器内；Hub 主应用 **MUST** 仅通过独立回环服务 `shared-vault-owner`（`127.0.0.1:8443`）获取受控最小权限凭据。
5. **红线 5 — 严禁通过符号链接或目录联接实现提权与越界访问**：
   `MUST NOT` 利用 Windows Symlink、NTFS Junction、Hardlink 或路径穿越绕过容器/进程文件系统边界，使 Hub 主应用或其他非属主进程获得对明文凭据或他仓私有目录的访问权限。
6. **红线 6 — 下游 `standards.lock.json` 严禁锁定未发布提交**：
   任何下游工程（`AI-Engineering-Hub`、`AI-KB`、`vtip-ai-sidecar`、`vtip-platform-catalog`）的 `standards.lock.json` **MUST ONLY** 引用 `xiefeifeihu/AI-Engineering-Standards` 官方 `main` 上已签发并验证的 **Annotated Tag** 四元组（`version`、`tag`、`tag_object_sha`、`peeled_commit`），**MUST NEVER** 锁定未发布分支、未打标签的候选 Commit 或本机临时提交。

---

## 6. 机器契约与迁移指南引用

- **机器校验 Schema**：[`schemas/shared-infra-ownership-transition.schema.json`](../../schemas/shared-infra-ownership-transition.schema.json)
- **切换实体证据校验器**：[`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py)
- **共享推理探测与 18317/18318 端口分类工具**：[`tools/check-shared-inference.py`](../../tools/check-shared-inference.py)
- **基础资源实体 Schema**：[`schemas/resource.schema.json`](../../schemas/resource.schema.json)
- **迁移实施指南（`v3.2.0`）**：[`docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md`](../../docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md)
- **历史隧道废弃通告**：[`deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md`](../../deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md)

---

## 7. 分布式云锚点与跨架构无状态算力节点扩展契约 (`PERSONAL_LOCAL` 零费用私网拓扑)

在 `PERSONAL_LOCAL` 模式下，当个人终端包含多台间歇性在线或移动热点算力 PC 时，允许将常驻控制面与重型算力面按以下契约解耦，同时保持全部既有属主与安全红线不变：

1. **常驻控制锚点 (`CLOUD_CONTROL_ANCHOR`)**：
   - `AI-Engineering-Hub` 主控制面、同机独立回环 `hub-vault-owner`（`127.0.0.1:8443` mTLS，Hub 主应用容器零明文目录挂载）以及 `AI-KB Control Center` 主控制面与轻量化混合检索层（`PostgreSQL + pgvector + FTS` + 同机轻量单句查询向量编码器）允许同机部署于 24×7 常驻私网云锚点（如 `oci-161`），消除多终端 SQLite / 索引库双写分裂。
   - **零费用与存储水位红线**：云锚点 **MUST** 严格运行于零费用免费配额（如 Oracle Always Free 200 GB 块存储上限）之内，**MUST NOT** 新建超额云盘或任何付费云资源；云锚点必须实施 Docker 日志轮转与磁盘高水位硬阻断（如 `50 GB` 告警 / `65 GB` 阻断大附件上传）。
   - **知识主权与外发守门不变量**：`AI-KB` 在云锚点上继续独占执行 `external_ai_policy`（`hub_override_forbidden=true`），`LOCAL_ONLY` 资料在全部本地 PC 离线时 **MUST NOT** 外发至 `cpa-cloud`，且 Owner 网页人工审批唯一性保持不变。
2. **多架构无状态重算力节点 (`STATELESS_COMPUTE_WORKER`)**：
   - 重存储模型权重（如 48 GB Ollama GGUF）、GPU 推理/视觉/OCR、大文档深度解析与批量向量化保留在跨架构（`x86_64` / `aarch64`）无状态算力 PC Worker 上按需执行；老旧终端可作为零后端纯 Web 浏览器使用端接入。
   - Worker 领单 **MUST** 采用有界短租约（如 `60s` TTL + `20s` 心跳，休眠失联自动归还云端队列）及本地持久化 `Outbox` + `task_run_id`/`settlement_key` 幂等回传；多 Worker 并存时 `cpa-local` OAuth 令牌刷新 **MUST** 受控于 Hub 全局单活跃刷新租约。
   - 算力 PC 永久退役重置前，**MUST** 通过退役自检脚本（`decommission-pc.ps1`）完成代码推送核验、`Outbox` 排空、云端三副本加密灾备哈希对齐及节点凭证吊销。
