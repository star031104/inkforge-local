/* 剧情推演: compare routes for the next chapters; only a chosen one changes the plan. */
function plotPathCard(path, session) {
  const chosen = session.chosen === path.id;
  return `<article class="entry-card"><h4>${escapeHtml(path.name)}${chosen ? ' <span class="badge memory">已采用</span>' : ""}</h4>
    <p>${escapeHtml(path.premise)}</p>
    ${[["gain", "读者得到"], ["cost", "人物代价"], ["risk", "写作风险"]].filter(([key]) => path[key]).map(([key, label]) => `<p class="muted">${label}：${escapeHtml(path[key])}</p>`).join("")}
    ${path.steps.map(step => `<details open><summary>第 ${step.number} 章</summary><p>${escapeHtml(step.goal)}</p>${[["conflict", "冲突"], ["turning_point", "转折"], ["ending_hook", "章末"]].filter(([key]) => step[key]).map(([key, label]) => `<p class="muted">${label}：${escapeHtml(step[key])}</p>`).join("")}</details>`).join("")}
    ${asArray(path.warnings).map(note => `<p class="warning-text">${escapeHtml(note)}</p>`).join("")}
    <button type="button" class="wide" data-path="${escapeAttr(path.id)}">${chosen ? "重新写入这条走向" : "采用这条走向"}</button></article>`;
}

function renderPlotPaths() {
  const session = asObject(project.plot_paths), paths = asArray(session.paths);
  $("#toolBody").innerHTML = `<div class="form-grid compact-grid">
      <label>推演几章<input id="pathSpan" type="number" min="1" max="6" value="${asArray(session.chapters).length || 3}" data-ui-only></label>
      <label class="span-two">你的想法（可留空）<textarea id="pathWish" rows="2" maxlength="800" placeholder="例如：希望女主在这几章第一次输" data-ui-only></textarea></label></div>
    <button type="button" class="wide" id="pathPropose">${paths.length ? "重新推演" : "开始推演"}</button>
    ${paths.length ? `<p class="muted">从第 ${session.after_chapter} 章之后开始推演。采用后只改写这几章的路线，已写和锁定的章节不变。</p><div class="path-grid">${paths.map(path => plotPathCard(path, session)).join("")}</div>` : ""}`;
  $("#pathPropose").onclick = workspaceGuard(async () => {
    $("#pathPropose").textContent = "正在推演，通常需要一两分钟…";
    try {
      await toolResult("/api/plot-paths/propose", {span: +$("#pathSpan").value || 3, wish: $("#pathWish").value.trim()},
        result => { project.plot_paths = result.session; }, "plot-paths");
    } finally { if ($("#pathPropose")) $("#pathPropose").textContent = "重新推演"; }
    if ($("#pathPropose")) renderPlotPaths();
  });
  $$("[data-path]").forEach(button => button.onclick = workspaceGuard(async () => {
    const result = await toolMutation("/api/plot-paths/choose", {id: button.dataset.path}, "plot-path-chosen");
    renderPlotPaths();
    toast(`已改写第 ${result.chapters.join("、")} 章的路线`, 5000);
  }));
}

function plotPathsModal() {
  openToolModal("剧情推演", "动笔之前，先比较接下来几章的三种走法。推演会调用一次规划模型，采用之前不会改动任何内容。");
  renderPlotPaths();
}
Inkforge.register("plotPaths", {open: plotPathsModal});
