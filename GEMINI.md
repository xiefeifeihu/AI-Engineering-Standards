# GEMINI.md — AI Engineering Standards 项目核心规则（Always-On）

> **权威入口与去重声明**：本仓库是全平台工程规范的**唯一事实源（Single Source of Truth）**，既有项目级规则锚点为 [`AGENTS.md`](./AGENTS.md)（`STD-034` 十五项铁律 A–O）、[`VERSION`](./VERSION)、[`standards.lock.json`](./standards.lock.json) 与 [`docs/当前权威基线.md`](./docs/当前权威基线.md)。不在规则文件中硬编码易漂移的版本号或 Commit / Tag SHA，精确版本始终以 `VERSION` 与 `standards.lock.json` 为准。

## 1. 项目定位与范围边界

- **定位**：制定并维护跨工程共享架构、研发、测试、文档、发布、证据与运行契约（`STD-001` 至 `STD-035`）、JSON Schema、模板及官方校验器；不替下游产品实现其业务代码。
- **跨仓边界**：严禁未经独立授权修改 `AI-KB`、`AI-Engineering-Hub`、`vtip-ai-sidecar`、`vtip-platform-catalog` 或 `AI-Hub-Verify` 仓库及生产资产；下游工程锁定哪一版 Standards 由各自 `standards.lock.json` 与正式决策决定，不得擅自强制升级。

## 2. 共享 AI 基础设施属主契约基线（`STD-002` `EFFECTIVE`）

- **AI-Engineering-Hub（共享基础设施独占属主）**：Local CPA（`127.0.0.1:18117`）、Cloud CPA 私有直连运维治理（`https://cpa.in.ecarx.eu.org/v1`）、Ollama（`127.0.0.1:11434`）、独立 Vault 服务源码与受控运维（`hub-vault-owner.service`，`127.0.0.1:8443`）、共享模型目录、路由策略、统一项目额度与执行归因。
- **AI-KB（个人知识独占属主）**：个人知识生产、`AI-KB Control Center`、RAGFlow 及知识数据面（MySQL/ES/Valkey/MinIO）、知识资料与授权范围、资料外发授权策略（`hub_override_forbidden=true`）及单 Run 业务迭代保护。
- **安全与兼容不变量**：
  - Vault 保持独立回环 mTLS 进程，Hub 主应用零明文凭据目录挂载。
  - 物理路径保留在 `D:\AI-KB\` 不代表逻辑属主归属 AI-KB；既有 `AIKB_VAULT_*` 与 `aikb-vault://` 兼容别名不影响正式属主判定。
  - 历史 `18317` / `18318` SSH 隧道禁用规则须按服务身份与进程区分合法 `docker-inference-gateway.py`（Docker 桥接 `18318`），禁止仅凭端口号误判。

## 3. 版本发布与 `PERSONAL_LOCAL` 纪律

- **严禁篡改历史发布**：禁止覆盖、移动或重新签发已发布的正式附注 Tag（如 `v3.2.0`）；正式规范语义变更须先做跨工程影响评估、迁移策略与审批，并依据版本规则决定是否签发补丁版本，严禁为让下游测试变绿而弱化标准。
- **状态严格分层**：严格区分 `RELEASED`、`CANDIDATE`/`Draft` 与历史废弃标准；严禁伪造 `AI_APPROVED`、`OWNER_APPROVED`、`HUMAN_ACCEPTED` 或 `OVERALL=PASS`。
- **`PERSONAL_LOCAL` 个人日常模式（`STD-032 §1.3`）**：日常收口优先使用本地校验与远端备份，不引入自托管 Runner、付费资源或无意义的跨仓重刷。
- **禁止依旧路径恢复写权限**：禁止根据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复 AI-KB 共享运维写权限，禁止恢复 `18317`/`18318` Cloud CPA SSH 隧道。

## 4. 多 AI 协作治理与分级预授权发布薄引用（`STD-032 §1.3.1` / `STD-034 §17`）

- **分级预授权发布（[`STD-032 §1.3.1`](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-tiered-preauthorization)）**：`PERSONAL_LOCAL` 下严格区分 `TIER_1_APP_PATCH`（单仓可逆、零付费调用、不动宿主机 `systemd`/网络/网桥、无破坏性库迁移、具备 `:prev` 镜像与 DB 自动回滚；声明 `AUTO_RELEASE_ON_VERIFY_PASS=true` 且本地 `verify` 与 `STD-007` 密钥扫描全 `exit_code=0` 时允许同会话连续 `merge-backup -> deploy -> smoke`，失败自动 `rollback`）与 `TIER_2_INFRA_OR_COST`（宿主机基建/跨仓/破坏性迁移/真实付费/正式公开 Tag，强制预检 + Owner 单独审批两步制）。
- **单任务单目标、角色分工与并行单写者（[`STD-034 §17.1–§17.2`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance)）**：严禁将紧急业务修复与慢治理补证/基建切换捆绑；Owner 掌握架构与发版唯一终审权（`D2` 独立审核与 Owner 批准严格独立，隔离测试合成夹具严禁冒充正式审批证据）；云端总控/独立评审（如 ChatGPT）负责架构裁定、验收标准、风险边界与独立复核（严禁无本机运行验证盲推半成品代码），本地执行 Agent（如 Antigravity/Codex/Claude Code）负责只读现网溯源、编码、Windows/WSL/Playwright 全量实测与授权内本地发布；多智能体并行协作时各 Worker 必须在独立 `git worktree`/沙盒分支或只读边界内作业，仅唯一 `@coordinator` 单写者负责汇总合入目标候选分支并统一跑全量门禁。
- **标准 8 行会话任务头与缺省兜底（[`STD-034 §17.3`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance)）**：固定 `TASK_ID`、`CHANGE_TIER`、`AUTO_RELEASE_ON_VERIFY_PASS`、`WORK_SCOPE`、`FORBIDDEN_TOUCH`、`RECEIPT_REQUIRED`、`RECEIPT_FORMAT`、`RETURN_TO_MAINLINE`；人工自然语言或自生成任务未带完整任务头时按安全默认推断（默认 `AUTO_RELEASE_ON_VERIFY_PASS=false`，涉 `TIER_2` 自动升档），仅在风险级别或部署权限存在真实歧义时咨询 Owner。
- **固定回执与反馈提示词（[`STD-034 §17.4`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance) / [`STD-020`](./standards/16-handoff/STD-020-Cross-Session-Handoff.md)）**：按 `RECEIPT_REQUIRED=true|false` 决定是否输出回执，默认使用 `COMPACT_5_FACTS`（`IDENTITY`、`VERIFICATION`、`CHANGES_AND_ROOT_CAUSE`、`ROLLBACK_POINT`、`BLOCKERS_AND_NEXT`），冗长明细落盘 `.artifacts/` JSON；需另一 AI 会话评审或跟进时，必须直接输出自带 8 行任务头与明确 `RECEIPT_REQUIRED` 的可复制反馈提示词代码块。

## 5. 待审分布式云锚点与热点流量硬熔断演进边界（`Std-032` · `PROPOSED`）

- **状态分层与冻结纪律**：跨工程分布式演进提案 [`docs/proposals/PROPOSAL-STD032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER.md`](./docs/proposals/PROPOSAL-STD032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER.md)（联动 `HUB-042`、`AIKB-040`）当前处于 `PROPOSED` / `CANDIDATE`（待独立 ChatGPT 架构评审与 Owner 指令实施）；在五轨切流全绿前，**严禁将候选拓扑冒充现网已生效基线**，并保持实施前业务写入冻结（不上传新文档、不触发正式问答与配置变更）。
- **零费用与容量红线**：严禁在主 Oracle Cloud 租户新建任何块存储卷（现有 `oci-161` + `oci-168` + `oci-140` 已占满 Always Free 200 GB 上限，统一复用 `oci-161` 现有空闲磁盘）或收费资源；`hub-vault-owner` 上云后仍严格绑定本机回环 `127.0.0.1:8443` mTLS，云间 6 小时热备（`oci-161 -> oci-168 / oci-140`）与 PC 冷备必须强加密落盘。
- **热点省流四重硬熔断（`HOTSPOT_TRAFFIC_GUARD`）**：移动/异构算力 Worker（如 `XFFHJ`）默认 Fail-Closed；仅物理有线网及命中白名单 SSID（含 `xiefeifeihu`、`zhoupa1188`、`SXHZ`、`SXHZJF`、`圣翔`，或精确等于 `301` / `301-5G`）具备 `UNMETERED` 候选资格，且**系统计费标志、USB RNDIS/蓝牙 PAN 与手机热点网关段（`172.20.10.0/28`、`192.168.43.0/24`、`192.168.42.0/24`、`192.168.137.0/24`）享有一票否决权**（防热点同名误放行）；`METERED_HOTSPOT` 模式下后台同步 `0 B`，单日累计业务收发满 **`500 MB`** 硬熔断暂停接单。

## 6. 核心校验入口

```powershell
python tools/validate-schemas.py
python tools/validate-documentation-collection.py --project-root . --schema schemas/documentation-metadata.schema.json --check-templates
python tools/generate_engineering_baseline.py --project-root . --verify-only
python tools/standards_sync/cli.py verify-lock --project-root .
python tools/validate_test_coverage.py templates/test-coverage-verification.template.json
python -m unittest discover -s tests -v
```
