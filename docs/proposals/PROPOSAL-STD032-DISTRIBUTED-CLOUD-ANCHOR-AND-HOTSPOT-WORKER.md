---
document_id: "DOC-STD032-DISTRIBUTED-CLOUD-ANCHOR-PROPOSAL"
document_version: "1.1.0"
project_id: "ai-engineering-standards"
document_type: "TECHNICAL_DESIGN"
status: "CANDIDATE"
approval_status: "IN_REVIEW"
approval_scope: "OWNER_MANDATORY"
approval_evidence_ref: null
source_commit: null
applies_to_release: "v3.3.0-CANDIDATE"
last_updated: "2026-12-20"
supersedes: null
change_summary: "整合 Owner 2026-12-20 拓扑交接：解耦 PERSONAL_LOCAL 与 CLOUD_CONTROL_ANCHOR/STATELESS_WORKER，双 PC Local CPA 默认拓扑退役并切换 7x24 Cloud CPA（完整保留 v3.2.0-v3.2.2 历史事实），统一十进制 500,000,000 字节/天（400,000,000 预警）12 项热点计量不变量与 3-2-1 公钥加密备份隔离恢复 11 项不变量"
history_reference: "CHANGELOG.md"
primary_entrypoint: false
---

# Standards 架构演进提案：分布式云端控制锚点、多架构无状态算力节点与热点省流硬熔断契约（`Std-032`）

> **治理状态声明（`STD-034` / `STD-035`）**
> - **提案编号**：`TASK_ID=Std-032-DISTRIBUTED-CLOUD-ANCHOR-AND-HOTSPOT-WORKER-CONTRACT`
> - **当前状态**：跨工程五轨演进提案保持 `PROPOSED` / `CANDIDATE`（`approval_status: IN_REVIEW`；其中第一轨 Standards 通用规范与校验契约以仓库 [`VERSION`](../../VERSION) 与 [`standards.lock.json`](../../standards.lock.json) 锁定状态为准，第二至五轨下游 `oci-161` / `AI-Engineering-Hub` / `AI-KB` 现网切流仍待独立评审与 Owner 指令后实施，**当前生产现网仍运行单机本地闭环基线**）
> - **实施前冻结窗口**：在 5 轨协同实施完成并通过四场景全链路验收前，暂停生产新文档上传、正式知识问答与人工配置修改，确保切流快照 100% 零增量无损。

---

## 1. 背景与 Owner 拓扑交接资源台账（`OWNER_DECLARED_TOPOLOGY_HANDOFF` · 2026-12-18～12-20）

单机绑定模式无法同时满足以下真实个人工程场景：
1. **多终端不常开机且网络异构**：移动新主力机 `XFFHJ`（Win11 Pro / 24 核 / 32G RAM / RTX 4060 8G）多数时间处于**关机**或**手机热点计费网络**状态；短期办公主力机 `sxhz-xw`（Win11 / RTX 5060）未来将**重置回收并彻底停用**；老旧机 `win10-zpa`（Win10 / 单 C 盘）仅适合作为**零安装纯浏览器使用端**。
2. **多机双向同步关系型/向量/签名账本不可行**：跨 PC 双向同步 SQLite、MySQL、Elasticsearch 与 Vault Ed25519 签名哈希链必然引发主键冲突、向量索引损坏与审计链分叉。
3. **跨架构（Intel / AMD / ARM）长期演进需求**：算力终端涵盖 Intel、AMD 与 ARM64，重型 `amd64` 专属单机栈无法在异构终端间自由流转。

### 1.1 四台私网云节点与三台终端拓扑台账（Owner `2026-12-20` 交接实例事实，非 Standards CI 在线探针目标）

| 节点标识 | Tailscale IP | 实测架构与规格 | 实测可用存储 | 直连 RTT | 规划定位 |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`oci-161`** | `100.74.234.65` | `aarch64` Neoverse-N1 2C / **11 GiB RAM**（空余 >10 GiB） | **94 GB 可用** / 96 GB（原始卷 100 GiB） | `65 ms` | **24×7 唯一权威控制锚点 & 轻量混合检索库** |
| **`oci-168`** | `100.65.92.39` | `x86_64` AMD EPYC 2C / 951 MiB RAM + 2G Swap | **41 GB 可用** / 48 GB（原始卷 50 GiB） | `63 ms` | 私网 HTTPS 网关（Caddy）、主 DNS、Syncthing 中枢、**云内异地加密备份仓 A** |
| **`oci-140`** | `100.96.191.71` | `x86_64` AMD EPYC 2C / 951 MiB RAM + 2G Swap | **39 GB 可用** / 45 GB（原始卷 46.6 GiB） | `66 ms` | 备 DNS、AList/SMB、**云内异地加密备份仓 B** |
| **`pxx-213`** | `100.97.30.109` | `x86_64` AMD EPYC 2C / 952 MiB RAM | **34 GB 可用** / 45 GB | `233 ms` | 24×7 `Cloud CPA` 轻推理代理（`cpa.in.ecarx.eu.org`） |
| **`sxhz-xw`** | `100.101.128.87` | Win11 / RTX 5060 / 办公固定网 | `D:` 充裕 | 本地 | **短期主力无状态 GPU Worker（配一键安全退役脚本）** |
| **`XFFHJ`** | `100.75.196.68` | Win11 Pro / 24C / 32G / RTX 4060 8G | `D:` >320 GB 可用 | 热点/移动 | **弹性移动无状态 GPU Worker & 主开发机（默认热点保护）** |
| **`win10-zpa`** | `100.79.211.41` | Win10 / 单 `C:` 盘 | 低余量 | 私网 | **零后端纯浏览器 Web 使用端** |

### 1.2 零费用与 Oracle Always Free 容量硬红线（`ZERO_COST_INVARIANT`）

1. **严禁新建云端块存储卷**：主租户 `oci-161`（100 GiB）+ `oci-168`（50 GiB）+ `oci-140`（46.6 GiB）已占满 Oracle Always Free **200 GB 免费块存储总额度**；必须直接复用 `oci-161` 现有 **94 GB 空闲空间**，严禁创建任何会产生账单的卷或快照服务。
2. **不启用 Oracle Autonomous DB**：规避 Oracle SQL 方言迁移成本（现网 Hub 192 处 + AI-KB 66 处原生 `sqlite3` 调用）以及官方“7 天无连接自动停机 / 90 天停机永久删库”风险；直接在 `oci-161` 自建容器化控制面与本地数据库（SQLite + 轻量 `PostgreSQL 16 + pgvector + FTS`）。
3. **Ampere 内存保活与轻量算力平衡**：`oci-161` 常驻组件总 CPU 平时 `< 2%`；通过合理分配 `PostgreSQL shared_buffers`（约 `2.5 GiB`）使常驻内存稳定保持在 `23%～30%`（`> 20%`），在零算力浪费的前提下满足 Oracle Ampere A1 免闲置回收指标。

---

## 2. 拟增补跨工程核心契约条款（`STD-002` / `STD-003` / `STD-012` / `STD-032`）

### 2.1 云端唯一权威状态与无状态算力分离契约（`STD-002` 扩展）

1. **云端常驻层（`oci-161`，唯一权威状态锚点）**：
   - `AI-Engineering-Hub` 主控制面（模型目录、路由 `/api/model/select`、统一项目额度账本、编程网关、**分布式算力节点注册表 `Compute Worker Registry`**）；
   - `hub-vault-owner` 唯一权威 Vault（**继续严格仅监听 `oci-161` 本机回环 `127.0.0.1:8443` mTLS**，同机服务 `AI-Engineering-Hub`，彻底杜绝多机 Ed25519 审计哈希链分叉与公网/跨网密钥暴露）；
   - `AI-KB Control Center` 主业务控制面（权威 `aikb.sqlite3` 全部 34 张表 + 已纳管核心文档与派生件，`oci-161` 纳管资料设 **50 GB 告警 / 65 GB 硬阻断新大文件写入** 水位门禁）；
   - 跨架构轻量混合检索层（`PostgreSQL 16 + pgvector + FTS` + 同机 ARM64 CPU `qwen3-embedding:0.6b` 单句查询编码器），100% 兼容 `AI-KB` 既有 8 个检索/切块接口，确保**所有 PC 关机时**仍具备完整向量+关键词混合检索、资产浏览、人工审核与任务排单能力。
2. **分布式 PC 无状态算力层（Intel / AMD / ARM 通用 Worker）**：
   - 重存储（48 GB Ollama GGUF 模型权重、未纳管海量本地资料归档）与重算力（GPU 推理、多模态视觉理解、批量文档切片向量化、复杂 PDF 版面/OCR 解析）100% 保留在 PC 端；
   - 任意架构 PC 仅需 `Tailscale + 原生 Ollama + 轻量纯 Python hub-worker-agent` 即可接入，**禁止在 Worker PC 上保存独占业务权威状态**；
   - 无在线 Worker 时，重算力任务进入 `QUEUED_WAITING_FOR_WORKER` 持久化队列；在线 `STATELESS_WORKER` 通过 **短租约 + 心跳续租（`lease_ttl=60s`，心跳 `20s`）+ 租约围栏代次 + 本地 Outbox 幂等提交（`task_run_id` / `settlement_key`）** 认领并回传轻量化结果（KB 级文本/向量 JSON），休眠或热点熔断失联时由控制锚点安全回收重排，杜绝重复执行、重复扣费与悬挂死锁。
3. **双 PC `Local CPA` 默认拓扑退役与四层拓扑兼容（Owner `2026-12-20` 更新）**：
   - 在当前候选默认拓扑中，双 PC 上的 `cpa-local`（`18117`）默认退役（`desired_state: RETIRED`），统一由 7×24 `Cloud CPA`（当前实例 `https://cpa.in.ecarx.eu.org/v1`）提供常驻在线推理代理；PC 端 `Ollama`（`11434`）与无状态算力 Worker **不退役**；
   - 严格区分四层拓扑：① `v3.2.0`–`v3.2.2` 历史单机交接事实（`18117`/`18317`/`18318` 条款与证据永久保留不可删改）、② 单机/兼容拓扑迁移兼容（若兼容拓扑显式启用 `cpa-local`，仍归 Hub 独占并受单活跃 OAuth 租约保护）、③ 当前候选默认拓扑、④ 通用规范允许拓扑（不硬编码单一 URL 或云厂商为所有消费端唯一合法配置）。

### 2.2 手机热点与计费网络四重流量硬熔断契约（`HOTSPOT_TRAFFIC_GUARD`）

所有运行在终端 PC（尤其是移动笔记本 `XFFHJ`）上的 `hub-worker-agent` 与同步脚本 **MUST** 强制执行以下 Fail-Closed 流量护栏：

1. **无限流量网络白名单（`UNMETERED_SSID_ALLOWLIST`）**：
   - 物理有线以太网（非 USB 手机共享网卡）视为 `UNMETERED`；
   - Wi-Fi SSID（大小写不敏感）仅当命中以下 Owner 授权规则之一时，才具备 `UNMETERED` 候选资格：
     - 包含 `xiefeifeihu`
     - 包含 `zhoupa1188`
     - 精确等于 `301` 或 `301-5G`
     - 包含 `SXHZ`、`SXHZJF` 或 `圣翔`
   - 凡未命中上述规则的任意 Wi-Fi，**一律默认强制进入 `METERED_HOTSPOT`（热点省流保护模式）**。
2. **计费标志与手机热点网段一票否决（`HOTSPOT_VETO_OVERRIDES_SSID = true`）**：
   - **防撞名铁律**：为防止手机个人热点名称本身包含 `xiefeifeihu` 等关键字导致误放行，只要检测到以下任一特征，**无条件一票否决白名单，强制进入 `METERED_HOTSPOT` 模式**：
     - 操作系统将当前网络标记为按流量计费（Windows `NetworkCostType != Unrestricted` / `Roaming` / `ApproachingDataLimit`）；
     - 网卡类型为 USB NDIS/RNDIS 手机共享或蓝牙 PAN；
     - 本机默认网关/子网命中常见移动热点网段（iPhone `172.20.10.0/28`、Android `192.168.43.0/24` 与 `192.168.42.0/24`、Windows 移动热点 `192.168.137.0/24`），除非该连接同时命中已显式绑定的固定路由器网关 BSSID 白名单。
3. **`METERED_HOTSPOT` 模式下的动作禁令**：
   - **强制暂停（0 字节后台同步）**：立即挂起云端冷备镜像下载、Syncthing 文件夹同步、模型权重拉取、Docker 镜像更新及未显式确认的超阈值大文件/大附件（`> 256 KiB`）拉取与后台大文件同步（`0 B`）；
   - **仅放行轻控制与纯文本推理流**：仅允许心跳、任务认领及本地 GPU 推理后的纯文本/向量 JSON 回传；Hub 路由器感知节点的 `network_cost_mode=METERED_HOTSPOT` 后，优先将含大附件拉取的任务派发给 `UNMETERED` 节点或排队等待。
4. **单日十进制 `500 MB/天` 硬熔断（`HOTSPOT_DAILY_CAP_BYTES = 500,000,000`，80% 预警 `400,000,000`）**：
   - **候选期单位校准记录（`524,288,000 -> 500,000,000`）**：早期未发布草案曾暂用 `500 MiB = 524,288,000` 字节，现统一校准为十进制 SI **`500,000,000` 字节（`500 MB/天`）** 与 **`400,000,000` 字节（80% 预警）**（不改动任何历史已发布版本记录）；未知网络或风险遥测缺失一律保守进入 `METERED_HOTSPOT`；
   - 严格执行 `STD-032 §1.3.2` 十二项计量不变量：北京时间自然日（`UTC+8`）、`tx_bytes + rx_bytes` 双向累计、显式计量主体、在途预留与预估超额拒领、并发原子防双花、长连接/分块中途重检暂停落盘 `Outbox`、进程重启带摘要快照持久化恢复、负值/缺遥测/计数器回退/时钟回拨/跨零点翻日/网络模式切换 Fail-Closed 零误放行（严禁将负数截断为 0 放行），以及熔断后最小控制心跳与恢复边界；
   - 诚实职责边界：`tools/hotspot_traffic_guard.py` 为规范参考策略评估器，消费端计量执行器负责真实套接字采集与流控截断，不宣称“阈值停领 == 物理无线链路零字节超调”。

### 2.3 3-2-1 公钥加密备份、隔离恢复验证与临时主力机退役契约

1. **云内免 PC 流量 3-2-1 公钥加密热备与隔离恢复（满足 `STD-032 §1.3.2` 全部 11 项不变量）**：
   - 至少 **3 份副本**、跨至少 **2 类独立存储介质/宿主机故障域**、至少 **1 份异地副本**（如 `oci-161` 主库 + `oci-168` 与 `oci-140` 异机备份仓）并显式声明离线/隔离冷备策略；
   - `oci-161` 定时在线快照经 `zstd` 压缩后使用**受控接收方公钥（如 `age` X25519 / 非对称封装 `AES-256-GCM`）强加密**，记录密文 `SHA-256`、UTC 时间戳、备份范围与代码/Schema 恢复身份；**解密私钥仅由 Owner 本地/离线保管，严禁与备份无保护同机存放，云端备份作业零常驻解密私钥**；
   - **备份生成成功 `!=` 恢复验证通过**：必须通过独立隔离沙盒目录/库执行解密、摘要与数据库一致性恢复演练通过后，方可判定灾备恢复验证 `PASS`。
2. **PC 固定网机会性冷备拉取（严格服从热点护栏）**：
   - Worker PC 仅在经完整遥测核验处于 `UNMETERED` 网络时机会式拉取加密冷备镜像并校验哈希；`METERED_HOTSPOT` 模式下冷备拉取流量强制为 `0 B`。
3. **临时主力机（`sxhz-xw`）安全退役门禁（`decommission-pc.ps1`）**：
   - 重置回收任意 PC 前执行退役脚本，机器强制校验：① 四仓所有本地分支与 Worktree 无未推送提交、② 无未归档至云锚点的独有业务数据、③ 云内三副本最新备份哈希校验 `PASS`、④ 从 Hub 吊销该节点 Worker 身份令牌；全部通过后输出 `SAFE_TO_RESET_PC = PASS`。

---

## 3. 全面潜在风险复盘与闭环对策矩阵

| 编号 | 潜在风险点 | 触发场景 | 硬性工程对策（已纳入实施契约） |
| :---: | :--- | :--- | :--- |
| **R1** | **手机热点 SSID 撞名误放行** | 手机热点名含 `xiefeifeihu` 命中子串白名单 | **计费 API + 热点网关网段（`172.20.10.x` / `192.168.43.x` 等）+ USB RNDIS 一票否决**，优先于 SSID 白名单 |
| **R2** | **全 PC 关机时无法算提问向量** | 所有 GPU PC 关机，`win10-zpa` 发起语义检索 | `oci-161` 本地 ARM64 CPU 部署同哈希 `qwen3-embedding:0.6b`（仅 600 MB，单句查询 `< 150 ms`），强制校验 `model_digest + dim=1024` 一致性 |
| **R3** | **移动热点/电梯断网丢结果或重扣费** | 5G 抖动或退化走 Tailscale DERP 中继瞬断 | Worker 本地持久化 Outbox 暂存回包 + `task_run_id` / `settlement_key` 端到端幂等重试 |
| **R4** | **笔记本合盖休眠导致任务卡死** | `XFFHJ` 执行中途 Modern Standby 休眠 | 60s 短租约 + 20s 心跳续期；超时未续租由 `oci-161` 自动回收租约重新入队 |
| **R5** | **多 PC 共用 Local CPA OAuth 互踢** | 两台间歇在线 PC 同时刷新同一订阅 `refresh_token` | **当前候选默认拓扑退役双 PC `cpa-local`（切换为 7×24 Cloud CPA）**；兼容拓扑若显式启用仍强制 Hub 单活跃刷新租约锁，PC Worker 默认专注跑零费用 Ollama |
| **R6** | **`oci-161` 94 GB 磁盘写满或日志膨胀** | 容器日志或上传附件累积且不可新建云盘 | 全局 Docker `max-size=20m, max-file=3`；50 GB 告警 / 65 GB 硬拦截新大文件写入；本地仅留 2 份快照 |
| **R7** | **云主机意外宕机或厂商回收** | `oci-161` 故障或被回收 | Ampere 内存保持 `23%～30%` 保活 + `oci-168` / `oci-140` 6 小时加密双备份 + PC 冷备 + 10 分钟一键异机恢复脚本与 Caddy 秒级切流 |
| **R8** | **跨仓实施干扰现网稳定基线** | 5 仓改造期间影响现有服务 | 蓝绿灰度先行（`hub-next.in` / `kb-next.in` 全绿并通过 4 大场景实测后，最后一步才切 `hub.in` / `kb.in`，支持 5 秒切回） |

---

## 4. 五轨协同实施与切流验收门禁（供 `/teamwork` 或统一指令执行）

1. **Track 1（`Standards` · `Std-032`）**：正式修订 `STD-002 / 003 / 012 / 032` 条款与 JSON Schema，全量 413+ 单测全绿。
2. **Track 2（`oci-161` & `MyVPCNet`）**：部署 ARM64 Docker、2G Swap、`tailscale0` 防火墙、6 小时双异地加密热备（`oci-168` / `oci-140`）与 `oci-168` Caddy 灰度域名。
3. **Track 3（`AI-Engineering-Hub` · `HUB-042`）**：实现 `Compute Worker Registry`（含 `METERED_HOTSPOT` 路由感知与单活跃 Local CPA 锁），构建 `linux/arm64` 部署 `oci-161`，无损迁入 Hub 账本与回环 `hub-vault-owner`（`127.0.0.1:8443`）。
4. **Track 4（`AI-KB` · `AIKB-040`）**：部署 `oci-161` 轻量 `PostgreSQL 16 + pgvector + FTS` + CPU `qwen3-embedding:0.6b` 查询编码器，无损迁移现网 438 MB 知识切片与 `aikb.sqlite3`；实现 `QUEUED_WAITING_FOR_WORKER` 离线队列与 60s 租约回收。
5. **Track 5（跨平台 `hub-worker-agent`、`decommission-pc.ps1` 与四场景终验）**：
   - 场景 1：热点模拟测试（断言未知 Wi-Fi 及撞名热点网段 100% 触发 `METERED_HOTSPOT`，后台同步 `0 B`，累计达 `500 MB` 精确硬熔断）；
   - 场景 2：双 PC 全关机测试（断言从浏览器/纯 Web 端访问 `kb-next.in` / `hub-next.in` 混合检索、资产审阅、排单 100% 正常）；
   - 场景 3：单/双 PC 开机自动认领消化积压任务 + 合盖断连 60s 租约自动恢复测试；
   - 场景 4：从 `oci-168` 加密备份包异地一键恢复完整性演练；
   - 全部 `PASS` 后将 `hub.in.ecarx.eu.org` / `kb.in.ecarx.eu.org` 正式切流至 `oci-161` 并解除写入冻结。
