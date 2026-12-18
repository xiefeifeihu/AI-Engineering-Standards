---
document_id: "DOC-MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-V320"
document_version: "3.2.0"
project_id: "ai-engineering-standards"
document_type: "TECHNICAL_DESIGN"
status: "IN_REVIEW"
approval_status: "IN_REVIEW"
approval_scope: "OWNER_MANDATORY"
approval_evidence_ref: null
source_commit: "bbfe920ab110735dad571452e70322df1eb730ab"
applies_to_release: "v3.2.0"
last_updated: "2026-12-17"
supersedes: null
change_summary: "定义共享 AI 基础设施所有权迁移单版本双态契约（TRANSITION 与 EFFECTIVE）、Cloud CPA 官方直连入口更正、独立 Vault 隔离与六项迁移红线。"
history_reference: null
primary_entrypoint: false
content_sha256: null
---

# Standards v3.2.0 迁移指南：共享 AI 基础设施所有权迁移 (`STD-002` v2.0.0)

> **Std-030 发布后核对**　`v3.2.0` 已签发，主线[自锁](../../standards.lock.json)记录 `DECISION-STD=APPROVED_CONDITIONAL`。D13 文档仍在审核，条件批准不能替代切换所需的 `OWNER_APPROVED`。基线与交接中的旧候选描述须待完整发布凭证补齐后重新生成。
> 发布标签不触发状态切换。根 Schema 用于兼容读取历史快照。切换验收使用同文件的 `#/$defs/effective_gate`，并独立核验六项门禁的原始证据。单凭结构验证、总项批准或条件批准均不得判定交接生效。
> **计划与任务标识**：`PROGRAM_ID=SHARED-AI-INFRASTRUCTURE-OWNERSHIP-MIGRATION` | `TASK_ID=Std-030-SHARED-AI-INFRASTRUCTURE-OWNERSHIP-CONTRACT`。

---

## 1. 迁移目标与仓库职责边界

本次规范演进将本机**共享 AI 基础设施**的所有权从历史 `ai-kb-infra` 归属收敛至 `ai-engineering-hub`，同时保持 `ai-kb-infra` 对**个人知识服务与资产**的完全独占：

| 职责域 | 归属仓库 (`owner_repo`) | 核心资源与治理范围 | 禁止越权项 |
| :--- | :--- | :--- | :--- |
| **共享 AI 基础设施** | `ai-engineering-hub` | `cpa-local` (`18117`)、`cpa-cloud` (`https://cpa.in.ecarx.eu.org/v1`)、`ollama` (`11434`)、`shared-vault-owner` (`127.0.0.1:8443` 独立回环服务)、`shared-quota-governance` | 严禁把明文凭据挂载进 Hub 主容器；严禁修改 AI-KB `external_ai_policy` 或个人知识数据 |
| **个人知识服务与资产** | `ai-kb-infra` | `ai-kb-control` (`18090`)、`ai-kb-ragflow` (`18080` + ES/MinIO/MySQL/Redis)、个人知识库卷与审核资产、`external_ai_policy` | 严禁继续写入共享 CPA/Ollama 配置；严禁恢复 `18317`/`18318` SSH 隧道 |

---

## 2. 单版本双态契约设计 (`TRANSITION` -> `EFFECTIVE`)

为避免迁移窗口期内反复签发破坏性规范大版本，[`STD-002`](../../standards/00-governance/STD-002-resource-ownership.md)（v2.0.0）与 [`schemas/shared-infra-ownership-transition.schema.json`](../../schemas/shared-infra-ownership-transition.schema.json) 在单一 `v3.2.0` 规范版本中显式建模两种状态：

### 2.1 `TRANSITION`（迁移过渡态）
- `ai-engineering-hub` 执行分阶段运维接管（`lifecycle_authority = STAGED_TAKEOVER`）与统一项目配额治理。
- `ai-kb-infra` 立即禁用历史共享设施写入路径（`legacy_aikb_writes_disabled = true`），同时保留只读回退与兼容别名（`AIKB_VAULT_*`、`aikb-vault://`，`readonly_fallback_active = true`），保证业务消费不中断。
- `DECISION-M2`–`DECISION-M5` 与 `T01`–`T10` 处于推进与验证状态，不得提前宣称 `EFFECTIVE`。

### 2.2 `EFFECTIVE`（正式交接稳态）
- `ai-engineering-hub` 成为五项共享 AI 基础设施（`cpa-local`、`cpa-cloud`、`ollama`、`shared-vault-owner`、`shared-quota-governance`）的唯一权威属主（`lifecycle_authority = SOLE_AUTHORITATIVE_OWNER`）。
- 必须同时满足以下全部可机检切换条件：
  1. `DECISION-STD`、`DECISION-M2`、`DECISION-M3`、`DECISION-M4`、`DECISION-M5` 全部为 `OWNER_APPROVED`。其中 `DECISION-M3 = DECISION-M3-CPA AND DECISION-M3-OLLAMA`，`DECISION-M4 = DECISION-M4-VAULT`，逐项核验批准与冒烟证据；
  2. `T01`–`T10` 全部 10 项跨仓解耦测试真实执行且 `PASS`（`tests_passed = 10`、`tests_failed = 0`、`tests_skipped = 0`，含有效 `evidence_ref`）；
  3. `legacy_aikb_ops_writers_stopped = true`（已验证无 AI-KB 遗留运维写进程）；
  4. `vault_standalone_handover_verified = true`，且 `shared-vault-owner`（`127.0.0.1:8443`）已启用 `mtls_required = true`、`monotonic_revocation_enabled = true`、`audit_log_append_only = true`；
  5. `no_hub_plaintext_credential_mount_verified = true`（`hub_app_plaintext_credential_mount = false` 且 `symlink_privilege_expansion_detected = false`）；
  6. `cloud_cpa_direct_https_verified = true`（`cpa-cloud` 指向 `https://cpa.in.ecarx.eu.org/v1` 且 `active_tunnel_ports = []`）。

---

## 3. Cloud CPA 官方入口、永久废弃隧道与 Docker 网桥生命周期 (`F04` / `F07`)

- **官方唯一入口**：`https://cpa.in.ecarx.eu.org/v1`（私有直连 HTTPS，`PRIVATE_DIRECT_HTTPS`）。
- **永久废弃清单**：`scripts/cpa/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.sh`、端口 `18317` / `18318` SSH 隧道及历史旧公网域名。
- 仅将经进程、命令行脚本参数和严格回环转发目标核实的历史 Cloud CPA SSH 隧道计入 `active_tunnel_ports`（由 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) `classify_port_18318_binding`、`evaluate_listener_observation_evidence` 与 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py) 执行判定）：
  - **18317 端口策略**：维持永久禁用/保留策略；未确认 SSH 进程或隧道脚本身份时返回 `FORBIDDEN_RESERVED_LEGACY_PORT` 或 `UNVERIFIED_SOURCE`，严禁仅凭监听端口判定实际 SSH 身份。
  - **18318 历史网桥条件兼容（非必选）**：仅在 Python 进程、实际执行脚本 `docker-inference-gateway.py`、显式 `is_ssh_tunnel=false` 与严格回环推理端口转发目标（`127.0.0.1:18117` / `11434` 或 `[::1]`）均核实通过时判定为 `VERIFIED_DOCKER_BRIDGE`，不得设为 Cloud CPA 官方入口；**`18318 -> 18317` 失效映射必须拒绝**；任何伪装参数、无效端口、非回环目标或证据矛盾均返回 `UNVERIFIED_SOURCE` 并阻断正式切换。
  - **无监听清退终态 (`VERIFIED_ZERO_LISTENERS`)**：正式监听观测证据必须可追溯采集时间（`collected_at`）、执行来源（`collector`）、覆盖 `18317`/`18318` 的扫描范围（`scan_scope`）、完成状态（`collection_status=COMPLETE`）及观察结果（`listeners`）。经完整观测证实 `18317`、`18318` 均无监听即满足历史隧道清退门禁，不要求 Hub 为通过校验恢复 `18318`。未采集（`NOT_RUN`）、无证明空数组（`UNPROVEN_EMPTY_LIST`）、部分采集（`PARTIAL_COLLECTION`）或采集失败（`COLLECTION_FAILED`）均不得通过正式认证。
  - **下游候选新网桥事实记录**：已只读核实 `AI-Engineering-Hub v0.23.3` 包含候选实现 `ops/infra/hub-docker-inference-gateway.py`（默认映射 `8317 -> 127.0.0.1:18117` 与 `11434 -> 127.0.0.1:11434`，明确排除 `18317`/`18318`，Cloud CPA 走 `https://cpa.in.ecarx.eu.org/v1`）。该实现仅记录为当前已核实的下游实现事实，未经 Owner 批准不得将其全部实现细节提升为跨工程永久强制标准。

---

## 3.1 M5 追加式长期证据契约 (`F04` / `F05` / `F06`) 与最小合成示例

因 `schemas/shared-infra-ownership-transition.schema.json` 根对象与关键子对象启用 `additionalProperties: false`，严禁直接修改原始 M5 归档文件或向其中塞入新字段。长期验收与补充核验必须采用“原始 M5 不可变 + 独立补充记录 + 重新验证快照”外层关联模式，并由 `tools/validate_shared_infra_cutover.py` 独立输出五类门禁结果（`ROOT_SCHEMA_VALIDATION`、`STRICT_SCHEMA_GATE`、`PHYSICAL_EVIDENCE_VALIDATION`、`LISTENER_CLASSIFICATION`、`FORMAL_CUTOVER_CERTIFICATION`）：

1. **原始 M5 与历史测试保持不可变**：通过 `original_m5_sha256` 绑定原始归档摘要，不覆盖或改写生产 M5 原始文件、已有补充记录或历史测试结果，不将真实生产 M5 资料或敏感数据提交到仓库。
2. **严格 SHA-256 分类与规范化快照摘要 (`F06`)**：区分 `MISSING`、`INVALID`、`VALID_MATCH`、`VALID_MISMATCH`；非法摘要（如 `"INVALID"`）一律拒绝而非静默跳过；`verification_snapshot_sha256` 采用确定性规范化 JSON（`sort_keys=True`、分隔符 `(",", ":")`、`ensure_ascii=False`、`allow_nan=False`、UTF-8 编码）的 SHA-256；`evidence_digests` 与 `supplement.evidence_sha256` 同路径摘要冲突一律拒绝。
3. **冲突结果与重复用例拦截 (`F05`)**：suite、case、component 各层同时提供 `result` 与 `status` 时必须语义一致，任意显式失败/阻断/跳过/未知均不得被 `PASS` 遮盖；禁止静默覆盖重复 `T01`–`T10` 编号；支持单条目内 `attempts` 重试历史与 `LATEST_ATTEMPT_AUTHORITATIVE` 受控最终结果规则。
4. **批准实体核验 (`F06`)**：`auto_generated: false` 与非空 `original_approval_ref` 仅代表声明存在，须通过本地受控引用（校验路径安全、文件 SHA-256、全部 8 项正式决策 `OWNER_APPROVED` 与来源元数据）或外部批准系统可信导出证据（`EXTERNAL_TRUSTED_EXPORT`）完成实体验证；无法核验时不得产生正式认证通过，严禁替 Owner 生成批准。
5. **受控持久化目录与独立离线预检**：长期证据存放于受控持久化证据根目录（由 `--evidence-root` 传入）；`.artifacts/` 仅作为中间生成目录，严禁作为长期唯一引用；`--schema-precheck-only` 仅用于离线结构预检且永远输出 `overall_cutover_certified=False`，正式 CLI 在证据不足时返回非零退出码。

## 3.2 跨仓追加式 `T01`–`T10` 联合证据 (8+2) 与组件冒烟证明范围

1. **跨仓 8+2 追加式联合证据 (`CROSS_REPO_JOINT_DECOUPLING_EVIDENCE`)**：允许 `AI-Engineering-Hub`（例如 8 项：`T01/T03/T05–T10`）与 `AI-KB`（独立补证 2 项：`T02/T04`）在各自仓库与运行边界内独立产出原件，通过只读汇总生成独立验证快照（`merge_cross_repo_decoupling_evidence`）：
   - 保留各自实际 `source_repo`、40 位 `commit_sha`、真实 `executed_at`、原始 `evidence_ref` 与 SHA-256；**不要求两仓 Commit 相同，不伪造同一次执行时间**；
   - 显式区分 `historical_evidence_status`（如 `NOT_FOUND`）与当前复验通过（`retroactive_backfill_claimed: false`）；
   - 记录不同执行时间、运行版本与 `runtime_config` 适用范围，遇到同编号跨来源重复/结果矛盾、缺失 `T02`/`T04`、摘要损坏、来源/Commit 不一致或运行配置不兼容时一律阻断。
2. **组件冒烟证明范围 (`BASIC_REACHABILITY` vs `FORMAL_INVARIANT_VERIFICATION`)**：
   - `cpa`：HTTP 401 仅证明端点可达及未认证请求响应，不得直接推导授权推理正常；
   - `ollama`：`/api/tags` HTTP 200 仅证明目录可读，不得自动推导真实推理已验证；
   - `vault`：TCP 连通与 `systemd active` 仅证明进程存活，不得自动推导 `mTLS`、单调吊销保护与只追加审计日志全部通过；
   - 优先复用已有合法独立验收凭证，严禁为通过校验读取真实业务资料、暴露真实密钥或发起有费用的真实模型调用。

最小合成示例（脱敏，仅用于结构说明，不代表生产记录）：

```json
{
  "record_type": "M5_APPEND_ONLY_SUPPLEMENT",
  "original_m5_ref": "evidence/std-030/m5/original-m5-record.json",
  "original_m5_sha256": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "original_m5_immutable": true,
  "retroactive_backfill_claimed": false,
  "reverified_at": "2026-12-17T03:05:00Z",
  "code_identity": {
    "repository": "xiefeifeihu/AI-Engineering-Standards",
    "commit_sha": "79b89ee9b76913d46cda1b255003aa28a5aa41cc"
  },
  "owner_approval_traceability": {
    "verification_mode": "LOCAL_CONTROLLED_REF",
    "original_approval_ref": "evidence/std-030/m5/owner-approvals.json",
    "original_approval_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
    "auto_generated": false
  },
  "verification_snapshot_sha256": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
  "evidence_sha256": {
    "evidence/std-030/m5/decoupling-t01-t10.json": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "evidence/std-030/m5/smoke-bundle.json": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
    "evidence/std-030/m5/owner-approvals.json": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
  }
}
```

核验命令示例：

```powershell
python tools/validate_shared_infra_cutover.py <controlled-root/joint-example/verification-snapshot.json> --evidence-root <controlled-root> --supplement <controlled-root/supplemental-hub040-v0.23.3/m5-supplement.json> --original-m5 <controlled-root/prod-20261216T143826Z/original-m5-record.json> --listeners-json <controlled-root/supplemental-hub040-v0.23.3/listeners-observation.json> --json
```

## 3.3 Hub 独立只读复用校验器与多子目录合成调用指南（`F08`–`F10` / `SYNTHETIC`）

消费仓（`AI-Engineering-Hub`、`AI-KB`）**保持自身 `standards.lock.json` 锁定 `v3.2.0` 不变**（`CONSUMER_LOCK_UPGRADE_REQUIRED=false`），仅通过独立只读快照调用指定完整 Commit 的校验器，无需修改下游锁或复制工具源码：

1. **获取独立只读快照与环境依赖**：
   - Python `>= 3.10`（CI 当前使用 Python `3.12`），安装官方依赖 `python -m pip install -r requirements-standards.txt`（仅需 `jsonschema` 与 `PyYAML`）。
   - 从官方 Standards 仓库导出固定 40 位 Commit `<VALIDATOR_COMMIT>` 到独立只读目录（例如临时隔离工作树或 `git archive`）：
     ```powershell
     git -C <STANDARDS_CLONE> archive --format=zip --output <TEMP_DIR>/validator-snapshot.zip <VALIDATOR_COMMIT> tools/validate_shared_infra_cutover.py tools/check-shared-inference.py schemas/shared-infra-ownership-transition.schema.json requirements-standards.txt
     ```
2. **受控多子目录证据布局（`SYNTHETIC` 示例，严禁置于 `.artifacts/` 下）**：
   ```text
   controlled-root/
     prod-20261216T143826Z/
       original-m5-record.json           # 不可变原始 M5 快照（验证前后字节与 SHA-256 严格不变）
       owner-approvals.json              # 受控 Owner 批准实体（全部 8 项决策 OWNER_APPROVED + 溯源元数据）
       vault-m4-formal-acceptance.json   # 可选受控既有 M4 Vault 凭证（供 reused_acceptance_evidence_ref 核验）
     supplemental-hub040-v0.23.3/
       hub-decoupling-8.json             # Hub 8 项（T01/T03/T05-T10）+ 独立 commit_sha/executed_at + runtime_config
       smoke-cpa.json                    # CPA 正式不变量证明（direct_https + auth_boundary + hub_owner）
       smoke-ollama.json                 # Ollama 正式不变量证明（service_health_verified + hub_owner_boundary，允许零推理）
       smoke-vault.json                  # Vault 正式不变量证明（mtls + monotonic_revocation + audit_append_only）
       listeners-observation.json        # 完整范围 18317/18318 监听观测（含 collected_at/collector/scan_scope/collection_status=COMPLETE）
       m5-supplement.json                # M5_APPEND_ONLY_SUPPLEMENT 追加补充记录
     supplemental-aikb036-t02-t04/
       aikb-decoupling-2.json            # AI-KB 2 项（T02/T04）+ 独立 commit_sha/executed_at + runtime_config
     joint-example/
       case-ownership-manifest.json      # 可选任务级受控用例归属清单（Std-030 默认内置核实映射）
       decoupling-joint-8plus2.json      # 由 `merge-joint` CLI 只读生成的跨仓追加联合索引
       verification-snapshot.json        # 绑定全部多子目录相对引用的复验快照
   ```
3. **步骤 1 — 通过官方 CLI `merge-joint` 只读生成联合证据索引（不修改任何原件）**：
   ```powershell
   python tools/validate_shared_infra_cutover.py merge-joint `
     --evidence-root <controlled-root> `
     --source supplemental-hub040-v0.23.3/hub-decoupling-8.json `
     --source supplemental-aikb036-t02-t04/aikb-decoupling-2.json `
     --output joint-example/decoupling-joint-8plus2.json `
     --historical-evidence-status NOT_FOUND `
     --json
   ```
4. **步骤 2 — 执行正式五层门禁校验（所有正式凭证均校验受控目录边界与摘要）**：
   ```powershell
   python tools/validate_shared_infra_cutover.py joint-example/verification-snapshot.json `
     --evidence-root <controlled-root> `
     --supplement supplemental-hub040-v0.23.3/m5-supplement.json `
     --original-m5 prod-20261216T143826Z/original-m5-record.json `
     --listeners-json supplemental-hub040-v0.23.3/listeners-observation.json `
     --case-ownership-manifest joint-example/case-ownership-manifest.json `
     --json
   ```
5. **完整监听观测样例（`SYNTHETIC`，不得将手写空数组作为生产事实）**：
   ```json
   {
     "collected_at": "2026-12-18T03:00:00Z",
     "collector": "synthetic-host-listener-collector",
     "scan_scope": {
       "ports": [18317, 18318],
       "scope_complete": true
     },
     "collection_status": "COMPLETE",
     "listeners": []
   }
   ```
6. **返回码与五层门禁判定**：
   - 返回码 `0`：当且仅当 `ROOT_SCHEMA_VALIDATION=PASS`、`STRICT_SCHEMA_GATE=PASS`、`PHYSICAL_EVIDENCE_VALIDATION=PASS`、`LISTENER_CLASSIFICATION=PASS`、`FORMAL_CUTOVER_CERTIFICATION=PASS` 且 `overall_cutover_certified=true`。
   - 返回码 `1`：任一门禁为 `FAIL`、`BLOCK`、`NOT_VERIFIABLE` 或 `NOT_RUN`，或任意输入逃逸 `--evidence-root`、命中符号链接/Windows Junction/重解析点、跨盘或位于 `.artifacts/`。
   - 离线结构预检 `--schema-precheck-only` 仅校验根 Schema 与严格门禁，永远输出 `overall_cutover_certified=false`。

---

## 4. 六项迁移绝对红线检查表

| 编号 | 红线要求 | 机检字段 (`migration_red_lines`) |
| :--- | :--- | :--- |
| **RL-1** | 严禁物理搬迁 `D:\AI-KB\Models\`、`D:\AI-KB\Runtime\`、`D:\AI-KB\Backup\`、`D:\AI-KB\LocalConfig\` | `no_directory_relocation: true` + `preserved_host_paths` |
| **RL-2** | 严禁创建 `D:\AI-Infra\` 目录 | `no_d_ai_infra_directory: true` |
| **RL-3** | 严禁对 `LocalConfig` 打包明文 `.zip` | `no_plaintext_localconfig_zip: true` |
| **RL-4** | 严禁将明文凭据目录挂载进 Hub 主应用容器 | `no_hub_plaintext_credential_mount: true` & `vault_isolation.hub_app_plaintext_credential_mount: false` |
| **RL-5** | 严禁通过符号链接或目录联接扩大权限或绕过隔离 | `no_symlink_privilege_expansion: true` & `vault_isolation.symlink_privilege_expansion_detected: false` |
| **RL-6** | 下游 `standards.lock.json` 仅允许锁定官方正式 Annotated Tag，严禁锁定未发布提交 | `downstream_lock_official_annotated_tag_only: true` |

---

## 5. 受控发布与下游升级顺序

1. **发布核对**：核对正式标签与主线自锁四元组，禁止重签、移动标签或锁定工作分支。
2. **下游锁升级（仅限正式 Tag 发布后）**：`AI-Engineering-Hub` 与 `AI-KB` 使用 `tools/standards_sync/cli.py` 发现官方 `v3.2.0` 四元组并受控升级 `standards.lock.json`，初期工作态设为 `TRANSITION`。
3. **里程碑验证与切换 (`DECISION-M2..M5`)**：在 `TRANSITION` 态完成 `T01`–`T10` 解耦验收、停用 AI-KB 遗留写路径、完成独立 `shared-vault-owner`（`127.0.0.1:8443`）交接与零明文挂载核验；经 Owner 批准 `DECISION-M2..M5` 后切入 `EFFECTIVE`。
4. **安全回退**：若 `TRANSITION` 或切换期间任一门禁失败，立即维持或回退至 `TRANSITION`（保留 `AIKB_VAULT_*` / `aikb-vault://` 只读回退与已停写保护），严禁回退恢复已废弃的 `18317`/`18318` SSH 隧道或违反六项迁移红线。

---

## 6. 下游正式发布后跨仓阻断解除登记（`v3.2.2` 收口事实）

以下跨仓 CI 与版本锁消费阻断按事实登记为已解除；产品发布成功与版本锁消费畅通**独立于** M5 生产全量证据认证，严禁由产品发布通过直接推导 M5 全量证据认证通过，严禁强制要求 `latest_official_tag == locked_tag` 或将上游存在较新正式版本视为强制升锁理由：

| 事项 | 状态 | 证据来源与关联 Commit | 实际核验层次 |
| :--- | :--- | :--- | :--- |
| **`MAIN_CI_FAILED`** | `RESOLVED` | Standards `v3.2.2`（`badff33154eab0c3ad32f6fe5f83aff3c3c79624`，Tag Object `2586c2f2a7eced61d52f03f5084c8a616b5da5ee`），Main CI Run `50064246139` 与收口 CI Run `50069045146` 双平台全绿 | Standards 仓库 `docs/release-evidence/v3.2.2.json` 与本机 Git 附注 Tag 直接核验 |
| **`UNAUTHORIZED_POST_TAG_COMMIT_BLOCKED`** | `RESOLVED` | Standards `main=91b13230e8be2866866b55f15f982ecf0c67d6fc` 位于 `v3.2.2` 之后；Hub `app/standards_resolver.py` 对 `v3.2.0` 锁消费 `UPSTREAM_NEWER_RELEASE_LOCKED_SNAPSHOT` 通过 | Standards Git 历史 + Hub `app/standards_resolver.py` 只读核验 + 下游回执 |
| **消费端保留 `v3.2.0` 读取较新官方发布** | `RESOLVED` | `AI-KB` 与 `AI-Engineering-Hub` 的 `standards.lock.json` 均保持精确锁定 `v3.2.0`（`837a2f00756905aceb902afb47dc36e248578bc3`），与上游 `v3.2.2` 兼容共存 | 两消费仓 `standards.lock.json` 只读直接核验（未改锁） |
| **Hub 运行身份读取锁文件** | `RESOLVED` | `AI-Engineering-Hub` `affa3cb442b8afedc32e311998d796de5a26fe6a`（`v0.23.3`），回执报告 `verify-lock` 与 `preflight` 通过、`worktree_relation=UPSTREAM_NEWER_RELEASE_LOCKED_SNAPSHOT` | 只读核验 Hub Git/VERSION/lock + 纳入下游回执（未直接重跑 Hub 运行服务） |
| **`AI-KB v0.13.4` 正式发布回执** | `RECORDED_RECEIPT` | `AI-KB` 提交 `b9748d47550d53bd57630b35a7abfd31167976cd`（`VERSION=0.13.4`，`standards.lock.json=v3.2.0`）；现场回执报告 1701 项必选测试通过、`verify-lock exit=0`、`remote_latest_status=PASS` | 只读核验 AI-KB 提交/VERSION/lock + 纳入下游现场回执（未在 Standards 侧重跑 AI-KB 测试） |
| **`AI-Engineering-Hub v0.23.3` 正式发布回执** | `RECORDED_RECEIPT` | `AI-Engineering-Hub` 提交 `affa3cb442b8afedc32e311998d796de5a26fe6a`（`VERSION=0.23.3`，`standards.lock.json=v3.2.0`）；现场回执报告 1141 项测试通过、产品发布完成 | 只读核验 Hub 提交/VERSION/lock + 纳入下游现场回执（未在 Standards 侧重跑 Hub 测试） |

> **M5 生产全量认证边界声明**：下游现场回执报告 `ORIGINAL_M5_SHA256=03504957...`、`HUB_SUPPLEMENT_SHA256=d074cc45...`、`HUB_RELEASE_RECEIPT_SHA256=ee9c5b15...`，其中 `T01/T03/T05–T10=HUB_REPORTED_PASS`、`T02/T04=NOT_RERUN_IN_HUB_SCOPE`、`HISTORICAL_EVIDENCE=NOT_FOUND`、`PHYSICAL_EVIDENCE_STATUS=FAIL`、`LISTENER_CLASSIFICATION_STATUS=FAIL`（存在旧网桥 `18318->18317`）、`OVERALL_CERTIFICATION=NOT_APPROVED`。上述属于下游报告输入，Standards 仓未独立读取生产原件且未将生产 M5 认定为认证通过；生产认证保持 `NOT_APPROVED`，等待 AI-KB 独立补证 `T02`/`T04` 与 Owner 审批新网桥切换后再做实测复验。

Thin Reference 按本工程锁定的 STD-002 和已核验的交接状态判断属主。共享设施进入过渡期后 AI-KB 停写，交接生效后由 AI-HUB 独占运维。禁止根据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复旧写权限。
