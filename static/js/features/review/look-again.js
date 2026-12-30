/* Every written chapter, looked through once more by the program: what it found, and what of it goes on the refinement's list. */
(function (global) {
  "use strict";
  const READ_BEFORE = "前面的章写过";
  const ROWS = [
    ["手上的小动作，每千字几处", "hands", ""], ["写心里想什么的话，每千字几处", "mind", ""],
    ["叙述一句平均几个字", "sentence", ""], ["三十个字以上的对白", "long", "%"],
  ];
  const MARKS = {"&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;"};
  const list = value => Array.isArray(value) ? value : [];
  const safe = value => String(value ?? "").replace(/[&<>"']/g, mark => MARKS[mark]);

  function card(item, ticked) {
    const beside = list(item.beside).map(row => `<br><small class="muted">第 ${+row.chapter} 章写的是：“${safe(row.quote)}”</small>`).join("");
    const unsaid = list(item.evidence).filter(row => !String(item.message).includes(row.quote));
    const where = beside ? "" : unsaid.map(row => `<br><small class="muted">原文：${safe(row.quote)}</small>`).join("");
    return `<label class="audit-choice"><input type="checkbox" class="look-pick" value="${safe(item.key)}" ${ticked ? "checked" : ""} data-ui-only>`
      + `<span><b>第 ${+item.number} 章 · ${safe(item.category)}</b><br>${safe(item.message)}${where}${beside}</span></label>`;
  }

  function prose(numbers) {
    if (!numbers || !numbers.book) return "";
    const rows = ROWS.map(([name, key, unit]) => `<tr><th>${name}</th><td>${+numbers.book[key]}${unit}</td><td>${+numbers.lately[key]}${unit}</td>`
      + `<td>${list(numbers.human[key]).map(value => +value).join("–")}${unit}</td></tr>`).join("");
    return `<details><summary><b>文字是什么做成的，和人写的比一比</b></summary><div class="workspace-table"><table><thead><tr><th></th><th>全书</th><th>最近三章</th><th>人写的</th></tr></thead>`
      + `<tbody>${rows}</tbody></table></div><p class="muted">“人写的”是${safe(numbers.models)}里数出来的，不是非要一样；差出好几倍的，写下一章时会提醒写手。</p></details>`;
  }

  function html(look) {
    if (!look || !Array.isArray(look.chapters)) return "";
    const rows = look.chapters.flatMap(chapter => list(chapter.findings).map(item => ({...item, number: chapter.number})));
    const again = rows.filter(item => item.category === READ_BEFORE), others = rows.filter(item => item.category !== READ_BEFORE);
    const asked = list(look.asked);
    return `<h3>写好的章，程序从头又查了一遍</h3><div class="entry-card">
      <p>${rows.length ? `查出 ${rows.length} 处。这一步不花钱，也没有改动正文。` : "没有查出要改的地方。这一步不花钱。"}</p>
      ${others.length ? `<details open><summary><b>写错的、对不上的 · ${others.length} 处</b></summary>${others.map(item => card(item, true)).join("")}</details>` : ""}
      ${again.length ? `<details><summary><b>前面的章写过，又写了一遍 · ${again.length} 章</b></summary>
        <label class="audit-choice"><input type="checkbox" id="lookAll" data-ui-only><span>全选这些章</span></label>${again.map(item => card(item, false)).join("")}</details>` : ""}
      ${rows.length ? `<button type="button" class="wide" id="lookToList">把勾上的放进精修清单</button><p class="muted">放进清单还不花钱。什么时候让 AI 照着改，到“精修任务队列”里由你来点，一章算一次精修。</p>` : ""}
      ${asked.length ? `<details><summary><b>书里自己问过、程序没有找到回答的 · ${asked.length} 个</b></summary>${asked.map(item => `<p>第 ${list(item.chapters).map(Number).join("、")} 章：${safe(item.question)}</p>`).join("")}
        <p class="muted">后面还有章要写的，排计划时会提醒它答；已经写完的，可以在“精修任务队列”里写一条，指定哪一章补上。</p></details>` : ""}
      ${prose(look.prose)}</div>`;
  }

  global.inkforgeLookAgain = Object.freeze({html, READ_BEFORE});
})(window);

function lookAgainActions() {
  if (!$("#lookToList")) return;
  if ($("#lookAll")) $("#lookAll").onchange = event => event.target.closest("details").querySelectorAll(".look-pick").forEach(pick => { pick.checked = event.target.checked; });
  $("#lookToList").onclick = async () => {
    const keys = $$(".look-pick:checked").map(pick => pick.value);
    if (!keys.length) return toast("先勾上要改的");
    try {
      const result = await api("/api/project/repairs/found", {method: "POST", body: JSON.stringify({project, keys})});
      project = normalizeProject(result.project);
      updateCounts();
      toast(result.added ? `已放进精修清单 ${result.added} 条` : "这些已经在清单上了", 6000);
    } catch (error) { toast(error.message, 6000); }
  };
}
