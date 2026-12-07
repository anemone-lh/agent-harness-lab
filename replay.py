import json
import sys
from harness import execute, record_event
from pathlib import Path
from uuid import UUID

RETRYABLE_TOOLS = {"search_materials"}

args = sys.argv[1:]
if len(args) != 1 and not (
    len(args) == 2 and args[1] in {"--retry", "--reconcile"}
):
    print("用法：python3 replay.py <call_id> [--retry|--reconcile]")
    sys.exit(1)

call_id = args[0]
retry_requested = args[1:] == ["--retry"]
reconcile_requested = args[1:] == ["--reconcile"]

with open("events.jsonl", "r", encoding="utf-8") as file:
    saved_events = []
    for line in file:
        if line.strip():
            saved_events.append(json.loads(line))

matching_events = []
for event in saved_events:
    if event["call_id"] == call_id:
        matching_events.append(event)

retry_ids = {
    event["call_id"]
    for event in saved_events
    if event["event"] == "tool_started"
    and event.get("retry_of") == call_id
}

has_successful_retry = any(
    event["event"] == "tool_completed" and event["call_id"] in retry_ids
    for event in saved_events
)

def check_note(start_event):
    arguments = start_event["arguments"]
    note_dir = Path(__file__).resolve().parent / "notes"
    path = note_dir / f"{UUID(start_event['call_id'])}.md"

    expected = f"# {arguments['title']}\n\n{arguments['content']}\n"

    try:
        actual = path.read_bytes()
    except FileNotFoundError:
        return "missing", path, "未找到笔记文件"

    if actual == expected.encode("utf-8"):
        return "match", path, "笔记已存在，内容与原始请求一致"

    return "mismatch", path, "笔记已存在，但内容不一致，需要人工核对"

if matching_events:
    last_event = matching_events[-1]
    event_type = last_event["event"]
    tool_name = last_event["tool"]

    if event_type == "tool_failed":
        error_code = last_event["failure"]["error"]
        print(f"{tool_name}：失败（{error_code}）")
    elif event_type == "tool_completed":
        print(f"{tool_name}：成功")
    elif event_type == "approval_requested":
        print(f"{tool_name}：已请求审批，未记录到审批决定")
    elif event_type == "approval_granted":
        print(f"{tool_name}：已批准，执行结果未知")
        if tool_name == "write_note" and matching_events[0]["event"] == "tool_started":
            status, path, message = check_note(matching_events[0])
            print(f"产物核对：{message}")
    else:
        print(f"{tool_name}：未记录到结束事件")
        if event_type == "tool_started":
            if has_successful_retry:
                print("恢复建议：已有成功的重试，请查看下方记录")
            elif tool_name in RETRYABLE_TOOLS:
                print("恢复建议：可以用原参数重新发起查询")
            else:
                print("恢复建议：先核对操作是否已生效")

    print(json.dumps(matching_events, ensure_ascii=False, indent=2))
else:
    print(f"没有找到调用记录：{call_id}")

if matching_events:
    for event in saved_events:
        if event["event"] != "tool_started" or event.get("retry_of") != call_id:
            continue

        retry_id = event["call_id"]
        retry_events = [
            item for item in saved_events
            if item["call_id"] == retry_id
        ]

        last_type = retry_events[-1]["event"]
        if last_type == "tool_completed":
            status = "成功"
        elif last_type == "tool_failed":
            status = "失败"
        else:
            status = "未记录到结束事件"

        print(f"重试 {retry_id}：{status}")

if reconcile_requested:
    if (
        not matching_events
        or matching_events[0]["event"] != "tool_started"
        or matching_events[0]["tool"] != "write_note"
        or matching_events[-1]["event"] != "approval_granted"
    ):
        print("无法补记：需要一笔已批准但没有结束记录的笔记调用")
        sys.exit(1)

    start_event = matching_events[0]
    status, path, message = check_note(start_event)

    if status != "match":
        print(f"未补记：{message}")
        sys.exit(1)

    arguments = start_event["arguments"]
    record_event(
        "tool_completed",
        "write_note",
        call_id=call_id,
        result={
            "title": arguments["title"],
            "characters": len(arguments["content"]),
            "path": str(path),
        },
        completion_source="artifact_reconciliation",
    )
    print(f"已根据笔记文件补记完成：{call_id}")

if retry_requested:
    if has_successful_retry:
        print("无需再次重试：已有成功的重试记录")
        sys.exit(1)
    if (
        len(matching_events) != 1
        or matching_events[0]["event"] != "tool_started"
        or matching_events[0]["tool"] not in RETRYABLE_TOOLS
    ):
        print("无法重试：需要一条仅有开始事件、且工具允许重试的记录")
        sys.exit(1)

    original = matching_events[0]
    result = execute(
        {
            "name": original["tool"],
            "arguments": original["arguments"],
        },
        retry_of=original["call_id"],
    )
    print("重试结果：", result)