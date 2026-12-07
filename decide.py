import json
import sys

from harness import record_event, write_note

if len(sys.argv) != 3 or sys.argv[2] not in {"deny", "approve"}:
    print("用法：python3 decide.py <call_id> <deny|approve>")
    sys.exit(1)

call_id = sys.argv[1]
decision = sys.argv[2]
last_event = None
started_event = None

with open("events.jsonl", "r", encoding="utf-8") as file:
    for line in file:
        if not line.strip():
            continue
        event = json.loads(line)
        if event["call_id"] == call_id:
            last_event = event
            if event["event"] == "tool_started":
                started_event = event

if last_event is None or last_event["event"] != "approval_requested":
    print("这笔调用当前不在等待审批")
    sys.exit(1)

tool_name = last_event["tool"]

if decision == "deny":
    record_event("approval_denied", tool_name, call_id=call_id)
    record_event(
        "tool_failed",
        tool_name,
        call_id=call_id,
        failure={"error": "approval_denied", "tool": tool_name},
    )
    print(f"已记录拒绝决定：{call_id}")
else:
    if (
        tool_name != "write_note"
        or started_event is None
        or started_event["tool"] != tool_name
    ):
        print("无法批准：找不到对应的模拟写入请求")
        sys.exit(1)

    arguments = started_event.get("arguments")
    if (
        not isinstance(arguments, dict)
        or arguments.keys() != {"title", "content"}
        or not isinstance(arguments["title"], str)
        or not isinstance(arguments["content"], str)
    ):
        print("无法批准：原始写入参数不符合要求")
        sys.exit(1)

    record_event("approval_granted", tool_name, call_id=call_id)
    result = write_note(**arguments, call_id=call_id)
    record_event("tool_completed", tool_name, call_id=call_id, result=result)
    print(f"已批准并完成：{call_id}")