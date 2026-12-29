# 切片契约（读数剖面片段）

状态：研究读数剖面，不是记录 schema。当前记录 schema 仍是 `eeo-dataset-review/0.5`；本片段不向签名记录新增任何必填字段，记录级强制随 V0.6 readout schema 迁移落地。

## 1. 分段归属（schema 撞车表）

一条评测切片按段归属到已有 schema；DSR 不平行实现第四套 schema。

| 切片段 | 承载 schema | 拥有字段 | DSR 是否新增 |
|---|---|---|---|
| 报告标识、嵌套三元、档位、单位、相关与声明 | ERS 报告剖面 `ers-report.schema.json`（`report` / `triple` / `rung` / `units` / `correlation` / `attestations` / `clusters`） | benchmark、release(id/date/commit)、trial_unit、cluster_unit、cell、estimand、clock、attestation(clause/by/role/date/evidence)、逐簇 cluster/n/successes | 否，引用剖面 |
| 逐试次环境快照 | Archive `eval_log_min.schema.json` | attempt_id、benchmark、model、task、trial、outcome、seed、init_state_digest、termination_cause、operator_mode | 否，引用 |
| 数据溯源（版本、哈希、数据协议、授权） | Croissant 1.1（W3C PROV-O chain-of-custody，DUO＋ODRL 可机校验授权）；RO-Crate Workflow Run Crate | 数据集 id/version、文件级 sha256、许可与使用条款、溯源链 | 否，引用 |
| **簇键出处、tie-break 状态、不可定簇账** | **DSR 新增段** `dsr-cluster-identity.schema.json` | key_fields、cluster_key 出处、tie-break 规则与状态、不可定簇计数（具名、K/N 同总体） | **是，唯一新增** |

## 2. 契约组合

一条切片 = ERS 报告剖面（引用）＋ eval_log_min 快照（引用）＋ Croissant/RO-Crate 溯源（引用）＋ DSR 簇身份段。

- 引用方式是按名指针；followed 标准的版本/版本 DOI 可得时记 `declared`（记标准版本与版本 DOI，不挂可变的 Pages URL 充当锚点）；事实未被记录（未报告）记 `undeclared`；仅当源工件确实无法提供该事实才记 `declared_missing`。
- DSR 段只承载上表最后一段；报告、快照、溯源的判定语义沿用各自 schema。

### 版本 token 映射

切片文档带两个版本 token，由文档内 `profiles` 块绑定，不混用：

| token | 指向 |
|---|---|
| `eeo-slice/0.1` | 整条切片读数剖面（本文件定义的组合） |
| `dsr-cluster-identity/0.1` | 簇身份段 schema（`dsr-cluster-identity.schema.json`，`$id` 末段） |

草案说明：段 schema 的 `$id` 主机 `eeo.local` 是本地草案标识，公网不可解析，不是已发布的不可变地址。

## 3. 三态

可选事实一律按三态记录，不用缺字段表达：

- `declared`：给出值；
- `declared_missing`：源工件无法提供该事实，不测量、不估计、不编造；
- `undeclared`：未报告。

环境快照同理：源工件是 aggregate-exact、未发布逐试次行时，整段快照记 `declared_missing`（合法），而不是因缺 seed 判违约；也不为空位填默认值。`declared_missing ≠ 数据差`，不出合格/不合格结论。

`tie_break.status=blocked` 不是可签发状态：校验门把 blocked 切片作为硬失败拒绝，读数只作为阻塞件保留，不得进入签发路径；引用被阻塞读数作为来源的记录同理不得签发（当前记录 schema 的 `readout` 为自由文本、未挂制品指针，该跨记录拦截待制品指针落地后接入）。

## 4. 边界

- 本片段是离线读数剖面，不接 harness，不做端到端采集；
- 不声明与任何外部标准相符；外部标准只作为段归属与字段出处的引用；
- 不做认证、评级或入表背书；
- 不可定簇账沿用既有行宇宙机制：被排除的计数必须具名，K 与 N 在同一剩余总体上计算；空键仍 fail-closed，不在聚合里静默单列。
