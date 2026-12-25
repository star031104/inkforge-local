/* 质量债: small problems of accepted chapters, settled arc by arc. */
function renderSmallIssues(board) {
  const counts = asObject(board.counts);
  $("#toolBody").innerHTML = `<p>待处理 ${counts.open || 0} 条，已排入精修 ${counts.queued || 0} 条，已解决 ${counts.fixed || 0} 条，已忽略 ${counts.dismissed || 0} 条。</p>
    ${board.recurring ? `<section class="entry-card"><b>反复出现，写下一章时会提醒写手</b><pre class="report-text">${escapeHtml(board.recurring)}</pre></section>` : ""}
    ${board.arcs.length ? `<div class="tool-actions"><button type="button" id="issuesQueue">把选中的排入精修</button><button type="button" class="ghost" id="issuesDismiss">忽略选中的</button></div>` : '<p class="empty-state">没有待处理的小问题。自动写作通过一章后，没有拦下它的小问题会记在这里。</p>'}
    ${board.arcs.map((arc, index) => `<details class="settings-section" ${index ? "" : "open"}><summary>第 ${arc.start} 到 ${arc.end} 章 · ${arc.items.length} 条</summary>
      <label class="toggle-row"><input type="checkbox" class="issues-all" data-ui-only><span>全选这一段</span></label>
      ${arc.items.map(item => `<label class="entry-card issue-row"><input type="checkbox" class="issue-pick" value="${escapeAttr(item.id)}" ${item.status === "open" ? "" : "disabled"} data-ui-only><span><b>第 ${item.chapter_number} 章 · ${escapeHtml(item.category)}</b>${item.status === "queued" ? ' <span class="badge">已排入精修</span>' : ""}<br>${escapeHtml(item.message)}${item.quote ? `<br><small class="muted">“${escapeHtml(item.quote)}”</small>` : ""}${item.suggestion ? `<br><small class="muted">建议：${escapeHtml(item.suggestion)}</small>` : ""}</span></label>`).join("")}</details>`).join("")}`;
  $$(".issues-all").forEach(input => input.onchange = () => input.closest("details").querySelectorAll(".issue-pick:not(:disabled)").forEach(pick => { pick.checked = input.checked; }));
  const settle = action => workspaceGuard(async () => {
    const ids = $$(".issue-pick:checked").map(input => input.value);
    if (!ids.length) throw new Error("请先勾选要处理的问题");
    const result = await toolMutation("/api/small-issues/settle", {ids, action}, "small-issues");
    renderSmallIssues(result.board);
    toast(action === "queue" ? `已排入精修 ${result.changed} 条，运行“AI 自动精修”时处理` : `已忽略 ${result.changed} 条`, 5000);
  });
  if ($("#issuesQueue")) { $("#issuesQueue").onclick = settle("queue"); $("#issuesDismiss").onclick = settle("dismiss"); }
}

async function smallIssuesModal() {
  collect();
  openToolModal("质量债清单", "没有拦下章节的小问题先记在这里，写完一段故事弧再集中处理。系统不会自动改动已经通过的正文。");
  try { renderSmallIssues(await api("/api/small-issues/board", {method: "POST", body: JSON.stringify({project})})); }
  catch (error) { $("#toolBody").innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`; }
}
Inkforge.register("smallIssues", {open: smallIssuesModal});
