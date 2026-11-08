"""New ending hooks are checked against unanswered ones and the debt backlog."""
from __future__ import annotations

from app.story.hook_ledger import (
    evaluate_hook_admission,
    record_chapter_hook,
    render_hook_debts_for_prompt,
    settle_hooks,
)


def _book(count: int) -> dict:
    return {"chapters": [{"id": f"c{i}", "route": {}} for i in range(1, count + 1)], "memory": {}}


def test_duplicate_of_open_hook_is_flagged_and_recorded():
    project = _book(4)
    project["chapters"][0]["route"]["ending_hook"] = "神秘黑衣人深夜潜入沈家祠堂偷走族谱"
    record_chapter_hook(project, project["chapters"][0], 1)
    verdict = evaluate_hook_admission(project, 2, "黑衣人深夜潜入沈家祠堂，族谱被偷走")
    assert verdict["admit"] is False and verdict["duplicate_of"]["origin_chapter"] == 1
    fresh = evaluate_hook_admission(project, 2, "师兄在码头收到一封无名信")
    assert fresh["admit"] is True
    project["chapters"][1]["route"]["ending_hook"] = "黑衣人深夜潜入沈家祠堂，族谱被偷走"
    record = record_chapter_hook(project, project["chapters"][1], 2)
    assert record["duplicate_of"] == verdict["duplicate_of"]["id"]


def test_debt_backlog_blocks_admission_and_pressures_prompt():
    project = _book(12)
    hooks = ["账册失踪", "师父的遗言", "渡口的火光", "无名的信"]
    for number, text in enumerate(hooks, start=1):
        project["chapters"][number - 1]["route"]["ending_hook"] = text
        record_chapter_hook(project, project["chapters"][number - 1], number, window=2)
    for number in range(2, 7):
        settle_hooks(project, number, "雨落了一整夜。", [])
    verdict = evaluate_hook_admission(project, 7, "全新的悬念：城门失火")
    assert verdict["open_debts"] >= 3 and verdict["admit"] is False
    assert "不要再开新的悬念" in render_hook_debts_for_prompt(project, 7)
