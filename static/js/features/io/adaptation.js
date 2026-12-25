/* 改编输出: chapters as a script, a storyboard or a playable story.
   One request per chapter, so closing the window simply stops after the current one. */
let adaptationStop = false;

async function adaptationModal() {
  collect();
  const projectId = project.id, base = `/api/projects/${encodeURIComponent(projectId)}/adaptations`;
  openToolModal("改编输出", "把写好的章节改成剧本、漫剧分镜，或可以在浏览器里玩的互动故事。每章调用一次模型，原文不会改动。");
  try {
    if (!await save()) throw new Error("请先解决保存问题");
    const status = await api(base);
    if (project?.id === projectId && $("#toolBody")) renderAdaptation(base, status, Object.keys(status.formats)[0]);
  } catch (error) { if ($("#toolBody")) $("#toolBody").innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`; }
}

function renderAdaptation(base, status, format) {
  const labels = {ready: "已改编", stale: "原文已改，建议重做"};
  const ready = status.chapters.filter(item => item.formats[format]).length;
  $("#toolBody").innerHTML = `<div class="segmented" role="group" aria-label="改编格式">${Object.entries(status.formats).map(([key, label]) => `<label><input type="radio" name="adaptFormat" value="${key}" ${key === format ? "checked" : ""} data-ui-only><span>${escapeHtml(label)}</span></label>`).join("")}</div>
    <label class="toggle-row"><input type="checkbox" id="adaptAll" data-ui-only><span>全选没有改编或需要重做的章节</span></label>
    <div class="adapt-list">${status.chapters.map(item => `<label class="toggle-row"><input type="checkbox" class="adapt-pick" value="${escapeAttr(item.chapter_id)}" data-state="${item.formats[format] || ""}" data-ui-only><span>第 ${item.number} 章 ${escapeHtml(item.title)}<small>${labels[item.formats[format]] || "未改编"}</small></span></label>`).join("") || '<p class="empty-state">还没有写好的章节。</p>'}</div>
    <p id="adaptProgress" class="muted" aria-live="polite"></p>
    <div class="tool-actions"><button type="button" id="adaptRun">改编选中的章节</button><button type="button" class="ghost hidden" id="adaptStop">写完这章就停</button><button type="button" class="ghost" id="adaptDownload" ${ready ? "" : "disabled"}>导出已改编的 ${ready} 章</button></div>`;
  $$("[name=adaptFormat]").forEach(input => input.onchange = () => renderAdaptation(base, status, input.value));
  $("#adaptAll").onchange = event => $$(".adapt-pick").forEach(input => { input.checked = event.target.checked && input.dataset.state !== "ready"; });
  $("#adaptDownload").onclick = () => {
    const link = document.createElement("a");
    link.href = `${base}/${format}/download`; link.download = ""; link.click();
  };
  $("#adaptStop").onclick = () => { adaptationStop = true; $("#adaptProgress").textContent = "写完当前这章后停止"; };
  $("#adaptRun").onclick = workspaceGuard(async () => {
    const run = $("#adaptRun"), ids = $$(".adapt-pick:checked").map(input => input.value);
    if (!ids.length) throw new Error("请先勾选章节");
    adaptationStop = false;
    $$("[name=adaptFormat],.adapt-pick,#adaptAll").forEach(input => { input.disabled = true; });
    $("#adaptStop").classList.remove("hidden");
    let latest = status, failure = null;
    for (const [index, id] of ids.entries()) {
      if (adaptationStop || !run.isConnected) break;
      $("#adaptProgress").textContent = `正在改编第 ${index + 1} / ${ids.length} 章…`;
      try { latest = {...latest, ...await api(`${base}/${format}/${encodeURIComponent(id)}`, {method: "POST"})}; }
      catch (error) { failure = error; break; }
    }
    if (run.isConnected) renderAdaptation(base, latest, format);
    if (failure) throw failure;
    toast(adaptationStop ? "已停止，完成的章节都保留了" : "改编完成，可以导出", 5000);
  });
}
Inkforge.register("adaptation", {open: adaptationModal});
