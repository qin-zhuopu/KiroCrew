# local-gate 的 related 集是「整条分支 vs origin/main」的传递闭包，且 5 条 cron 断言在本机中文 locale 下必红

时间：2026-10-22 14:23（ACP-2286 folder-workspace-dir 收尾）

## 现象

改完 8 个文件跑 `scripts/local-gate.py`，后端 related 分片 2/5 报 **10 failed, 38290 passed**。
失败的全是八竿子打不着的测试：`test_cron.py`（5 条格式断言）、`test_cli_logging.py`（2 条）、
`test_builtin_skill_sync_safety.py`、`test_cli_doctor.py`、`test_cron_string_field_validation.py`。
我的 diff 只碰了 chat folders 的建目录逻辑——没有任何一条失败测试 import 或引用它。

## 根因（两层，各挖了一阵）

1. **为什么它们会进 related 集**：local-gate 的 diff 基准是 `--base origin/main` 的
   merge-base，量的是**整条分支**（我这分支从 `release/v0.9.0` 切出，与 origin/main 差 76 个文件，
   里面有 `test/conftest.py`、`mcp_*`、`acp/*` 等别人的提交），不是我这一刀。
   实测：这 10 个文件对 `chat_folders` 的 token 零引用、name-match 也是空——它们是被
   分支上别人的改动拽进 related 集的。「related」≠「我的改动相关」。
2. **为什么它们红**：本机 `LANG=zh_CN.utf8`。5 条 `test_cron.py::TestFormatSchedule` 断言
   `'Monday through Friday' in ...`，实际返回 `'在 10:00, Monday 到 Friday'`——调度描述的
   本地化把英文断言吃了。另两条依赖宿主机 tzdata：本机
   `/usr/share/zoneinfo/America/Argentina/ComodRivadavia` 不存在，
   `ZoneInfo(...)` 直接 `ZoneInfoNotFoundError`，被 `cron_service.fields` 里
   `build_job` 的时区校验包成 `ValueError: Invalid timezone`，
   测试（`test_cron_string_field_validation.py` 里那条
   `test_timezone_semantic_acceptance`）期望「语义合法的时区被接受」就炸了。**都是与我改动无关的宿主机状态差异**。

## 判定办法（可复用）

先跑**正对照**（证明「就是 locale」而不是「我看走眼」）：

```bash
LC_ALL=C LANG=C .venv/bin/python -m pytest -n0 \
  "test/test_cron.py::TestFormatSchedule::test_every_5_minutes" \
  "test/test_cron.py::TestFormatSchedule::test_cron_expr_human_readable" -q
# 2 passed  → 英文断言在英文 locale 下是好的，红是中文 locale 造成的
```

再把 10 个失败 node id 抄下来，在我这一刀的**父提交**上开临时 worktree 原样重跑：

```bash
git worktree add /tmp/attr-<sha> <父提交> --detach
cd /tmp/attr-<sha> && HOME=<临时> <主venv>/bin/python -m pytest -n0 <10个node id> -q
```

基线上 9 失败 1 通过（第 10 条 `test_a_rejected_refresh_vault_owner_is_not_a_green_row`
单独跑时过了——它依赖跑批时的环境顺序，是 flaky）。失败集合与报错文本和我的树上**逐字一致**
→ 全部判为「非我这刀」，写进报告，不修（修别人的宿主机敏感测试不在任务范围）。

## 顺带的坑

- 想绕开 local-gate 直接跑 `scripts/run_scoped_tests.py --surface frontend` 时，它**不读 git 历史**，
  必须显式给 `SCOPED_TESTS_BASE_REF=$(git merge-base HEAD origin/main)`，否则 exit 2
  「SCOPED_TESTS_BASE_REF is empty」拒跑（fail-closed，设计如此）。
- `run_scoped_tests` 多批次时**第一批非 0 就 return**，后面的批次根本不跑——local-gate 的
  后端 2/5 挂了之后 3/5~5/5 和全部前端批次都是没跑的，别把「跑完」当成「都绿」。
- **前端面用 `run_scoped_tests.py --surface frontend` 单跑，也会红 7 个文件（26 条用例），根因还是
  「worktree 挂主仓的符号链接」**：`website/node_modules` → 主仓的 `node_modules`，
  vite dev server 的模块 fs 白名单只放行 worktree 自己的目录，`@pierre/diffs` 那个
  worker 解析成主仓真实路径后直接 `Error: Denied ID /home/.../KiroCrew/website/node_modules/@pierre/...worker-portable.js?worker&url`，
  把 DiffBlock / ArtifactDetailPage / ChatInput.approval / SchedulePage.secrets 全拖下水。
  在**父提交** worktree 里同样软链、同样跑 → 同样红（26 条里 25 条逐字相同，第 26 条是
  worker 崩掉时「最后一个用例」记名不同）。定性：环境，不是代码。想真正跑绿得给
  node_modules 做真拷贝或按 vite 配置放开 `server.fs`，那不是测试该干的事。

## 怎么避免

- 跑 local-gate 前想清楚基准：分支落后主干很多时，related 集会吃进别人改动的所有传递依赖；
  判失败归属一律用「父提交临时 worktree 重跑」，不要凭「看着不像我的」下结论。
- 断言英文文案的后端测试在本机（zh_CN locale）天然有噪声，收尾报告里单列一节，
  别为它们改代码。
