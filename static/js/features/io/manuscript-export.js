// 作品导出（Word / PDF / Markdown / TXT / EPUB），是“导出”面板的第一部分；导出正文前先跑一遍 export-cleanup 检查。
const EXPORT_FORMATS = {
  docx: ["Word", "带封面、目录和页码，可以接着改。目录里要显示页码时，在 Word 里右键目录选“更新域”。"],
  pdf: ["PDF", "版式固定，适合阅读、打印和发给别人；目录可以点。"],
  md: ["Markdown", "纯文本加标题标记，适合放进笔记软件。"],
  txt: ["TXT", "纯文本，记事本和各种阅读器都能打开。"],
  epub: ["EPUB", "电子书，适合手机和阅读器。"],
};
const EXPORT_CONTENTS = {book: "整本小说", chapter: "当前这一章", range: "选几章", materials: "设定资料"};

function exportPreference(key, value) {
  try {
    if (value === undefined) return localStorage.getItem(`inkforge-export-${key}`) || "";
    localStorage.setItem(`inkforge-export-${key}`, value);
  } catch { /* 隐私模式下不记住就好 */ }
  return "";
}

function exportChoices(name, items, chosen, label) {
  return `<div class="field-block"><span class="field-label">${label}</span><span class="segmented" role="radiogroup" aria-label="${label}">${items.map(([value, text]) => `<label><input type="radio" name="${name}" value="${value}" ${value === chosen ? "checked" : ""} data-ui-only><span>${text}</span></label>`).join("")}</span></div>`;
}

function manuscriptExportForm() {
  const total = project.chapters.length, saved = exportPreference("format");
  return `<section class="export-book">
    ${exportChoices("pubContent", Object.entries(EXPORT_CONTENTS), "book", "导出什么")}
    <div id="pubRange" class="export-range hidden"><label>从第几章<input id="pubStart" type="number" min="1" max="${total}" value="1" data-ui-only></label><label>到第几章<input id="pubEnd" type="number" min="1" max="${total}" value="${total}" data-ui-only></label></div>
    ${exportChoices("pubFormat", Object.entries(EXPORT_FORMATS).map(([key, [name]]) => [key, name]), EXPORT_FORMATS[saved] ? saved : "docx", "存成什么")}
    <p id="pubHint" class="export-hint"></p>
    <label class="export-author">作者署名<input id="pubAuthor" placeholder="印在书名下面，可以不填" value="${escapeAttr(exportPreference("author"))}" data-ui-only></label>
    <details class="export-options"><summary>更多选项</summary>
      <div class="form-grid">
        <label data-export-for="text">章节编号<select id="pubNumber" data-ui-only><option value="cn">第一章 / 第十二章</option><option value="arabic">第1章 / 第12章</option></select></label>
        <label data-export-for="pdf">PDF 纸张<select id="pubPage" data-ui-only><option value="a4">A4，适合打印</option><option value="a5">A5，适合屏幕阅读</option></select></label>
      </div>
      <div class="pub-checks" data-export-for="text">
        <label><input type="checkbox" id="pubIndent" checked data-ui-only> 段首空两格</label>
        <label><input type="checkbox" id="pubIntro" data-ui-only> 附上故事简介</label>
        <label><input type="checkbox" id="pubLocked" data-ui-only> 只要已锁定的章节</label>
        <label data-export-for="txt"><input type="checkbox" id="pubBlank" checked data-ui-only> 段间空一行</label>
      </div>
    </details>
    <button type="button" id="pubExport"></button>
    <div id="pubCleanup" class="pub-cleanup hidden"></div><div id="pubExportResult" aria-live="polite"></div></section>`;
}

function exportSelection() {
  const content = $("[name=pubContent]:checked").value, format = $("[name=pubFormat]:checked").value;
  const current = project.chapters.findIndex(item => item.id === activeChapterId) + 1;
  const [start, end] = content === "chapter" ? [current, current] : content === "range" ? [+$("#pubStart").value || 1, +$("#pubEnd").value || 0] : [1, 0];
  return {content, format, start, end};
}

// 桌面端由窗口自己弹“另存为”，能知道存到了哪里；浏览器里走普通下载。
async function saveExportedFile(result, kind) {
  const bridge = window.pywebview?.api;
  if (bridge?.save_file) return bridge.save_file(result.filename, result.content_base64, kind);
  const bytes = Uint8Array.from(atob(result.content_base64), char => char.charCodeAt(0));
  downloadFile(result.filename, bytes, result.mime);
  return {status: "downloaded"};
}

function showExportResult(result, saved) {
  const box = $("#pubExportResult");
  if (!box) return;
  if (saved.status === "cancelled") { box.innerHTML = ""; return toast("没有保存"); }
  if (saved.status === "error") throw new Error(saved.message);
  const where = saved.path ? `已保存到 ${saved.path}` : `已导出 ${result.filename}`;
  const size = result.content === "materials" ? "" : `，${result.chapters.length} 章`;
  const missing = result.missing_characters?.length ? `<div class="planning-status warning">这台电脑的字体里没有这些字，PDF 里用 □ 代替了：${escapeHtml(result.missing_characters.slice(0, 40).join(" "))}</div>` : "";
  box.innerHTML = `<div class="planning-status success">${escapeHtml(where)}${size}，共 ${result.total_words.toLocaleString("zh-CN")} 字</div>${missing}${saved.path ? '<button type="button" class="ghost" id="pubReveal">打开所在文件夹</button>' : ""}`;
  if (saved.path) $("#pubReveal").onclick = async () => { if (!await window.pywebview.api.show_in_folder(saved.path)) toast("文件已经不在原来的位置了"); };
}

function bindManuscriptExport() {
  const refresh = () => {
    const {content, format} = exportSelection();
    const applies = {text: content !== "materials", txt: format === "txt", pdf: format === "pdf"};
    $("#pubRange").classList.toggle("hidden", content !== "range");
    $$("[data-export-for]").forEach(item => item.classList.toggle("hidden", !applies[item.dataset.exportFor]));
    $(".export-options").classList.toggle("hidden", !applies.text && !applies.pdf);
    $("#pubHint").textContent = content === "materials" ? `设定、规划、人物、世界书和线索整理成一份。${EXPORT_FORMATS[format][1]}` : EXPORT_FORMATS[format][1];
    $("#pubExport").textContent = `导出 ${EXPORT_FORMATS[format][0]}`;
  };
  $$("[name=pubContent],[name=pubFormat]").forEach(input => input.onchange = refresh);
  refresh();
  const runExport = async () => {
    const button = $("#pubExport"), {content, format, start, end} = exportSelection(), projectId = project.id;
    const author = $("#pubAuthor").value.trim();
    const options = {
      start, end, author, number_style: $("#pubNumber").value, page_size: $("#pubPage").value,
      only_locked: $("#pubLocked").checked, indent: $("#pubIndent").checked,
      blank_line: $("#pubBlank").checked, include_intro: $("#pubIntro").checked,
    };
    exportPreference("format", format);
    exportPreference("author", author);
    button.disabled = true;
    $("#pubExportResult").innerHTML = '<div class="planning-status working">正在排版……</div>';
    try {
      if (!await save("before-export")) throw new Error("请先解决保存问题，再导出");
      const result = await api(`/api/projects/${projectId}/export/manuscript`, {method: "POST", body: JSON.stringify({format, content: content === "materials" ? "materials" : "manuscript", options})});
      showExportResult({...result, content}, await saveExportedFile(result, EXPORT_FORMATS[format][0]));
    } catch (error) {
      if ($("#pubExportResult")) $("#pubExportResult").innerHTML = `<div class="planning-status error">${escapeHtml(error.message)}</div>`;
    } finally {
      button.disabled = false;
    }
  };
  // 导出正文前先检查所选章节（export-cleanup.js）；设定资料没有这一步。
  $("#pubExport").onclick = () => {
    const cleanup = window.Inkforge?.exportCleanup, {content, start, end} = exportSelection();
    if (!cleanup || content === "materials") return runExport();
    return cleanup.inline($("#pubCleanup"), {start, end}, () => {
      $("#pubCleanup").classList.add("hidden");
      return runExport();
    });
  };
}
