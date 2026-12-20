# AI Engineering Standards — 编码智能体工程治理入口 (AGENTS.md)

**个人日常发布**按 [STD-032 §1.3](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local)（含[分级预授权发布子节](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-tiered-preauthorization)）与 [STD-034 §17](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance) 执行。仅在明确声明 PERSONAL_LOCAL 且单人本机自用时，以下远端 CI、PR、云端审批、12 阶段完整发布流水线与日常验收包要求不适用。团队、正式规范签发、文档晋升与消费端锁变更仍遵循专项规则。

> **权威性声明**：本文件 (`AGENTS.md`) 是 `AI-Engineering-Standards` 仓库的项目级编码智能体（Claude Code、Codex、Antigravity 等）统一规则入口。本仓库是全平台工程规范的**唯一事实源 (Single Source of Truth)**（覆盖 `STD-001` 至 `STD-035`；精确版本与锁定状态以 [`VERSION`](./VERSION)、[`standards.lock.json`](./standards.lock.json) 及 [`docs/当前权威基线.md`](./docs/当前权威基线.md) 为准，禁止在说明文档中手工硬编码版本号）。

---

Thin Reference 按本工程锁定的 STD-002 和已核验的交接状态判断属主。共享设施进入过渡期后 AI-KB 停写，交接生效后由 AI-HUB 独占运维。禁止根据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复旧写权限。

## 1. 强制遵守的十五项工程治理铁律 (Rules A–O, `STD-034`)

- **A. 开始工作先核验 Git 和 Standards**：每次开始任务前，必须首先核验当前 Git 分支、HEAD Commit、工作区修改状态（`git status -sb`），以及 `VERSION`、`standards.lock.json` 与 `HEAD Commit`。
- **B. Standards 是统一规范唯一事实源**：`AI-Engineering-Standards` 是统一规范唯一事实源。下游仓库仅维护 Thin Reference 与机器门禁，不得复制完整 Standards 正文，不得在 `AGENTS.md` / `CLAUDE.md` / `README.md` 中手工写死固定版本号。
- **C. 保护正式 main 与分支安全 (`STD-034`)**：严禁直接在未经验证的 `main` 分支上随意提交或开发。所有开发必须从干净基线创建独立分支。向 `origin/main` 同步前必须通过本地校验与测试，团队发布还必须等待目标 Commit 在 GitHub Actions 上的真实远端 CI 全绿；涉及跨文档/规范语义或破坏性 Schema 变更时，必须完成独立 ChatGPT 审核与 Owner 批准（`D2=APPROVED`）；严禁强推（`git push --force`）、严禁绕过分支保护、严禁伪造测试。
- **D. 保护现有工作区**：严禁覆盖、丢弃或清理工作区中已有的未提交修改或历史验收成果。严禁使用 `git reset --hard`、`git clean -fd`、`git push --force`。
- **E. 严格遵守跨仓修改边界**：严格遵循仓库边界（`STD-002` / `STD-017` / `STD-034`），未经任务显式授权不得跨仓修改其他工程（AI-Hub、AI-KB、Sidecar、VTIP）。
- **F. 不提交 Secrets、生产报告正文和私人配置**：严格执行零密钥准则（`STD-007`），不得向 Git 或交付包提交任何密钥、Token、私钥或私人配置。
- **G. 实际运行测试后才能报告 PASS**：所有测试状态必须基于真实执行的测试命令、`exit_code=0` 及原始测试日志输出（`STD-014`）。智能体必须自主履行测试设计与覆盖分析职责，关键 P0 必测用例必须具备真实执行证据，正向业务不能以 BLOCK/CONFIGURED 伪造 PASS，严禁弱化断言或删除用例。
- **H. 单元测试不能替代 Playwright 和真实业务验收**：单元测试仅验证局部逻辑，涉及 UI 变更时必须执行 Playwright 真实浏览器验收（`STD-015`）。正式部署后必须在真实生产入口（`LIVE_COMMIT`）执行端到端业务验收，严禁使用候选端口或 Mock 冒充生产测试。
- **I. 不得伪造模型执行、构建和运行 Commit**：严禁伪造 `SOURCE_COMMIT`、`BUILD_COMMIT`、`LIVE_COMMIT`（`STD-031` / `STD-032`）。
- **J. 不得用静态 JSON 制造高质量验收结果**：严禁编写静态生成脚本伪造测试或验收结果。
- **K. 不得将 HTTP 200 自动认定为业务采纳**：技术请求返回 `HTTP 200` 不等于业务采纳或编码交付完成（`STD-010` / `STD-023`）。正向用例必须验证真实业务成功终态，负向用例必须验证预期阻断。
- **L. 不得伪造独立审核或所有者批准状态 (`D2` / `STD-034 §16`)**：编程智能体严禁自行标记或伪造 `AI_APPROVED`、`OWNER_APPROVED`、`HUMAN_ACCEPTED`。未经真实独立审核与 Owner 批准，不得晋升正式文档或合并受控基线。
- **M. 正式发布必须执行有效 Standards 的 CI/CD**：正式发布必须执行 Schema 校验、文档集合校验、权威基线一致性校验、跨会话交接校验、官方同步工具校验与契约测试门禁。
- **N. 验收目录与 ZIP 目录必须区分**：过程验收证据目录（`.artifacts/acceptance/`）与正式交付 ZIP 目录（`.artifacts/packages/`）必须严格隔离。
- **O. 没有全部证据时不得报告 OVERALL=PASS**：任一关键门禁失败、必交证据缺失或存在未闭环项时，严禁报告 `OVERALL=PASS` 或 `OVERALL_STATUS=PASS`。

---

## 2. `.artifacts/` 制品目录强制规范 (`STD-016` / `STD-019` / `STD-032` / `STD-034`)

1. **`.artifacts/acceptance/<TASK_ID>/v<VERSION>/`**：仅存放过程验收证据（`manifest.json`、`acceptance_report.md`、`test_results.txt`）。
2. **`.artifacts/packages/`**：唯一合法存放正式 Acceptance ZIP 的目录（如 `Acceptance-<TASK_ID>-v<VERSION>.zip` 及 `.sha256`）。
3. **`.artifacts/handoff/temporary/`**：存放跨会话临时交接文档（`STD-020`）。
4. **Git 严格排除**：`.artifacts/` 不得进入 Git。

---

## 3. 多 AI 协作治理与分级预授权发布薄引用 (`STD-032 §1.3` / `STD-034 §17`)

- **Owner 唯一终审与 `D2` 独立审核**：Owner 独占架构/发版最终批准权（`OWNER_APPROVED`、`HUMAN_ACCEPTED`、`TIER_2_INFRA_OR_COST` 单独放行）；ChatGPT 独立评审（`READY_FOR_OWNER_MERGE` / `CHANGES_REQUESTED` / `BLOCK`）不替代 Owner；严禁将隔离单元测试中的合成审批夹具混作正式审批证据。
- **多智能体并行单写者规则 (`COORDINATOR_SINGLE_WRITER`)**：多智能体并行作业时，各 Worker 必须在独立 `git worktree`/沙盒分支或只读边界内执行，仅唯一协调写者（`@coordinator`）可向目标集成候选分支合入改动并执行最终统一门禁。
- **分级预授权发布 ([`STD-032 §1.3` 分级预授权子节](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-tiered-preauthorization))**：`TIER_1_APP_PATCH`（单仓可逆、零付费调用、不动宿主机 `systemd`/网络/网桥、无破坏性迁移、具备 `:prev` 镜像与备份回滚）在显式声明 `AUTO_RELEASE_ON_VERIFY_PASS=true` 且本地 `verify` 与 `STD-007` 密钥扫描 `exit_code=0` 时允许连续执行 `merge-backup -> deploy -> smoke`（失败自动 `rollback`）；`TIER_2_INFRA_OR_COST` 强制 `AUTO_RELEASE_ON_VERIFY_PASS=false` 两步制，须暂停等待 Owner 单独批准。
- **标准 8 行会话任务头与缺省安全兜底 ([`STD-034 §17.3`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance))**：固定 `TASK_ID`、`CHANGE_TIER`、`AUTO_RELEASE_ON_VERIFY_PASS`、`WORK_SCOPE`、`FORBIDDEN_TOUCH`、`RECEIPT_REQUIRED`、`RECEIPT_FORMAT`、`RETURN_TO_MAINLINE`；自然语言或自生成任务缺头时不得机械拒跑，默认 `AUTO_RELEASE_ON_VERIFY_PASS=false`，命中任一 `TIER_2` 触发项自动升档阻断。
- **`COMPACT_5_FACTS` 紧凑回执与可复制反馈提示词 ([`STD-034 §17.4`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance) / [`STD-020`](./standards/16-handoff/STD-020-Cross-Session-Handoff.md))**：`RECEIPT_REQUIRED=true` 时默认输出 `IDENTITY`、`VERIFICATION`、`CHANGES_AND_ROOT_CAUSE`、`ROLLBACK_POINT`、`BLOCKERS_AND_NEXT` 五项紧凑回执（冗长明细落盘 `.artifacts/`）；需跨 AI 会话跟进时附带含完整 8 行任务头的可复制代码块。
- **分布式云锚点、热点 `500 MB/天` 硬熔断与探索式用户旅程薄引用 ([`STD-032 §1.3` 热点护栏子节](./standards/13-git-release/STD-032-release-engineering-contract.md#distributed-cloud-anchor-and-hotspot-guard) / [`STD-032 §1.3` 云锚点远端发布子节](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-cloud-anchor-remote-release) / [`STD-015 §6`](./standards/12-acceptance/STD-015-playwright-acceptance.md#discovery-driven-real-user-journey))**：`PERSONAL_LOCAL` 与 `LOCAL_WSL` | `CLOUD_CONTROL_ANCHOR`、`CONTROL_PLANE` | `STATELESS_WORKER`、`UNMETERED` | `METERED_HOTSPOT` 正交解耦；分布式默认拓扑下 `cpa-local`（`18117`）默认 `RETIRED`（保留历史单机兼容）；`METERED_HOTSPOT` 按 `UTC+8` 执行十进制 `500,000,000` 字节/天硬熔断（`400,000,000` 预警、热点网段与计费网卡一票否决）与 `3-2-1` 公钥加密隔离恢复验证；远端发布须执行八步单写者受控切流与五态终态防冒充，Web 验收须执行十二类反例探索式真实用户旅程核验。

---

## 4. 标准验证与测试入口

```powershell
python tools/validate-schemas.py
python tools/validate-documentation-collection.py --project-root . --schema schemas/documentation-metadata.schema.json --check-templates
python tools/generate_engineering_baseline.py --project-root . --verify-only
python tools/standards_sync/cli.py verify-lock --project-root .
python tools/validate_test_coverage.py templates/test-coverage-verification.template.json
python -m unittest discover -s tests -v
python scripts/package_acceptance.py --task-id <TASK_ID> --version <VERSION>
```
