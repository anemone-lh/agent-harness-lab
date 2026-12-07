import argparse
from inspect import signature
from pathlib import Path
from uuid import UUID, uuid4
import json
import os
import subprocess
from urllib.error import URLError
from urllib.request import Request, urlopen

PROJECT_DIR = Path(__file__).resolve().parent
MCP_DIR = Path(os.environ.get("COURSE_MATERIALS_MCP_DIR", PROJECT_DIR.parent / "course-materials-mcp")).expanduser()


def call_mcp_tool(name, arguments):
    completed = subprocess.run(
        ["node", str(PROJECT_DIR / "search-bridge.mjs"), name, json.dumps(arguments)],
        cwd=MCP_DIR,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=30,
    )
    return json.loads(completed.stdout)


def search_materials(query):
    return call_mcp_tool("search_materials", {"query": query, "limit": 3})


def read_material(path, start_line, line_count=4):
    return call_mcp_tool(
        "read_material",
        {"path": path, "startLine": start_line, "lineCount": line_count},
    )


def write_note(title, content, *, call_id):
    note_dir = Path(__file__).resolve().parent / "notes"
    note_dir.mkdir(exist_ok=True)

    path = note_dir / f"{UUID(call_id)}.md"
    with path.open("x", encoding="utf-8") as file:
        file.write(f"# {title}\n\n{content}\n")

    return {"title": title, "characters": len(content), "path": str(path)}


def summarize_material(content):
    prompt = (
        "把下面的讲义片段忠实改写成一句中文。只保留原文明确陈述的事实，"
        "不要补充作用、原因或推论。只输出摘要。\n\n"
        f"讲义片段：\n{content}"
    )
    payload = {
        "model": "qwen3:8b",
        "prompt": prompt,
        "stream": False,
        "think": False,
        "options": {"temperature": 0},
    }
    request = Request(
        "http://127.0.0.1:11434/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with urlopen(request, timeout=120) as response:
        result = json.load(response)

    summary = result.get("response", "").strip()
    if not summary:
        raise ValueError("Ollama 返回了空摘要")

    return {"summary": summary}

tools = {
    "search_materials": search_materials,
    "read_material": read_material,
    "write_note": write_note,
    "summarize_material": summarize_material,
}

TOOLS_REQUIRING_APPROVAL = {"write_note"}

events = []


def record_event(event_type, tool_name, **details):
    event = {
        "event": event_type,
        "tool": tool_name,
        **details,
    }
    events.append(event)
    with open("events.jsonl", "a", encoding="utf-8") as file:
        file.write(json.dumps(event, ensure_ascii=False) + "\n")

def execute(call, *, retry_of=None):
    name = call["name"]
    arguments = call["arguments"]
    call_id = str(uuid4())
    start_details = {"call_id": call_id, "arguments": arguments}
    if retry_of is not None:
        start_details["retry_of"] = retry_of

    record_event("tool_started", name, **start_details)
    tool = tools.get(name)
    if tool is None:
        result = {"error": "unknown_tool", "tool": name}
        record_event("tool_failed", name, call_id = call_id, failure=result)
        return result

    try:
        tool_arguments = dict(arguments)
        if name == "write_note":
            if "call_id" in tool_arguments:
                raise TypeError("call_id 由执行器生成")
            tool_arguments["call_id"] = call_id
        signature(tool).bind(**tool_arguments)
    except TypeError as exc:
        result = {
            "error": "invalid_arguments",
            "tool": name,
            "detail": str(exc),
        }
        record_event("tool_failed", name, call_id=call_id, failure=result)
        return result

    if name == "search_materials" and not isinstance(arguments["query"], str):
        result = {
            "error": "invalid_arguments",
            "tool": name,
            "detail": "query 必须是字符串",
        }
        record_event("tool_failed", name, call_id = call_id, failure=result)
        return result

    if name in TOOLS_REQUIRING_APPROVAL:
        record_event("approval_requested", name, call_id=call_id)
        answer = input(
            f"允许执行 {name}，标题为 {arguments['title']!r}？输入 yes 确认："
        )

        if answer.strip().lower() != "yes":
            record_event("approval_denied", name, call_id=call_id)
            result = {"error": "approval_denied", "tool": name}
            record_event("tool_failed", name, call_id=call_id, failure=result)
            return result

        record_event("approval_granted", name, call_id=call_id)

    try:
        result = tool(**tool_arguments)
    except (subprocess.SubprocessError, OSError, URLError, ValueError) as exc:
        result = {"error": "tool_execution_failed", "tool": name, "detail": str(exc)}
        record_event("tool_failed", name, call_id=call_id, failure=result)
        return result

    record_event("tool_completed", name, call_id = call_id, result=result)

    return result

def get_call_events(call_id):
    matching_events = []

    for event in events:
        if event["call_id"] == call_id:
            matching_events.append(event)

    return matching_events

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="搜索课程资料并生成待审批的学习笔记。")
    parser.add_argument("query", help="搜索关键词")
    args = parser.parse_args()

    query = args.query.strip()
    if not query:
        parser.error("搜索关键词不能为空")

    search = execute({
        "name": "search_materials",
        "arguments": {"query": query},
    })

    if "error" in search:
        print("搜索失败，详情见执行日志。")
    elif not search["results"]:
        print("搜索无命中。")
    else:
        hit = search["results"][0]
        if hit["location"]["kind"] == "lines":
            material = execute({
                "name": "read_material",
                "arguments": {
                    "path": hit["relativePath"],
                    "start_line": hit["location"]["start"],
                    "line_count": 4,
                },
            })
            if "error" in material:
                print("回读失败，详情见执行日志。")
            elif not material["content"].strip():
                print("回读内容为空，跳过笔记生成。")
            else:
                summary_result = execute({
                    "name": "summarize_material",
                    "arguments": {"content": material["content"]},
                })

                if "error" in summary_result:
                    print("摘要生成失败，详情见执行日志。")
                else:
                    source = (
                        f'{hit["relativePath"]}，'
                        f'第 {material["startLine"]}–{material["endLine"]} 行'
                    )
                    content = (
                        f'## 摘要\n\n{summary_result["summary"]}\n\n'
                        f'## 原文摘录\n\n{material["content"]}\n\n'
                        f'来源：{source}'
                    )
                    print("\n待写入的笔记正文：\n" + content + "\n")
                    execute({
                        "name": "write_note",
                        "arguments": {
                            "title": f"{query} 学习笔记",
                            "content": content,
                        },
                    })
        else:
            print("本次演示只处理按行定位的资料。")

    for event in events:
        print(event)
