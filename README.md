# Agent Harness Lab

一个带人工审批与故障恢复的工具执行原型。主流程从 Course Materials MCP 检索并回读课程资料，调用本地 Ollama 摘要，预览带原文和行号的 Markdown，获得批准后保存笔记。

## 运行

需要 Python 3、Node.js 20+、已安装依赖并构建的 [Course Materials MCP](https://github.com/anemone-lh/MCP-course-materials)，以及运行在本机的 Ollama（需拉取 `qwen3:8b`）。

从本仓库根目录运行。默认使用随仓库提供的演示资料。

```bash
export COURSE_MATERIALS_MCP_DIR=/absolute/path/to/MCP-course-materials
ollama pull qwen3:8b
python3 harness.py "ridge regression"
```

预览后输入 `yes` 保存笔记，输入 `no` 验证拒绝路径。用 `python3 harness.py qzxvjk84721` 验证搜索无命中分支。可通过 `COURSE_MATERIALS_ROOT` 指定自己的资料目录。

## 审批与恢复

- `python3 pending.py` 查看日志中等待审批的调用。
- `python3 decide.py CALL_ID approve` 或 `deny` 处理日志里已有的待审批写入调用。
- `python3 replay.py CALL_ID` 查看单次调用的事件。对符合条件的只读查询可加 `--retry`，对已经批准且缺结束事件的写入可加 `--reconcile`，在笔记与原请求一致时补记完成。

执行日志包含工具参数和结果。日志与生成的笔记默认由 Git 忽略。项目采用固定工作流，模型负责摘要。
