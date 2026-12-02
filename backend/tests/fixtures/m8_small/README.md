# M8 质量门小表 fixture（3 职业 × 3 技能）

用途：给 `ci.py` 的 e2e 链路提供一份**极小、确定、可复算**的临时知识库，
用来验证「测试不读冻结真实数据」这条质量门要求。

## 定位：只读源，不参与运行

- 这三张 CSV 是**只读源**，不是运行数据。服务正常启动、接口正常响应都不读这里。
- e2e 用例用 `tmp_path` 把它们**拷贝到临时目录**后再跑，用例结束自动清理，
  **不回写 fixture 本身**。
- 与真实数据**物理隔离**：`backend/data/processed` 下的冻结三表和
  `backend/data/manifest.json` 一律不动，fixture 与它们没有任何读写关系。
  冻结表的 sha256 在任何一次测试前后都保持一致。

## 数据口径（与冻结契约一致）

| 文件 | 行数 | 表头（逐列照抄冻结表） |
| --- | --- | --- |
| `occupations.csv` | 3 | `occupation_id,name,description,category,source,source_id` |
| `skills.csv` | 3 | `skill_id,name,category,description,source,source_id` |
| `occupation_skills.csv` | 7 | `occupation_id,skill_id,importance,required_level` |

- ID 保留 O*NET 原始点号，全程字符串（`OCC-ONET-` / `SKILL-ONET-` 前缀）。
- `importance` 为原始 IM 值，两位小数，落在 3.00~4.88（冻结表实际值域）。
- `required_level` 为整数，落在 1~3（冻结表实际值域）。
- UTF-8 无 BOM、逗号分隔、LF 换行、首行表头。
- `skills.csv` 的 `description` 留空，与冻结表的 `description_policy` 一致。

## 为什么是 7 条关联，不是 3×3=9 条

三个职业的技能集合刻意做成**互不相同**：

- Data Scientists：Programming / Mathematics / Critical Thinking
- Software Developers：Programming / Mathematics
- Business Intelligence Analysts：Mathematics / Critical Thinking

如果做成 9 条全连接，三个职业技能集合完全相同，Jaccard 相似度 = 1.0，
会被 matcher 的去重逻辑（`DIVERSITY_THETA=0.90`）剔到只剩 1 个职业，
`Top-5` 断言就会挂。互不相同也覆盖了「去重不误伤」这条真实场景。

## golden（用 `base_profile()` 画像时可复算）

`importance_norm = (IM-1)/4`，`idf = ln((1+N)/(1+df))+1`（N=3），
`weight = importance_norm × idf`，`match_score = Σ(weight×达标度) / Σ(weight)`。

预期顺序（分数降序、同分按 occupation_id 升序、ID 不重复、恰好 3 条）：
1. `OCC-ONET-13-1082.00` Business Intelligence Analysts — 1.0
2. `OCC-ONET-15-1252.00` Software Developers — 1.0
3. `OCC-ONET-15-2051.00` Data Scientists — 0.904

说明：BI 与 SD 的填报技能全部达标，match_score 均为 1.0，按 occupation_id
升序排（13-1082 < 15-1252）；DS 的 Mathematics 要求 3 级、用户自评 2 级未达标，
得分 0.904。分数经 `inference.generate_recommendations` 实跑确认，不是手算。

自检用例会把上面的期望写成 golden 完整列表断言。
