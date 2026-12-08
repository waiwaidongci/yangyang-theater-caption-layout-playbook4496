# yangyang-theater-caption-layout-playbook

剧院座椅字幕屏换语操作指南进入服务后，由字幕设备说明跨语和版本失效流程输出附显示型号与原文段落的观众自助路径。 业务对象、数据边界和运维流程见[业务说明](DOMAIN.md)。

## 本地运行

```sh
python3 --version
python3 -m unittest
python3 -m service actions
python3 -m service --db state/demo.sqlite3 demo
python3 -m service --db state/demo.sqlite3 audit
python3 -m service --db state/demo.sqlite3 snapshot state/demo-backup.sqlite3
python3 -m service inspect-snapshot state/demo-backup.sqlite3
python3 -m service --db state/live.sqlite3 serve
```

使用 Python 3.11.2。已有 pytest 的环境也可以运行 `pytest -q`。`demo` 读取 `fixtures/demo.json` 并校验每一步的响应。首次演示使用新的 SQLite 路径，下一次完整演示可换一个路径。每个业务动作都是 CLI 子命令，可用 `--input` 接收 JSON 文件或标准输入。`snapshot` 如遇同名目标会返回结构化冲突，`inspect-snapshot --sha256` 可核对预期摘要。

## 分语种启用与回读

八语种、96 条资料的演前滚转场景（英文更正已齐、中文校对未完成、英文观众仍读旧键）由
`fixtures/language-rollout.json` 驱动，31 步全部校验响应与预期错误码：

```sh
python3 scripts/generate_language_fixture.py
python3 -m service --db state/language-rollout.sqlite3 \
  demo --scenario fixtures/language-rollout.json
python3 -m service --db state/language-rollout.sqlite3 \
  list-caption-languages --json '{"shelf":"caption-hall"}'
```

服务在全局版次发布之外增加 `enable-caption-language`（单语种原子启用）、
`enable-caption-languages`（多语种整批原子统一启用）、`list-caption-languages` 与
`show-caption-language`（回读，另有 `GET /v1/caption-languages` 路由）、
`check-caption-language-pack`（完整性校验）和 `plan-caption-language-rollout`（只读预检）。
每个语种只读取自己锁定的一套完整版次，不能跨版拼补；切换失败该语种保留旧版，其他已启用
语种与回执不被误删；语种切换后其旧回执停发，其余语种仍可签发。先启用已齐语种与八语种齐
后统一启用两条路径的操作、原子性约定与各自代价见
[docs/LANGUAGE_ROLLOUT.md](docs/LANGUAGE_ROLLOUT.md)。

## 容器运行

```sh
docker compose up -d --build --wait
docker compose exec api python3 -m service demo
docker compose exec api python3 -m service audit
curl -fsS http://127.0.0.1:19819/health
docker compose down
```

Compose 默认绑定本机端口 19819，可用 `API_PORT` 覆盖。`SEARCH_DB` 指定本地 SQLite 路径，容器默认使用 `/data/service.sqlite3`。`docker compose down` 保留命名卷。容器内 CLI 和 HTTP 共享该卷。新库演示前可用 `docker compose exec api python3 -m service --db /data/second-demo.sqlite3 demo` 显式选择另一份数据库。

## 目录结构

```text
service/             业务服务包
  __main__.py       运行 python3 -m service 的入口
  cli.py            argparse 子命令及 JSON 输入
  application.py    事务分发、重试回执和审计记录
  http_api.py       ThreadingHTTPServer 接口与错误响应
  storage.py        建表、SQLite WAL 和事务管理
  maintenance.py   SQLite 快照与摘要校验命令
  snapshot.py      复制已提交状态并原子发布备份文件
  snapshot_report.py  备份完整性、摘要与表行数
  domain/           持久化业务状态、约束和计算
    audiences.py       Maintain current audience profiles with sponsor and channel constraints.
    decisions.py       Use structured domain evidence and preserve exact quoted provenance.
    desk.py            Capture follow-up questions and enforce reviewed handoff state transitions.
    index.py           Retrieve snapshot-local evidence and produce extractive, reader-bound proofs.
    languages.py       Per-language edition activation, completeness gates, atomic switch and readback.
    releases.py        Stage immutable source snapshots and cut over atomically to a reviewed edition.
    workflow.py        Wire each guide's actions through the same transactional operator interface.
tests/               领域规则、持久化、HTTP 与 CLI 的回归测试（含 96 条/8 语种滚转数据助手）
fixtures/            演示步骤及可复用业务示例输入（含 language-rollout.json 八语种滚转场景）
docs/                API、运维与业务操作步骤（含 LANGUAGE_ROLLOUT.md 分语种滚转指南）
examples/            可执行的 HTTP 请求样例
scripts/             场景夹具生成脚本
Dockerfile           Python 3.11.2 slim 镜像构建
compose.yaml         本机 API 服务、健康检查和 SQLite 命名卷
requirements.txt     依赖清单
pyproject.toml       Python 版本及项目元数据
Makefile             test、demo 和 run 快捷命令
```

## 操作资料

- [HTTP 接口](docs/API.md)与[HTTP 示例请求](examples/actions.http)
- [分语种启用与回读（八语种滚转、两条路径与代价）](docs/LANGUAGE_ROLLOUT.md)与[滚转示例请求](examples/language-rollout.http)
- [端到端演示](docs/SCENARIO.md)
- [备份与恢复](docs/OPERATIONS.md)
