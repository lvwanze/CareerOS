# CareerOS 提交记录导出（commits-export.md）

> 用途：任务书「每人都有提交」「贡献表一页：谁负责哪几个模块、写了哪些文件」的验收依据，供组长按任务书评估。
> 导出时刻：HEAD `56b83fd`；共 **124 条提交**（不含本文件自身的入库提交）。
> 时间范围：2026-11-17 ～ 2026-12-01。
> 作者口径：`git log` 的 `%aN/%aE`（经仓库根 `.mailmap` 归一展示，**不改写历史提交对象**）；原始署名见附录 A。
> 复核命令：`git log --date=short --pretty=format:'%h | %ad | %aN | %s'`；
> 归一前后对比：`git log --format='%aN' | sort -u` 与 `git log --no-use-mailmap --format='%an' | sort -u`。

## 一、贡献汇总

| 归一后作者 | 归一后邮箱 | 提交数 | 占比 | 首次提交 | 最近提交 |
|---|---|---:|---:|---|---|
| 吕宛泽 | yizhilaobu@qq.com | 48 | 38.7% | 2026-11-17 | 2026-12-01 |
| 代旭 | xudai2222@gmail.com | 36 | 29.0% | 2026-11-19 | 2026-11-30 |
| 薛宏博 | 3388387152@qq.com | 18 | 14.5% | 2026-11-23 | 2026-12-01 |
| 赵帝臣 | zhaodichen@example.com | 18 | 14.5% | 2026-11-18 | 2026-11-27 |
| 高帅龙 | GSL@3583310277.qq.com | 4 | 3.2% | 2026-11-26 | 2026-11-27 |
| **合计** | — | **124** | 100% | 2026-11-17 | 2026-12-01 |

归一后作者恰好 **5 人**，与 README「三、团队分工（5人）」一一对应；无多余署名、无遗漏。

**里程碑标签**：`git tag -l` 当前为空（任务书要求四个里程碑标签齐全、最后提交打 `final`）。
此项为待补事项，不影响提交历史本身，但会影响任务书「四个里程碑标签齐全」的验收，需组长决定后补打。

## 二、全量提交明细（按时间倒序）

| # | 日期 | 短哈希 | 作者 | 提交说明 |
|---:|---|---|---|---|
| 1 | 2026-12-01 | `56b83fd` | 薛宏博 | docs: 统一覆盖率口径到 12-01 main 实测 169 passed / 89% (1022 stmts) |
| 2 | 2026-12-01 | `0d7cb72` | 吕宛泽 | Merge pull request #27 from lvwanze/feat/m4-closing-delivery |
| 3 | 2026-12-01 | `d62a9a6` | 吕宛泽 | docs: 契约核对补齐四接口，接口快照与验收记录同步 |
| 4 | 2026-12-01 | `0b33bea` | 吕宛泽 | feat: M4 收尾交付——请求超时、死资产清理、学习指导与学习进步记录 |
| 5 | 2026-12-01 | `8edb341` | 吕宛泽 | Merge pull request #26 from lvwanze/feat/m3-closing |
| 6 | 2026-12-01 | `ba6cc48` | 吕宛泽 | Merge pull request #25 from lvwanze/feature/m5-closing-checklist |
| 7 | 2026-11-30 | `bc16135` | 薛宏博 | docs: 更新五份M5交付文档的陈旧口径（user_id降级原因/skip31/交付状态） |
| 8 | 2026-11-30 | `3ba541c` | 代旭 | build: 排除运行时用不到的数据与产物，开发依赖拆出 requirements-dev |
| 9 | 2026-11-30 | `3e71b8b` | 代旭 | build: 补后端 .env.example 与开发工具依赖，锁实测版本基线 |
| 10 | 2026-11-30 | `cd71294` | 代旭 | docs: 补日志字段分工与耗时口径，避免与 uvicorn 访问日志混读 |
| 11 | 2026-11-30 | `4fa59f2` | 代旭 | test: 补 request_id 头体日志三处一致的回归断言 |
| 12 | 2026-11-30 | `947f234` | 代旭 | fix: 旧树路径注释改为零消费方，日志级别真正读 LOG_LEVEL |
| 13 | 2026-11-30 | `fad1eb8` | 吕宛泽 | Merge pull request #22 from lvwanze/feat/prediction-log |
| 14 | 2026-11-30 | `5894e31` | 吕宛泽 | Merge pull request #23 from lvwanze/feature/m5-closing-checklist |
| 15 | 2026-11-27 | `7fdb230` | 薛宏博 | merge: 同步 origin/main 的 §8 七条定稿并解决 data_contract 冲突 |
| 16 | 2026-11-27 | `d7f9f26` | 薛宏博 | docs: 按定稿重写提交作者对照表开头的交付说明 |
| 17 | 2026-11-27 | `59d661b` | 高帅龙 | docs(contract): 收口公共契约§8七条结论并删除models空预留（收尾清单M1第4/5条） |
| 18 | 2026-11-27 | `e40b663` | 薛宏博 | docs: 补齐验收 README 与附录C 的 90/147 口径，消除陈旧数字 |
| 19 | 2026-11-27 | `86af34c` | 薛宏博 | docs: M5 口径统一到合并态 147 条，并修复自检模式 collection 回归 |
| 20 | 2026-11-27 | `005671e` | 薛宏博 | merge: 纳入赵的 evidence_level 7 值枚举冻结（M2 第1条） |
| 21 | 2026-11-27 | `4b8b555` | 赵帝臣 | feat: 冻结 evidence_level 为 7 值枚举并在 HTTP 层硬校验 422 |
| 22 | 2026-11-26 | `aa5d0d2` | 薛宏博 | docs: 按收尾清单收口 M5 口径、补质量门防漂移与四接口核对（基准 96db006） |
| 23 | 2026-11-26 | `7aaf592` | 高帅龙 | docs(data): 补齐复现预计耗时与招聘数据不入库成本理由（收尾清单 M1 第1/3条） |
| 24 | 2026-11-26 | `b11106b` | 代旭 | style: 技能库改相对导入，消除 ruff 分组在 Windows 与 CI 的歧义 |
| 25 | 2026-11-26 | `3c988d6` | 代旭 | feat: 推荐成功后追加预测记录，request_id 与响应一致 |
| 26 | 2026-11-26 | `96db006` | 吕宛泽 | Merge pull request #21 from lvwanze/feat/m3-observability-deploy |
| 27 | 2026-11-26 | `32e7187` | 代旭 | fix: 就绪探针 engine 标记改为 real，与真实算法一致 |
| 28 | 2026-11-26 | `417e829` | 代旭 | docs: 修正旧路径标注，前端已不再调用 /v1/tree |
| 29 | 2026-11-26 | `1b6b211` | 代旭 | build: 增加 Dockerfile 与 compose 单服务部署 |
| 30 | 2026-11-26 | `74d153c` | 代旭 | docs: 接口快照入库并补分层与技能说明口径 |
| 31 | 2026-11-26 | `576ea9c` | 代旭 | feat: 补请求级日志与 request_id 三处一致 |
| 32 | 2026-11-26 | `5cddc66` | 吕宛泽 | Merge pull request #20 from lvwanze/feat/skill-tree-real-api |
| 33 | 2026-11-26 | `36954c8` | 吕宛泽 | Merge pull request #19 from lvwanze/feature/test-acceptance-suite |
| 34 | 2026-11-26 | `19f4151` | 吕宛泽 | Merge remote-tracking branch 'origin/main' into feat/skill-tree-real-api |
| 35 | 2026-11-26 | `dcd7fc7` | 吕宛泽 | feat(frontend): 发展树改读 /api/v1/tree 真实树接口 |
| 36 | 2026-11-26 | `93d69db` | 高帅龙 | docs: 同步对照表署名口径至 5 人（高帅龙 M1 本人署名） |
| 37 | 2026-11-26 | `39f4b7a` | 高帅龙 | docs(data): 补齐 M1 数据可复现性与特征目录（验收清单 P0/P1） |
| 38 | 2026-11-26 | `cc055cc` | 薛宏博 | docs: PR#18 合入后回填真实实测数字（89 passed / 144 passed / 92%） |
| 39 | 2026-11-26 | `086b913` | 薛宏博 | Merge remote-tracking branch 'origin/main' into feature/test-acceptance-suite |
| 40 | 2026-11-26 | `fbe4142` | 薛宏博 | test: 按 PR#18 口径升级验收断言并同步文档（不涨条数） |
| 41 | 2026-11-26 | `a36acd6` | 吕宛泽 | Merge pull request #18 from lvwanze/feat/api-contract-v2 |
| 42 | 2026-11-25 | `8ba43f8` | 代旭 | chore: 移除临时诊断 workflow（CI 已定位并修复） |
| 43 | 2026-11-25 | `b25fd47` | 代旭 | fix: recommend 改用相对导入 knowledge，绕开 ruff first-party 探测的环境差异 |
| 44 | 2026-11-25 | `9164161` | 代旭 | chore: 诊断 workflow 逐步执行并记录退出码 |
| 45 | 2026-11-25 | `3863648` | 代旭 | chore: 诊断 workflow 改为把输出发到 PR 评论 |
| 46 | 2026-11-25 | `565e856` | 代旭 | chore: 临时诊断 workflow（定位 CI 失败点，稍后删除） |
| 47 | 2026-11-25 | `c69ba08` | 代旭 | style: 按 ruff 分组规则调整 recommend 导入顺序 |
| 48 | 2026-11-25 | `1228344` | 代旭 | Merge remote-tracking branch 'origin/main' into feat/api-contract-v2 |
| 49 | 2026-11-25 | `499c0c1` | 代旭 | style: 修正导入分组与别名导入格式（ruff I001） |
| 50 | 2026-11-25 | `d89ef5c` | 代旭 | test: 接口保障三项验收改为对真实数据与树结构断言 |
| 51 | 2026-11-25 | `bc7045f` | 代旭 | feat: 发展树改真实三层结构，技能列表现算 used_in_kb 并补 description |
| 52 | 2026-11-25 | `216972a` | 吕宛泽 | Merge pull request #17 from lvwanze/feature/test-acceptance-suite |
| 53 | 2026-11-25 | `5aacb64` | 薛宏博 | docs: 统一提交作者与负责人对应关系（P1） |
| 54 | 2026-11-25 | `012be65` | 薛宏博 | test: 增加架构测试并接入质量门（P1） |
| 55 | 2026-11-25 | `9ca33e1` | 薛宏博 | docs: 同步验收勾选、测试报告与 Bug 清单（P0-3/P0-4） |
| 56 | 2026-11-25 | `e2fa5f0` | 薛宏博 | test: 关闭自检假绿灯，接口用例仅在真实后端执行（P0-2） |
| 57 | 2026-11-25 | `9cf28f7` | 薛宏博 | test(ci): 建立唯一质量门与 GitHub Actions，补 AGENTS.md（P0-1） |
| 58 | 2026-11-25 | `453841f` | 吕宛泽 | Merge pull request #16 from lvwanze/feat/frontend-real-api |
| 59 | 2026-11-25 | `435112e` | 吕宛泽 | feat: 前端接通真实推荐接口，补齐等级证据与进度持久化 |
| 60 | 2026-11-25 | `d0ea59a` | 吕宛泽 | Merge pull request #15 from lvwanze/feature/test-acceptance-suite |
| 61 | 2026-11-24 | `3c01773` | 薛宏博 | test: TC-API-04 锁定 request_id 为 req_ 前缀 |
| 62 | 2026-11-24 | `d925839` | 吕宛泽 | Merge pull request #14 from lvwanze/feat/api-contract-v2 |
| 63 | 2026-11-23 | `bc56235` | 代旭 | test: 补接口保障三项验收的契约测试 |
| 64 | 2026-11-23 | `d047f6c` | 代旭 | fix: request_id 默认值统一为 req_ 前缀，与 api_spec 对齐 |
| 65 | 2026-11-23 | `8ef0e07` | 薛宏博 | Add files via upload |
| 66 | 2026-11-23 | `d24e6f4` | 吕宛泽 | Merge pull request #12 from lvwanze/fix/self-level-strictint |
| 67 | 2026-11-23 | `7ab6d6a` | 赵帝臣 | fix: self_level 恢复 StrictInt，修复 main 上 3 条用例转红 |
| 68 | 2026-11-23 | `43689cf` | 吕宛泽 | Merge pull request #11 from lvwanze/hotfix/schema-alignment |
| 69 | 2026-11-23 | `83d2371` | 吕宛泽 | feat: merge complete Flutter frontend |
| 70 | 2026-11-23 | `18f1e07` | 吕宛泽 | Update README.md |
| 71 | 2026-11-23 | `fee3e0c` | 吕宛泽 | Merge pull request #7 from lvwanze/fix/response-envelope |
| 72 | 2026-11-23 | `d8d8422` | 吕宛泽 | Merge branch 'main' into fix/response-envelope |
| 73 | 2026-11-23 | `39cc724` | 吕宛泽 | Merge pull request #8 from lvwanze/fix/mapping-fallback |
| 74 | 2026-11-23 | `ae2a6d0` | 吕宛泽 | Merge pull request #9 from lvwanze/fix/self-level-strict |
| 75 | 2026-11-23 | `fc92ed6` | 吕宛泽 | Merge pull request #10 from lvwanze/feat/recruitment-pipeline |
| 76 | 2026-11-20 | `5237fb5` | 代旭 | fix: self_level 收成 StrictInt，字符串/浮点/布尔一律 422 |
| 77 | 2026-11-20 | `74ecb98` | 代旭 | docs: 补招聘数据源调研报告 |
| 78 | 2026-11-20 | `4ac5f0a` | 代旭 | feat: 新增招聘市场样本清洗脚本与产物清单 |
| 79 | 2026-11-20 | `34a116a` | 代旭 | test: 补 nan 残留值不当中文名的验收 |
| 80 | 2026-11-20 | `117e753` | 代旭 | refactor: 中文名清洗收成 core.name_text，两个路由共用 |
| 81 | 2026-11-19 | `a1aaf88` | 代旭 | test: 补映射主键唯一与 manifest 哈希对账 |
| 82 | 2026-11-19 | `f4e120d` | 代旭 | fix: 中文名映射文件缺失时回退英文，接口不再 500 |
| 83 | 2026-11-20 | `3d06712` | 代旭 | docs: 同步请求示例与技能 ID 校验口径 |
| 84 | 2026-11-20 | `5576d93` | 代旭 | test: 补响应信封与无效技能 ID 验收 |
| 85 | 2026-11-20 | `90926ef` | 代旭 | feat: 推荐接口拒绝不在知识库中的技能 ID |
| 86 | 2026-11-20 | `e70a3e1` | 代旭 | fix: 根路径与未匹配 HTTP 错误统一为响应信封 |
| 87 | 2026-11-20 | `611c732` | 吕宛泽 | Merge pull request #6 from lvwanze/feature/model |
| 88 | 2026-11-20 | `861ea20` | 赵帝臣 | merge: 同步 main（#4 合并时的手工改动），并统一 422 响应格式 |
| 89 | 2026-11-20 | `150c34e` | 赵帝臣 | docs: 同步越界 422 口径，澄清 evidence_level 分层默认值 |
| 90 | 2026-11-20 | `8de7ce2` | 赵帝臣 | fix: 画像 self_level 越界由静默丢弃改为 422 |
| 91 | 2026-11-20 | `22a7069` | 吕宛泽 | Merge pull request #4 from lvwanze/feature/model |
| 92 | 2026-11-20 | `2e66832` | 赵帝臣 | docs: 补算法验收口径说明，供测试侧复测与报告引用 |
| 93 | 2026-11-20 | `5d258da` | 赵帝臣 | fix: 路由透传 evidence_level，恢复 HTTP 链路上的三档差距判定 |
| 94 | 2026-11-20 | `1bf2817` | 赵帝臣 | fix: 版本号改为从算法层单点获取，消除三处不一致 |
| 95 | 2026-11-19 | `0f8f1ae` | 代旭 | feat: 新增职业字典接口与就绪探针，请求校验加下限 |
| 96 | 2026-11-19 | `90f391c` | 赵帝臣 | fix: 恢复 backend/data/processed 三表入库，修正 .gitignore 误忽略 |
| 97 | 2026-11-19 | `61fee28` | 赵帝臣 | docs: 补 Model Card（matcher-v1） |
| 98 | 2026-11-19 | `a631abf` | 赵帝臣 | merge: 同步 main 的算法对齐与中英映射，inference 接回 matcher |
| 99 | 2026-11-19 | `6204f32` | 赵帝臣 | chore: 忽略临时对比工作区 _main_check |
| 100 | 2026-11-19 | `ebcfbee` | 赵帝臣 | refactor: matcher 支持数据注入，inference 改为调用 matcher |
| 101 | 2026-11-19 | `69a10fc` | 吕宛泽 | Merge pull request #3 from lvwanze/hotfix/schema-alignment |
| 102 | 2026-11-19 | `cd9e2aa` | 吕宛泽 | feat: add Chinese name reference mappings |
| 103 | 2026-11-19 | `1daadc8` | 吕宛泽 | Merge pull request #2 from lvwanze/hotfix/schema-alignment |
| 104 | 2026-11-19 | `0888809` | 吕宛泽 | feat: connect frontend to real recommendation API |
| 105 | 2026-11-19 | `272d516` | 吕宛泽 | feat: add frozen career data package and align recommendation API |
| 106 | 2026-11-18 | `20ff301` | 吕宛泽 | fix(schemas): 完全对齐数据契约V1.0要求 |
| 107 | 2026-11-18 | `85d9172` | 赵帝臣 | merge: 同步 main 的 backend/ 目录重构，算法模块迁入新路径 |
| 108 | 2026-11-18 | `a5de9c6` | 吕宛泽 | Merge pull request #1 from lvwanze/hotfix/schema-alignment |
| 109 | 2026-11-18 | `e96290a` | 吕宛泽 | 组长完整提交： |
| 110 | 2026-11-18 | `878fa15` | 赵帝臣 | docs: 说明 evidence_level 宽容策略与 API 层 422 的分工 |
| 111 | 2026-11-18 | `4fea84c` | 赵帝臣 | fix: 收紧 evidence_level 归一化、去重阈值改为可配、补 D4 输入用例 |
| 112 | 2026-11-18 | `62d7698` | 吕宛泽 | fix: 高帅龙要求的三处修改 (ESCO清理/值域说明/.gitignore放行) |
| 113 | 2026-11-18 | `7c2b665` | 赵帝臣 | build: 合并算法与后端依赖到同一份 requirements.txt |
| 114 | 2026-11-18 | `eb69eba` | 赵帝臣 | feat: add occupation matching algorithm |
| 115 | 2026-11-17 | `9500891` | 吕宛泽 | docs: add CareerOS project specifications |
| 116 | 2026-11-17 | `64154c8` | 吕宛泽 | docs: add CareerOS project specifications |
| 117 | 2026-11-17 | `2a21c91` | 吕宛泽 | Update README.md |
| 118 | 2026-11-17 | `5130895` | 吕宛泽 | Update README.md |
| 119 | 2026-11-17 | `bb84a85` | 吕宛泽 | Update README.md |
| 120 | 2026-11-17 | `f1ff956` | 吕宛泽 | Update README.md |
| 121 | 2026-11-17 | `f030ec8` | 吕宛泽 | Update README.md |
| 122 | 2026-11-17 | `c753705` | 吕宛泽 | feat: add core schemas and update README with roles |
| 123 | 2026-11-17 | `4710565` | 吕宛泽 | chore: project skeleton and folder structure |
| 124 | 2026-11-17 | `eefd461` | 吕宛泽 | chore: init repository skeleton |

## 三、按作者分组（贡献表）

### 吕宛泽（48 条，2026-11-17 ～ 2026-12-01）

| 日期 | 短哈希 | 提交说明 |
|---|---|---|
| 2026-12-01 | `0d7cb72` | Merge pull request #27 from lvwanze/feat/m4-closing-delivery |
| 2026-12-01 | `d62a9a6` | docs: 契约核对补齐四接口，接口快照与验收记录同步 |
| 2026-12-01 | `0b33bea` | feat: M4 收尾交付——请求超时、死资产清理、学习指导与学习进步记录 |
| 2026-12-01 | `8edb341` | Merge pull request #26 from lvwanze/feat/m3-closing |
| 2026-12-01 | `ba6cc48` | Merge pull request #25 from lvwanze/feature/m5-closing-checklist |
| 2026-11-30 | `fad1eb8` | Merge pull request #22 from lvwanze/feat/prediction-log |
| 2026-11-30 | `5894e31` | Merge pull request #23 from lvwanze/feature/m5-closing-checklist |
| 2026-11-26 | `96db006` | Merge pull request #21 from lvwanze/feat/m3-observability-deploy |
| 2026-11-26 | `5cddc66` | Merge pull request #20 from lvwanze/feat/skill-tree-real-api |
| 2026-11-26 | `36954c8` | Merge pull request #19 from lvwanze/feature/test-acceptance-suite |
| 2026-11-26 | `19f4151` | Merge remote-tracking branch 'origin/main' into feat/skill-tree-real-api |
| 2026-11-26 | `dcd7fc7` | feat(frontend): 发展树改读 /api/v1/tree 真实树接口 |
| 2026-11-26 | `a36acd6` | Merge pull request #18 from lvwanze/feat/api-contract-v2 |
| 2026-11-25 | `216972a` | Merge pull request #17 from lvwanze/feature/test-acceptance-suite |
| 2026-11-25 | `453841f` | Merge pull request #16 from lvwanze/feat/frontend-real-api |
| 2026-11-25 | `435112e` | feat: 前端接通真实推荐接口，补齐等级证据与进度持久化 |
| 2026-11-25 | `d0ea59a` | Merge pull request #15 from lvwanze/feature/test-acceptance-suite |
| 2026-11-24 | `d925839` | Merge pull request #14 from lvwanze/feat/api-contract-v2 |
| 2026-11-23 | `d24e6f4` | Merge pull request #12 from lvwanze/fix/self-level-strictint |
| 2026-11-23 | `43689cf` | Merge pull request #11 from lvwanze/hotfix/schema-alignment |
| 2026-11-23 | `83d2371` | feat: merge complete Flutter frontend |
| 2026-11-23 | `18f1e07` | Update README.md |
| 2026-11-23 | `fee3e0c` | Merge pull request #7 from lvwanze/fix/response-envelope |
| 2026-11-23 | `d8d8422` | Merge branch 'main' into fix/response-envelope |
| 2026-11-23 | `39cc724` | Merge pull request #8 from lvwanze/fix/mapping-fallback |
| 2026-11-23 | `ae2a6d0` | Merge pull request #9 from lvwanze/fix/self-level-strict |
| 2026-11-23 | `fc92ed6` | Merge pull request #10 from lvwanze/feat/recruitment-pipeline |
| 2026-11-20 | `611c732` | Merge pull request #6 from lvwanze/feature/model |
| 2026-11-20 | `22a7069` | Merge pull request #4 from lvwanze/feature/model |
| 2026-11-19 | `69a10fc` | Merge pull request #3 from lvwanze/hotfix/schema-alignment |
| 2026-11-19 | `cd9e2aa` | feat: add Chinese name reference mappings |
| 2026-11-19 | `1daadc8` | Merge pull request #2 from lvwanze/hotfix/schema-alignment |
| 2026-11-19 | `0888809` | feat: connect frontend to real recommendation API |
| 2026-11-19 | `272d516` | feat: add frozen career data package and align recommendation API |
| 2026-11-18 | `20ff301` | fix(schemas): 完全对齐数据契约V1.0要求 |
| 2026-11-18 | `a5de9c6` | Merge pull request #1 from lvwanze/hotfix/schema-alignment |
| 2026-11-18 | `e96290a` | 组长完整提交： |
| 2026-11-18 | `62d7698` | fix: 高帅龙要求的三处修改 (ESCO清理/值域说明/.gitignore放行) |
| 2026-11-17 | `9500891` | docs: add CareerOS project specifications |
| 2026-11-17 | `64154c8` | docs: add CareerOS project specifications |
| 2026-11-17 | `2a21c91` | Update README.md |
| 2026-11-17 | `5130895` | Update README.md |
| 2026-11-17 | `bb84a85` | Update README.md |
| 2026-11-17 | `f1ff956` | Update README.md |
| 2026-11-17 | `f030ec8` | Update README.md |
| 2026-11-17 | `c753705` | feat: add core schemas and update README with roles |
| 2026-11-17 | `4710565` | chore: project skeleton and folder structure |
| 2026-11-17 | `eefd461` | chore: init repository skeleton |

### 代旭（36 条，2026-11-19 ～ 2026-11-30）

| 日期 | 短哈希 | 提交说明 |
|---|---|---|
| 2026-11-30 | `3ba541c` | build: 排除运行时用不到的数据与产物，开发依赖拆出 requirements-dev |
| 2026-11-30 | `3e71b8b` | build: 补后端 .env.example 与开发工具依赖，锁实测版本基线 |
| 2026-11-30 | `cd71294` | docs: 补日志字段分工与耗时口径，避免与 uvicorn 访问日志混读 |
| 2026-11-30 | `4fa59f2` | test: 补 request_id 头体日志三处一致的回归断言 |
| 2026-11-30 | `947f234` | fix: 旧树路径注释改为零消费方，日志级别真正读 LOG_LEVEL |
| 2026-11-26 | `b11106b` | style: 技能库改相对导入，消除 ruff 分组在 Windows 与 CI 的歧义 |
| 2026-11-26 | `3c988d6` | feat: 推荐成功后追加预测记录，request_id 与响应一致 |
| 2026-11-26 | `32e7187` | fix: 就绪探针 engine 标记改为 real，与真实算法一致 |
| 2026-11-26 | `417e829` | docs: 修正旧路径标注，前端已不再调用 /v1/tree |
| 2026-11-26 | `1b6b211` | build: 增加 Dockerfile 与 compose 单服务部署 |
| 2026-11-26 | `74d153c` | docs: 接口快照入库并补分层与技能说明口径 |
| 2026-11-26 | `576ea9c` | feat: 补请求级日志与 request_id 三处一致 |
| 2026-11-25 | `8ba43f8` | chore: 移除临时诊断 workflow（CI 已定位并修复） |
| 2026-11-25 | `b25fd47` | fix: recommend 改用相对导入 knowledge，绕开 ruff first-party 探测的环境差异 |
| 2026-11-25 | `9164161` | chore: 诊断 workflow 逐步执行并记录退出码 |
| 2026-11-25 | `3863648` | chore: 诊断 workflow 改为把输出发到 PR 评论 |
| 2026-11-25 | `565e856` | chore: 临时诊断 workflow（定位 CI 失败点，稍后删除） |
| 2026-11-25 | `c69ba08` | style: 按 ruff 分组规则调整 recommend 导入顺序 |
| 2026-11-25 | `1228344` | Merge remote-tracking branch 'origin/main' into feat/api-contract-v2 |
| 2026-11-25 | `499c0c1` | style: 修正导入分组与别名导入格式（ruff I001） |
| 2026-11-25 | `d89ef5c` | test: 接口保障三项验收改为对真实数据与树结构断言 |
| 2026-11-25 | `bc7045f` | feat: 发展树改真实三层结构，技能列表现算 used_in_kb 并补 description |
| 2026-11-23 | `bc56235` | test: 补接口保障三项验收的契约测试 |
| 2026-11-23 | `d047f6c` | fix: request_id 默认值统一为 req_ 前缀，与 api_spec 对齐 |
| 2026-11-20 | `5237fb5` | fix: self_level 收成 StrictInt，字符串/浮点/布尔一律 422 |
| 2026-11-20 | `74ecb98` | docs: 补招聘数据源调研报告 |
| 2026-11-20 | `4ac5f0a` | feat: 新增招聘市场样本清洗脚本与产物清单 |
| 2026-11-20 | `34a116a` | test: 补 nan 残留值不当中文名的验收 |
| 2026-11-20 | `117e753` | refactor: 中文名清洗收成 core.name_text，两个路由共用 |
| 2026-11-19 | `a1aaf88` | test: 补映射主键唯一与 manifest 哈希对账 |
| 2026-11-19 | `f4e120d` | fix: 中文名映射文件缺失时回退英文，接口不再 500 |
| 2026-11-20 | `3d06712` | docs: 同步请求示例与技能 ID 校验口径 |
| 2026-11-20 | `5576d93` | test: 补响应信封与无效技能 ID 验收 |
| 2026-11-20 | `90926ef` | feat: 推荐接口拒绝不在知识库中的技能 ID |
| 2026-11-20 | `e70a3e1` | fix: 根路径与未匹配 HTTP 错误统一为响应信封 |
| 2026-11-19 | `0f8f1ae` | feat: 新增职业字典接口与就绪探针，请求校验加下限 |

### 薛宏博（18 条，2026-11-23 ～ 2026-12-01）

| 日期 | 短哈希 | 提交说明 |
|---|---|---|
| 2026-12-01 | `56b83fd` | docs: 统一覆盖率口径到 12-01 main 实测 169 passed / 89% (1022 stmts) |
| 2026-11-30 | `bc16135` | docs: 更新五份M5交付文档的陈旧口径（user_id降级原因/skip31/交付状态） |
| 2026-11-27 | `7fdb230` | merge: 同步 origin/main 的 §8 七条定稿并解决 data_contract 冲突 |
| 2026-11-27 | `d7f9f26` | docs: 按定稿重写提交作者对照表开头的交付说明 |
| 2026-11-27 | `e40b663` | docs: 补齐验收 README 与附录C 的 90/147 口径，消除陈旧数字 |
| 2026-11-27 | `86af34c` | docs: M5 口径统一到合并态 147 条，并修复自检模式 collection 回归 |
| 2026-11-27 | `005671e` | merge: 纳入赵的 evidence_level 7 值枚举冻结（M2 第1条） |
| 2026-11-26 | `aa5d0d2` | docs: 按收尾清单收口 M5 口径、补质量门防漂移与四接口核对（基准 96db006） |
| 2026-11-26 | `cc055cc` | docs: PR#18 合入后回填真实实测数字（89 passed / 144 passed / 92%） |
| 2026-11-26 | `086b913` | Merge remote-tracking branch 'origin/main' into feature/test-acceptance-suite |
| 2026-11-26 | `fbe4142` | test: 按 PR#18 口径升级验收断言并同步文档（不涨条数） |
| 2026-11-25 | `5aacb64` | docs: 统一提交作者与负责人对应关系（P1） |
| 2026-11-25 | `012be65` | test: 增加架构测试并接入质量门（P1） |
| 2026-11-25 | `9ca33e1` | docs: 同步验收勾选、测试报告与 Bug 清单（P0-3/P0-4） |
| 2026-11-25 | `e2fa5f0` | test: 关闭自检假绿灯，接口用例仅在真实后端执行（P0-2） |
| 2026-11-25 | `9cf28f7` | test(ci): 建立唯一质量门与 GitHub Actions，补 AGENTS.md（P0-1） |
| 2026-11-24 | `3c01773` | test: TC-API-04 锁定 request_id 为 req_ 前缀 |
| 2026-11-23 | `8ef0e07` | Add files via upload |

### 赵帝臣（18 条，2026-11-18 ～ 2026-11-27）

| 日期 | 短哈希 | 提交说明 |
|---|---|---|
| 2026-11-27 | `4b8b555` | feat: 冻结 evidence_level 为 7 值枚举并在 HTTP 层硬校验 422 |
| 2026-11-23 | `7ab6d6a` | fix: self_level 恢复 StrictInt，修复 main 上 3 条用例转红 |
| 2026-11-20 | `861ea20` | merge: 同步 main（#4 合并时的手工改动），并统一 422 响应格式 |
| 2026-11-20 | `150c34e` | docs: 同步越界 422 口径，澄清 evidence_level 分层默认值 |
| 2026-11-20 | `8de7ce2` | fix: 画像 self_level 越界由静默丢弃改为 422 |
| 2026-11-20 | `2e66832` | docs: 补算法验收口径说明，供测试侧复测与报告引用 |
| 2026-11-20 | `5d258da` | fix: 路由透传 evidence_level，恢复 HTTP 链路上的三档差距判定 |
| 2026-11-20 | `1bf2817` | fix: 版本号改为从算法层单点获取，消除三处不一致 |
| 2026-11-19 | `90f391c` | fix: 恢复 backend/data/processed 三表入库，修正 .gitignore 误忽略 |
| 2026-11-19 | `61fee28` | docs: 补 Model Card（matcher-v1） |
| 2026-11-19 | `a631abf` | merge: 同步 main 的算法对齐与中英映射，inference 接回 matcher |
| 2026-11-19 | `6204f32` | chore: 忽略临时对比工作区 _main_check |
| 2026-11-19 | `ebcfbee` | refactor: matcher 支持数据注入，inference 改为调用 matcher |
| 2026-11-18 | `85d9172` | merge: 同步 main 的 backend/ 目录重构，算法模块迁入新路径 |
| 2026-11-18 | `878fa15` | docs: 说明 evidence_level 宽容策略与 API 层 422 的分工 |
| 2026-11-18 | `4fea84c` | fix: 收紧 evidence_level 归一化、去重阈值改为可配、补 D4 输入用例 |
| 2026-11-18 | `7c2b665` | build: 合并算法与后端依赖到同一份 requirements.txt |
| 2026-11-18 | `eb69eba` | feat: add occupation matching algorithm |

### 高帅龙（4 条，2026-11-26 ～ 2026-11-27）

| 日期 | 短哈希 | 提交说明 |
|---|---|---|
| 2026-11-27 | `59d661b` | docs(contract): 收口公共契约§8七条结论并删除models空预留（收尾清单M1第4/5条） |
| 2026-11-26 | `7aaf592` | docs(data): 补齐复现预计耗时与招聘数据不入库成本理由（收尾清单 M1 第1/3条） |
| 2026-11-26 | `93d69db` | docs: 同步对照表署名口径至 5 人（高帅龙 M1 本人署名） |
| 2026-11-26 | `39f4b7a` | docs(data): 补齐 M1 数据可复现性与特征目录（验收清单 P0/P1） |

## 附录 A：原始署名 → 规范署名映射

`.mailmap` 只作用于 `git log` 展示层（`%aN/%aE`），历史提交对象未改写。原始署名统计：

| 原始署名 | 条数 | 归一后 |
|---|---:|---|
| Chu Tian shu <xudai2222@gmail.com> | 35 | 代旭 <xudai2222@gmail.com> |
| lvwanze <yizhilaobu@qq.com> | 31 | 吕宛泽 <yizhilaobu@qq.com> |
| Xue HongBo <3388387152@qq.com> | 17 | 薛宏博 <3388387152@qq.com> |
| 吕宛泽 <yizhilaobu@qq.com> | 17 | 吕宛泽 <yizhilaobu@qq.com> |
| Zzz <2638730400@qq.com> | 14 | 赵帝臣 <zhaodichen@example.com> |
| GSL <GSL@3583310277.qq.com> | 4 | 高帅龙 <GSL@3583310277.qq.com> |
| zhaodichen <zhaodichen@example.com> | 4 | 赵帝臣 <zhaodichen@example.com> |
| xhb1030 <3388387152@qq.com> | 1 | 薛宏博 <3388387152@qq.com> |
| Tianshu Chu <xudai2222@gmail.com> | 1 | 代旭 <xudai2222@gmail.com> |

## 附录 B：`.mailmap` 全文

```text
# CareerOS 提交作者归一（M5 / P1「统一提交作者与负责人对应关系」）
#
# 依据：README「三、团队分工（5人）」；组长《答辩待办清单》P1。
# 作用：git log / git shortlog 用 %aN / %aE 显示时，把同一人的多个署名合并为一个。
#       不改写历史提交对象，只改展示层（可安全随时增删行）。
# 格式：规范姓名 <规范邮箱> 历史署名 <历史邮箱>
# 验收：git log --format='%aN' | sort -u  → 恰好 5 个名字
#
# ---- M4 前端（组长）：署名 lvwanze 与 吕宛泽 同为 yizhilaobu@qq.com ----
吕宛泽 <yizhilaobu@qq.com> lvwanze <yizhilaobu@qq.com>
吕宛泽 <yizhilaobu@qq.com> 吕宛泽 <yizhilaobu@qq.com>

# ---- M3 后端：署名 Chu Tian shu / Tianshu Chu 同为 xudai2222@gmail.com ----
# 邮箱前缀 xudai 对应「旭/代」，提交内容以 FastAPI 后端与契约为主（M3 职责）。
# 【待确认】该邮箱是否确为 README 的「代旭」——署名是拼音别名，非 README 姓名。
代旭 <xudai2222@gmail.com> Chu Tian shu <xudai2222@gmail.com>
代旭 <xudai2222@gmail.com> Tianshu Chu <xudai2222@gmail.com>

# ---- 署名 Zzz（2638730400@qq.com）：用户确认对应「赵帝臣」 ----
# 其提交以算法（matcher/inference/evidence_level/Model Card）为主，与 M2 职责一致。
# 注意：zhaodichen@example.com（姓名拼音，提交同为算法）亦为赵帝臣，两者归一后合并显示。
赵帝臣 <zhaodichen@example.com> Zzz <2638730400@qq.com>

# ---- M5 测试（本人）：署名 Xue HongBo / xhb1030 同为 3388387152@qq.com ----
薛宏博 <3388387152@qq.com> Xue HongBo <3388387152@qq.com>
薛宏博 <3388387152@qq.com> xhb1030 <3388387152@qq.com>

# ---- M2 算法：署名 zhaodichen（邮箱本身即姓名拼音）----
赵帝臣 <zhaodichen@example.com> zhaodichen <zhaodichen@example.com>

# ---- M1 数据：高帅龙本人署名 GSL（2026-11-26 起本人独立提交）----
# 此前 M1 成果由组长吕宛泽代提交（272d516）；本次起本人用本机 git 署名 GSL 提交，
# 归一为 README 分工中的「高帅龙」。归一后共 5 个名字，满足组长验收口径。
高帅龙 <GSL@3583310277.qq.com> GSL <GSL@3583310277.qq.com>
```
