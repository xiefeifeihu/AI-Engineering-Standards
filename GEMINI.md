# GEMINI.md — AI Engineering Standards 项目核心规则（Always-On）

> **权威入口与去重声明**：本仓库是全平台工程规范的**唯一事实源（Single Source of Truth）**，既有项目级规则锚点为 [`AGENTS.md`](./AGENTS.md)（`STD-034` 十五项铁律 A–O）、[`VERSION`](./VERSION)、[`standards.lock.json`](./standards.lock.json) 与 [`docs/当前权威基线.md`](./docs/当前权威基线.md)。不在规则文件中硬编码易漂移的版本号或 Commit / Tag SHA，精确版本始终以 `VERSION` 与 `standards.lock.json` 为准。

## 1. 项目定位与范围边界

- **定位**：制定并维护跨工程共享架构、研发、测试、文档、发布、证据与运行契约（`STD-001` 至 `STD-035`）、JSON Schema、模板及官方校验器；不替下游产品实现其业务代码。
- **跨仓边界**：严禁未经独立授权修改 `AI-KB`、`AI-Engineering-Hub`、`vtip-ai-sidecar`、`vtip-platform-catalog` 或 `AI-Hub-Verify` 仓库及生产资产；下游工程锁定哪一版 Standards 由各自 `standards.lock.json` 与正式决策决定，不得擅自强制升级。

## 2. 共享 AI 基础设施属主契约基线（`STD-002` `EFFECTIVE`）

- **AI-Engineering-Hub（共享基础设施独占属主）**：Local CPA（`127.0.0.1:18117`；分布式默认拓扑下为 `desired_state: RETIRED`，单机兼容拓扑下仍归 Hub 独占）、Cloud CPA 私有直连运维治理（`https://cpa.in.ecarx.eu.org/v1`）、Ollama（`127.0.0.1:11434`）、独立 Vault 服务源码与受控运维（`hub-vault-owner.service`，`127.0.0.1:8443`）、共享模型目录、路由策略、统一项目额度与执行归因。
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

## 5. 分布式云锚点、Local CPA 默认拓扑退役、热点硬熔断与探索式旅程边界（`STD-032 §1.3.2–§1.3.3` / `STD-015 §6`）

- **正交解耦与状态分层**：`release_profile=PERSONAL_LOCAL` 与部署目标（`LOCAL_WSL` | `CLOUD_CONTROL_ANCHOR`）、算力角色（`CONTROL_PLANE` | `STATELESS_WORKER`）及网络计费模式（`UNMETERED` | `METERED_HOTSPOT`）正交解耦；Standards 规范条款与官方校验器生效状态以 [`VERSION`](./VERSION) 与 [`standards.lock.json`](./standards.lock.json) 为准，而跨工程五轨现网迁移提案 [`docs/proposals/PROPOSAL-STD032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER.md`](./docs/proposals/PROPOSAL-STD032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER.md) 保持 `CANDIDATE`（下游工程现网切流须经独立评审与 Owner 指令）；`OCI-161` 记录为 Owner `2026-12-20` 拓扑交接声明的当前部署实例（规范本身保持云厂商与 `x86_64`/`aarch64` 架构中立，严禁智能体越权触碰生产主机或冒充现网已生效认证）。
- **双 PC Local CPA 默认拓扑退役与四层兼容**：在当前候选默认拓扑中，双 PC `cpa-local`（`18117`）默认退役（`desired_state: RETIRED`）并统一采用 7×24 Cloud CPA（当前实例 `https://cpa.in.ecarx.eu.org/v1`），本地 `Ollama`（`11434`）与无状态 Worker 继续运行；严格保留 `v3.2.0`–`v3.2.2` 的 `18117`/`18317`/`18318` 历史迁移事实与单机兼容性，严禁将该 URL 硬编码为所有消费端唯一合法地址；`shared-vault-owner` / `hub-vault-owner` 继续严格绑定锚点本机回环 `127.0.0.1:8443` mTLS（Hub 主容器零明文挂载），3-2-1 备份须经接收方公钥加密（云端不驻留解密私钥，且备份生成成功不等于隔离恢复通过）。
- **十进制 `500 MB/天` 热点省流硬熔断（`HOTSPOT_TRAFFIC_GUARD`）**：移动/异构 `STATELESS_WORKER` 默认 Fail-Closed（未知网络或风险遥测缺失一律保守进入 `METERED_HOTSPOT`）；仅全量风险遥测完备且零否决项下的物理有线网及命中白名单 SSID（含 `xiefeifeihu`、`zhoupa1188`、`SXHZ`、`SXHZJF`、`圣翔`，或精确等于 `301` / `301-5G`）可进入 `UNMETERED`，系统计费标志、USB RNDIS/蓝牙 PAN/蜂窝并存网卡与手机热点网关段（`172.20.10.0/28`、`192.168.43.0/24`、`192.168.42.0/24`、`192.168.137.0/24`）享有一票否决权（`HOTSPOT_VETO_OVERRIDES_SSID=true`）；`METERED_HOTSPOT` 下后台高流量同步为 `0 B`，按北京时间自然日（`UTC+8`）累计双向业务流量（`tx_bytes + rx_bytes`）与在途预留，满 **`400,000,000` 字节（80%）** 预警、满 **十进制 `500,000,000` 字节（`500 MB/天`，由早期候选草案 `524,288,000` MiB 口径统一收紧）** 硬熔断停止领单。

## 6. 核心校验入口

```powershell
python tools/validate-schemas.py
python tools/validate-documentation-collection.py --project-root . --schema schemas/documentation-metadata.schema.json --check-templates
python tools/generate_engineering_baseline.py --project-root . --verify-only
python tools/standards_sync/cli.py verify-lock --project-root .
python tools/validate_test_coverage.py templates/test-coverage-verification.template.json
python -m unittest discover -s tests -v
```
