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

发布标签不触发状态切换。根 Schema 用于兼容读取历史快照。正式切换验收 **MUST** 区分并独立报告五类结论，严禁以 Schema 结构通过、离线预检或 `NOT_RUN` / `NOT_VERIFIABLE` 替代正式认证通过：
1. **根 Schema 兼容校验 (`ROOT_SCHEMA_VALIDATION` / `root_schema_status`)**：验证快照满足 `schemas/shared-infra-ownership-transition.schema.json` 根结构（允许只读解析历史快照，含历史 `.artifacts/` 引用）。
2. **严格生效门禁 (`STRICT_SCHEMA_GATE` / `strict_gate_status`)**：调用 `#/$defs/effective_gate`，强制校验完整快照、`DECISION-M3-CPA`/`DECISION-M3-OLLAMA`/`DECISION-M4-VAULT` 子项 `OWNER_APPROVED`、`decoupling_tests.evidence_ref` 与 `component_smoke_evidence`（`cpa`/`ollama`/`vault`）均满足 `#/$defs/durable_evidence_ref`（拒绝空串、纯空白、路径穿越、绝对路径与临时 `.artifacts/` 引用）。
3. **实体证据核验 (`PHYSICAL_EVIDENCE_VALIDATION` / `physical_evidence_status`)**：调用官方校验器 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py) 在受控持久化证据根目录下核验文件存在可读、规范化路径防穿越与防符号链接/重解析点逃逸、文件 SHA-256 完整性及冲突拒绝、`T01`–`T10` 逐项唯一可追溯（支持单源与跨仓追加式 8+2 联合汇总，拒绝 `result`/`status` 矛盾与静默覆盖重复用例）、`cpa`/`ollama`/`vault` 独立正式组件不变量冒烟证明范围，以及本地受控引用或外部可信导出的原始 Owner 批准实体核验；任何本机绝对生产路径不得写死为通用标准。
4. **监听观测与网桥分类 (`LISTENER_CLASSIFICATION` / `listener_classification_status`)**：调用 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) 的 `evaluate_listener_observation_evidence` / `classify_port_18318_binding`，要求完整可追溯的观测元数据（采集时间 `collected_at`、执行来源 `collector`、覆盖 `18317`/`18318` 的扫描范围 `scan_scope`、完成状态 `collection_status=COMPLETE` 及观测结果 `listeners`），严格区分未采集、无证明空数组、已证明零监听终态、部分采集、采集失败、合法历史 `18318` 非 SSH 网桥、已确认 SSH 隧道与来源未知/失效转发目标（含 `18318 -> 18317`）。
5. **正式切换认证 (`FORMAL_CUTOVER_CERTIFICATION` / `overall_cutover_certified`)**：仅当上述全部必要门禁实测为 `PASS` 且 Owner 批准实体为 `VERIFIED` 时方可输出 `True`；任何 `NOT_RUN`、`UNKNOWN`、`NOT_VERIFIABLE`、`FAIL` 或 `BLOCK` 均 **MUST NOT** 产生正式认证通过。离线 Schema 预检（`--schema-precheck-only`）仅用于结构预检，不得被解释为正式认证通过。

单凭根 Schema 结构验证、严格门禁 PASS、总项批准、条件批准或离线预检均不得判定交接生效。

### 3.1 M5 追加式长期证据契约 (`M5_APPEND_ONLY_SUPPLEMENT`) 与跨仓 8+2 联合证据

为在不篡改既有不可变 M5 历史记录（且不向 `additionalProperties: false` 的原始 M5 报文违规增塞新字段）的前提下完成后续补充核验与跨仓联合补证，正式长期验收 **MUST** 遵循以下追加式证据契约（协同 [`STD-033`](../12-acceptance/STD-033-platform-verification-governance.md) 与 [`STD-016`](../12-acceptance/STD-016-acceptance-evidence-zip.md)）：

1. **原始 M5 与历史结果不可变**：原始 M5 记录及各仓已归档补充/测试原件一经生成保持只读不可变，严禁原地改写、覆盖或向原始报文塞入未定义字段。
2. **摘要分类与规范化快照绑定 (`F06`)**：严格区分 `MISSING`（未提供）、`INVALID`（非法格式）、`VALID_MATCH` 与 `VALID_MISMATCH` 四类 SHA-256 状态；非法摘要（如 `"INVALID"`）不得静默跳过；`verification_snapshot_sha256` 须按确定性规范化 JSON 方法（`sort_keys=True`、紧凑分隔符 `(",", ":")`、`ensure_ascii=False`、`allow_nan=False`、UTF-8 编码）计算并强绑定；`evidence_digests` 与 `supplement.evidence_sha256` 出现同路径不同摘要冲突时一律拒绝。
3. **冲突结果与重复用例禁止静默遮盖 (`F05`)**：在 suite、case、component 各层同时存在 `result` 与 `status` 时必须语义一致，任何显式失败/阻断/跳过/未知均不得被另一字段的 `PASS` 遮盖；`T01`–`T10` 须具备唯一完整条目，禁止通过后续记录静默覆盖重复编号（重试须保留单条目内的 `attempts` 尝试历史并遵循 `LATEST_ATTEMPT_AUTHORITATIVE` 受控最终结果规则）。
4. **跨仓追加式 `T01`–`T10` 联合证据 (`CROSS_REPO_JOINT_DECOUPLING_EVIDENCE`, `F08`)**：允许 `AI-Engineering-Hub` 与 `AI-KB` 分别在各自边界内独立产出解耦用例证据（例如 Hub 8 项 `T01/T03/T05–T10` + AI-KB 2 项 `T02/T04`），再只读合并为独立验证快照（支持 `merge_cross_repo_decoupling_evidence()` 及官方 CLI `merge-joint`）；不要求两仓 Commit SHA 或执行时间相同，严禁强制跨仓操作对方生产进程；各来源须保留实际 `source_repo`、40 位 `commit_sha`、真实 `executed_at`、原始 `evidence_ref` 与 SHA-256、兼容运行配置范围及 `historical_evidence_status`（禁止以当前复验事后追认历史缺失，`retroactive_backfill_claimed` 必须为 `false`）；正式联合验收 **MUST** 依据受控任务级用例归属清单（`--case-ownership-manifest` 或 Std-030 核实映射，严禁由待验证证据自声明预期归属自证通过）校验每项用例真实来源归属，并 **MUST** 核验每一来源的 `runtime_config` 兼容性（必填 `ownership_state`、`cloud_cpa_endpoint`、`vault_endpoint`、`standards_contract_version`、`config_epoch` 及受控摘要/引用；禁止通过缺失 `runtime_config` 静默跳过，禁止将当前配置倒填历史运行，禁止编造 `config_epoch`；不同 `config_epoch` 须具备可核验的 `epoch_compatibility` 范围证据）；跨来源同一用例编号重复、归属互换/越界、结果矛盾、缺失 `T02`/`T04` 或运行配置不兼容时一律阻断。
5. **受控持久化证据目录与全输入边界 (`F10`)**：长期验收证据 **MUST** 保存在单一受控持久化证据根目录（支持 `prod-*/`、`supplemental-hub*/`、`supplemental-aikb*/`、`joint-*/` 等多子目录相对路径引用）；所有作为正式长期凭证传入的文件（`snapshot`、`--original-m5`、`--supplement`、`--listeners-json`、`--approval-traceability-json`）均 **MUST** 接受受控根目录包含校验、路径穿越与跨盘拦截、符号链接与 Windows NTFS Junction/重解析点拒绝以及摘要一致性核验（`--original-m5` 严禁绕过受控根目录与链接安全机制）；`.artifacts/` 仅可作为生成中间目录，**MUST NOT** 作为长期唯一证据引用。
6. **批准实体核验 (`F06`)**：`auto_generated: false` 与非空 `original_approval_ref` 仅代表声明存在，须区分声明存在、批准实体已核验 (`VERIFIED`) 与批准无法核验 (`NOT_VERIFIABLE`) 三类语义；本地受控引用须核验文件、路径安全、SHA-256、全部 8 项正式决策编号为 `OWNER_APPROVED` 及来源元数据；外部批准系统须通过受控接口或可信导出证据核验；无法核验时严禁产生正式认证通过，严禁替 Owner 生成批准。
7. **五类结论独立保留**：校验输出必须独立保留 `ROOT_SCHEMA_VALIDATION`、`STRICT_SCHEMA_GATE`、`PHYSICAL_EVIDENCE_VALIDATION`、`LISTENER_CLASSIFICATION` 与 `FORMAL_CUTOVER_CERTIFICATION` 五类结果；不将生产 M5 原始资料或真实敏感数据提交到仓库。

### 3.2 组件冒烟证明范围 (`BASIC_REACHABILITY` vs `FORMAL_INVARIANT_VERIFICATION` vs `NOT_VERIFIABLE`, `F09`)

正式组件切换证明 **MUST** 区分 `BASIC_REACHABILITY`、`FORMAL_INVARIANT_VERIFICATION` 与 `NOT_VERIFIABLE`，优先复用既有合法独立验收凭证，**MUST NOT** 为通过校验强制读取真实业务资料、暴露真实密钥或发起有费用的真实模型调用；严禁使用宽松关键词子串匹配（如 `"mtls" in token`、`"revocation" in token`、`"audit" in token`）做最终通过判断，必须采用精确规范标识、显式正向白名单别名及结构化不变量证明（`invariant_id`、`result`、`evidence_ref`、`evidence_sha256`、`verified_at`、`source_commit`，自包含证据显式区分以避免自引用哈希循环）：
- **CPA (`cpa`)**：HTTP `401` 仅证明端点可达及未认证请求被拦截（`BASIC_REACHABILITY`），**MUST NOT** 直接推导授权推理正常或单独作为完整正式认证；正式组件认证 **MUST** 覆盖 `official_direct_https_endpoint`、`auth_boundary_enforced` 与 `hub_owner_control_plane` 三项正向不变量。
- **Ollama (`ollama`)**：`/api/tags` HTTP `200`（`model_catalog_readable`）仅证明服务可达与模型目录可读（`BASIC_REACHABILITY`），**MUST NOT** 单独作为正式不变量认证，更不得自动推导真实推理已验证；正式组件认证允许不发起真实推理，但最小必要证明集合 **MUST** 同时覆盖受控服务控制面健康（`service_health_verified`）与 Hub 属主/AI-KB 停写边界（`hub_owner_boundary`）。
- **独立 Vault (`vault`)**：TCP 连通与 `systemd active` 仅证明进程与监听存活（`BASIC_REACHABILITY`），**MUST NOT** 自动推导安全不变量通过；正式 Vault 核验 **MUST** 具备 `mtls`、`monotonic_revocation` 与 `audit_append_only` 三项真实可追溯的正向不变量证明，任何负向/失败/未验证 token（如 `mtls_disabled`、`revocation_failed`、`audit_unverified`）或未知不变量一律拒绝。
- **既有 M4 凭证受控复用 (`reused_acceptance_evidence_ref`)**：若采用既有受控独立验收凭证复用，校验器 **MUST** 核验引用文件真实存在、受控路径合法、SHA-256 一致、组件归属匹配且证明范围达标；**MUST NOT** 将未核实的 `reused_acceptance_evidence_ref` 展示字符串作为正式通过依据。证明不足时保留基础冒烟 `PASS`，正式不变量返回 `NOT_VERIFIABLE` 或 `FAIL` 且不予正式认证。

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

## 4. Cloud CPA 官方入口更正、历史 SSH 隧道永久废弃与 Docker 网桥生命周期契约 (`F07`)

仅将经真实进程身份、命令行脚本参数和转发目标严格核实的历史 Cloud CPA SSH 隧道计入 `active_tunnel_ports`（由 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) 的 `classify_port_18318_binding`、`evaluate_listener_observation_evidence` 及 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py) 执行判定）：
- **严格地址与端口解析**：转发目标必须通过严格回环地址与合法数字端口（`1..65535`）解析，且仅允许转发至已授权的本地共享推理端口（`11434` / `18117`）；禁止仅凭字符串前缀放行，拒绝非数字、空端口、`0`、`65536`、非回环地址、失效历史映射（例如 **`18318 -> 18317`**）及任何指向 Cloud CPA 官方域名的伪装目标。
- **18317 端口策略**：`18317` 保持永久禁用/保留端口政策；仅当确认 SSH 进程或历史隧道脚本身份时返回 `FORBIDDEN_LEGACY_SSH_TUNNEL`，非 SSH 进程占用返回 `FORBIDDEN_RESERVED_LEGACY_PORT`，来源未知或证据矛盾返回 `UNVERIFIED_SOURCE`，**MUST NOT** 仅凭监听端口判定实际 SSH 身份。
- **18318 历史条件兼容策略（非必选）**：仅当同时核实 Python 进程身份、实际执行脚本为 `docker-inference-gateway.py`（拒绝文件名子串或无关参数伪装）、无矛盾监听参数、显式 `is_ssh_tunnel=false` 且转发目标为合法本地回环共享推理端口（`127.0.0.1:18117` / `11434` 或 `[::1]`，严禁 `18318 -> 18317`）时，方可判定为 `VERIFIED_DOCKER_BRIDGE`；不得将其设为 Cloud CPA 官方入口；来源未知、证据矛盾或转发目标失效时返回 `UNVERIFIED_SOURCE` 并阻断正式切换通过。
- **无监听清退终态 (`VERIFIED_ZERO_LISTENERS`)**：经完整范围观测证据（含采集时间、执行来源、明确覆盖 `18317` 与 `18318` 的扫描范围及 `collection_status=COMPLETE`）证实本机 `18317` 与 `18318` 均无监听，即满足历史隧道清退相关门禁；**MUST NOT** 要求 `AI-Engineering-Hub` 为通过校验而恢复 `18318` 监听。
- **下游候选新网桥事实界定（非强制跨工程永久标准）**：已只读核实 `AI-Engineering-Hub v0.23.3` 存在候选实现 `ops/infra/hub-docker-inference-gateway.py`（默认映射 `8317 -> 127.0.0.1:18117` 与 `11434 -> 127.0.0.1:11434`，显式排除 `18317`/`18318`，Cloud CPA 走 `https://cpa.in.ecarx.eu.org/v1`，且尚未经 Owner 批准在生产切换）。该实现仅记录为当前已核实的下游实现事实，**MUST NOT** 在未经 Owner 批准的情况下将其全部实现细节提升为跨工程永久强制标准；其与 `18317`/`18318` 无监听终态兼容。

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

## 7. 分布式云锚点、无状态算力节点与双 PC Local CPA 默认拓扑退役扩展契约 (`v3.3.0` 候选演进)

为支持多终端间歇在线、异构算力与移动热点计费网络场景，本节将治理模式与物理部署拓扑正交解耦，并在保持第 1–6 节全部既有属主与安全红线 100% 不变的前提下定义分布式扩展契约：

### 7.1 四维正交拓扑解耦（复用既有字段、禁止同义状态重复定义）

受管工程与资源清单（[`schemas/engineering-manifest.schema.json`](../../schemas/engineering-manifest.schema.json)、[`schemas/resource.schema.json`](../../schemas/resource.schema.json)）**MUST** 将以下四个正交维度严格解耦，直接复用既有枚举与状态字段（如 `release_profile`、`desired_state`、`actual_state`），**MUST NOT** 发明同义重复状态字段：
1. **治理与发布模式 (`release_profile`)**：`PERSONAL_LOCAL` | `MAINTAINER_RELEASE` | `HIGH_ASSURANCE`。`PERSONAL_LOCAL` 定义“单一自然人所有者、无外部团队协作”的个人治理边界，**不再与“单台本机或单机 WSL”物理部署位置硬绑定**。
2. **部署目标 (`deployment_target`)**：`LOCAL_WSL`（本机 Windows / WSL2 容器或进程环境）| `CLOUD_CONTROL_ANCHOR`（受控私网 7×24 常驻云端控制锚点）。
3. **算力与职责角色 (`compute_role`)**：`CONTROL_PLANE`（常驻控制面与唯一权威账本持有角色）| `STATELESS_WORKER`（跨架构按需无状态重算力执行角色，正文亦称 `STATELESS_COMPUTE_WORKER`）。
4. **网络计费模式 (`network_cost_mode`)**：`UNMETERED`（已核验无限流量固定网络）| `METERED_HOTSPOT`（手机热点或风险未知网络，强制受 [`STD-032 §1.3.2`](../13-git-release/STD-032-release-engineering-contract.md#distributed-cloud-anchor-and-hotspot-guard) `HOTSPOT_TRAFFIC_GUARD` 约束）。

### 7.2 常驻云端控制锚点 (`CLOUD_CONTROL_ANCHOR`) 与无状态算力节点 (`STATELESS_WORKER`)

1. **云端控制锚点契约 (`CLOUD_CONTROL_ANCHOR`)**：
   - **云厂商与 CPU 架构中立**：规范条款保持云厂商中立与 CPU 架构中立（同时支持 `x86_64` 与 `aarch64` 标准 Linux 容器/服务宿主），**MUST NOT** 在通用规范条款中硬编码特定云厂商免费套餐配额。根据 Owner `2026-12-20` 拓扑交接声明，`OCI-161`（`aarch64` 私网节点）记录为**当前候选部署实例事实**（`OWNER_DECLARED_TOPOLOGY_INSTANCE`，非 Standards 仓库编码智能体在线实测生产目标，亦非所有消费端唯一合法主机）。
   - **全 PC 离线连续在线能力**：`AI-Engineering-Hub` 主控制面、同机独立回环 `shared-vault-owner` / `hub-vault-owner`（严格仅绑定锚点本机回环 `127.0.0.1:8443` mTLS，Hub 主应用容器零明文凭据目录挂载）以及 `AI-KB Control Center` 主控制面与轻量混合检索层允许部署于 `CLOUD_CONTROL_ANCHOR`；当全部个人 PC 关机或离线时，控制面经受控私网（`private_mesh`，云部署不等于强制公网暴露）保持 7×24 在线，持续提供路由与配额治理、知识检索浏览、人工审批与异步任务排单（`QUEUED_WAITING_FOR_WORKER`）。
   - **权威状态与配额属主唯一性**：所有权威业务状态、审计哈希链、项目配额与预算预留账本 **MUST** 由本规范第 2.2 节明确的唯一属主（共享基础设施与配额归 `ai-engineering-hub`，个人知识数据面与外发策略归 `ai-kb-infra`）在权威控制锚点上独占持有，**MUST NEVER** 将 `STATELESS_WORKER` 本地缓存作为权威状态源。
   - **知识主权、外发守门与零额外付费红线**：`ai-kb-infra` 在云锚点上继续独占治理 `external_ai_policy`（`hub_override_forbidden=true`），`LOCAL_ONLY` 资料在全部本地 PC 离线时 **MUST NOT** 外发至 `cpa-cloud`，Owner 人工审核唯一性保持不变；云锚点 **MUST** 运行在已授权零额外付费资源边界内并实施容器日志轮转与磁盘高水位硬阻断。
2. **无状态算力节点租约、心跳与超时幂等恢复契约 (`STATELESS_WORKER`)**：
   - 重型模型权重（如本地 `Ollama` 模型库）、GPU 推理/多模态/OCR 与批量切片向量化保留在按需在线的 `STATELESS_WORKER` 节点执行；低配终端可作为零后端纯浏览器使用端接入。
   - Worker 认领任务 **MUST** 采用有界短租约（如 `lease_ttl_seconds=60`）+ 周期心跳续期（如 `heartbeat_interval_seconds=20`）+ 单调租约围栏代次（Lease Fencing Epoch）+ 本地持久化 `Outbox` 与 `task_run_id` / `settlement_key` 端到端幂等结算。
   - 当 Worker 合盖休眠、断网失联或触发热点流量硬熔断时，过期租约由控制锚点自动安全回收并重排或终止，迟到的过期租约回包 **MUST** 被幂等拒绝或去重，**严禁导致重复业务执行、重复扣减配额/计费、悬挂未结预留额度或任务永久挂起**。
   - 算力 PC 永久退役重置前，**MUST** 执行退役门禁核验（所有仓库分支/Worktree 无未推送提交、`Outbox` 排空、3-2-1 加密备份哈希校验通过、吊销该节点 Worker 凭证）。

### 7.3 双 PC `Local CPA` 当前默认拓扑退役与四层拓扑兼容区分契约

为彻底消除多台间歇在线 PC 共用 `cpa-local` 引发的 OAuth 刷新互踢与关机断供问题，依据 Owner `2026-12-20` 拓扑交接，**必须严格区分以下四层拓扑语义**，严禁混淆或删除历史事实：

1. **第一层 — 历史已发布版本拓扑（`v3.2.0`–`v3.2.2` `HISTORICAL_RELEASED_TOPOLOGY`）**：
   - `v3.2.0` 至 `v3.2.2` 记录的是单机本地闭环所有权交接基线（`cpa-local` `http://127.0.0.1:18117`、`cpa-cloud` `https://cpa.in.ecarx.eu.org/v1`、`ollama` `http://127.0.0.1:11434`、`shared-vault-owner` `127.0.0.1:8443` 归属 `ai-engineering-hub`，永久废弃 `18317`/`18318` Cloud CPA SSH 隧道并兼容无监听清退终态与已核实非 SSH Docker 网桥）。
   - **严禁删除或篡改**任何 `18117` / `18317` / `18318` 历史迁移条款、切换校验规则、锁定与发布记录（`standards.lock.json` 中的 `v3.2.0`–`v3.2.2`、`docs/release-evidence/v3.2.2.json`、`docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md`、`deprecated/CLOUD-CPA-TUNNEL-DEPRECATED.md`）及已发布 Git Tag。
2. **第二层 — 迁移与向后兼容契约（`MIGRATION_COMPATIBILITY`）**：
   - 既有 `v3.2.x` 合规快照、`schemas/shared-infra-ownership-transition.schema.json` 及仍采用单机 `LOCAL_WSL` 的兼容部署记录保持 100% 有效，不因默认拓扑演进而失效。
   - 在任何显式启用 `cpa-local` 的兼容拓扑中，其唯一权威属主仍为 `ai-engineering-hub`（严禁回退给 `ai-kb-infra`），且若多节点并存仍须受 Hub 全局单活跃 OAuth 刷新租约保护。
3. **第三层 — 当前候选默认拓扑（`CURRENT_CANDIDATE_DEFAULT_TOPOLOGY`，Owner `2026-12-20` 交接）**：
   - **双 PC `Local CPA` 默认退役**：在当前分布式候选默认拓扑中，双 PC 上的 `cpa-local`（`18117`）标记为退役停用（复用 `desired_state: "RETIRED"`），在线代理由 7×24 常驻 **Cloud CPA**（当前部署实例为 `https://cpa.in.ecarx.eu.org/v1`，`PRIVATE_DIRECT_HTTPS`）统一承担。
   - **`Ollama` 与其他无状态 Worker 不退役**：`cpa-local` 的默认退役 **MUST NOT** 被推广为淘汰本地 `Ollama`（`11434`）或其他 `STATELESS_WORKER` 算力角色；PC 端 `Ollama` 与本地重算力 Worker 继续作为按需零边际成本推理与批处理主力。
4. **第四层 — 通用规范允许拓扑（`GENERAL_ALLOWED_TOPOLOGIES`）**：
   - 作为跨工程通用规范，本标准同时允许受控 `LOCAL_WSL` 单机拓扑与 `CLOUD_CONTROL_ANCHOR` + `STATELESS_WORKER` 分布式私网拓扑。
   - **禁止硬编码唯一消费地址**：`https://cpa.in.ecarx.eu.org/v1` 与 `OCI-161` 仅为当前平台实例事实，通用规范与校验器 **MUST NOT** 将该 URL 硬编码为所有消费端工程或未来环境唯一合法的推理地址（具体端点由各工程受控 `STD-001` 清单与 `STD-003` 端点注册表在受认证私网/HTTPS 边界内声明，但 `18317`/`18318` 历史 SSH 隧道永久禁止恢复）。
