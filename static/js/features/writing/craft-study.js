/* 拆书与写法: technique cards learned from style references or the book itself. */
const CRAFT_FIELDS = {structure: "场面结构", pacing: "节奏", dialogue: "对白", information: "信息揭示", endings: "收尾"};

function craftCard(card, index) {
  return `<article class="entry-card">
    <label class="toggle-row"><input type="checkbox" data-craft-on="${index}" ${card.enabled ? "checked" : ""} data-ui-only><span>${escapeHtml(card.name)}<small>勾选后用于规划和写作，最多同时用两张</small></span></label>
    ${Object.entries(CRAFT_FIELDS).filter(([key]) => card[key]).map(([key, label]) => `<p><b>${label}</b>：${escapeHtml(card[key])}</p>`).join("")}
    ${asArray(card.techniques).map(item => `<p><b>${escapeHtml(item.name)}</b>：${escapeHtml(item.how)}${item.when ? `（${escapeHtml(item.when)}）` : ""}<br><small class="muted">原文依据：“${escapeHtml(item.quote)}”，不会发给写手</small></p>`).join("")}
    ${asArray(card.avoid).map(item => `<p class="muted">避免：${escapeHtml(item)}</p>`).join("")}
    ${asArray(card.rule_check).some(row => row.strict) ? `<p class="warning-text">这份样文常被本地规则误判：${card.rule_check.filter(row => row.strict).map(row => `${escapeHtml(row.category)}（${row.segments}/${row.total} 段）`).join("、")}。如果你喜欢这种写法，这几类提醒可以少信一些。</p>` : ""}
    <button type="button" class="ghost" data-craft-delete="${index}">删除</button></article>`;
}

function renderCraftStudies() {
  const styles = asArray(project.references).filter(item => item?.kind === "style");
  const cards = asArray(project.craft_studies);
  $("#toolBody").innerHTML = `<section class="entry-card"><b>选择样文</b>
      ${styles.map(item => `<label class="toggle-row"><input type="checkbox" class="craft-source" value="${escapeAttr(item.id)}" data-ui-only><span>${escapeHtml(item.name || "未命名样文")}<small>${(+item.char_count || String(item.text || "").length).toLocaleString()} 字</small></span></label>`).join("") || '<p class="muted">还没有文风样文。</p>'}
      <div class="tool-actions"><button type="button" id="craftStudy" ${styles.length ? "" : "disabled"}>拆解选中的样文</button><button type="button" class="ghost" id="craftOwn">拆解本书已定稿章节</button><button type="button" class="ghost" id="craftUpload">上传样文</button></div></section>
    ${cards.map(craftCard).join("") || '<p class="empty-state">拆解完成后，写法卡会出现在这里。</p>'}`;
  const study = async ids => {
    const buttons = $$("#craftStudy,#craftOwn");
    buttons.forEach(button => { button.disabled = true; });
    try {
      toast("正在拆解，会调用一到三次模型…", 5000);
      await toolResult("/api/craft-study", {source_ids: ids}, result => { project.craft_studies = [result.card, ...asArray(project.craft_studies)]; }, "craft-study");
      toast("写法卡已生成，看过之后勾选才会生效", 5000);
    } finally { if ($("#craftStudy")) renderCraftStudies(); }
  };
  $("#craftStudy").onclick = workspaceGuard(() => {
    const ids = $$(".craft-source:checked").map(input => input.value);
    if (!ids.length) throw new Error("请先勾选样文");
    return study(ids);
  });
  $("#craftOwn").onclick = workspaceGuard(() => study(["own"]));
  $("#craftUpload").onclick = () => referencesModal("style");
  $$("[data-craft-on]").forEach(input => input.onchange = workspaceGuard(async () => {
    const card = project.craft_studies[+input.dataset.craftOn];
    if (input.checked && project.craft_studies.filter(item => item.enabled).length >= 2) {
      input.checked = false;
      throw new Error("最多同时使用两张写法卡，请先关掉一张");
    }
    card.enabled = input.checked;
    editVersion += 1;
    await save("craft-study");
  }));
  $$("[data-craft-delete]").forEach(button => button.onclick = workspaceGuard(async () => {
    const card = project.craft_studies[+button.dataset.craftDelete];
    if (!confirm(`删除写法卡“${card.name}”？`)) return;
    project.craft_studies = project.craft_studies.filter(item => item !== card);
    editVersion += 1;
    await save("craft-study");
    renderCraftStudies();
  }));
}

function craftStudyModal() {
  collect();
  openToolModal("拆书与写法", "从你喜欢的文章里总结场面、节奏、对白等写法。写手只会收到写法，不会收到原文、人名和情节。");
  renderCraftStudies();
}
Inkforge.register("craftStudy", {open: craftStudyModal});
