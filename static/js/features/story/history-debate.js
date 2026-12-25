/* Historical-fiction tools and the debate / confrontation workbench (交锋场景). */
const DEBATE_FIELDS = [
  ["topic", "辩题", "这场交锋到底争什么"],
  ["venue_and_judge", "场合与裁决者", "在哪里交锋，最后由谁拍板"],
  ["stakes", "赌注", "输赢各意味着什么"],
  ["opponent_strongest_arguments", "对手最强论点（每行一条，最多 3 条）", "以对手本人的立场、术语写足，不得写弱"],
  ["protagonist_arguments", "主角论点", "必须在当时的知识与语境中成立"],
  ["protagonist_weak_points", "主角软肋", "对手能抓住的漏洞"],
  ["opponent_counterattack", "对手反击", "对手如何抓住软肋反击"],
  ["outcome_and_cost", "结果与代价", "胜负由利益与权力决定；主角付出什么"]
];

function hasDebateContent(debate) {
  return DEBATE_FIELDS.some(([key]) => key === "opponent_strongest_arguments" ? asArray(debate?.[key]).some(x => String(x || "").trim()) : String(debate?.[key] || "").trim());
}

function currentChapterDebate(c) {
  for (const holder of [asObject(c?.plan), asObject(c?.route)]) {
    if (hasDebateContent(asObject(holder.debate))) return asObject(holder.debate);
  }
  return {};
}

function planningRouteFor(c) {
  if (!c?.route_id) return null;
  for (const volume of asArray(project?.planning?.volumes)) {
    const route = asArray(volume.chapters).find(item => item?.id === c.route_id);
    if (route) return route;
  }
  return null;
}

function storeChapterDebate(c, debate) {
  // Keep plan, chapter route and the planning route in sync so a later
  // re-plan or route re-apply does not silently drop the author's fields.
  const holders = [c.plan = asObject(c.plan), c.route && typeof c.route === "object" ? c.route : null, planningRouteFor(c)].filter(Boolean);
  for (const holder of holders) {
    if (debate) holder.debate = debate; else delete holder.debate;
  }
}

function debateModal() {
  collect();
  const targetId = activeChapterId, projectId = project.id;
  const c = chapterById(targetId);
  if (!c) return;
  const d = currentChapterDebate(c);
  $("#modalTitle").textContent = `交锋场景 · ${c.title || "本章"}`;
  $("#modalBody").innerHTML = `<p class="workspace-intro">只在辩论、论战、廷议、问对等以言辞对抗为主的章节填写。填写后，写作会注入“交锋结构”，审计会额外检查对手是否被写弱、主角是否靠现代金句取胜、结果是否由利益与权力决定并付出代价。普通章节留空即可，不增加任何调用。</p>
    <div class="form-grid debate-grid">${DEBATE_FIELDS.map(([key, label, hint]) => {
      const value = key === "opponent_strongest_arguments" ? asArray(d[key]).join("\n") : String(d[key] || "");
      return `<label>${label}<textarea id="debate-${key}" rows="${key === "opponent_strongest_arguments" ? 4 : 2}" placeholder="${escapeHtml(hint)}">${escapeHtml(value)}</textarea></label>`;
    }).join("")}</div>
    <div class="audit-actions"><button type="button" id="debateSave">保存交锋结构</button><button type="button" class="ghost" id="debateClear">清空（本章不是交锋场景）</button></div>`;
  const persist = debate => {
    if (project.id !== projectId) return toast("作品已切换，未保存交锋结构", 5000);
    const target = chapterById(targetId);
    if (!target) return;
    storeChapterDebate(target, debate);
    dirty(); $("#modal").close();
    toast(debate ? "交锋结构已保存" : "已清空本章交锋结构");
  };
  $("#debateSave").onclick = () => {
    const debate = {};
    for (const [key] of DEBATE_FIELDS) {
      const raw = $(`#debate-${key}`).value;
      debate[key] = key === "opponent_strongest_arguments" ? raw.split("\n").map(x => x.trim()).filter(Boolean).slice(0, 3) : raw.trim();
    }
    persist(hasDebateContent(debate) ? debate : null);
  };
  $("#debateClear").onclick = () => persist(null);
  $("#modal").showModal();
}

function formatEraTerm(rule) {
  const year = value => Number.isFinite(value) ? String(value) : "";
  return [rule.term || "", year(rule.from_year), year(rule.to_year), rule.note || ""].join(" | ");
}

function parseEraTerms(text) {
  const year = value => { const parsed = parseInt(String(value || "").trim(), 10); return Number.isFinite(parsed) ? parsed : null; };
  return String(text || "").split("\n").map(line => line.split(/[|｜]/).map(part => part.trim())).filter(parts => parts[0]).map(([term, from, to, ...note]) => ({term, from_year: year(from), to_year: year(to), note: note.join(" ").trim()}));
}

function eraTermsModal() {
  collect();
  const projectId = project.id;
  const rules = asArray(asObject(project.governance).era_terms);
  $("#modalTitle").textContent = "称谓与官制的年代规则";
  $("#modalBody").innerHTML = `<p class="workspace-intro">每行一条：<code>用语 | 起始年 | 截止年 | 说明</code>。公元前写负数，年份留空表示不限。章节填写故事年份后，正文在有效年代之外使用这些词，会在审计中标为“称谓与官制”问题。</p>
    <textarea id="eraTermsText" rows="10" placeholder="皇帝 | -221 | | 秦统一后始称皇帝&#10;朕 | -221 | | 秦以后为天子专用自称">${escapeHtml(rules.map(formatEraTerm).join("\n"))}</textarea>
    <div class="audit-actions"><button type="button" id="eraTermsSave">保存规则</button></div>`;
  $("#eraTermsSave").onclick = () => {
    if (project.id !== projectId) return toast("作品已切换，未保存规则", 5000);
    project.governance = asObject(project.governance);
    project.governance.era_terms = parseEraTerms($("#eraTermsText").value);
    dirty(); $("#modal").close();
    toast(`已保存 ${project.governance.era_terms.length} 条年代规则`);
  };
  $("#modal").showModal();
}

/* Web-novel realm ladder (governance.power_system) and characters' starting levels. */
function powerSystemModal() {
  collect();
  const projectId = project.id;
  project.governance = asObject(project.governance);
  const ps = asObject(project.governance.power_system);
  const levels = asArray(ps.levels).join("\n");
  const starts = asArray(project.characters).filter(c => c && c.name).map(c => `${c.name} | ${c.power_level || ""}`).join("\n");
  $("#modalTitle").textContent = "等级体系与爽点节奏";
  $("#modalBody").innerHTML = `<p class="workspace-intro">填写本书自己的等级阶梯（从低到高，每行一级）。审计会按已接受章节推算人物当前等级：无交代的倒退标为高严重度，一次跨越过多等级标为中严重度；连续多章没有兑现或爽点时给出提示。留空即关闭。</p>
    <div class="form-grid compact-grid">
      <label>体系名称<input id="psName" value="${escapeAttr(ps.name || "境界")}" placeholder="境界 / 等级 / 段位"></label>
      <label>单次最多跨几级<input id="psJump" type="number" min="1" max="9" value="${escapeAttr(String(ps.max_jump || 1))}"></label>
      <label>爽点间隔提示（章，0 关闭）<input id="psGap" type="number" min="0" max="20" value="${escapeAttr(String(ps.payoff_gap ?? 3))}"></label>
      <label class="check-field"><input id="psRegression" type="checkbox" ${ps.allow_regression ? "checked" : ""}> 允许无交代的倒退</label>
      <label class="span-two">等级阶梯（低 → 高）<textarea id="psLevels" rows="6" placeholder="炼气&#10;筑基&#10;金丹&#10;元婴">${escapeHtml(levels)}</textarea></label>
      <label class="span-two">人物初始等级（人物 | 等级）<textarea id="psStarts" rows="5">${escapeHtml(starts)}</textarea></label>
    </div>
    <div class="audit-actions"><button type="button" id="psSave">保存</button></div>`;
  $("#psSave").onclick = () => {
    if (project.id !== projectId) return toast("作品已切换，未保存", 5000);
    const list = $("#psLevels").value.split("\n").map(item => item.trim()).filter(Boolean);
    project.governance = asObject(project.governance);
    project.governance.power_system = {enabled: list.length > 0, name: $("#psName").value.trim() || "境界", levels: list,
      max_jump: Math.max(1, parseInt($("#psJump").value, 10) || 1), payoff_gap: Math.max(0, parseInt($("#psGap").value, 10) || 0),
      allow_regression: $("#psRegression").checked};
    const starts = new Map($("#psStarts").value.split("\n").map(line => line.split(/[|｜]/).map(part => part.trim())).filter(parts => parts[0]).map(([name, level]) => [name, level || ""]));
    for (const c of asArray(project.characters)) if (c && starts.has(c.name)) c.power_level = starts.get(c.name);
    dirty(); $("#modal").close();
    toast(list.length ? `已保存 ${list.length} 级${project.governance.power_system.name}` : "已关闭等级体系检查");
  };
  $("#modal").showModal();
}

/* Progress of a verification re-audit (audit_mode "verify"), shown in the audit card. */
function auditVerificationNotice(r) {
  if (r?.audit_mode !== "verify") return "";
  const resolved = asArray(r.resolved_issues), prior = asArray(r.prior_issue_ids);
  const open = asArray(r.issues).filter(x => x?.verification).length;
  const fresh = asArray(r.issues).filter(x => !x?.verification).length;
  const list = resolved.length ? `<details><summary>已解决的问题（${resolved.length}）</summary>${resolved.map(x => `<p><s>${escapeHtml(x.category || "")} · ${escapeHtml(x.message || "")}</s></p>`).join("")}</details>` : "";
  return `<div class="planning-status ${open || fresh ? "warning" : "success"}">修订复核：上轮 ${prior.length} 条问题已解决 ${resolved.length} 条、仍存 ${open} 条；改动句新增 ${fresh} 条。未改动的句子不再重新挑错。</div>${list}`;
}

/* Serious findings the second look rejected: visible, but they cost no points. */
function auditDismissedNotice(r) {
  const items = asArray(r?.dismissed_issues);
  if (!items.length) return "";
  return `<details><summary>复判后不算问题（${items.length}）</summary>${items.map(x => `<p><b>${escapeHtml(x.category || "")}</b> · ${escapeHtml(x.message || "")}<br><span class="muted">${escapeHtml(x.reason || "")}</span></p>`).join("")}</details>`;
}

if ($("#debateWorkbenchBtn")) $("#debateWorkbenchBtn").onclick = debateModal;
if ($("#eraTermsBtn")) $("#eraTermsBtn").onclick = eraTermsModal;
if ($("#powerSystemBtn")) $("#powerSystemBtn").onclick = powerSystemModal;

Inkforge.register("historyDebate", {
  debateModal,
  eraTermsModal,
  powerSystemModal,
  auditVerificationNotice,
  auditDismissedNotice,
  currentChapterDebate,
  hasDebateContent,
});
