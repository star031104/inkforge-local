/* 伏笔面板: the whole ledger grouped by what the author can do next. */
const THREAD_WINDOWS = {immediate: "马上", near_term: "近几章", mid_arc: "故事弧中段", slow_burn: "慢线", endgame: "终局"};

function threadCard(item, targets) {
  const closed = item.group === "closed", deferred = item.group === "deferred";
  const others = targets.filter(target => target.id !== item.id);
  return `<article class="entry-card" data-thread="${escapeAttr(item.id)}">
    <b>${escapeHtml(item.title)}</b> <span class="badge">${item.tier === "main" ? "主线" : "支线"}</span>
    <p class="muted">第 ${item.created_chapter || "?"} 章埋下，最近在第 ${item.last_advanced_chapter || "?"} 章推进</p>
    ${item.latest ? `<p>${escapeHtml(item.latest)}</p>` : ""}
    ${item.expected_payoff ? `<p class="muted">预期回收：${escapeHtml(item.expected_payoff)}</p>` : ""}
    ${item.payoff ? `<p class="muted">说明：${escapeHtml(item.payoff)}</p>` : ""}
    <div class="tool-actions">
      ${closed || deferred ? '<button type="button" class="ghost" data-act="reopen">重新打开</button>' : `
        <button type="button" class="ghost" data-act="close">标为已回收</button>
        <button type="button" class="ghost" data-act="defer">先放一放</button>
        <button type="button" class="ghost" data-act="tier" data-value="${item.tier === "main" ? "minor" : "main"}">改为${item.tier === "main" ? "支线" : "主线"}</button>
        <select data-act="window" aria-label="回收时机" data-ui-only>${Object.entries(THREAD_WINDOWS).map(([key, label]) => `<option value="${key}" ${key === item.window ? "selected" : ""}>回收：${label}</option>`).join("")}</select>
        ${others.length ? `<select data-act="merge" aria-label="并入另一条伏笔" data-ui-only><option value="">并入…</option>${others.map(target => `<option value="${escapeAttr(target.id)}">${escapeHtml(target.title)}</option>`).join("")}</select>` : ""}`}
    </div></article>`;
}

function renderThreadBoard(board) {
  const targets = asArray(board.groups).filter(group => !["closed", "deferred"].includes(group.key)).flatMap(group => group.items);
  $("#toolBody").innerHTML = `<p>下一章是第 ${board.next_chapter} 章，目前有 ${board.open_count} 条未回收的伏笔。</p>
    ${board.duplicates.length ? `<section class="entry-card"><b>可能重复</b>${board.duplicates.map((pair, index) => `<p>“${escapeHtml(pair.drop_title)}”和“${escapeHtml(pair.keep_title)}” <button type="button" class="ghost" data-pair="${index}">合并成后一条</button></p>`).join("")}</section>` : ""}
    ${board.groups.map(group => `<details class="settings-section" ${group.items.length && group.key !== "closed" ? "open" : ""}><summary>${escapeHtml(group.label)} ${group.items.length}</summary>${group.items.map(item => threadCard(item, targets)).join("") || '<p class="empty-state">没有伏笔</p>'}</details>`).join("")}`;
  const act = async (action, threadId, extra = {}) => {
    const result = await toolMutation("/api/threads/action", {action, thread_id: threadId, ...extra}, "thread-board");
    renderThreadBoard(result.board);
  };
  $$("[data-pair]").forEach(button => button.onclick = workspaceGuard(() => {
    const pair = board.duplicates[+button.dataset.pair];
    return act("merge", pair.drop, {target_id: pair.keep});
  }));
  $$("#toolBody [data-thread] button[data-act]").forEach(button => button.onclick = workspaceGuard(() =>
    act(button.dataset.act, button.closest("[data-thread]").dataset.thread, {value: button.dataset.value || ""})));
  $$("#toolBody [data-thread] select[data-act]").forEach(select => select.onchange = workspaceGuard(() => {
    if (!select.value) return null;
    const merge = select.dataset.act === "merge";
    return act(select.dataset.act, select.closest("[data-thread]").dataset.thread, merge ? {target_id: select.value} : {value: select.value});
  }));
}

async function threadBoardModal() {
  collect();
  openToolModal("伏笔面板", "在这里合并重复的伏笔、确认已经回收的伏笔，或调整回收时机。改动会影响后面章节的写作安排，不会改正文。");
  try { renderThreadBoard(await api("/api/threads/board", {method: "POST", body: JSON.stringify({project})})); }
  catch (error) { $("#toolBody").innerHTML = `<p class="empty-state">${escapeHtml(error.message)}</p>`; }
}
Inkforge.register("threadBoard", {open: threadBoardModal});
