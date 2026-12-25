/* 上下文查看器: what the writer was given for each generation of a chapter. */
async function contextReportModal(chapterId = activeChapterId) {
  collect();
  const projectId = project.id;
  openToolModal("上下文查看器", "查看写某一章时，模型实际收到了什么、哪些内容没有发出去。");
  try {
    const items = asArray(await api(`/api/projects/${encodeURIComponent(projectId)}/context-snapshots?limit=100`));
    if (project?.id !== projectId || !$("#toolBody")) return;
    const known = new Set(items.map(item => item.chapter_id));
    const chapters = project.chapters.map((item, index) => ({...item, number: index + 1})).filter(item => known.has(item.id));
    if (!chapters.length) { $("#toolBody").innerHTML = '<p class="empty-state">还没有记录。写过一章之后就能在这里查看。</p>'; return; }
    const current = known.has(chapterId) ? chapterId : chapters.at(-1).id;
    const rows = items.filter(item => item.chapter_id === current);
    const option = item => `<option value="${escapeAttr(item.id)}">${escapeHtml(new Date(item.created_at).toLocaleString())} · 约 ${(+item.estimated_tokens || 0).toLocaleString()} tokens</option>`;
    $("#toolBody").innerHTML = `<div class="form-grid compact-grid">
        <label>章节<select id="reportChapter" data-ui-only>${chapters.map(item => `<option value="${escapeAttr(item.id)}" ${item.id === current ? "selected" : ""}>第 ${item.number} 章 ${escapeHtml(item.title || "")}</option>`).join("")}</select></label>
        <label>哪一次生成<select id="reportRun" data-ui-only>${rows.map(option).join("")}</select></label>
        <label class="span-two">和另一次比较（可不选）<select id="reportCompare" data-ui-only><option value="">不比较</option>${items.map(item => {
          const chapterItem = chapters.find(row => row.id === item.chapter_id);
          return option(item).replace('">', `">第 ${chapterItem?.number || "?"} 章 · `);
        }).join("")}</select></label></div><div id="reportBody"></div>`;
    const show = async () => {
      const id = $("#reportRun").value, compare = $("#reportCompare").value;
      const report = await api(`/api/context-report/${encodeURIComponent(id)}${compare && compare !== id ? `?compare_to=${encodeURIComponent(compare)}` : ""}`);
      if ($("#reportRun")?.value === id) $("#reportBody").innerHTML = contextReportHtml(report);
    };
    $("#reportChapter").onchange = () => contextReportModal($("#reportChapter").value);
    $("#reportRun").onchange = $("#reportCompare").onchange = workspaceGuard(show);
    await show();
  } catch (error) { if ($("#toolBody")) $("#toolBody").innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`; }
}

function contextReportHtml(report) {
  return `<p>${report.model ? `模型 ${escapeHtml(report.model)}，` : ""}约 ${(+report.estimated_tokens || 0).toLocaleString()} tokens。</p>
    ${asArray(report.notes).length ? `<section class="entry-card"><b>需要留意</b>${report.notes.map(note => `<p class="warning-text">${escapeHtml(note)}</p>`).join("")}</section>` : '<p class="muted">关键内容都已发送，没有发现缺口。</p>'}
    ${asArray(report.changes).length ? `<table class="evaluation-table"><thead><tr><th>内容</th><th>对照</th><th>这次</th></tr></thead><tbody>${report.changes.map(row => `<tr><td>${escapeHtml(row.name)}</td><td>${row.before}</td><td>${row.after}</td></tr>`).join("")}</tbody></table>` : ""}
    ${report.groups.map(group => `<details class="settings-section"><summary>${escapeHtml(group.name)} · ${group.tokens.toLocaleString()} tokens · ${Math.round(group.share * 100)}%</summary>
      ${group.sections.map(item => `<details class="entry-card"><summary>${escapeHtml(item.name)} · ${escapeHtml(item.status)}${item.tokens ? ` · ${item.tokens} tokens` : ""}</summary>${item.reason ? `<p class="muted">${escapeHtml(item.reason)}</p>` : ""}${item.content ? `<pre class="report-text">${escapeHtml(item.content)}</pre>` : ""}</details>`).join("")}</details>`).join("")}`;
}
Inkforge.register("contextReport", {open: contextReportModal});
