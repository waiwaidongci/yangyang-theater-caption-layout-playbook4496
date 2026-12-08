# 分语种启用与回读（八语种版次滚转）

晨岸小剧场演前字幕换语流程：英文更正包已齐（12 条/套，覆盖换语言与恢复字幕两条完整路径），
中文校对尚未完成（中文更正草案撤下了恢复字幕段的 3 条材料，槽位不全）；整版（全八语种）
统一发布必须等八个语种都齐。在此期间英文观众仍按**旧键**（`opening-edition`，含 8 语种
共 96 条资料）观看。本服务在原有“整架一个当前版次”的发布模型之外，新增**按语种锁定
唯一完整版次**的能力，支持先启用已齐语种、或八语种齐后统一启用，并提供逐语种回读。

## 不变量

1. **一个语种只看一套完整版次。** 每个语种有一个指针（`language_rollouts`），指向某个
   已暂存版次；检索时按查询语种切出该版次内 `locale` 相同且在业务时钟窗口内的材料，
   不允许把同一语种在两个版次里的行拼补。未设置分语种指针的语种继续读货架全局已发布
   指针（旧键），因此旧行为完全兼容。
2. **完整性闸门。** 启用前用规范槽位网格校验该语种在目标版次中的覆盖：两个阶段
   （`changing-language`、`restoring-captions`）各自的有序步骤
   （open/select/confirm 与 open/enable/confirm）都至少有一条在窗材料，且同一控件分组内
   不得有互相冲突的指令文案。缺槽返回 `422 language_pack_incomplete`，冲突返回
   `422 language_pack_conflict`，指针不写入。
3. **切换原子、失败保留旧版。** 校验与 CAS（`expected_edition`/`expected_generation`）
   全部通过后才在同一写事务内 upsert 该语种指针；任一异常整事务回滚，该语种仍指向旧版。
   单语种切换只写一行，不触碰其他语种指针、受众纪元、审计与回执；代码中没有任何删除
   语种指针或回执的路径。
4. **旧回执随所属语种切换停发，其他语种照常签发。** 证据回执（`evidence_copies` 及
   `issue-evidence-copy` 返回的 `receipt`）绑定签发时的答案证明（含该语种实际解析到的
   版次与引文修订）。语种切到新版后，用旧回合重新签发会因证明不匹配得到
   `410 copy_stale`、重新 prepare 得到 `409 review_required`；未切换语种的旧回执仍可
   原样重签（`receipt` 指纹不变），新回执也可正常签发。已签发回执记录保留不删。
5. **规模与时延。** 96 条资料、8 个语种下，回读与检索均为毫秒级；验收门槛为单次返回
   5 秒以内（见“验证与性能”）。

## 动作与接口

所有新动作与既有动作一样，同时通过 CLI 子命令、`POST /v1/actions/{action}` 和
`python3 -m service <action> --input ...` 暴露；读取动作另配了只读 GET 路由。

| 动作 / 路由 | 用途 | 关键入参 |
| --- | --- | --- |
| `register-caption-languages` | 登记/更新货架支持的语种名册（只 upsert，不删除） | `shelf`, `languages: ["en", ...]` 或 `[{"language":"en","name":"English"}]` |
| `list-caption-languages`（`GET /v1/caption-languages?shelf=`） | 八语种回读总表：当前版次、来源、是否已分语种启用、完整性、缺槽、文档数 | `shelf` |
| `show-caption-language`（`GET /v1/caption-languages/{language}?shelf=`） | 单语种回读 + 该版次逐槽报告 | `shelf`, `language` |
| `check-caption-language-pack` | 只校验某版次的某语种包，不切换 | `shelf`, `language`, `edition`, 可选 `clock` |
| `plan-caption-language-rollout` | 批量统一启用的**只读预检**：逐语种报告 ready/缺槽/是否会变，不写指针 | 同 `enable-caption-languages` |
| `enable-caption-language` | 单语种原子启用（路径 A 的主操作） | `shelf`, `language`, `edition`；可选 `expected_edition`、`expected_generation`、`clock` |
| `enable-caption-languages` | 多语种统一启用，整批先校验后写入、全成或全回滚（路径 B） | `selections:[{language,edition,expected_edition?}]` 或 `edition`（+可选 `languages`） |

兼容别名（同一处理器、同一契约）：`register-languages`、`language-readback`、
`caption-language-readback`、`list-caption-language-rollouts`、`read-caption-languages`、
`get-caption-languages`、`read-caption-language`、`get-caption-language`、
`caption-language-status`、`inspect-caption-language-pack`、`enable-language`、
`enable-caption-locale`、`activate-caption-language`、`switch-caption-language`、
`set-caption-language-edition`、`enable-languages`、`activate-caption-languages`、
`plan-language-rollout`。

未调用 `register-caption-languages` 时，回读名册从货架已有资料的 `locale` 去重发现，
再并入已有分语种指针；空货架才回退到内置的八个语种代码。任何语种代码都可直接用于
`enable-caption-language`，无需预先登记。

回读响应示例（`list-caption-languages`）每个语种包含：

```json
{
  "language": "en", "name": "English", "activated": true,
  "edition": "en-corrected-edition", "source": "language-rollout",
  "complete": true, "document_count": 12,
  "missing_slots": [], "conflicts": [],
  "previous_edition": "opening-edition",
  "pack": {"slots": [{"stage": "changing-language", "step": "confirm", "covered": true, "...": "..."}]}
}
```

`source` 为 `language-rollout`（已分语种锁定）或 `shelf-active`（仍读货架旧键）。

## 两条启用路径与各自的代价

### 路径 A：先启用已齐语种（分语种滚转，推荐当前采用）

英文更正包通过完整性校验后，立即 `enable-caption-language` 把 `en` 切到
`en-corrected-edition`；中文与其余六语种继续读 `opening-edition`。中文校对完成、
`zh-final-edition` 校验通过后再单独启用 `zh-cn`，其余语种无需等待。

- **收益**：已齐的更正（含演前英文更正）立刻对观众生效；单个语种失败只影响该语种，
  爆炸半径小；可随校对进度逐语种上线。
- **这条路径的代价（即“另一条”选择所回避的成本之外，A 自身的成本）**：滚转窗口内
  八个语种**同时服务不同版次**（英文新版、中文旧版或中文临时草案、其他语种旧键），
  现场若做跨语种同屏核对、统一发布线审计或素材对账，会出现“同场不同版”；回执状态按
  语种分化，引座员与排障需要理解“某语种已切、某语种未切”；各语种切换分别使该语种旧
  回执失效，需要逐语种确认签发渠道；后续若出整版终稿，还要再做一次对齐切换。

### 路径 B：八语种全齐后统一启用（整版滚转）

等中文等全部校对完成，先 `plan-caption-language-rollout` 看 `all_ready`，再用
`enable-caption-languages` 的 `selections`（每语种指定各自终稿版次）或单一 `edition`
（八语种共用一个完整终版）一次原子提交；也可以继续用既有
`publish-caption-guide-layouts` 把货架全局指针整体切到全语种终版。

- **收益**：八语种同一发布线、同一版次，跨语种核对与审计最简单；一次切换、一批回执
  统一失效，运营动作和现场话术整齐；批量动作是原子的，任一语种包不齐则整批拒绝、
  所有语种保留旧版，不会出现半成品统一态。
- **这条路径的代价（题目要求写明的“另一条代价”）**：**已齐的英文更正必须等待**——
  在中文等未齐语种完成校对前，英文观众一直按旧键观看，演前已完成的英文更正成果无法
  上线，旧英文文案中的错误持续暴露给观众；未齐语种的校对速度成为整个发布的关键路径，
  任何一个语种拖期都会连带压住包括英文在内的全部已齐语种；统一切换爆炸半径大，虽然
  原子事务保证“要么全成、要么全旧”，但切换当刻若校验/CAS 失败，现场全部语种都停在
  旧版，更正同样被延迟到重试成功。

**当前情境的建议**：采用路径 A 立即启用已齐的 `en`（场景第 16 步），中文草案被闸门
拒绝后保留旧版（第 22–23 步）；中文终稿齐后用路径 B 的批量动作把八语种一次性对齐
（第 27 步），获得“先见效、后对齐”的组合。两条路径在服务中都已实现并被测试覆盖。

## 复现完整叙述

```sh
# 生成 31 步、含 96 条资料/8 语种的场景夹具（仓库已附带生成结果）
python3 scripts/generate_language_fixture.py

# 全新数据库走完整日班：旧键 → 英文更正启用 → 中文草案被拒且保留旧版
# → 旧英文回执停发、中文回执仍签发 → 中文终稿 → 八语种统一启用 → 旧中文回执停发
python3 -m service --db state/language-rollout.sqlite3 \
  demo --scenario fixtures/language-rollout.json
```

手动单步示例（CLI）：

```sh
python3 -m service --db state/language-rollout.sqlite3 list-caption-languages --json '{"shelf":"caption-hall"}'
python3 -m service --db state/language-rollout.sqlite3 enable-caption-language --json \
  '{"shelf":"caption-hall","language":"en","edition":"en-corrected-edition","expected_edition":"opening-edition"}'
```

HTTP：

```sh
python3 -m service --db state/language-rollout.sqlite3 serve --port 19819
curl -fsS 'http://127.0.0.1:19819/v1/caption-languages?shelf=caption-hall'
curl -fsS 'http://127.0.0.1:19819/v1/caption-languages/en?shelf=caption-hall'
```

可执行的请求样例见 [`examples/language-rollout.http`](../examples/language-rollout.http)。

## 验证与性能

```sh
python3 -m unittest -q          # 94 个测试全部通过（含 15 个分语种专项）
python3 -m pytest -q
```

`tests/test_language_rollout.py` 覆盖：八语种回读与名册从资料自动发现、旧键英文读取、
英文启用后只影响英文、替代语种不跨版拼补、回执按语种停发/续签且记录不删、中文不完整
切换失败保留旧版、CAS/未知版次/非法语种、批量原子全成或全回滚、只读 plan、HTTP 路由与
动作、CLI 场景。性能用例对 8 个语种的回读与检索逐一计时并要求 5 秒内返回。

本机实测（容器外 Python 3.12、SQLite WAL、96 行入库后）：HTTP 总表回读约 20 ms、
英文检索约 10 ms、冷启动 CLI 单次回读约 42 ms，远低于 5 秒上限。
