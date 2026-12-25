/* 样章重评: audit the same frozen chapters again to see whether the critic drifted. */
function renderJudgeSamples(report) {
  const chapters = asArray(project.chapters).map((item, index) => ({...item, number: index + 1})).filter(item => item.content?.trim());
  $("#toolBody").innerHTML = `${asArray(report.notes).map(note => `<p><b>${escapeHtml(note)}</b></p>`).join("")}
    ${report.samples.map(item => `<article class="entry-card"><b>${escapeHtml(item.title || "样章")}</b>
      <p>${item.runs.map(run => `<span class="badge" title="${escapeAttr(`${run.model || "未知模型"} · ${new Date(run.at).toLocaleString()}`)}">${run.score} 分${run.hard ? ` · 硬伤 ${run.hard}` : ""}</span>`).join(" ") || '<span class="muted">还没有评过</span>'}</p>
      <p class="muted">${item.spread === null ? "同一模型至少评两次才能看出波动。" : `当前模型的分数相差 ${item.spread} 分。`}${item.shift === null ? "" : `比上一个模型平均 ${item.shift > 0 ? "高" : "低"} ${Math.abs(item.shift)} 分。`}</p>
      <div class="tool-actions"><button type="button" data-sample-run="${escapeAttr(item.id)}">重评一次</button><button type="button" class="ghost" data-sample-drop="${escapeAttr(item.id)}">移除样章</button></div></article>`).join("") || '<p class="empty-state">先选两三章作为样章，最好好坏都有。</p>'}
    ${report.samples.length < report.max_samples && chapters.length ? `<div class="form-grid compact-grid"><label>添加样章<select id="sampleChapter" data-ui-only>${chapters.map(item => `<option value="${escapeAttr(item.id)}">第 ${item.number} 章 ${escapeHtml(item.title || "")}</option>`).join("")}</select></label></div><button type="button" class="wide ghost" id="sampleAdd">把这一章冻结为样章</button>` : ""}
    <button type="button" class="wide ghost" id="sampleBack">返回评分校准</button>`;
  const store = result => { project.judge_samples = result.samples; };
  if ($("#sampleAdd")) $("#sampleAdd").onclick = workspaceGuard(async () =>
    renderJudgeSamples((await toolResult("/api/judge-samples/freeze", {chapter_id: $("#sampleChapter").value}, store, "judge-samples")).report));
  $("#sampleBack").onclick = calibrationModal;
  $$("[data-sample-run]").forEach(button => button.onclick = workspaceGuard(async () => {
    button.textContent = "正在完整审校…";
    try {
      const result = await toolResult("/api/judge-samples/recheck", {id: button.dataset.sampleRun}, store, "judge-samples");
      if (button.isConnected) renderJudgeSamples(result.report);
    } finally { button.textContent = "重评一次"; }
  }));
  $$("[data-sample-drop]").forEach(button => button.onclick = workspaceGuard(async () => {
    if (!confirm("移除这篇样章和它的评分记录？章节正文不受影响。")) return;
    project.judge_samples = asArray(project.judge_samples).filter(item => item.id !== button.dataset.sampleDrop);
    editVersion += 1;
    await save("judge-samples");
    await judgeSamplesModal();
  }));
}

async function judgeSamplesModal() {
  collect();
  openToolModal("样章重评", "把同几章反复交给审校模型，看分数稳不稳。换模型或改提示词之后再评一次，就知道是文章变了还是标准变了。每次重评约等于一次完整审校的额度。");
  try { renderJudgeSamples(await api("/api/judge-samples/report", {method: "POST", body: JSON.stringify({project})})); }
  catch (error) { $("#toolBody").innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`; }
}
Inkforge.register("judgeSamples", {open: judgeSamplesModal});
