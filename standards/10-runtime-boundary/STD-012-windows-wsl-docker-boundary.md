# STD-012: Windows / WSL / Docker Runtime Boundary (多环境运行时边界规范)

```text
STANDARD_ID=STD-012
VERSION=1.1.3
STATUS=ACTIVE
SCOPE=跨 Windows 宿主、WSL2 子系统与 Docker 桥接网络的开发与运行环境
OWNER=AI Platform Governance Committee
LAST_UPDATED=2026-09-25
```

### 规范性关键词说明 (Normative Keywords)
本文档严格遵循 RFC 2119 规范性用词：
- **MUST / 必须**：绝对强制要求，违反即判定为不合规。
- **MUST NOT / 严禁**：绝对禁止项，绝不允许出现。
- **SHOULD / 应当**：在有充分合理理由的前提下可以例外，但常规情况下必须遵守。
- **SHOULD NOT / 不宜**：不推荐的做法，存在隐患或更优实践。
- **MAY / 可以**：完全可选功能或扩展实现。

---

## 1. 三层环境拓扑定义

1. **Windows Host (宿主环境)**：
   负责原生 IDE、用户浏览器交互、原生 CLI 命令执行、Windows Host Action Bridge (18777)。
2. **WSL2 (Linux 子系统)**：
   运行 Docker 守护进程及 Linux 原生构建工具，为 Hub 提供 host network namespace。
3. **Docker Bridge (容器网络)**：
   运行各业务系统容器（`vtip-ai-sidecar`, `ai-kb-control`, RAGFlow, Elasticsearch, MySQL, Redis, Local CPA）。

---

## 2. 访问规则与安全边界

1. **Hub 双端点拓扑隔离**：
   - **HOST_ENDPOINT (`http://127.0.0.1:80`)**：
     仅监听本地回环接口 `127.0.0.1`。供宿主 Windows、WSL 及浏览器管理使用。**严禁直接修改为 0.0.0.0**。
   - **DOCKER_ENDPOINT (`http://host.docker.internal:18000`)**：
     由 Hub 内置 Docker Ingress 提供，**严格仅绑定 Docker 网桥网关接口**（如 `172.17.0.1`, `172.18.0.1` 等 `docker0`, `br-*`）。
2. **物理 LAN 零暴露红线**：
   - Hub Docker Ingress **MUST NOT** 监听物理 LAN 接口（如 `192.168.10.x`）。
   - Client ACL 校验：仅允许来自 Docker bridge 子网（`172.16.0.0/12`）与 loopback 的连接，阻断任何外来流量。
3. **宿主资源直通保障**：
   Hub 必须保持 host 网络模式运行，以确保持续直接访问 Windows Host Action Bridge (18777)、Local CPA (18117)、Cloud CPA (私有直连 HTTPS)、Ollama (11434) 及基础设施存储，不得降级为普通 bridge 模式。
4. **容器访问宿主服务规范**：
   普通 bridge 容器通过 `host.docker.internal:<PORT>` 访问宿主/网桥暴露的服务（需配置 `extra_hosts: host.docker.internal:host-gateway`）。
   Owner 工程若需向外部 bridge 容器暴露宿主 Loopback 资源（不含 Cloud CPA 历史隧道），**MUST** 通过仅绑定 Docker 网桥接口的受控专用中继（如历史条件兼容的 `18318` 或经审批的 Hub 网桥映射，但不要求恢复 `18318`；完整观测证明 `18317`/`18318` 无监听即满足历史隧道清退门禁，Cloud CPA 统一走 `https://cpa.in.ecarx.eu.org/v1`）并于 `engineering-manifest.yaml` 显式声明其 `docker_consumer` 端点。

---

## 3. 精简容器无 Git 环境运行身份核验契约 (`F11`)

在精简生产容器镜像（例如 `python:3.12-slim-bookworm`）中，通常不安装 `git` CLI，也不应要求暴露宿主机 `.git`、Git 凭据或扩大容器权限。针对容器只读挂载 Standards 目录或消费仓锁文件场景，运行态与通用同步工具（`tools/standards_sync/core.py` 的 `resolve_runtime_standards_identity` 与 `verify_project_lock`）**MUST** 以向后兼容方式遵循以下契约：

1. **标准运行身份字段**：
   - `locked_standards_commit`：仅来自消费仓根目录 `standards.lock.json` 的精确 `peeled_commit`（40 位小写 SHA）。
   - `standards_source`：标明实际核验依据来源（如 `GIT_WORKTREE`、`READONLY_MOUNT_NO_GIT`、`TRUSTED_ARTIFACT_DIGEST`、`TRUSTED_BUILD_IDENTITY`、`STANDARDS_LOCK_JSON_ONLY`）。
   - `standards_actual_commit`：经独立可信来源核实得到的 40 位实际 Commit；当无 Git 且缺少可信替代证据时，**MUST** 为 `UNVERIFIED`。
   - `standards_verification_status`：显式区分 `MATCH`、`MISMATCH`、`UNVERIFIABLE_NO_GIT`、`NOT_VERIFIABLE`、`UNKNOWN`。
   - `standards_verification_reason`：当因容器未安装 `git` CLI 触发 `FileNotFoundError` 且无替代可信证据时，**MUST** 为 `CONTAINER_GIT_UNAVAILABLE`。
   - `worktree_relation`：区分 `EXACT_LOCK_MATCH`、`UPSTREAM_NEWER_RELEASE_LOCKED_SNAPSHOT`、`DIVERGED_OR_MISMATCH`、`DIRTY_WORKTREE`、`UNKNOWN`。
   - `drift_verification_status`：严格三态枚举 **`MATCH` | `MISMATCH` | `UNKNOWN`**，用于明确表达“是否已核实无差异”。
2. **诚实表达与禁止双向伪造**：
   - 当容器内调用 `git` 出现 `FileNotFoundError` 且缺少替代可信证据时，**MUST** 返回 `standards_actual_commit=UNVERIFIED`、`standards_verification_status=UNVERIFIABLE_NO_GIT`、`standards_verification_reason=CONTAINER_GIT_UNAVAILABLE`、`worktree_relation=UNKNOWN`、`drift_verification_status=UNKNOWN`。
   - **MUST NOT** 虚构 `MATCH` 或将“未核验”等同于“已确认没有差异”。
   - **MUST NOT** 仅因 `FileNotFoundError` 伪造 `DIRTY`、`MISMATCH` 或多个 `BLOCK_MISMATCH`。
3. **合法无 Git 可信替代核验路径**：
   - 允许在容器内使用正式只读制品 SHA-256 摘要清单（`trusted_artifact_manifest`）、经构建完整性核验的构建身份（`trusted_build_identity`）或独立的宿主机核验记录（`host_verification_record`）完成验证。
   - 宿主机独立核验发现的真实差异可以单独记录在 `host_drift_observation` 中，**MUST** 明确标注 `evidence_source` 与观测时间 `observed_at`，不得与容器自身无 Git 观测结果混淆。
4. **安全与门禁不变量**：
   - **MUST NOT** 要求精简生产镜像安装 `git` CLI。
   - **MUST NOT** 要求向生产容器暴露宿主机 `.git`、私密凭据或扩大容器权限。
   - 本契约仅确保无 Git 运行态诚实表达，**MUST NOT** 降低依赖真实制品身份的正式发布与执行门禁（`UNVERIFIABLE_NO_GIT` 时 `release_gate_satisfied` 保持 `false`）。
