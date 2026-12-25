"""改编输出: a finished chapter as a script, a storyboard or an interactive story.

One model call per chapter.  Results live beside the project, not inside it,
and remember which text they came from.
"""
from __future__ import annotations

import hashlib
import html
import json
from collections.abc import Awaitable, Callable
from typing import Any

from app.core.clock import utc_now
from app.llm.json_schemas import object_schema

Completion = Callable[..., Awaitable[tuple[dict[str, Any], list[str]]]]

STORE_KEY = "adaptations"
FORMATS = {"script": "剧本", "storyboard": "漫剧分镜", "interactive": "互动故事"}
MAX_SOURCE_CHARS = 14000

_TEXT = {"type": "string"}
_COMMON = "忠于原文的事件顺序、人物动机和结果，不新增重要剧情。原文的心理描写改成看得见、听得见的动作或对白。"
_SPECS: dict[str, tuple[str, dict[str, Any]]] = {
    "script": (
        "你是影视编剧，把小说章节改成剧本。" + _COMMON
        + "按场景拆分；beats 里 type 只能是 action 或 dialogue，dialogue 必须写 who，tone 写表演提示，可以留空。"
        '只输出 JSON：{"scenes":[{"heading":"内/外·地点·时间","beats":[{"type":"action","who":"","text":"","tone":""}]}]}',
        object_schema({"scenes": {"type": "array", "items": object_schema({
            "heading": _TEXT,
            "beats": {"type": "array", "items": object_schema(
                {"type": _TEXT, "who": _TEXT, "text": _TEXT, "tone": _TEXT}, ["type", "text"])},
        })}}),
    ),
    "storyboard": (
        "你是漫剧分镜师，把小说章节改成竖屏漫剧分镜。" + _COMMON
        + "每格只表现一个瞬间，全章 15-40 格。shot 写景别和角度，visual 写画面，line 写对白或旁白（带说话人），"
        "sound 写音效，seconds 写 2-8 的整数。"
        '只输出 JSON：{"panels":[{"shot":"","visual":"","line":"","sound":"","seconds":3}]}',
        object_schema({"panels": {"type": "array", "items": object_schema(
            {"shot": _TEXT, "visual": _TEXT, "line": _TEXT, "sound": _TEXT, "seconds": {"type": "integer"}},
            ["shot", "visual"])}}),
    ),
    "interactive": (
        "你是互动叙事设计师，把小说章节改成可以选择的故事。" + _COMMON
        + "拆成 3-6 段。每段 text 用第二人称或原视角重述 100-250 字；段末放 2-3 个主角此刻真会考虑的选择，"
        "恰好一个 canonical 为 true，与原文一致；其他选择的 result 写 40-120 字的后果，并自然回到原文的走向。最后一段可以没有选择。"
        '只输出 JSON：{"passages":[{"text":"","choices":[{"label":"","result":"","canonical":true}]}]}',
        object_schema({"passages": {"type": "array", "items": object_schema({
            "text": _TEXT,
            "choices": {"type": "array", "items": object_schema(
                {"label": _TEXT, "result": _TEXT, "canonical": {"type": "boolean"}}, ["label", "result", "canonical"])},
        }, ["text"])}}),
    ),
}


def source_hash(text: Any) -> str:
    return hashlib.sha256(str(text or "").strip().encode("utf-8")).hexdigest()


def _rows(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _clean(value: Any, limit: int = 1200) -> str:
    return str(value or "").strip()[:limit]


def _clean_script(result: dict[str, Any]) -> list[dict[str, Any]]:
    scenes = []
    for scene in _rows(result.get("scenes")):
        beats = []
        for beat in _rows(scene.get("beats")):
            text, who = _clean(beat.get("text")), _clean(beat.get("who"), 40)
            if text:
                kind = "dialogue" if beat.get("type") == "dialogue" and who else "action"
                beats.append({"type": kind, "who": who, "text": text, "tone": _clean(beat.get("tone"), 60)})
        if beats:
            scenes.append({"heading": _clean(scene.get("heading"), 80) or "场景", "beats": beats})
    return scenes


def _clean_storyboard(result: dict[str, Any]) -> list[dict[str, Any]]:
    panels = []
    for panel in _rows(result.get("panels")):
        visual = _clean(panel.get("visual"), 400)
        if not visual:
            continue
        try:
            seconds = max(1, min(15, int(panel.get("seconds", 3))))
        except (TypeError, ValueError):
            seconds = 3
        panels.append({
            "shot": _clean(panel.get("shot"), 60), "visual": visual, "line": _clean(panel.get("line"), 300),
            "sound": _clean(panel.get("sound"), 120), "seconds": seconds,
        })
    return panels


def _clean_interactive(result: dict[str, Any]) -> list[dict[str, Any]]:
    passages = []
    for passage in _rows(result.get("passages")):
        text = _clean(passage.get("text"), 2000)
        if not text:
            continue
        choices = [
            {"label": _clean(item.get("label"), 80), "result": _clean(item.get("result"), 600),
             "canonical": item.get("canonical") is True}
            for item in _rows(passage.get("choices")) if _clean(item.get("label"), 80)
        ][:3]
        # Exactly one choice follows the book, or the thread of the story is lost.
        if len(choices) < 2 or not any(item["canonical"] for item in choices):
            choices = []
        first = next((position for position, item in enumerate(choices) if item["canonical"]), -1)
        for position, item in enumerate(choices):
            item["canonical"] = position == first
        passages.append({"text": text, "choices": choices})
    return passages if any(item["choices"] for item in passages) else []


_CLEANERS = {"script": _clean_script, "storyboard": _clean_storyboard, "interactive": _clean_interactive}


async def adapt_chapter(
    project: dict[str, Any], chapter: dict[str, Any], fmt: str, completion: Completion
) -> dict[str, Any]:
    if fmt not in FORMATS:
        raise ValueError("不支持的改编格式")
    text = str(chapter.get("content", "")).strip()
    if not text:
        raise ValueError("这一章还没有正文")
    if len(text) > MAX_SOURCE_CHARS:
        raise ValueError(f"这一章超过 {MAX_SOURCE_CHARS} 字，请先拆成两章再改编")
    system, schema = _SPECS[fmt]
    result, _warnings = await completion(
        project.get("settings", {}),
        [
            {"role": "system", "content": system},
            {"role": "user", "content": f"【{project.get('title', '')}·{chapter.get('title', '')}】\n{text}"},
        ],
        temperature=0.4,
        max_tokens=6000,
        timeout_seconds=300,
        workload="reasoning",
        schema=schema,
    )
    data = _CLEANERS[fmt](result)
    if not data:
        raise ValueError(f"模型没有返回完整的{FORMATS[fmt]}，请重试")
    return {"data": data, "source_hash": source_hash(text), "at": utc_now()}


def save_adaptation(current: Any, fmt: str, chapter_id: str, record: dict[str, Any]) -> dict[str, Any]:
    value = current if isinstance(current, dict) else {}
    value.setdefault(fmt, {})[chapter_id] = record
    return value


def adaptation_status(project: dict[str, Any], stored: Any) -> list[dict[str, Any]]:
    """Per written chapter: which formats exist and which are out of date."""
    stored = stored if isinstance(stored, dict) else {}
    rows = []
    for number, chapter in enumerate(project.get("chapters", []), start=1):
        if not str(chapter.get("content", "")).strip():
            continue
        current, states = source_hash(chapter.get("content")), {}
        for fmt in FORMATS:
            record = (stored.get(fmt) or {}).get(str(chapter.get("id", "")))
            if record:
                states[fmt] = "ready" if record.get("source_hash") == current else "stale"
        rows.append({
            "chapter_id": str(chapter.get("id", "")), "number": number, "title": str(chapter.get("title", "")), "formats": states,
        })
    return rows


def _script_lines(data: list[dict[str, Any]]) -> list[str]:
    lines = []
    for number, scene in enumerate(data, start=1):
        lines.append(f"### 第 {number} 场　{scene['heading']}\n")
        for beat in scene["beats"]:
            if beat["type"] == "dialogue":
                lines.append(f"**{beat['who']}**{'（' + beat['tone'] + '）' if beat['tone'] else ''}：{beat['text']}\n")
            else:
                lines.append(f"△ {beat['text']}\n")
    return lines


def _storyboard_lines(data: list[dict[str, Any]]) -> list[str]:
    def cell(value: Any) -> str:
        return str(value).replace("|", "｜").replace("\n", " ")

    lines = ["| 格 | 景别 | 画面 | 对白/旁白 | 音效 | 秒 |", "| --- | --- | --- | --- | --- | --- |"]
    lines.extend(
        f"| {number} | {cell(item['shot'])} | {cell(item['visual'])} | {cell(item['line'])} | {cell(item['sound'])} | {item['seconds']} |"
        for number, item in enumerate(data, start=1)
    )
    lines.append(f"\n合计约 {sum(item['seconds'] for item in data)} 秒\n")
    return lines


_PLAYER = """
const story = JSON.parse(document.getElementById("story").textContent);
const page = document.getElementById("page");
let position = 0;
function add(tag, text, name) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (name) node.className = name;
  page.append(node);
  return node;
}
function next() { position += 1; show(); }
function show() {
  page.replaceChildren();
  window.scrollTo(0, 0);
  const item = story[position];
  if (!item) { add("p", "（完）"); add("button", "从头再来").onclick = () => { position = 0; show(); }; return; }
  if (item.title) add("h2", item.title);
  add("p", item.text);
  if (!item.choices.length) { add("button", "继续").onclick = next; return; }
  item.choices.forEach(choice => {
    add("button", choice.label).onclick = () => {
      page.querySelectorAll("button").forEach(button => button.remove());
      add("p", "你选择了：" + choice.label, "chosen");
      if (choice.result) add("p", choice.result);
      add("button", "继续").onclick = next;
    };
  });
}
show();
"""


def _interactive_html(title: str, chapters: list[tuple[str, list[dict[str, Any]]]]) -> str:
    story = [
        {**passage, "title": heading if position == 0 else ""}
        for heading, data in chapters for position, passage in enumerate(data)
    ]
    # "</script>" inside the story must not end the script element.
    payload = json.dumps(story, ensure_ascii=False).replace("<", "\\u003c")
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{html.escape(title)}</title><style>"
        "body{max-width:42rem;margin:0 auto;padding:2rem 1.2rem;font:18px/1.9 serif;color:#2b2622;background:#fbf7ef}"
        "p{white-space:pre-wrap}button{display:block;width:100%;margin:.6rem 0;padding:.8rem;font:inherit;text-align:left;"
        "background:#fff;border:1px solid #cbbba5;border-radius:.5rem;cursor:pointer}.chosen{color:#8f3d32}</style>"
        f'<h1>{html.escape(title)}</h1><main id="page"></main>'
        f'<script type="application/json" id="story">{payload}</script><script>{_PLAYER}</script></html>'
    )


def export_adaptation(
    project: dict[str, Any], stored: Any, fmt: str, chapter_ids: list[str]
) -> tuple[str, str, str]:
    """``(file name, media type, content)`` for the chosen chapters in book order."""
    if fmt not in FORMATS:
        raise ValueError("不支持的改编格式")
    records = (stored if isinstance(stored, dict) else {}).get(fmt) or {}
    wanted = set(chapter_ids)
    chapters = [
        (f"第 {number} 章　{chapter.get('title', '')}".strip(), records[str(chapter.get("id", ""))]["data"])
        for number, chapter in enumerate(project.get("chapters", []), start=1)
        if str(chapter.get("id", "")) in records and (not wanted or str(chapter.get("id", "")) in wanted)
    ]
    if not chapters:
        raise ValueError("还没有可以导出的改编内容")
    title = str(project.get("title", "") or "未命名故事")
    if fmt == "interactive":
        return f"{title}-互动故事.html", "text/html;charset=utf-8", _interactive_html(title, chapters)
    render = _script_lines if fmt == "script" else _storyboard_lines
    lines = [f"# {title}·{FORMATS[fmt]}\n"]
    for heading, data in chapters:
        lines.extend([f"## {heading}\n", *render(data), ""])
    return f"{title}-{FORMATS[fmt]}.md", "text/markdown;charset=utf-8", "\n".join(lines)
