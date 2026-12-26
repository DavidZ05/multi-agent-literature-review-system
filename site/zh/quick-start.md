# 中文快速开始

该项目是本地优先的文献综述工作流。SQLite 数据库、论文审批记录和运行产物默认保存在本机；只有启用外部检索源或模型 API 时，相关查询和提示才会发送到对应服务。

## 安装

系统支持 macOS 或 Linux，以及 Python 3.11–3.12：

```bash
git clone https://github.com/DavidZ05/multi-agent-literature-review-system.git
cd multi-agent-literature-review-system
python3 -m pip install -e .
literature-review doctor
```

`doctor` 会初始化本地存储并检查语料与配置，不会调用模型或文献检索服务。

## 启动工作台

```bash
literature-review-workbench
```

浏览器会打开 `http://127.0.0.1:8765/`。工作台仅监听本机回环地址，不应直接暴露到公网。

## 调研新主题

创建任务时，将“综述模式”切换为“通用”或“自定义”。开启检索时可以留空语料路径，从零开始筛选；关闭检索时，请提供本领域的 JSON 语料库。

点击“预览计划”，逐行编辑研究问题、关键词、检索式、纳排标准、章节和评审标准，确认后再启动。预览在本地生成，不调用外部服务。修改后需要重新确认。审批计划不代表批准候选论文。

```bash
literature-review plan --profile general --topic "Retrieval-Augmented Generation" --output rag.json
```

检查并编辑 `rag.json` 后运行。下面的示例允许最多一轮补充检索，发送补充检索式前需要你确认：

```bash
literature-review start --topic "Retrieval-Augmented Generation" \
  --plan rag.json --approve-plan --discover --providers arxiv \
  --research-mode manual --research-max-rounds 1
```

初次检索后，逐篇处理待审批论文，再点击“继续运行”。无种子库时至少批准一篇论文才能起草；没有合适的论文时，可先重试初次检索。任务详情中可查看已批准的研究计划和 Agent 时间线。

## 补充研究与审批

开启检索后，可在新建任务时设置“补充研究”。默认关闭（`off`）。手动（`manual`）和自动（`auto`）都需要 `--discover`，都可以不提供种子库。**自动模式只预先授权补充检索，不会自动批准论文。**

评审后，系统会区分“现有论文未覆盖”和“草稿没有写到”。只有前者可能触发补充检索。打开“研究进度”，查看缺口、每轮检索式、新增候选数、实际入库数和停止原因，或运行：

```bash
literature-review research-progress RUN_ID
```

在 `awaiting_research_approval` 阶段，核对本轮检索式，选择“批准检索”或“拒绝检索”。命令行中，用 `pending_plan.plan_id` 的当前值替换 `PLAN_ID`；拒绝时把 `approve` 改为 `decline`。

```bash
literature-review research-decide RUN_ID --plan-id PLAN_ID --action approve
literature-review resume RUN_ID
```

两种决定都只保存记录，需要另点“继续运行”或执行 `resume`。拒绝后用现有语料继续；批准后若出现新候选，须逐篇审批再继续。中断后先刷新进度，已保存的决定无需重复提交。补充计划提出后不能再用 `retry-discovery`。

默认最多补充 2 轮，每轮最多 3 条检索式，每个来源每条最多 10 条结果。每次起草默认最多修改 2 次。补充检索前检查累计活跃时间（默认 30 分钟，不含等待审批时间）和可选的美元费用上限。它们不会中止常规模型调用，也不是账单上限。详见[参数范围与停止原因](../supplemental-discovery.md)。

## 运行原有记忆研究示例

不指定计划时保留原有记忆研究模板，仅修改主题不会切换写作模式。

```bash
literature-review start \
  --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json \
  --discover \
  --providers arxiv semantic_scholar \
  --max-results 10
```

命令返回的 `run_id` 用于查询、恢复和取消任务：

```bash
literature-review status RUN_ID
literature-review events RUN_ID
literature-review resume RUN_ID
literature-review cancel RUN_ID
```

自动检索完成后，逐篇批准、拒绝或暂缓候选论文。批准时填写分类、贡献、标签和理由。合并语料时，系统会用 DOI、arXiv ID 和规范化链接识别重复文献，并沿用种子库已有的引用键。

初次检索候选数为零时，恢复筛选检查点也会停在人工审批阶段。确认种子库适合当前主题后，再点击“继续运行”。后台任务完成时，工作台会保留你正在查看的任务和审批表单。

## 全文核验与证据审批

新建任务时启用全文核验，在“论断核验模式”中选择“确定性核验”（`deterministic`）。也可以运行：

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode deterministic
literature-review evidence RUN_ID
```

下载 PDF 可能需要联网。默认核验在本地进行，只从该条引用对应的论文中检索段落。系统先用 BM25 选出最多 10 段，重排后保留最多 5 段，默认核验前 3 段。`EVIDENCE_TOP_K` 可设为 1–5。

混合模式（`hybrid`）需要全文核验和模型凭据，会把论断、引用键和选中的原文片段发送给模型服务。`hybrid_adjudication` 在判断不一致或模型不确定时另请模型独立复核。两者都不能推翻本地拦截。启动时明确选择的模式优先于 `CLAIM_VERIFICATION_MODE`。恢复时沿用原配置和提示词校验值，旧任务沿用规则核验。

### 对照 PDF 原页

在 v0.9.3 的[证据工作区](../evidence-workspace.md)中，打开“论断证据审查”，选中论断，点击片段旁的“在 PDF 中查看”。切换“来源片段”可对照不同引文，也可以翻页、放大或切换到“仅看文本”。pypdfium2 和 Pillow 只在本机渲染页面，查看原页不需要 OCR。

**证据等级说明来源，不代表核验结论。** A 表示有页码和字符偏移量的原生文本，B 表示通过质量检查的 OCR 文本，C 表示有摘要记录但没有可用全文片段，D 表示仅有元数据，E 表示无文档记录。即使是 A 级，系统也要单独核对文字位置才能高亮；无法精确定位时不猜测位置。请对照原页核实数字、单位和表头。

### 可选：识别扫描页

新建任务时先勾选“下载 PDF，并按全文证据核验论断”，再勾选“对扫描页使用 OCR 文字识别”，选择“OCR 识别语言”。例如，中英混排文档可以这样启动：

```bash
literature-review start --topic "Memory-Augmented LLM Agents" \
  --corpus data/papers.json --full-text --verification-mode deterministic \
  --ocr --ocr-language eng+chi_sim
```

`--ocr` 必须与 `--full-text` 一起使用。未启用时省略两个 OCR 参数。启用后，`--ocr-language` 可选英语 `eng`（默认）、简体中文 `chi_sim` 或两者 `eng+chi_sim`。系统优先提取原生文本，只在文字缺失、过少或损坏时尝试本地识别。

请确保启动工作台或命令行的环境能从 `PATH` 找到可选的 Tesseract 程序。用 `tesseract --version` 和 `tesseract --list-langs` 检查程序及语言包。英文需要 `eng.traineddata`，简体中文需要 `chi_sim.traineddata`，混合模式两者都需要。若建索引时因缺少程序或语言包进入 `retry_wait`，补齐后执行 `literature-review resume RUN_ID`。旧任务不会自动开启 OCR，切换语言需要新建任务。

中文 OCR 负责提取文字，本地论断核验规则仍以英文为主。识别结果不合格时，系统会保留可读的原生短文本，不会把乱码当作证据。

### 处理待审论断

本地规则在 [v0.9.3 合成样本测试](../claim-verification.md#v093-results)中只识别出 50 条有依据的论断中的 31 条。被拦截不等于错误，请对照原文判断是否需要改写、补充文献或修正引用。

任务停在 `awaiting_evidence_review` 时，对照原句、引文和页码。覆盖率按需要引用的论断计算，每条取最差结果；即使覆盖率为 100%，仍可能有待处理的跨论文分歧。

- `require_revision`：要求改写或删除问题论断。每个任务最多两轮人工证据修订。
- `accept_risk`：仅当该论断的所有阻塞项都是全文不可用时，才可记录风险。也可先导入合法取得的 PDF，再刷新核验结果。
- `request_search`：仅当所有阻塞项都是未找到证据或仅部分支持，且已开启补充研究并有剩余额度时可用。手动模式需另批检索式，新增论文始终需要人工审批。
- `acknowledge_conflict`：仅当所有阻塞项各有原文支持、但研究之间存在分歧时可用。不能用它跳过与原文矛盾的论断。

填写理由，保存决定后再点“继续运行”或执行 `literature-review resume RUN_ID`。导入 PDF 后若核验指纹变化，旧决定不再生效。具体步骤见[证据核验指南](../claim-verification.md)。

## API 模式

默认规则模式可直接运行。使用兼容 OpenAI 协议的模型时，先创建本地配置文件。

```bash
cp -n .env.example .env
```

编辑 `.env`，将 `AGENT_BACKEND` 改为 `api`，填写 `AGENT_API_BASE_URL`、`AGENT_API_KEY` 和 `AGENT_MODEL`。在启动工作台的终端加载配置并检查。

```bash
set -a
source .env
set +a
literature-review doctor
```

如需估算费用，在启动前按实际模型名设置每百万输入和输出 token 的美元单价。以下仅为示例：

```bash
export LITERATURE_REVIEW_PRICING_JSON='{"example-model":{"input":2.5,"output":10}}'
```

“研究进度”按任务和 Agent 展示用量。缺少定价或 API 用量时，费用未知（`null`），不等于免费。设置 `--research-max-cost-usd` 后，费用未知会阻止下一轮补充检索。

不要提交 `.env`，也不要在截图、Issue 或导出的日志中公开密钥。检索服务会收到检索式，请勿在主题和关键词中填写敏感信息。

## 继续阅读

- [v0.9.3 更新说明](../releases/v0.9.3.md)
- [v0.9.2 更新说明](../releases/v0.9.2.md)
- [v0.9.1 更新说明](../releases/v0.9.1.md)
- [完整工作流](../workflow.md)
- [可靠性与审计](../reliability.md)
- [安全边界](../security.md)
- [GitHub 仓库](https://github.com/DavidZ05/multi-agent-literature-review-system)
