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

## 3. Cloud CPA 官方入口与永久废弃隧道校验

- **官方唯一入口**：`https://cpa.in.ecarx.eu.org/v1`（私有直连 HTTPS，`PRIVATE_DIRECT_HTTPS`）。
- **永久废弃清单**：`scripts/cpa/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.sh`、端口 `18317` / `18318` SSH 隧道及历史旧公网域名。
- 仅将经进程、命令行脚本参数和严格回环转发目标核实的历史 Cloud CPA SSH 隧道计入 `active_tunnel_ports`（由 [`tools/check-shared-inference.py`](../../tools/check-shared-inference.py) `classify_port_18318_binding` 与 [`tools/validate_shared_infra_cutover.py`](../../tools/validate_shared_infra_cutover.py) 执行判定）：
  - `18317` 维持永久禁用/保留策略；未确认 SSH 进程或隧道脚本身份时返回 `FORBIDDEN_RESERVED_LEGACY_PORT` 或 `UNVERIFIED_SOURCE`，不得直接宣称发现历史 SSH 隧道。
  - `18318` 仅在 Python 进程、实际执行脚本 `docker-inference-gateway.py`、显式 `is_ssh_tunnel=false` 与严格回环推理端口转发目标（`127.0.0.1:18117` / `11434` 或 `[::1]`）均核实通过时判定为 `VERIFIED_DOCKER_BRIDGE`，不得设为 Cloud CPA 官方入口；任何伪装参数、无效端口、非回环目标或证据矛盾均返回 `UNVERIFIED_SOURCE` 并阻断正式切换。

---

## 3.1 M5 追加式长期证据契约与最小合成示例

因 `schemas/shared-infra-ownership-transition.schema.json` 根对象与关键子对象启用 `additionalProperties: false`，严禁直接修改原始 M5 归档文件或向其中塞入新字段。长期验收与补充核验必须采用“原始 M5 不可变 + 独立补充记录 + 重新验证快照”外层关联模式，并由 `tools/validate_shared_infra_cutover.py` 独立输出三类结果（`root_schema_status`、`strict_gate_status`、`physical_evidence_status`）：

1. **原始 M5 保持不可变**：通过 `original_m5_sha256` 绑定原始归档摘要，不覆盖或改写生产 M5 原始文件，不将真实生产 M5 资料或敏感数据提交到仓库。
2. **受控持久化目录**：长期证据存放于受控持久化证据根目录（由 `--evidence-root` 传入，不写死任何机器绝对路径）；`.artifacts/` 仅作为中间生成目录，严禁作为长期唯一引用。
3. **禁止追认历史缺失**：新测试须记录真实执行时间（`executed_at` / `reverified_at`）与实际 40 位 `commit_sha`，且 `retroactive_backfill_claimed: false`。
4. **独立可核验证据**：`T01`–`T10` 逐项可追溯；`cpa`、`ollama`、`vault` 具备独立组件记录（可为独立文件，或同一受控包内通过 `#cpa` / `#ollama` / `#vault` 独立定位，禁止无组件区分复用同一文件）。
5. **原始 Owner 批准可追溯**：`owner_approval_traceability.auto_generated` 必须为 `false`，引用原始 Owner 批准记录。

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
    "original_approval_ref": "evidence/std-030/m5/original-m5-record.json#owner_approvals",
    "auto_generated": false
  },
  "verification_snapshot_sha256": "fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210",
  "evidence_sha256": {
    "evidence/std-030/m5/decoupling-t01-t10.json": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
    "evidence/std-030/m5/smoke-bundle.json": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
  }
}
```

核验命令示例：

```powershell
python tools/validate_shared_infra_cutover.py <verification-snapshot.json> --evidence-root <controlled-root> --supplement <m5-supplement.json> --original-m5 <immutable-m5.json> --listeners-json <listeners.json> --json
```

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

Thin Reference 按本工程锁定的 STD-002 和已核验的交接状态判断属主。共享设施进入过渡期后 AI-KB 停写，交接生效后由 AI-HUB 独占运维。禁止根据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复旧写权限。
