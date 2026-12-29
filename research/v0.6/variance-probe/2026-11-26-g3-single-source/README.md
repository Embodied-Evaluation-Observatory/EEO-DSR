# G3 单源三轴重跑

日期：2026-11-26。这是本地研究草案，不签发 NEES 记录。

## 为什么换单源

上一轮 G3 卡在 `episode_index ↔ uuid`：镜像有 `episode_index`/`building`，没有 `uuid`；raw metadata 有 `uuid`/`scene_id`，没有 `episode_index`。没有共同行键，跨源逐 episode 交集无法构造。

本轮不再尝试拼接两源，改用 **raw metadata 单源**，让三轴落在同一批 73,413 条 episode 上。

## 行集

| 读数 | 值 |
|---|---:|
| raw metadata 对象 | 74,896 |
| scene 非缺失且非 -1 | 73,511 |
| 与 `droid_scene.csv.gz` 对齐后 | 73,413 |
| 去重删除 | 98 |
| 结局与 `droid_scene.csv.gz` 不一致 | 0 |

`episode_id` 用 raw `uuid`；`outcome` 用 raw `success`。三轴共用这一张表，不跨源。

## 三轴

| 轴 | 键 | K | N | ρ 点 | n_eff 点 | deff | 零方差占比 | ρ 联合 bootstrap 百分位（未标定） | n_eff 联合 bootstrap 百分位（未标定） | n_eff 联合 bootstrap 相对宽 |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| site | `building` | 64 | 73,413 | 0.100021 | 568.234 | 129.195 | 14.29% | [0.061, 0.139] | [411.45, 893.74] | 73.90% |
| task_text | `building\|\|current_task` | 2,376 | 73,413 | 0.188072 | 6,027.313 | 12.180 | 39.03% | [0.160, 0.216] | [5,553.41, 6,653.50] | 18.02% |
| native | `scene_id\|building\|robot_serial` | 2,220 | 73,413 | 0.284524 | 5,953.539 | 12.331 | 47.83% | [0.258, 0.314] | [5,519.34, 6,428.41] | 15.22% |

区间构造（三轴相同）：联合簇 bootstrap——每轮以簇为单位有放回重采样 K 个簇，算该轮 ρ 与在其自身 ρ 下的 n_eff；区间取轮次分布的 2.5/97.5 百分位（B=1,000，seed 20261126）。ρ 与簇规模在重采样中共变；这不是把 ρ 界代入点 n₀ 的代入式（条件）区间。端点是 B=1,000 轮次的次序统计量百分位（约第 25／975 个），固定 seed 只保证可复现、不保证已收敛；蒙特卡洛误差在千分位量级，ρ 端点印到 3 位小数，不把末位读成精度声称。

标定状态（G2）：这三张 K 尺寸表（64 / 2,376 / 2,220）不在 percentile 簇 bootstrap 的覆盖标定网格里，实测覆盖低于名义 95% 水平；`interval_calibration: measured_below_nominal`、`nominal_95_claim: not_permitted`。这些区间只是诊断性研究读数，不得写成名义 95% 置信区间，也不随点值一起签发。

三轴都按同一条保守归一（NFKC / 去首尾空白 / 折叠内部空白 / 小写 / 去尾句点）分组；撇号、地址后缀、子地点不合并。native 轴的 K、N、ρ、n_eff 与 r3b 复合键完全一致；bootstrap 用同一 seed 20261126，区间也一致。归一前的旧读数（site 69、task_text 2,418）已在 `three-axis.json` 的 `superseded_readouts` 留档，标为不可比。

## 这个 task_text 轴不是镜像 cell 轴

raw 只有 `current_task`（1,220 个值），没有逐 episode 的 `language_instruction`（镜像 49,628 个值）。因此：

- 本轮 task_text 轴 K=2,418，镜像 `building||instruction` K=53,714；
- 本轮 task_text 轴是任务文本粒度，不是镜像的逐 episode 指令粒度；
- 两个读数不可直接比较，不能把 0.191744 写成“修正后的 DROID cell ρ”。

site 轴同样：raw 的 `building` 有 69 个原始标签，保守归一后 64 个实体；镜像有 73 个；这三个数不可互换。

### site 建筑实体：64 实体（保守归一，已采纳）

- 按保守口径（NFKC / 去首尾空白 / 折叠内部空白 / 小写 / 去尾句点），69 个原始 building 标签归一为 64 个实体；5 对是纯大小写/空白变体（`AUTOLab/Autolab`、`Bayes - Kitchen 1/…kitchen 1`、`Glen's office/…`、`Glens office/…`、`Mila Staff Kitchen/…`）。
- `claim_scope` 声明簇单位就是 building；把同一栋的大小写/空白变体数成两栋，是对已声明估计量的测量缺陷，不是另一种口径。小写化与空白折叠不构成实体身份判断，无需额外批准。这条归一与 task_text 轴采用的是同一条规则，site 不例外。
- 已采纳 64 实体：K=64、ρ=0.100021、n_eff=568.234，bootstrap 区间一并重生成。归一前的 69 标签读数（ρ=0.104613、n_eff=589.745）在 `three-axis.json` 留档，标为不可比。
- 方向（以本批数据实测为准）：把一栋拆成原始大小写/空白变体，ρ 与 n_eff 都更高——69 簇 ρ=0.104613、n_eff=589.745，64 实体 ρ=0.100021、n_eff=568.234。保留 69 标签使 n_eff 高出 21.51（相对 69 读数 +3.65%），即有效证据量偏乐观。合并变体后 ρ 降，但平均簇规模升得更多，n_eff 净降。早期一句“变体拆得越多 ρ 越低、n_eff 越高”中 ρ 的方向写反了，已更正。
- 未决项在 `building-identity-audit.json` 分两类，均不合并：撇号/地址后缀的同实体标签变体（`Glen's/Glens`、`780 Shary/780 Shary Ave` 等）需批准的 canonicalization 映射；子地点粒度错配（`Gates/Gates G60 Kitchen` 等）需房间→楼的实体消解，不是字符串归一。

## 行宇宙

每个数都绑定到一个行宇宙；不同宇宙的数字不能直接相减或互换。

| 行宇宙 | 行数 | 定义与用途 |
|---|---:|---|
| mirror total | 95,658 | 镜像全部 episode 行，不限 building |
| mirror building 非缺失 | 93,994 | 镜像 building 轴；1,664 条 building 缺失被排除 |
| raw metadata objects | 74,896 | 抓到的 raw metadata 对象总数 |
| raw metadata 唯一 uuid | 74,795 | 去重后；重复行 101 |
| raw scene 非缺失 | 73,413 | 去掉 `scene_id=-1` 并去重；native 轴与单源行集 |
| raw scene 去重前 | 73,511 | 非缺失且非 -1，去重前；去重删除 98 |
| `scene_id=-1` | 1,382 | 只作 scene 排除，不算碰撞 id |
| 单源三轴 | 73,413 | 与 raw scene 非缺失同一批行 |

差额必须带宇宙名：

- `95,658 - 74,896 = 20,762`：mirror total 减 raw metadata objects。
- `93,994 - 73,413 = 20,581`：mirror building 非缺失减 raw scene 非缺失。
- `74,896 - 73,413 = 1,483`：raw metadata objects 减 raw scene 非缺失。

## 解决了什么，没解决什么

已解决：三轴现在有同一批 73,413 条 episode 的行集，不再依赖缺失的跨源连接键。

未解决：镜像与 raw 的 20,762 行差仍未逐 episode 对账；本轮没有构造 `episode_index ↔ uuid`，也没有把 raw scene 行当作镜像子集。

### task_text K=2,432 vs 2,376：已发布 K 按声明归一重生成，轴仍阻塞

- 现象：tie-break 敏感性（`../../reference-and-representation/2026-11-27-label-conflicts/`）三规则 K 均为 2,432；first/last episodes 73,413、drop 73,372（drop 整组剔除 41 条、chosen_uuid 74,752，确实减行）。本目录 task_text 轴原先 K=2,418，现按声明的一致归一重生成后为 2,376、N=73,413。
- 核定（同键、同行集）：两侧键都是 `building||current_task`，N 同为 73,413，行集同为 raw-meta 按 uuid 首条、scene-valid、building/task 非空、success 合法。三规则 K 都不动，说明差不是 tie-break 取数规则效应。
- 差值来源是字符串归一化层级：probe 用未归一原始串 2,432；本目录早先派生语料经流水线部分归一 2,418；两侧按同一口径（NFKC / 去首尾空白 / 折叠内部空白 / 小写 / 去尾句点）归一后都收敛到 **2,376**。这不是第三类键错配，也不是为这 14 簇缺外部第三方记录。
- 阻塞定性（已更正）：早先把阻塞写成“缺外部记录、无法对账”，不成立。当前阻塞理由是——该轴已发布 K 原先建立在部分归一的键上，现已按声明归一口径重生成到 2,376；probe 2,432 与派生 2,376 之间的归一化层级仍未闭环对账，因此该轴在对账闭合前不可进入签发路径。
- 范围限定：阻塞**仅限 task_text 轴**。site（building，64）与 native（`scene_id||building||robot_serial`，2,220）的键已对各自语料去重值核对一致，不受此阻塞影响。
- 输入缺口：完整 raw-meta CSV（74,896 行，带 `uuid`、`success`、`scene_id`、`building`、`current_task`）未 vendored 进仓；仓内 gz 是去重归一后的派生单源表，不含重复 UUID 的原始两条记录。DROID metadata 公开、可再导出，只是未转载——不是“不可闭合”。
- 许可安全的闭合方式：不 vendored 第三方原始记录（第三方字段依源方条款、不转授权）；归档导出脚本 + 源 pin + 产出的聚合簇计数表（不含原始行），即可复算而不转载。
- 现状：task_text 切片 `tie_break.status=blocked`，校验门按硬失败处理，不可进入签发路径；对账前 2,432 不得当作单源任务轴 K。

## 文件

`droid_raw_single_source.csv.gz` 是共用的六列行集；`site_corpus.csv.gz`、`task_text_corpus.csv.gz`、`native_corpus.csv.gz` 是三轴输入；`driver-*.json`、`bootstrap-*.json` 是逐轴输出；`three-axis.json` 是汇总；`building-identity-audit.json` 是 site 建筑实体归一核对表。

## 边界

- 三轴都是成功率估计精度，`claim_scope` 为 `success_rate_precision_*_not_training_information`。
- 没有 NEES 记录，没有发布，没有提交。
- `5,953.539` 只留在本研究目录，不进对外材料。
