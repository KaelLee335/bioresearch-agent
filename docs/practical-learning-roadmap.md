# BioResearch Agent 实践学习路线

这份路线按“先跑起来、再读数据流、最后改一个真实行为”的方式学习。每一课都以一个可见产物结束；先理解输入和输出，再进入内部实现。

## 已准备的环境

截图和本机验证记录显示，Windows 侧 R 4.6.2、DESeq2 1.54.0、ggplot2 4.0.4、pheatmap 1.0.13 已安装在 D 盘；Docker EOF 通过从 WSL 调 Docker 的 Unix socket 构建路径解决。Compose 容器使用自己的 Linux R/DESeq2 版本，并在每份结果的 provenance 中记录版本。

在仓库根目录 `D:\ba\bioresearch-agent` 使用：

```powershell
uv --version
docker compose version
docker compose ps
curl.exe http://127.0.0.1:8001/health
```

预期前两条显示版本、服务为 healthy、最后返回 `{"status":"ok"}`。若 Compose 尚未运行，执行 `docker compose up --build -d`。本机 R 是之后单独运行 DESeq2 CLI 时才需要；完整 Web 工作流把 R 放在 Compose 容器中，不依赖 Windows PATH。

pytest 使用 Windows 临时目录下的独立 SQLite 文件，避免与 Compose 挂载数据库互相写入。更新代码后可保持 Compose 启动运行测试；Compose 数据库和测试数据库互相隔离。

## 学习节奏

### 课 1：把系统当成使用者

打开 `http://127.0.0.1:8001/workbench`，上传 `data/examples/airway_counts.tsv` 和 `data/examples/airway_metadata.tsv`。对照组填 `untrt`，处理组填 `trt`，条件列 `condition`，阻断列 `cell_line`，物种 `human`，PubMed 查询 `24926665[PMID]`。先不要勾选外部富集。

看到 `needs_approval` 时，先暂停：读 QC 的样本数、组别和 design。确认之后再批准。拿到结果后，用三个问题复盘：结论来自哪张表？用的对照是谁？PCA/火山图/热图各回答什么问题？

完成标准：一次运行得到 PMID、结果 TSV、三张 PNG、Markdown 报告，并能从执行轨迹指出每个产物由哪个 Skill 创建。

### 课 2：沿着一个请求追数据

打开 `GET /runs/{run_id}` 返回内容，按顺序找 `research_planner`、`skill_selection`、`data_quality_check`、`human_approval`、`differential_expression`、`scientific_visualization`、`evidence_validation`、`research_report`。

练习把每个节点解释成三件事：拿到什么输入、执行了什么可验证操作、留下什么输出/错误。再打开 `app/bioresearch_agent/agent/graph.py` 找相同节点，观察 conditional edge 如何决定走向。LangGraph 是这条明确状态流程的执行器，核心路线不靠模型“猜工具”。

完成标准：不看代码，能画出“文献请求 + RNA-seq 文件”的成功路径，以及 QC 失败和人工拒绝两条分支。

### 课 3：验证科学分析边界

打开本次的 DESeq2 结果 TSV，检查 `gene_id`、`log2FoldChange`、`pvalue`、`padj` 和 `significant`。抽查几个基因是否有原始计数支持；理解 `padj` 是多重检验校正后的显著性，项目中的 `significant` 还会叠加绝对 fold-change 门槛。

再对照 `data_quality_check` 的 QC 结果，解释为什么需要原始整数 counts，为什么至少每组 3 个样本是项目护栏，以及 `cell_line` 如何作为 blocking factor 放进设计。最后指出该设计仍然不能证明因果。

完成标准：能用结果文件说出项目的筛选定义、模型对比和至少两项限制。

### 课 4：读懂八个 Skills 的边界

访问 `http://127.0.0.1:8001/skills`，查看每个 manifest 的输入/输出 schema、前置条件和人工审阅要求。然后看 `app/bioresearch_agent/skills/default_registry.py`，确认名称如何绑定到函数。挑一个 Skill，在对应 `schemas.py` 和 `service.py` 里追一次输入验证和输出验证。

完成标准：能解释 registry 为什么拒绝任意函数名，以及 Skill 失败后如何在 trace 里留下稳定错误类别。

### 课 5：安全地打开富集

先了解隐私边界：勾选后，显著基因 ID 和所有测试基因 ID 会发给 g:Profiler；不要把敏感或受限数据上传。用公开 airway 示例再运行一次并勾选富集。报告中的基因集是过度代表性结果，背景集是本次经过检测的基因，校正方法为 g:Profiler FDR。

检查报告记录的 query/background 数、识别到的基因数、注释数据版本、来源、校正后 p 值和 overlap。若没有显著基因、没有富集条目或外部服务不可用，也要解释各自代表什么，而不是把“无结果”说成“没有生物学作用”。

完成标准：能从 trace 与 Markdown 报告证明富集确实运行，并能讲清楚为何它不等同于通路活性或机制推断。

## 你可以亲手改的第一个小功能

建议改 `app/bioresearch_agent/agent/planning.py` 的关键词规划：为一个你熟悉的研究问题增加更明确的意图/缺失输入规则，然后更新 `docs/evaluation/golden_cases.json`。先运行 `uv run python scripts/evaluate_agent.py` 看基线，再改动，最后运行同一命令和 `uv run pytest -q`。观察 evaluator 报告如何揭示规则变更是否破坏旧场景。

学习时每次只改一个可观察行为：描述预期输入、预期输出、验证命令，再去改代码。这样你能把项目真正学会，而不是只记住文件名。

## 技术限制

当前 Compose 使用 FastAPI BackgroundTasks 和 SQLite，适合本地演示和单机学习，不是持久化任务队列或多用户生产部署。没有用户认证/权限隔离；研究文件默认保存在本机挂载目录。富集调用依赖外部 g:Profiler 可用性，启用即会发送基因 ID。统计结果和文献候选需要研究者复核。
