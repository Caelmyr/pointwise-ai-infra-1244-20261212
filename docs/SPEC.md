# 相关积分与成像归档契约

除 `register` 外，每个业务命令都通过 `scan` 指定一次观测。观测名、天线名、频带名及各类票据 ID 是至多 64 字符的 ASCII 短标识。时钟以整数刻度计量，所有时间窗含开始且不含结束。

## 观测与累积

| 命令 | 请求和结果 |
|---|---|
| `register` | `scan`, `start`, `end`, `antennas`，和 `bands` 数组。每个频带为 `name`, `lower_hz`, `upper_hz`，无重叠。相同计划重送可读回原值。 |
| `ingest` | `samples` 数组。每条包含 `band`, `tick`, `first`, `second`, `revision`, `real`, `imag`, `weight`，可带 `valid`（默认真）。返回 `received`, `stored`, `replayed`。 |
| `evidence` | 以 `band`, `tick`, `first`, `second` 查询该格的全部记录版本。 |
| `acquisition` | 以 `band` 查询基线的现行记录计数、有效权重、无效和零权重记录，以及被修订覆盖的记录数。 |
| `cover` | `spans` 数组。每个覆盖段包含 `band`, `worker`, `start`, `end`。覆盖表示工作器已处理该时钟区间。 |
| `coverage` | 可选 `bands` 数组，返回每个频带现有覆盖、缺口和上报工作器。 |
| `worker-clock` | 以 `band` 查询各工作器实际报告范围及重叠段。 |

逻辑格由频带、时刻和无序天线对确定。输入顺序为反向基线时交换两天线并反号虚部。每个格以最高修订为准。同格同修订重送必须相符。分批接入的错误会回滚该请求。频带发布后，采样表允许既有记录重送，新增版本会被拒绝。

相关器交付相位已对齐的复数定点样本和整数非负权重。产品保存每条基线的精确累计以及供成像预检使用的同带累计。累计包括 `real_sum`, `imag_sum`, `weight`, `count` 和 `mean`。均值为有理数字符串对。正权且有效的记录才可成为 `evidence` 见证；其 `(tick, first, second, revision)` 按格顺序排列。有效权重为零时 `available` 为假且 `mean` 为 `null`。待处理时段由覆盖接口表示，和空有效产品有各自的状态。

## 天线状态和发行

| 命令 | 请求和结果 |
|---|---|
| `flag` | `notice`, `antenna`, `bands`, `start`, `end`, `reason`。遮盖命中天线任一端的基线。通知的原因及范围绑定到同一 ID，不同内容重用 ID 会冲突。新通知在同一事务内触发晚旗更正（见下），响应含 `stored`、`advisory_bands` 和 `correction`。 |
| `flags` | 返回观测的通知，可用 `band` 过滤。 |
| `flag-scope` | 指定 `band`, `start`, `end`，查裁剪后的天线掩码时段与通知来源。 |
| `preview` | 可指定 `bands`，基于当前台账计算未发行的结果。 |
| `slice` | 指定 `band`, `start`, `end`，检查一段时间的相关积分和原始时钟归属。 |
| `checkpoints` | 指定 `band` 和可选 `block_size`，按规范顺序输出预览的前缀收盘点。 |
| `release` | 指定 `bands`，要求选择的待发行频带都已覆盖完整时钟。第 1 代产品在一次事务里保存并设为当前。 |
| `product` | 以 `band` 查当前产品，可加 `generation` 读同带历史产品。 |
| `compare` | 以 `band` 对账台账预览和当前已发行的积分，返回权重、复数分量和见证的差异。 |
| `summary`, `history` | 查看发行概况，或查看每个频带的所有代。 |

通知先登记到证据台账，预览和首次发行都会考虑它。对已发行频带，`flag` 以原始记录的最高修订重新归约：只要有效见证集合发生变化（哪怕均值碰巧相等），该带即被更正。更正在一次事务里生效，保留全部历史产品；重送同一通知返回 `stored:false` 且不再发行；通知未改变任何有效见证时 `correction` 为 `null`，现行引用保持不变。更正产物可以是空产品（权重 0、`available:false`），仍可经 `product` 查询，但不能领票成像。未发行频带不受更正影响，继续按覆盖完整条件发行第 1 代。

每次更正使用观测内独占的新代：首次发行恒为第 1 代，每次更正取观测内现有最大代加一，因此无关的两次发行不会被误当作同代。重发范围是固定的业务策略——被更正的频带，加上经"已提交且更正前仍可使用"的联合图（多带票）与受影响频带连通的频带（含传递闭包），全部在同一新代重发；未提交的领票不扩大重发范围。该策略的代价：未被旗直接命中、但因连接而被重发的频带，其旧图（包括单带图）同样失去采用资格，须重新领票生成；作为交换，任何已提交的联合图所覆盖的整组频带都能在新代重新成像。`correction` 响应为 `{"generation": N, "affected": [...], "released": [...]}`：`affected` 是有效证据实际改变的频带，`released` 是本次重发的完整范围。值班员可从 `summary`、`history`、`images` 的采用资格和新领票结果看出这一策略的效果。

## 成像采用

`claim` 接受 `ticket`, `imager`, `bands`。申请频带须均有可用的当前产品且处于同一代。一张票保存每个频带的精确已发行代。`bundle` 接受 `ticket`, `imager`，返回绑定的产品包。`commit-image` 接受 `ticket`, `imager`, `artifact`, `sha256`，成像程序用它确认实际采用。产物名在观测内唯一，票主可原样重送已提交产物。`image` 读取单票，`images` 列票；`cancel-image` 允许票主取消尚未提交的票。

每张回执都带 `usable` 字段：仅当该票实际采用的各带产品仍是当前可用产品时，已提交图才可继续用于科学处理；`image`、`images`、`worklist`、`bundle` 都能观察到它。旧产品和已提交回执永远保留原始内容及确切的频带代。尚未提交的票一旦有任何频带在提交前被替换，`commit-image` 即以 409 拒绝此次实际采用，原票保持 `held` 且不能再变成已提交；续作通过满足领票条件的新票完成。已提交票的同内容重送读回原回执，并反映当前 `usable`；不同内容重送仍按冲突拒绝。

CLI 错误码为 2。HTTP 以 400 表示输入错误，404 表示查无结果，409 表示与业务状态冲突。成功响应包含操作实际读取或保存的结果。

## 值班员诊断

`receiver-bins` 接受 `lower_hz`, `upper_hz`，标明范围内的完整或部分频带及接收间隙。`worker-clock` 可加 `start`, `end`，返回实际覆盖段和工作器独占或重叠的时钟计数。`cell` 对单格同时展示最高修订和两端命中的天线通知。`notice-report` 按通知列出每带命中的现行记录及其中的有效权重。`trace` 在指定 `band`, `first`, `second`, `start`, `end` 内给出一条基线的实际贡献。`generation` 和 `snapshot` 提供历史世代和当前状态的产品摘要及摘要校验值。`verify-product` 以 `band` 和可选 `generation` 审核已归档产品能否由它保存的见证记录复算。`worklist` 按 `imager` 和可选 `state`, `after`, `limit` 分页读取成像回执。
