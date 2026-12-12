# Radiostitch · 射电阵列相关积分归档

## 本机运行

用 Python 3.11 在项目根目录执行以下命令。

```bash
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m radiostitch demo
python3 -m radiostitch demo --late-flag
python3 -m radiostitch bench --size 1000 --rounds 5
python3 -m radiostitch fuzz --rounds 32 --seed 710
```

`demo` 按不规则分片导入三段频带数据，发布第 1 代可见度积分，并展示联合成像和单带成像的提交回执。`--late-flag` 接着登记独立天线时钟报告：受影响的已发行频带被立即更正为新代，输出最新证据下的积分预览、当前归档摘要和各图的采用资格。默认探测使用内存数据库。

## 保存并重开一次观测

下面的命令在多个 Python 进程之间共用数据库。首次 `demo` 使用一个新的数据库文件。

```bash
python3 -m radiostitch --db mosaic.sqlite demo
python3 -m radiostitch --db mosaic.sqlite flag examples/late-antenna.json
python3 -m radiostitch --db mosaic.sqlite product examples/low.json
python3 -m radiostitch --db mosaic.sqlite preview examples/low.json
python3 -m radiostitch --db mosaic.sqlite images examples/mosaic.json
python3 -m radiostitch --db mosaic.sqlite claim examples/rejoint.json
python3 -m radiostitch --db mosaic.sqlite commit-image examples/pending-image.json
```

`demo` 提交了低+高联合图 `joint`、高带单图 `clean`，并留下未提交的中+高票 `pending`。迟到的天线通知按天线、频带和半开时钟区间生效：低带被更正为权重 3、均值 `(6,0)` 的第 2 代产品，中带均值仍是 `(17,1)` 但权重由 2 变 1；第 1 代低带仍可用 `product` 加 `"generation":1` 读出权重 6。因为已提交的 `joint` 连接了低带和高带，高带也随本次更正重发到第 2 代，旧的 `joint`、`clean` 失去采用资格，低+高可以用新票 `rejoint` 在同一代重新领取。最后一条 `commit-image` 以退出码 2 失败（409）：`pending` 引用的第 1 代产品已被替换，迟交提交被拒绝，原票保持未提交，中+高需另领新票完成续作。重送同一通知不会再次发行。

操作接受 JSON 文件路径，或从标准输入读入单个 JSON 对象。每个结果或错误输出为一行 JSON。积分快照和成像票的操作体见 [数据契约](docs/SPEC.md)。

## 启动 HTTP

```bash
python3 -m radiostitch --db mosaic.sqlite serve --port 24750
curl -fsS http://127.0.0.1:24750/healthz
curl -fsS http://127.0.0.1:24750/routes
curl -fsS http://127.0.0.1:24750/v1/product -H 'Content-Type: application/json' -d @examples/low.json
```

每个业务操作都以 `POST /v1/<command>` 接收与 CLI 相同的 JSON。成像工作器通过 `bundle` 获取与领票绑定的积分产品，完成消费后使用 `commit-image` 登记产物名与校验值。

## 可选 Docker Compose

```bash
docker compose up --build -d
curl -fsS http://127.0.0.1:24750/healthz
docker compose down
```

归档保存在 Compose 的 `archive-data` 卷中。
