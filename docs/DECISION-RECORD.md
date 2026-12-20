---
document_id: "DOC-STANDARDS-DECISION-RECORD"
document_version: "3.2.0"
project_id: "ai-engineering-standards"
document_type: "DECISION_RECORD"
status: "IN_REVIEW"
approval_status: "IN_REVIEW"
approval_scope: "OWNER_MANDATORY"
approval_evidence_ref: null
source_commit: "9687f961b22df612c4311961e06fc1c1fd508c37"
applies_to_release: "v3.2.0"
last_updated: "2026-12-17"
supersedes: null
change_summary: "区分共享设施契约签发、文档审批与运行交接。"
history_reference: "CHANGELOG.md"
primary_entrypoint: true
content_sha256: null
---

> **Std-030 发布后核对**　`v3.2.0` 已签发，主线自锁文件 `standards.lock.json` 记录 `DECISION-STD=APPROVED_CONDITIONAL`。D13 文档仍在审核，条件批准不能替代切换所需的 `OWNER_APPROVED`。基线与交接中的旧候选描述须待完整发布凭证补齐后重新生成。


# 架构与治理决策记录 (Architecture Decision Record - ADR)

## 1. 已由所有者正式批准的治理决策 (`D1`–`D5`)

| 决策编号 | 决策主题 | 决策内容摘要 | 审批状态 | 生效版本 |
| :--- | :--- | :--- | :--- | :--- |
| **`D1`** | 12 类正式文档分类与历史归档语义收敛 | 正式 `document_type` 调整为 12 类（新增 `ENGINEERING_BASELINE`，移除 `HISTORICAL_ARCHIVE` 枚举）。历史归档属于文档生命周期（`status=ARCHIVED` 或 `SUPERSEDED`, `primary_entrypoint=false`）及目录分类，保留原有语义类型，严禁静默篡改历史文档含义。 | `OWNER_APPROVED` | `v3.0.0` |
| **`D2`** | 双层文档治理与审批防伪造契约 | 建立“编程智能体维护 -> ChatGPT 跨文档及事实审核 -> 按策略判断 Owner 批准 -> Git 固化 -> Project Sources 同步”闭环。严格分离 `chatgpt_review` 与 `owner_approval` 记录，绑定文档版本、Commit 与 SHA-256；编程智能体严禁自行伪造 `AI_APPROVED`、`OWNER_APPROVED`、`HUMAN_ACCEPTED`；不确定时默认要求 Owner 批准。 | `OWNER_APPROVED` | `v3.0.0` |
| **`D3`** | 官方 `main` 唯一主干与四元组精确锁定 | `AI-Engineering-Standards` 官方 `main` 是唯一规范维护主干，正式 Tag 必须来自通过 `main` CI 的 Commit。各工程必须通过 `standards.lock.json` 精确锁定 `VERSION`、`TAG`、`TAG_OBJECT_SHA`、`PEELED_COMMIT`，禁止使用浮动 `main` 或在 `AGENTS.md`/`README.md` 手工硬编码版本号。 | `OWNER_APPROVED` | `v3.0.0` |
| **`D4`** | 规范与共享工具独立自治维护 | `AI-Engineering-Standards` 独立设计、实现和维护全部官方规范与共享工具（`tools/standards_sync/`），不将 `AI-KB` 或 `AI-Engineering-Hub` 作为工具属主或运行依赖。 | `OWNER_APPROVED` | `v3.0.0` |
| **`D5`** | 消费端显式接入与受控升级策略 | Standards 提供统一发现与受控升级能力，但不强制所有工程自动接入。首个消费端试点为 AI-Engineering-Hub；AI-KB、VTIP、SideCar 是否接入由各工程 Owner 后续独立决定。只有明确批准接入的工程才执行其 compatibility matrix/正式决策规定的巡检、兼容性门禁和升级状态机。 | `OWNER_APPROVED` | `v3.0.0` |

## 2. 消费端试点与工具链整改决策 (`D10`–`D12`, 候选评审)

| 决策编号 | 决策主题 | 决策内容摘要 | 审批状态 | 生效版本 |
| :--- | :--- | :--- | :--- | :--- |
| **`D10`** | 基线生成器 Scope 彻底解耦 (F10) | 彻底解耦 Standards 发布证据核验与消费端工程基线核验。默认 `--scope consumer` 仅校验消费端自身事实，Standards CI 显式调用 `--scope standards-release`。 | `IN_REVIEW` | `v3.0.0` |
| **`D11`** | 历史基线 Lock 回滚契约与原子性 (F11) | 历史 bootstrap lock 允许 `approval_evidence_ref: null`；CLI `rollback` 强制要求 `--rollback-authorization-ref`，核心 API `rollback_lock` 彻底移除 `require_authorization=False` 旁路并强绑定 `candidate_commit` 内容摘要；历史 Tag 远端与 `VERSION` 一致性核验；缺失 CI 严格默认标记 `NOT_VERIFIABLE`；两文件原子更新与失败回滚。 | `IN_REVIEW` | `v3.0.0` |
| **`D12`** | 单 Owner 双 Commit PR Merge 审批契约 (F12) | 采用方案 C，通过 `commit_bindings` 显式解耦消费端候选 Commit 与 Standards Peeled Commit；晋升与回滚作用域严格基于 `consumer.candidate_commit` (`prefer_git=True`) 重算比对内容摘要并核验 `consumer.repository == project.repository`，严禁工作区静默旁路与单 Commit 旁路绕过；彻底废除未实现的 `SIGNED_OWNER_EVENT` 伪枚举。 | `IN_REVIEW` | `v3.0.0` |
| <a id="D13"></a>**`D13`** (`DECISION-STD`) | 共享 AI 基础设施所有权迁移单版本双态契约 (`STD-002 v2.0.0`) | 在单一 `v3.2.0` 契约中定义 `TRANSITION`（Hub 分阶段接管与统一配额治理、AI-KB 停写并保留 `AIKB_VAULT_*`/`aikb-vault://` 只读兼容）与 `EFFECTIVE`（Hub 唯一持有 `cpa-local`/`cpa-cloud`/`ollama`/`shared-vault-owner` `127.0.0.1:8443`/配额治理，AI-KB 独占个人知识服务与 `external_ai_policy`）两态；更正 Cloud CPA 官方入口为 `https://cpa.in.ecarx.eu.org/v1` 并永久废弃 `cloud-cpa-tunnel.cmd` 与 `18317`/`18318` SSH 隧道；固化 `T01`–`T10` 切换门禁与六项迁移红线。 | `IN_REVIEW` | `v3.2.0` |

## 2.1 后续候选提案登记 (`PROPOSED` / 非本轮合入阻断)

> 完整跨工程现行条款定位、缺口、兼容性风险与测试建议参见 `docs/proposals/PROPOSAL-AIKB-CANDIDATE-STANDARDS-FEEDBACK-ASSESSMENT.md`（全部条目严格保持 `PROPOSED`，不扩大 `Std-030` 范围，不预占未核验新 `TASK_ID`）。

| 候选编号 | 提案摘要 | 审批状态 | 范围约束 |
| :--- | :--- | :--- | :--- |
| **`CAND-PL-001`**（主题 D） | `PROPOSED`: 区分 `personal_local_direct_release_enabled` 与真实资料读取、外发授权、正式知识晋升、生产基础设施操作等独立权限边界。 | `PROPOSED`（未获 `OWNER_APPROVED`） | 仅作后续候选登记；不改变现行 `STD-032` / `STD-034` 正式授权含义，不构成 Std-030 本轮合入阻断。 |
| **主题 A（待立项）** | `PROPOSED`: 已核实本地零外部计费调用（`LOCAL_ZERO_COST`）执行超时与项目级费用 `UNKNOWN` 冻结解耦；分离成本、执行终态、资源占用与单 Run 迭代保护；严禁放宽 `UPSTREAM_BILLABLE`、免费可转收费与未知计费分类风险防护。 | `PROPOSED`（未获 `OWNER_APPROVED`） | 仅登记现行条款定位与影响评估（涉及 `STD-028` / `STD-030`）；不在 Std-030 分支扩大修改。 |
| **主题 B（待立项）** | `PROPOSED`: 收费受限时经显式授权自动降级至受信任本地模型，强制披露原选模型、实际模型、降级原因与质量差异，保留数据授权、显式模型锁定、能力门槛与既有收费风险审计。 | `PROPOSED`（未获 `OWNER_APPROVED`） | 仅登记现行条款定位与影响评估（涉及 `STD-024` / `STD-028` / `STD-030`）；不在 Std-030 分支扩大修改。 |
| **主题 C（待立项）** | `PROPOSED`: 长任务与 `/health` 及交互 API 并发验收、真实挂载目录预览零正文读取、Windows OneDrive 占位及跨 WSL/Docker 挂载安全、合成数据驱动的 Playwright 关键旅程（严禁要求真实个人资料）。 | `PROPOSED`（未获 `OWNER_APPROVED`） | 仅登记现行条款定位与影响评估（涉及 `STD-012` / `STD-014` / `STD-015` / `STD-031`）；不在 Std-030 分支扩大修改。 |

## 3. 迁移与演进关联文档

- `v3.2.0` 共享 AI 基础设施所有权迁移指南参见：[`docs/migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md`](./migration/MIGRATION-GUIDE-SHARED-AI-INFRA-OWNERSHIP-v3.2.0.md)
- `v3.0.0` 跨工程迁移指南参见：[`docs/migration/MIGRATION-GUIDE-BASELINE-SYNC-GOVERNANCE-v3.0.0.md`](./migration/MIGRATION-GUIDE-BASELINE-SYNC-GOVERNANCE-v3.0.0.md)
- `v2.11.0` AI 自主测试治理迁移指南参见：[`docs/migration/MIGRATION-GUIDE-AI-DRIVEN-TEST-GOVERNANCE-v2.11.0.md`](./migration/MIGRATION-GUIDE-AI-DRIVEN-TEST-GOVERNANCE-v2.11.0.md)
