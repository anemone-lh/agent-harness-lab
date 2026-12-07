import json

latest_by_call = {}

with open("events.jsonl", "r", encoding="utf-8") as file:
    for line in file:
        if not line.strip():
            continue

        event = json.loads(line)
        latest_by_call[event["call_id"]] = event

pending_calls = []
for call_id, event in latest_by_call.items():
    if event["event"] == "approval_requested":
        pending_calls.append((call_id, event["tool"]))

if pending_calls:
    for call_id, tool_name in pending_calls:
        print(f"{call_id}  {tool_name}  等待审批")
else:
    print("没有待审批的调用")