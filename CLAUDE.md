# AI Engineering Standards — Claude Code 交互上下文 (CLAUDE.md)

- 仓库定位：全平台统一工程规范唯一事实源（Single Source of Truth，精确版本以 [`VERSION`](./VERSION) 与 [`standards.lock.json`](./standards.lock.json) 为准，禁止手工写死固定版本号）。
- 规范范围：`STD-001` 至 `STD-035`、JSON Schema 清单（`schemas/`）、通用模板（`templates/`）与官方同步及治理工具（`tools/`）。
- 开始任务前必须先阅读 [`AGENTS.md`](./AGENTS.md)、[`docs/DOCUMENT-INDEX.md`](./docs/DOCUMENT-INDEX.md)、[`docs/当前权威基线.md`](./docs/当前权威基线.md) 与 [`docs/CROSS-SESSION-HANDOFF.md`](./docs/CROSS-SESSION-HANDOFF.md)，核验 Git 分支、`VERSION`、`standards.lock.json` 与 `HEAD Commit`。
- 严禁直接向 `main` 分支提交；严禁自行伪造 `AI_APPROVED`、`OWNER_APPROVED`、`HUMAN_ACCEPTED`。
- 共享 AI 基础设施属主与 Thin Reference 边界以锁定版本 [`STD-002`](./standards/00-governance/STD-002-resource-ownership.md) 及已核验交接状态为准：过渡期 AI-KB 停写，交接生效后由 AI-HUB 独占共享运维；禁止依据旧模板、物理目录、`AIKB_VAULT_*` 或 `aikb-vault://` 恢复 AI-KB 共享运维写权限，禁止恢复 `18317`/`18318` Cloud CPA SSH 隧道。

## 常用命令

```powershell
python tools/validate-schemas.py
python tools/validate-documentation-collection.py --project-root . --check-templates
python tools/generate_engineering_baseline.py --project-root . --verify-only
python tools/standards_sync/cli.py verify-lock --project-root .
python -m unittest discover -s tests -v
```
