# AI Engineering Standards — Claude Code 交互上下文 (CLAUDE.md)

- 仓库定位：全平台统一工程规范唯一事实源（Single Source of Truth，精确版本以 [`VERSION`](./VERSION) 与 [`standards.lock.json`](./standards.lock.json) 为准，禁止手工写死固定版本号）。
- 规范范围：`STD-001` 至 `STD-035`、JSON Schema 清单（`schemas/`）、通用模板（`templates/`）与官方同步及治理工具（`tools/`）。
- 开始任务前必须先阅读 [`AGENTS.md`](./AGENTS.md)、[`docs/DOCUMENT-INDEX.md`](./docs/DOCUMENT-INDEX.md)、[`docs/当前权威基线.md`](./docs/当前权威基线.md) 与 [`docs/CROSS-SESSION-HANDOFF.md`](./docs/CROSS-SESSION-HANDOFF.md)，核验 Git 分支、`VERSION`、`standards.lock.json` 与 `HEAD Commit`。
- 严禁直接向 `main` 分支提交；严禁自行伪造 `AI_APPROVED`、`OWNER_APPROVED`、`HUMAN_ACCEPTED`（隔离测试合成夹具严禁冒充正式 `D2`/Owner 审批）。
- 多 AI 协作与 `PERSONAL_LOCAL` 分级预授权发布遵循 [`AGENTS.md`](./AGENTS.md)、[`STD-032 §1.3` 分级预授权子节](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-tiered-preauthorization) 与 [`STD-034 §17`](./standards/00-governance/STD-034-coding-agent-execution-governance.md#multi-ai-collaboration-governance)：Owner 唯一终审、多智能体并行单写者（`@coordinator` 唯一合流写者）、标准 8 行任务头与缺头安全兜底（`TIER_1_APP_PATCH` 仅在门禁全绿下允许 `AUTO_RELEASE_ON_VERIFY_PASS=true`，`TIER_2_INFRA_OR_COST` 强制 `AUTO_RELEASE_ON_VERIFY_PASS=false` 两步制）及 `COMPACT_5_FACTS` 回执。
- 共享 AI 基础设施属主与 Thin Reference 边界以锁定版本 [`STD-002`](./standards/00-governance/STD-002-resource-ownership.md) 及已核验交接状态为准：过渡期 AI-KB 停写，交接生效后由 AI-HUB 独占共享运维；分布式默认拓扑下双 PC `cpa-local`（`18117`）默认 `RETIRED` 并保留单机兼容；禁止依据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复 AI-KB 共享运维写权限，禁止恢复 `18317`/`18318` Cloud CPA SSH 隧道。
- 分布式云锚点远端发布、热点硬熔断与探索式 Web 验收遵循 [`STD-032 §1.3` 热点护栏子节](./standards/13-git-release/STD-032-release-engineering-contract.md#distributed-cloud-anchor-and-hotspot-guard)、[`STD-032 §1.3` 云锚点远端发布子节](./standards/13-git-release/STD-032-release-engineering-contract.md#personal-local-cloud-anchor-remote-release) 与 [`STD-015 §6`](./standards/12-acceptance/STD-015-playwright-acceptance.md#discovery-driven-real-user-journey)：`METERED_HOTSPOT` 执行十进制 `500,000,000` 字节/天硬熔断（`400,000,000` 预警）与 `3-2-1` 公钥加密隔离恢复校验；远端部署强制八步受控切流与五态终态防降级，严禁回滚/候选端口冒充线上 `PASS`。

## 常用命令

```powershell
python tools/validate-schemas.py
python tools/validate-documentation-collection.py --project-root . --check-templates
python tools/generate_engineering_baseline.py --project-root . --verify-only
python tools/standards_sync/cli.py verify-lock --project-root .
python -m unittest discover -s tests -v
```
