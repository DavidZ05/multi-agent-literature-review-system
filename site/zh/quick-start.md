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

检查并编辑 `rag.json` 后运行：

```bash
literature-review start --topic "Retrieval-Augmented Generation" --plan rag.json --approve-plan --discover --providers arxiv
```

无种子库时至少批准一篇论文才能继续。任务详情中可查看已批准的研究计划和 Agent 时间线。恢复中断的起草任务时，系统会复用校验通过的结果，重新执行受保护的审核步骤。详见 [v0.9.0 更新说明](../releases/v0.9.0.md)。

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

候选数为零时，恢复筛选检查点也会停在人工审批阶段。确认种子库适合当前主题后，再点击“继续运行”。后台任务完成时，工作台会保留你正在查看的任务和审批表单。

启用全文核验后，系统会检查论断中的数字与原文是否一致。润色调换比较起止值时，系统会回退并重新核验原稿。详见 [v0.8.2 更新说明](../releases/v0.8.2.md)。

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

不要提交 `.env`，也不要在截图、Issue 或导出的日志中公开密钥。本项目的模型插件不能绕过语料审批、引用门禁和最终验证。

## 继续阅读

- [完整工作流](../workflow.md)
- [可靠性与审计](../reliability.md)
- [安全边界](../security.md)
- [GitHub 仓库](https://github.com/DavidZ05/multi-agent-literature-review-system)
