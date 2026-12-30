"""The chapters that are written are looked through once more, for nothing, and what the author ticks goes on the list."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.api import container
from app.review.editorial_workflow import FOUND, ON_PURPOSE, enqueue_repair
from app.review.local_quality import page_faults
from app.review.look_again import HAD_ENOUGH, OTHERWISE, READ_BEFORE, look_again, put_on_the_list
from app.review.repair_list import asked_for
from app.review.said_again import OLD_MATTER_AGAIN
from app.storage.project_store import ProjectStore
from app.story.on_paper import read_off, written_otherwise
from app.main import app
from tests.test_old_days import _book

NURSE = "护士长胳膊底下夹着一叠没有盖章的病历，站在门边等人开口。"
FIRST = f"{NURSE}\n“今天谁值夜？”她问。\n林知遥把名单摊开，抄到第四行，笔停了：剩半个“周”字，后面让水泡掉了。"
BROKEN = "“照旧。“三号床，四号床。”她把两本病历摞到一处，“哪本补齐，哪本归档。”"
LONE = "“你在哪里学的写病历？”\n\n他在急诊干了十四年。\n\n“在镇上。”他说。"
LATER = "天亮了，电梯停在七楼。\n护士长胳膊底下夹着一叠没盖章的病历，站在窗边不出声。\n“第四行，李秀英。”他念。"


def _hospital(*texts: str) -> dict:
    return {
        "characters": [{"name": "林知遥"}], "planning": {}, "memory": {}, "repair_queue": [],
        "chapters": [{"id": f"c{number}", "title": f"第{number}夜", "content": text, "plan": {}} for number, text in enumerate(texts, start=1)],
    }


def test_three_slips_a_stranger_found_and_what_the_reader_has_read_before():
    found = look_again(_hospital(FIRST, BROKEN, LONE, "", LATER))
    kinds = {row["number"]: [item["category"] for item in row["findings"]] for row in found["chapters"]}
    assert kinds == {2: ["标点未闭合"], 3: ["孤零零的一句"], 5: [OTHERWISE, READ_BEFORE]} and found["count"] == 4
    other, again = found["chapters"][-1]["findings"]
    assert other["message"] == "第四行，这一章写的是“李秀英”，第1章写的是“周”" and other["beside"][0]["quote"].startswith("林知遥把名单摊开")
    assert "（第1章）" in again["message"] and again["evidence"][0]["quote"].startswith("护士长胳膊底下夹着一叠没盖章") and again["beside"][0]["chapter"] == 1
    assert set(found["prose"]) == {"book", "lately", "human", "models"} and set(found["prose"]["book"]) == set(found["prose"]["human"])


def test_a_sound_book_has_nothing_to_show_and_an_empty_one_no_numbers():
    sound = look_again(_hospital(FIRST, "她把灯关了。"))
    assert sound["chapters"] == [] and sound["count"] == 0
    assert look_again(_hospital("", ""))["prose"] == {}


def test_what_stands_in_a_line_is_read_off_the_sentence():
    assert read_off("录到第四行，笔停了——半个“周”字", "第四行") == "周" == read_off("第四行剩半个「周」字", "第四行")
    assert read_off("“第四行，李秀英。”他念。", "第四行") == "李秀英" and read_off("第四行空着。", "第四行") == ""
    assert read_off("“第四行，第五行也没有。”", "第四行") == ""
    # The same name in other words, and the same line twice in one chapter, are nothing to compare.
    assert written_otherwise(["“第一行，陈阿四家。”", "“第一行，陈阿四。”"]) == [] == written_otherwise(["“第二行，周水根。”\n“第二行，李秀英。”"])


def test_what_weighs_on_him_is_no_trifle_until_the_reader_has_had_enough_of_it():
    hurt = "他想起老梁，想起晚报的那二十分钟。"

    def told(*numbers: int) -> list[int]:
        project = _book(told=dict.fromkeys(numbers, hurt))
        return [row["number"] for row in look_again(project)["chapters"] if any(item["category"] == OLD_MATTER_AGAIN for item in row["findings"])]

    assert told(1, 4) == [] and told(1, 4, 7) == [7] and HAD_ENOUGH == 2


def test_what_is_ticked_goes_on_the_list_and_only_that():
    project = _hospital(FIRST, BROKEN, LONE)
    broken, lone = (row["findings"][0] for row in look_again(project)["chapters"])
    assert put_on_the_list(project, {broken["key"], "nobody"}) == 1 and put_on_the_list(project, {broken["key"]}) == 0
    entry, = project["repair_queue"]
    assert entry["source"] == FOUND in ON_PURPOSE and entry["chapter_id"] == "c2" and entry["evidence"][0]["quote"] == BROKEN
    assert asked_for(project, "c2") == [entry] and asked_for(project, "c3") == []
    # Ticked off, and there it stands: it is asked for once more.
    entry["status"] = "resolved"
    assert put_on_the_list(project, {broken["key"], lone["key"]}) == 2 and entry["status"] == "queued" and entry["tried"] == 0
    assert enqueue_repair(project, project["chapters"][1], broken, source=FOUND) == (entry, True)


def test_the_health_report_shows_it_and_takes_what_is_ticked(monkeypatch, tmp_path):
    monkeypatch.setattr(container, "store", store := ProjectStore(tmp_path / "look.db"))
    created = store.create("书")
    saved = store.save(created["id"], {**created, "chapters": [{"id": "c1", "title": "一", "content": LONE}]})
    with TestClient(app) as client:
        report = client.post("/api/project/manuscript-health", json={"project": saved}).json()
        finding = report["look_again"]["chapters"][0]["findings"][0]
        assert finding["category"] == "孤零零的一句" and "score" in report
        answer = client.post("/api/project/repairs/found", json={"project": saved, "keys": [finding["key"]]}).json()
        assert answer["added"] == 1 and answer["project"]["repair_queue"][0]["source"] == FOUND
        assert answer["project"]["chapters"][0]["content"] == LONE, "nothing is changed"
        assert client.post("/api/project/repairs/found", json={"project": saved, "keys": []}).status_code == 422


def test_a_speech_of_several_paragraphs_closes_only_once():
    letter = "他念道：\n\n“见字如面。家里都好，麦子收了。\n\n“你爹的腿也好些了，能拄着棍子走到井边。\n\n“别惦记。”\n\n他把信折起来。"
    assert page_faults(letter) == []
    lost, = page_faults(letter.replace("“别惦记。”", "“别惦记。"))
    assert lost["category"] == "标点未闭合" and lost["evidence"] == [{"quote": "“别惦记。"}]
