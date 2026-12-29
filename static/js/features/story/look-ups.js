/* 考据资料：写之前查到的现实资料，作者可以看、可以不用、可以自己问一句。 */

function lookUpNotes() { return asArray(project?.research?.notes); }

// 网页地址来自搜索结果，只认 http/https。
function lookUpLink(source) {
  const url = String(source?.url || ""), name = escapeHtml(source?.title || source?.site || "来源");
  const from = source?.site ? `<small class="muted">（${escapeHtml(source.site)}）</small>` : "";
  return /^https?:\/\//i.test(url) ? `<a href="${escapeAttr(url)}" target="_blank" rel="noopener noreferrer nofollow">${name}</a>${from}` : `${name}${from}`;
}

function lookUpFact(fact) {
  const how = fact.differs ? `说法不一：${fact.differs}` : fact.sure ? "几处资料说法一致，或出自可靠来源" : "只有一处这样说，写手会写得含糊些";
  return `<li>${escapeHtml(fact.text)}<br><small class="muted">${escapeHtml(how)}</small><br><small>${asArray(fact.sources).map(lookUpLink).join("、")}</small></li>`;
}

function lookUpCard(note) {
  const facts = asArray(note.facts), clashes = asArray(note.clashes), off = note.enabled === false;
  const place = asArray(project.chapters).findIndex(chapter => chapter.id === note.chapter_id);
  const whose = note.by === "author" ? "你问的" : place >= 0 ? `写第 ${place + 1} 章前查的` : "自动查的";
  return `<article class="entry-card" data-note="${escapeAttr(note.id)}">
    <b>${escapeHtml(note.question)}</b> <span class="badge">${whose}</span>${off ? ' <span class="badge">不用</span>' : ""}
    ${facts.length && note.answered === false ? '<p class="warning-text">没有查到直接的答案，下面只是相关的资料。</p>' : ""}
    ${facts.length ? `<ul>${facts.map(lookUpFact).join("")}</ul>` : clashes.length ? "" : '<p class="muted">没有找到靠得住的资料。</p>'}
    ${clashes.length ? `<p class="warning-text">和本书设定不一样，没有给写手：</p><ul>${clashes.map(item => `<li>${escapeHtml(item.text)}<br><small class="muted">本书：${escapeHtml(item.with)}</small></li>`).join("")}</ul>` : ""}
    <div class="tool-actions">${facts.length ? `<button type="button" class="ghost" data-act="toggle">${off ? "重新用上" : "先不用"}</button>` : ""}<button type="button" class="ghost" data-act="drop">删除</button></div>
  </article>`;
}

function renderLookUps() {
  const notes = [...lookUpNotes()].reverse();
  $("#toolBody").innerHTML = `<label>想知道什么，直接问<input id="lookUpQuestion" maxlength="100" placeholder="例如：宋代仵作验尸先看什么，后看什么"></label>
    <p class="muted">这句话会原样发给搜索服务，别写人名和剧情。</p>
    <button type="button" class="wide" id="lookUpAsk">查一下</button>
    ${project.settings?.web_lookup === "off" ? '<p class="planning-status warning">“写之前自动查资料”现在关着，已经查到的照样会用。可以在“模型设置 → 联网检索”里打开。</p>' : ""}
    ${notes.map(lookUpCard).join("") || '<p class="empty-state">还没有查过。写下一章之前会自动查这一章用得上的，也可以先问一句。</p>'}`;
  $("#lookUpAsk").onclick = askLookUp;
  $$("#toolBody [data-note] [data-act]").forEach(button => button.onclick = async () => {
    const id = button.closest("[data-note]").dataset.note, note = lookUpNotes().find(item => item.id === id);
    if (!note) return;
    if (button.dataset.act === "drop") project.research.notes = lookUpNotes().filter(item => item.id !== id);
    else note.enabled = note.enabled === false;
    await keepLookUps();
    renderLookUps();
  });
}

async function keepLookUps() {
  editVersion += 1;
  updateCounts();
  await save("look-ups");
}

function addLookUps(notes) {
  const have = new Set(lookUpNotes().map(note => note.id));
  project.research.notes = [...lookUpNotes(), ...asArray(notes).filter(note => !have.has(note.id))];
}

async function askLookUp() {
  const question = $("#lookUpQuestion").value.trim(), button = $("#lookUpAsk"), projectId = project.id;
  if (question.length < 2) return toast("先写想知道什么");
  button.disabled = true;
  button.textContent = "正在查…";
  try {
    const found = await api("/api/research/ask", {method: "POST", body: JSON.stringify({project, question})});
    if (project.id !== projectId) return;
    addLookUps(found.notes);
    await keepLookUps();
    // 等的时候窗口可能已经换成了别的，不去盖它。
    if ($("#lookUpAsk")) renderLookUps();
    toast(asArray(found.said).join("；") || "查好了", 5000);
  } catch (error) {
    toast(error.message, 7000);
  } finally {
    button.disabled = false;
    button.textContent = "查一下";
  }
}

// 手动细化一章之前也先查；查不成从不拦着往下走。
async function lookUpForChapter(chapterId, instruction) {
  if (project.settings?.web_lookup === "off") return;
  const projectId = project.id;
  try {
    const found = await api("/api/research/look-up", {method: "POST", body: JSON.stringify({project, chapter_id: chapterId, instruction})});
    if (project.id !== projectId) return;
    addLookUps(found.notes);
    project.research.looked_up = asObject(found.looked_up);
    updateCounts();
    if (asArray(found.said).length) toast(found.said.join("；"), 5000);
  } catch (error) {
    console.warn("look-up skipped", error);
  }
}

function lookUpsModal() {
  collect();
  openToolModal("考据资料", "写每一章之前，先查这一章用得上的行当、制度和器物，查到的直接交给写手和审校。本书的设定永远优先。");
  renderLookUps();
}

Inkforge.register("lookUps", {open: lookUpsModal, forChapter: lookUpForChapter});
