# [PERMANENTLY DEPRECATED] Cloud CPA SSH 隧道与旧管理脚本永久废弃说明

```text
STATUS=PERMANENTLY_DEPRECATED
FORBIDDEN_TO_RESTORE=true
OFFICIAL_ENDPOINT=https://cpa.in.ecarx.eu.org/v1
TRANSPORT_MODE=PRIVATE_DIRECT_HTTPS
SUPERSEDED_BY=STD-002 v2.0.0 (v3.2.0)
EFFECTIVE_DATE=2026-12-16
```

---

## 1. 永久废弃背景与历史错误更正

早期规范（`STD-002 v1.0.0` 及 2026-08 迁移记录）曾将 Cloud CPA 登记为经由本地 SSH 端口转发隧道访问：
- `scripts/tunnel/cloud-cpa-tunnel.cmd` / `scripts/tunnel/cloud-cpa-tunnel.sh`
- `scripts/cpa/cloud-cpa-tunnel.cmd`
- 本机回环端口 `127.0.0.1:18317`、Docker 宿主中继端口 `host.docker.internal:18318`（及容错端口 `18319`–`18320`）与旧公网域名。

经平台基础设施架构收敛，上述全部 SSH 隧道脚本与 `18317`/`18318` 端口转发方案已认定为历史过时设计并 **永久废弃 (`PERMANENTLY_DEPRECATED`)**。

---

## 2. 当前官方入口 vs 永久废弃项

| 属性 | 永久废弃项 (`PERMANENTLY_DEPRECATED`) | 官方正式入口 (`ACTIVE / OFFICIAL`) |
| :--- | :--- | :--- |
| **接入方式** | 本地 SSH 隧道转发至旧 VPS/公网域名 | **私有直连 HTTPS (`PRIVATE_DIRECT_HTTPS`)** |
| **访问端点** | `http://127.0.0.1:18317` / `http://host.docker.internal:18318` | **`https://cpa.in.ecarx.eu.org/v1`** |
| **历史脚本** | `scripts/cpa/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.cmd`、`scripts/tunnel/cloud-cpa-tunnel.sh` | **无需本地隧道脚本**（由 `ai-engineering-hub` 统一托管直连配置与配额治理） |
| **恢复策略** | **严禁恢复 (`MUST NOT RESTORE`)** | 唯一受控入口 |

---

仅将经进程、启动参数和转发目标核实的历史 Cloud CPA SSH 隧道计入 `active_tunnel_ports`。经核实的 `docker-inference-gateway.py` 非 SSH Docker 桥接可使用 `18318`，不得将其设为 Cloud CPA 官方入口。仅凭端口或文件名不能判定合规，来源不明时不得放行切换。

## 3. 跨工程强制禁令

1. 任何工程（`AI-Engineering-Hub`、`AI-KB`、`vtip-ai-sidecar`、`vtip-platform-catalog`）**MUST NOT** 恢复、重新启用或新建 `cloud-cpa-tunnel.cmd` 及 `18317`/`18318` SSH 隧道进程。
2. 所有 Cloud CPA 调用与健康探测 **MUST** 统一指向 `https://cpa.in.ecarx.eu.org/v1`，凭据通过独立 `shared-vault-owner`（`127.0.0.1:8443`）受控消费。
3. 历史提交与历史 Schema 兼容测试中的旧样例仅用于向后解析历史数据，不构成恢复 `18317`/`18318` 隧道的授权。
