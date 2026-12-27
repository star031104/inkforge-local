"""Slips a program can prove: a wrong office, a wrong sum of clock times, frost in June, a question before there is cause for it.

A 通判 who is called 主事 from chapter seventeen on, or a tide that comes 差一个
时辰 when the two times named are two and a half apart, reads as forgetting.
Critics overlook both, because every sentence is fine on its own.
"""
from __future__ import annotations

import re
from typing import Any

from app.story.asked_too_soon import asked_too_soon
from app.story.clock import clock_shifts, clock_slips, clock_times, shift_slips
from app.story.day_count import day_slips
from app.story.gap_slips import gap_slips
from app.story.matters import chapter_day
from app.story.scales import render_scales
from app.story.season import season_slips

# Longer words first: 副主任 before 主任.  Forms of address (大人, 先生, 掌柜) are free.
OFFICES = tuple(sorted((
    "通判 主事 知府 知州 知县 县令 县丞 县尉 主簿 典史 巡检 巡使 巡按 巡抚 总督 总兵 提督 提刑 转运使 尚书 侍郎 郎中 员外郎 "
    "御史 都尉 校尉 都督 节度使 太守 刺史 长史 参军 别驾 太尉 丞相 宰相 太傅 太师 太保 祭酒 书手 书吏 司吏 典吏 经历 照磨 "
    "推官 判官 同知 参将 游击 千总 把总 百户 千户 里正 保长 段长 捕头 都头 押司 主任 副主任 局长 副局长 处长 副处长 科长 副科长 "
    "所长 副所长 队长 副队长 大队长 支队长 院长 副院长 校长 副校长 部长 厂长 副厂长 船长 舰长 连长 营长 团长 师长 旅长"
).split(), key=len, reverse=True))
_COMPOUND = (
    "欧阳 上官 诸葛 东方 皇甫 尉迟 公孙 慕容 令狐 司徒 司马 夏侯 南宫 长孙 宇文 端木 百里 独孤 轩辕 东郭 申屠 鲜于 闻人"
).split()
SURNAMES = set(
    "赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许何吕施张孔曹严华金魏陶姜戚谢邹喻柏窦章苏潘葛奚范彭郎鲁韦昌马苗凤花方俞任袁柳鲍史唐"
    "费廉岑薛雷贺倪汤滕殷罗毕郝邬安常乐于傅皮卞齐康伍余元卜顾孟平黄和穆萧尹姚邵湛汪祁毛禹狄米贝明臧计伏成戴谈宋茅庞熊纪舒屈项祝董"
    "梁杜阮蓝闵席季麻强贾路娄危江童颜郭梅盛林刁钟徐邱骆高夏蔡田樊胡凌霍虞万支柯管卢莫经房裘缪干解应宗丁宣邓郁单杭洪包诸左石崔吉钮龚"
    "程嵇邢裴陆荣翁荀羊甄曲封储靳糜松井段富巫乌焦巴牧隗山谷车侯宓蓬全班仰秋仲伊宫宁仇栾甘厉戎祖武符刘景詹束龙叶幸司韶郜黎蓟薄印宿白"
    "怀蒲邰从鄂索咸籍赖卓蔺屠蒙池乔阴胥能苍双闻莘党翟谭贡劳姬申扶堵冉宰郦雍桑桂濮牛寿通边扈燕冀浦尚农温别庄晏柴瞿阎充慕连茹习宦艾鱼容"
    "向古易慎戈廖庾终暨居衡步都耿满弘匡国文寇广禄阙东沃利蔚越隆师巩厍聂晁勾敖融冷辛阚那简饶空曾沙养鞠须丰巢关蒯相查荆红游权盖益桓公"
    "肖覃涂代付候闫邸"
)
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?[”」』]?")
QUOTES = 6
LINE_CHARS = 80
SLIPS = "fact_slips"


def surname_of(name: str) -> str:
    if len(name) > 2 and name[:2] in _COMPOUND:
        return name[:2]
    return name[0] if 2 <= len(name) <= 4 and name[0] in SURNAMES else ""


def _offices(text: str) -> list[str]:
    found = []
    for office in OFFICES:
        if office in text:
            found.append(office)
            text = text.replace(office, "　")
    return found


def _people(project: dict[str, Any]) -> dict[str, list[tuple[str, list[str], str]]]:
    """Surname to ``(name, offices of the card, whole card)``."""
    people: dict[str, list[tuple[str, list[str], str]]] = {}
    for item in project.get("characters", []):
        if not isinstance(item, dict) or not str(item.get("name", "")).strip():
            continue
        aliases = [str(value).strip() for value in item.get("aliases") or []] if isinstance(item.get("aliases"), list) else []
        name = str(item["name"]).strip()
        card = "\n".join(str(item.get(key, "") or "") for key in ("role", "description", "state", "goal", "secrets", "origin"))
        own = _offices("\n".join([str(item.get("role", "") or ""), *aliases]))
        for surname in {surname_of(value) for value in (name, *aliases)} - {""}:
            people.setdefault(surname, []).append((name, own, card + "\n" + "\n".join(aliases)))
    return people


def office_slips(project: dict[str, Any], text: str, allowed: str = "") -> list[dict[str, Any]]:
    """Offices ``text`` gives a known person although the card says another.

    ``allowed`` is what else the story has settled: a promotion named there, or
    in the sentence itself with the full name, is no slip.
    """
    slips = []
    for surname, cast in _people(project).items():
        known = [office for _name, own, _card in cast for office in own]
        if not known:
            continue
        cards = "\n".join(card for _name, _own, card in cast)
        names = [name for name, own, _card in cast if own]
        for office in OFFICES:
            called = surname + office
            if called not in text or office in cards or called in allowed or any(
                name in line and office in line for name in names for line in allowed.splitlines()
            ):
                continue
            # 小韩主事 and 韩副主事 are read as they stand; 姓韩的主事 is somebody else.
            quotes = [match[0].strip() for match in _SENTENCE.finditer(text) if called in match[0]]
            slips.append({
                "name": names[0], "wrong": called, "right": surname + known[0], "office": known[0],
                "count": text.count(called), "quotes": quotes[:QUOTES],
            })
    return slips


def _settled(project: dict[str, Any], index: int) -> str:
    """Lines that may record a new office: settled facts, events and this chapter's route."""
    memory = project.get("memory", {})
    chapters = project.get("chapters", [])
    chapter = chapters[index] if 0 <= index < len(chapters) else {}
    lines = [str(item.get("text", "")) for item in memory.get("facts", []) if isinstance(item, dict)]
    lines += [str(item.get("event", "")) for item in memory.get("timeline", []) if isinstance(item, dict)]
    lines += [
        str(value) for holder in (chapter.get("route"), chapter.get("plan")) if isinstance(holder, dict)
        for value in holder.values() if isinstance(value, str)
    ]
    # Only a line about the change itself counts: a slip stored as a fact must not excuse the next one.
    return "\n".join(line for line in lines if re.search(r"升|擢|授|改任|调任|出任|接任|署理|兼|罢|贬|革|降|任命|当上|做了", line))


def _shift_slips(project: dict[str, Any], text: str) -> list[dict[str, str]]:
    """Times that fit neither the author's official hour nor the distance he gives from it."""
    author = str(project.get("production_spec", "") or project.get("premise", "") or "")
    return shift_slips(text, clock_shifts(author))[:3]


def _as_worked_out(project: dict[str, Any], index: int, item: dict[str, str]) -> bool:
    """Whether the chapter's own figures, worked out beforehand, have this distance with one of these times."""
    chapters = project.get("chapters") or []
    plan = chapters[index].get("plan") if 0 <= index < len(chapters) else {}
    facts = plan.get("hard_facts") if isinstance(plan, dict) else []
    times = {time.text for time, _start, _end in clock_times(item["quote"])}
    return any(item["said"] in str(fact) and any(time in str(fact) for time in times) for fact in (facts if isinstance(facts, list) else []))


def check_fact_slips(project: dict[str, Any], index: int, draft: str) -> list[dict[str, Any]]:
    """The provable slips of ``draft`` as local findings, both sides quoted."""
    issues = [
        {
            "severity": "medium", "category": "称谓走样",
            "message": f"{item['name']}的官职是{item['office']}，正文有 {item['count']} 处写成“{item['wrong']}”",
            "suggestion": f"统一写成“{item['right']}”；如果说的是另一个人，给他换一个姓。",
            "evidence": item["quotes"], "authority_evidence": f"{item['name']}：{item['office']}",
            "source": SLIPS,
        }
        for item in office_slips(project, draft, _settled(project, index))
    ]
    issues += [
        {
            "severity": "medium", "category": "时刻算错",
            "message": f"{item['fact']}，正文写成“{item['said']}”",
            "suggestion": f"差数改成{item['right'].removeprefix('约')}{'上下' if item['right'].startswith('约') else ''}，或者改其中一个时刻；全书只用一个说法。",
            "evidence": [item["quote"]], "authority_evidence": item["fact"],
            "source": SLIPS,
        }
        for item in [slip for slip in clock_slips(draft) if not _as_worked_out(project, index, slip)][:3]
    ]
    issues += [
        {
            "severity": "medium", "category": "时刻算错",
            "message": f"设定里的两个时刻是{item['time']}和比它{item['distance']}，正文写成“{item['said']}”，两边都对不上",
            "suggestion": f"改成{item['right']}的一个时刻；同一个数在别处也写了的，一起改。",
            "evidence": [item["quote"]], "authority_evidence": f"比{item['time']}{item['distance']}，就是{item['right']}",
            "source": SLIPS,
        }
        for item in _shift_slips(project, draft)
    ]
    today = chapter_day(project, index)
    issues += [
        {
            "severity": "medium", "category": "天数算错",
            "message": f"本章是{today}，到{item['day']}还有{item['right']}，正文写成“{item['said']}”",
            "suggestion": f"把“{item['said']}”改成“{item['right']}”；这句话说的如果不是今天，就写清是从哪一天算起。",
            "evidence": [item["quote"]], "authority_evidence": f"{today}到{item['day']}有{item['right']}",
            "source": SLIPS,
        }
        for item in day_slips(draft, today)[:3]
    ]
    issues += [
        {
            "severity": "medium", "category": "时令不对",
            "message": f"本章的日子是{today}（{item['season']}），正文写了“{item['said']}”",
            "suggestion": "改成这个时节该有的样子，或者把这几个字删掉，别的不动。",
            "evidence": [item["quote"]], "authority_evidence": f"{today}：{item['season']}",
            "source": SLIPS,
        }
        for item in season_slips(project, draft, today)[:3]
    ]
    issues += [
        {
            "severity": "medium", "category": "时刻算错",
            "message": f"照尺度表，{item['fact']}，正文写成“{item['said']}”",
            "suggestion": f"差数改成{item['right']}；这句话说的如果是另一天，就把是哪一天写清楚。",
            "evidence": [item["quote"]], "authority_evidence": item["fact"],
            "source": SLIPS,
        }
        for item in gap_slips(draft, render_scales(project), today)[:3]
    ]
    chapters = project.get("chapters") or []
    issues += [
        {
            "severity": "medium", "category": "问早了",
            "message": f"{item['to']}问“{item['question']}”的时候，{item['who']}还没有说过这件事（{item['thing']}），后面才说出来",
            "suggestion": f"把{item['who']}说出这件事的几句挪到{item['to']}问以前；问过以后，{item['who']}只答{item['to']}问的那一处，不从头再说一遍。",
            "evidence": [item["question"], item["telling"]], "authority_evidence": f"计划里{item['who']}先说出这件事，{item['to']}听了才问",
            "source": SLIPS,
        }
        for item in asked_too_soon(chapters[index].get("plan") if index < len(chapters) else {}, draft)
    ]
    return issues


def slip_lines(project: dict[str, Any], index: int, text: str) -> list[str]:
    """The same slips in a plan that is not written yet, stated as facts, each with the line it stands in.

    Told only that a figure is wrong, the model left the line that had it and
    took the figure out of two others.
    """
    slips = [
        (f"{item['name']}的官职是{item['office']}，称呼是“{item['right']}”，不是“{item['wrong']}”", item["quotes"][0])
        for item in office_slips(project, text, _settled(project, index))
    ]
    slips += [(f"{item['fact']}，不是{item['said']}", item["quote"]) for item in clock_slips(text)[:3]]
    slips += [
        (f"比{item['time']}{item['distance']}，就是{item['right']}，不是{item['said']}", item["quote"]) for item in _shift_slips(project, text)
    ]
    slips += [
        (f"照尺度表，{item['fact']}，不是{item['said']}", item["quote"])
        for item in gap_slips(text, render_scales(project), chapter_day(project, index))[:3]
    ]
    return [f"{fact}（写错的是这一行：{line[:LINE_CHARS]}）" for fact, line in slips]
