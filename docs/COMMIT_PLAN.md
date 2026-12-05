# COMMIT PLAN — BioResearch Agent

状态：**已执行（2026-12-04，本地 9 个提交，未 push）**。仓库此前无任何提交，整棵树都是未跟踪文件；执行后 `main` 有一条完整的初始历史，`git status` 干净，`data/*.sqlite*`、`data/results/`、`data/uploads/` 均未入库。

## 现有忽略规则

`.gitignore` 覆盖 `__pycache__/`、`.venv/`、`.env`、`*.sqlite`、`*.sqlite-wal`、`*.sqlite-shm`、`.pytest_cache/`、`NEXT_ACTION.md`，并已补上 `data/results/`、`data/uploads/`、`data/evaluation_report.json`（运行产物）。
`*.sqlite` 已挡住 `data/bioresearch.sqlite`、`bioresearch.corrupt-backup.sqlite`、`bioresearch-recovered.sqlite`；`data/examples/` 的 airway 公开数据与来源说明已入库。

## 提交顺序

| # | 提交 | 主要内容 | 理由 |
|---|---|---|---|
| 1 | `chore: project scaffolding` | `pyproject.toml`、`uv.lock`、`.gitignore`、`.dockerignore`、`.env.example` | 先定依赖与忽略规则，后续提交才可复现。`.env.example` 只放示例路径，不含凭据。 |
| 2 | `feat(p0): fastapi app, sqlite persistence and langgraph planning` | `app/bioresearch_agent/main.py`、`settings.py`、`cli.py`、`database/models.py`、`schemas/`、`agent/planning.py`、`security/rate_limit.py` | 运行时底座：API、SQLite 模型、确定性规划流。其余功能都挂在这上面。 |
| 3 | `feat(p1): deseq2 skill with python-to-r subprocess` | `skills/data_quality/`、`skills/differential_expression/`、`skills/visualization/`、`r_scripts/deseq2_analysis.R`、`data/examples/`（airway 公开数据与来源说明） | 真实统计能力，含输入校验、子进程执行、产物哈希与三张图；单独提交便于对照 63,677 × 8 的实跑证据。 |
| 4 | `feat(p2): pubmed e-utilities client and evidence persistence` | `skills/literature/`、`skills/evidence/` | 外部文献检索与证据落库，与统计链路解耦，可独立回滚（避免网络故障影响 DESeq2 路径）。 |
| 5 | `feat(p3-p6): skill registry, conditional graph, report and enrichment` | `skills/registry.py`、`skills/default_registry.py`、`skills/report/`、`skills/enrichment/`、`agent/graph.py` | 把前面几个 Skill 编排成条件图，并加入报告与可选 g:Profiler 富集；此提交后 `/skills` 应返回 8 个 Skill。 |
| 6 | `feat(p5): workbench ui and container runtime` | `frontend/`、`docker/`、`docker-compose.yml` | 浏览器工作台与 Python+R 合体镜像；compose 固定 `127.0.0.1:8001`，与占用 8000 的 V2 项目共存。 |
| 7 | `test: unit, api, live deseq2 and rate-limit coverage` | `tests/`（含 `conftest.py` 的临时 SQLite 隔离与 `test_deseq2_integration.py`） | 测试独立成提交，便于 review 时区分"实现"与"断言"；`conftest.py` 的库隔离是防 checkpoint 损坏的关键，需在说明里点明。 |
| 8 | `docs+eval: module guides, evaluation scripts and acceptance numbers` | `docs/`、`scripts/evaluate_agent.py`、`evaluate_planner.py`、`smoke_compose.py`、`prepare_airway_example.R`、`README.md`、`progress.md`、`task_plan.md`、`findings.md` | 文档与评测脚本是"证据"层，集中一个提交；README 的 58 passed / benchmark 数字与本提交同步。 |

## 提交前检查清单
1. `.venv\Scripts\python.exe -m pytest -q` → 期望 **58 passed**（本轮实测 30.2s）。
2. `git diff --check` 无空白错误。
3. 确认 `data/*.sqlite*`、`data/results/`、`data/uploads/` 未进入暂存区。
4. `docker compose config --quiet` 通过（WSL 内）。
5. 每个提交只用 `git add <上表路径>`，不用 `git add -A`。

## 边界

- 不提交 `NEXT_ACTION.md`（已忽略，属 agent 交接状态）。
- 未执行的推送、CI、教学材料均不在本计划内，需用户明确授权。
- 首次提交前请确认 `data/examples/` 里的 airway 数据来源说明（GSE52778）与其 README 一并入库，否则数据出处不可追溯。
