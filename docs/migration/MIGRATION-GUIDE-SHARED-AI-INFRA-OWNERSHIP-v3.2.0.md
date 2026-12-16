---
document_id: "DOC-MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-V320"
document_version: "3.2.0"
project_id: "ai-engineering-standards"
document_type: "TECHNICAL_DESIGN"
status: "IN_REVIEW"
approval_status: "IN_REVIEW"
approval_scope: "OWNER_MANDATORY"
approval_evidence_ref: null
source_commit: "af7d5292ea5333001542375e58e4753cf6224303"
applies_to_release: "v3.2.0"
last_updated: "2026-12-16"
supersedes: null
change_summary: "定义共享 AI 基础设施所有权迁移单版本双态契约（TRANSITION 与 EFFECTIVE）、Cloud CPA 官方直连入口更正、独立 Vault 隔离与六项迁移红线。"
history_reference: null
primary_entrypoint: false
content_sha256: null
---

# Standards v3.2.0 迁移指南：共享 AI 基础设施所有权迁移 (`STD-002` v2.0.0 候选)

> **方案状态**：`CANDIDATE / IN_REVIEW / NOT_APPROVED`（须经 Owner 显式批准 `DECISION-STD` 及 `DECISION-M2`–`DECISION-M5` 后方可正式发布 `v3.2.0` 与切入 `EFFECTIVE`）。  
> **当前正式锁定事实**：官方已发布并锁定的 Standards 正式版本仍为 `v3.1.0`（Annotated Tag Object SHA: `fae1ecb5a2d992acaedae2eccd3b175966d5966c`，Peeled Commit: `a7fbbb90507519ac089ca9a805113e583d149249`）。在正式发布 `v3.2.0` Annotated Tag 之前，严禁任何下游工程将 `standards.lock.json` 指向未发布分支或临时提交。  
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

为避免迁移窗口期内反复签发破坏性规范大版本，[`STD-002`](../../standards/00-governance/STD-002-resource-ownership.md)（v2.0.0 候选）与 [`schemas/shared-infra-ownership-transition.schema.json`](../../schemas/shared-infra-ownership-transition.schema.json) 在单一 `v3.2.0` 规范版本中显式建模两种状态：

### 2.1 `TRANSITION`（迁移过渡态）
- `ai-engineering-hub` 执行分阶段运维接管（`lifecycle_authority = STAGED_TAKEOVER`）与统一项目配额治理。
- `ai-kb-infra` 立即禁用历史共享设施写入路径（`legacy_aikb_writes_disabled = true`），同时保留只读回退与兼容别名（`AIKB_VAULT_*`、`aikb-vault://`，`readonly_fallback_active = true`），保证业务消费不中断。
- `DECISION-M2`–`DECISION-M5` 与 `T01`–`T10` 处于推进与验证状态，不得提前宣称 `EFFECTIVE`。

### 2.2 `EFFECTIVE`（正式交接稳态）
- `ai-engineering-hub` 成为五项共享 AI 基础设施（`cpa-local`、`cpa-cloud`、`ollama`、`shared-vault-owner`、`shared-quota-governance`）的唯一权威属主（`lifecycle_authority = SOLE_AUTHORITATIVE_OWNER`）。
- 必须同时满足以下全部可机检切换条件：
  1. `DECISION-STD`、`DECISION-M2`、`DECISION-M3`、`DECISION-M4`、`DECISION-M5` 全部为 `OWNER_APPROVED`；
  2. `T01`–`T10` 全部 10 项跨仓解耦测试真实执行且 `PASS`（`tests_passed = 10`、`tests_failed = 0`、`tests_skipped = 0`，含有效 `evidence_ref`）；
  3. `legacy_aikb_ops_writers_stopped = true`（已验证无 AI-KB 遗留运维写进程）；
  4. `vault_standalone_handover_verified = true`，且 `shared-vault-owner`（`127.0.0.1:8443`）已启用 `mtls_required = true`、`monotonic_revocation_enabled = true`、`audit_log_append_only = true`；
  5. `no_hub_plaintext_credential_mount_verified = true`（`hub_app_plaintext_credential_mount = false` 且 `symlink_privilege_expansion_detected = false`）；
  6. `cloud_cpa_direct_https_verified = true`（`cpa-cloud` 指向 `https://cpa.in.ecarx.eu.org/v1` 且 `active_tunnel_ports = []`）。

---

## 3. Cloud CPA 官方入口与永久废弃隧道校验

- **官方唯一入口**：`https://cpa.in.ecarx.eu.org/v1`（私有直连 HTTPS，`PRIVATE_DIRECT_HTTPS`）。
- **永久废弃清单**：`scripts/cpa/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.sh`、端口 `18317` / `18318` SSH 隧道及历史旧公网域名。
- **合规校验**：任何配置或状态快照若尝试恢复 `18317` / `18318` 活跃端口，或将 `official_endpoint` 改回 `127.0.0.1:18317` / `host.docker.internal:18318`，Schema 校验器与单元测试将直接阻断。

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

1. **Standards 候选审定 (`DECISION-STD`)**：在 `feat/std-030-shared-ai-infra-ownership-contract` 分支完成全量校验与独立复核；经 Owner 批准 `DECISION-STD` 后，再将 `VERSION` 升至 `3.2.0`、合入 `main` 并由官方工作流签发不可变 `v3.2.0` Annotated Tag。
2. **下游锁升级（仅限正式 Tag 发布后）**：`AI-Engineering-Hub` 与 `AI-KB` 使用 `tools/standards_sync/cli.py` 发现官方 `v3.2.0` 四元组并受控升级 `standards.lock.json`，初期工作态设为 `TRANSITION`。
3. **里程碑验证与切换 (`DECISION-M2..M5`)**：在 `TRANSITION` 态完成 `T01`–`T10` 解耦验收、停用 AI-KB 遗留写路径、完成独立 `shared-vault-owner`（`127.0.0.1:8443`）交接与零明文挂载核验；经 Owner 批准 `DECISION-M2..M5` 后切入 `EFFECTIVE`。
4. **安全回退**：若 `TRANSITION` 或切换期间任一门禁失败，立即维持或回退至 `TRANSITION`（保留 `AIKB_VAULT_*` / `aikb-vault://` 只读回退与已停写保护），严禁回退恢复已废弃的 `18317`/`18318` SSH 隧道或违反六项迁移红线。
