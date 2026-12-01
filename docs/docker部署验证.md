# Docker 部署验证（镜像与编排的实跑记录）

> 归属：M3 代旭（收尾清单第 6 条 / 原 P0-4「Docker 实跑、留存运行证据」）
> 代码：`backend/Dockerfile`、`docker-compose.yml`、`.dockerignore`、`scripts/docker_evidence.sh`
> 最后更新：2026-12-01

## 0. 当前状态一句话

**镜像与编排文件已就绪，但本机（Windows + 安全策略）不具备运行 Docker 的条件，"healthy 截图"尚未取得。**
因此本文档在取得实测记录之前，**不得**出现"可一键部署""已验证可运行"这类表述——这是硬规矩，见第 5 节。

## 1. 为什么本机跑不了（三条路全断，2026-11-30 / 12-01 两次确认）

| 尝试 | 结果 |
|---|---|
| `docker` | `command not found`（未装 Docker Desktop，也没有 docker-ce） |
| `podman` | `command not found` |
| `wsl.exe` | **PROGRAM BLOCKED BY SECURITY POLICY**（安全中心 → 命令安全 → 程序黑名单），而 Windows 版 Docker Desktop 必须靠 WSL2 或 Hyper-V 后端 |

结论：不是"没配好"，是这台机器上不存在任何能跑容器的后端。`docker build` / `compose up` 一次都没有真正执行过。

## 2. 之前做过的替代验证（能验的都验了）

跑不了引擎，就把"不依赖引擎就能判断对错"的部分逐个验掉（2026-11-30，记录在同目录外部的工作区文档里，结论摘要如下）：

- **镜像文件集合复刻**：按 `.dockerignore` 的规则在临时目录复刻镜像里会有的文件，在该结构里直接起 uvicorn ——`/ready` 200、`engine:real`、28/35/492；`/health` 200；`POST /api/v1/recommendations` 200 且落盘 `predictions.jsonl`。→ 说明 `parents[N]` 路径推算（现收敛为 `core/settings.py` 一处）在镜像的 `/app/backend` 结构下成立。
- **compose healthcheck**：那行一行式 Python 原样执行，`exit=0`。
- **Dockerfile 三条 COPY 源路径**：`backend/requirements.txt`、`backend/packages`、`backend/data` 全部存在（`backend/.env` 已加入 `.dockerignore`，不会进构建上下文）。
- **编排文件结构**：`docker-compose.yml` 可被 pyyaml 解析。
- **体积**：复刻后 `packages` 132K + `data` 100K ≈ 232K（不做排除时整拷 `backend/data` 是 49MB）。

这些能证明"文件没错、路径没错、探针逻辑没错"，但**不能**替代"镜像真的构建出来、容器真的 healthy"。

## 3. 一键取证（有 Docker 的机器，约 10 分钟）

```bash
# 仓库根目录
bash scripts/docker_evidence.sh --out docker-evidence.md
```

脚本会依次做：环境自检 → `docker compose up -d --build` → 等 healthcheck 变 healthy（最多 120 秒）→ 打印 `compose ps` 与镜像体积 → 检查镜像内数据集合规 → 打 `/ready`、`/health`、`/` → 发一次真实推荐并确认容器内 `predictions.jsonl` 落盘 → 8 条判据逐项打勾 → `compose down`。

退出码 0 表示 8 项全过；非 0 会指名是哪一项失败——那种情况下不要贴图，先看输出。

## 4. 四条人工判据（脚本之外，肉眼确认）

| # | 命令 | 期望 | 说明 |
|---|---|---|---|
| 1 | `docker compose up -d --build` | 构建完成，无 ERROR | 首次约 2–5 分钟（装 pandas/numpy 占大头） |
| 2 | `docker compose ps` | `STATUS` 列出现 **(healthy)** | 只出现 `Up` 不算，健康检查没通过就是 503 |
| 3 | `docker compose exec api ls -1 data/processed` | 恰好三个 csv | 多出 `job_postings.csv` 说明 `.dockerignore` 白名单漂了 |
| 4 | `curl -s http://127.0.0.1:8000/ready` | `{"status":"ready","engine":"real",...}`，`data` 里 28/35/492 | `engine` 若为 `stub` 说明跑的是桩数据 |

第 2 条是这一整条任务的核心：**`/ready` 200 比 `/health` 200 值钱得多**（`/health` 只说明进程活着，`/ready` 证明三表读得到、能干活）。

## 5. 拿到证据后，文档该怎么改

- **可以写**：「`docker compose up -d --build` 后 `/ready` 返回 200、healthcheck 为 healthy（截图见附）」——必须带日期与主机环境。
- **禁止写**：「一键部署」「开箱即用」「已验证生产可用」。本阶段的证据只覆盖"单机 compose 起得来"，不含反向代理、HTTPS、多副本、资源限额。
- 截图或脚本输出贴到本文档新增的「6. 实测记录」小节，并把第 0 节的"尚未取得"改成实际日期。

## 6. 实测记录

（待填。填之前请保持本节为空——留一个空节比留一段编的记录安全。）

## 7. 已登记的剩余风险

1. **容器内 `predictions.jsonl` 不持久**：没有挂卷，容器重建即丢。属配置/部署范畴（可用 `CAREEROS_DATA_DIR` 指到挂载卷解决），当前不影响验收。
2. **`.dockerignore` 的数据白名单靠人工同步**：M2 若将来改读 `job_postings.csv`，必须同步删掉对应排除项，否则容器里 `/ready` 直接 503。第 4 节第 3 条判据就是拦这个。
3. **镜像本身没有 `HEALTHCHECK` 指令**，健康检查只在 compose 里。单机 compose 够用；若以后上 K8s，要把探针写进 Deployment 而不是指望镜像自述。
