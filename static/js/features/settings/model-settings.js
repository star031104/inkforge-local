/* Settings: one OpenAI-compatible endpoint, connection test, model pick. */
function settingsModal() {
  const s=project.settings;
  const savedKey=String(s.api_key||""),savedBraveKey=String(s.research?.brave_api_key||"");
  const caps=asObject(s.capabilities);
  let probe={ok:false,models:[],capabilities:caps.detected?caps:{},base_url:s.base_url||""};
  let tested=false;
  $("#modalTitle").textContent="模型与服务设置";
  $("#modalBody").innerHTML=`<div class="model-setup">
    <section class="model-step"><div class="model-step-head"><span class="model-step-no">1</span><div><b>模型接口</b><small>填写任意 OpenAI 兼容服务的地址：本地 llama.cpp、vLLM、Ollama 或云端服务均可</small></div></div>
      <div class="form-grid compact-grid">
        <label class="span-two">Base URL<input id="mBase" value="${escapeHtml(s.base_url||"")}" placeholder="例如 http://127.0.0.1:8080/v1 或 https://api.example.com/v1" spellcheck="false" autocomplete="off"></label>
        <label class="span-two">API Key<input id="mKey" type="password" value="" placeholder="${savedKey?"已保存；输入新 Key 可替换":"本地服务可留空"}" autocomplete="new-password">${savedKey?'<span class="key-clear"><input id="mClearKey" type="checkbox">清除已保存 Key</span>':""}</label>
      </div>
      <div class="model-test-row"><button type="button" class="ghost" id="mTest">测试连通</button><button type="button" class="ghost" id="mPreset" title="按接口类型（本地 / DeepSeek / 其他云端）推荐上下文、输出与审校参数">应用推荐参数</button><div class="model-test-state" id="mTestState" data-state="idle"><span class="dot"></span><div><b>尚未测试</b><small>测试会读取服务的模型列表并识别服务类型</small></div></div></div>
      <button type="button" class="wide hidden" id="mSaveNow">保存设置</button>
      <div class="model-caps" id="mCaps"></div>
      <div class="model-preset hidden" id="mPresetBox"></div>
    </section>
    <section class="model-step"><div class="model-step-head"><span class="model-step-no">2</span><div><b>选择模型</b><small>测试连通后从列表选择；服务不提供列表时可手动填写模型 ID</small></div></div>
      <div class="form-grid compact-grid">
        <label class="span-two">写作模型 <small class="field-hint">正文、续写与修订</small><select id="mModelSelect"></select><input id="mModelManual" class="hidden" value="" placeholder="手动输入模型 ID" spellcheck="false"></label>
        <label class="check-field span-two"><input id="mSplit" type="checkbox" ${s.planning_model&&s.planning_model!==s.model?"checked":""}> 规划、审校与记忆提取使用另一个模型 <small class="field-hint">建议勾选：同一个模型审自己写的稿子容易偏袒</small></label>
        <label class="span-two" id="mPlanningWrap">规划审校模型 <small class="field-hint">规划、审校、记忆提取与资料研究</small><select id="mPlanningSelect"></select><input id="mPlanningManual" class="hidden" value="" placeholder="手动输入模型 ID" spellcheck="false"></label>
        <label class="span-two">语义检索模型（可选）<small class="field-hint">同一接口的 /embeddings 模型 ID，例如 bge-m3；留空只用关键词检索</small><input id="mEmbeddingModel" value="${escapeAttr(s.embedding_model||"")}" placeholder="留空则关闭" spellcheck="false"></label>
      </div>
    </section>
    <section class="model-step"><div class="model-step-head"><span class="model-step-no">3</span><div><b>每章下多少功夫</b><small>选一档，“写作质量”里相关的开关一起调好；想单独改哪一项，到那里再改</small></div></div>
      ${inkforgeEffort.html()}
    </section>
  </div>
  <details class="settings-section"><summary>高级参数</summary><div class="form-grid compact-grid">
    <label>温度<input id="mTemp" type="number" min="0" max="2" step=".05" value="${s.temperature}"></label><label>Top P<input id="mTopP" type="number" min="0" max="1" step=".01" value="${s.top_p}"></label><label>Top K<input id="mTopK" type="number" min="0" max="200" value="${s.top_k??40}"></label><label>Min P<input id="mMinP" type="number" min="0" max="1" step=".01" value="${s.min_p??.05}"></label><label>重复惩罚<input id="mRepeat" type="number" min="1" max="2" step=".01" value="${s.repeat_penalty??1.08}"></label><label class="check-field"><input id="mThinking" type="checkbox" ${s.enable_thinking?"checked":""}> 启用模型思考</label><label>最大生成 tokens<input id="mMax" type="number" min="64" max="32768" value="${s.max_tokens}"></label><label>上下文预算 tokens<input id="mCtx" type="number" min="2048" max="1000000" value="${s.context_budget}"></label><label>每次检索记忆数<input id="mMemory" type="number" min="4" max="40" value="${s.memory_items??12}"></label><label>世界书预算 tokens<input id="mLoreBudget" type="number" min="500" max="30000" value="${s.lore_budget??4500}"></label><label>世界书递归层数<input id="mLoreSteps" type="number" min="0" max="5" value="${s.lore_recursion_steps??2}"></label>
  </div><p class="muted settings-note">Top K、Min P、重复惩罚只会发送给识别为支持这些参数的服务（如 llama.cpp）。</p></details>
  <details class="settings-section quality-section" id="qualitySection"><summary>写作质量 <small class="field-hint">去套话、候选择优、对白演出、审校与时代用语</small></summary><div class="quality-settings">
    <section class="quality-group"><h4>去 AI 套话</h4><p>只改写含套话的句子，不会整章重写。</p><div class="quality-grid">
      <label class="toggle-row"><input id="qAntislop" type="checkbox" ${s.antislop_enabled!==false?"checked":""}><span>生成后局部改写套话<small>“深吸一口气”“嘴角勾起”等超量出现时逐句替换</small></span></label>
      <label class="toggle-row"><input id="qLogitBias" type="checkbox" ${s.antislop_logit_bias!==false?"checked":""}><span>生成时压低套话概率<small>仅 llama.cpp 生效，其余服务自动忽略</small></span></label>
      <label>每稿最多改写句数<input id="qAntislopMax" type="number" min="0" max="12" value="${s.antislop_max_rewrites??6}"></label>
      <label class="span-two">本书禁用短语<textarea id="qBanned" rows="2" placeholder="例如：命运的齿轮，不容置疑">${escapeHtml(asArray(project.governance?.banned_phrases).join("，"))}</textarea><span class="phrase-hint">逗号或换行分隔；出现一次即局部改写。通用套话与本书自动学到的疲劳词无需填写。</span></label>
    </div></section>
    <section class="quality-group"><h4>候选与演出</h4><p>关键章节多写几版再两两比较，比反复整章修改更稳。</p><div class="quality-grid">
      <div class="span-two field-block"><span class="field-label">关键章候选稿数</span><span class="segmented" role="radiogroup" aria-label="候选稿数">${[1,2,3].map(n=>`<label><input type="radio" name="qCandidates" value="${n}" ${(+(s.candidate_count??1))===n?"checked":""}><span>${n===1?"1 份 · 不比较":n+" 份"}</span></label>`).join("")}</span></div>
      <label>候选稿适用范围<select id="qCandidateScope"><option value="key" ${s.candidate_scope!=="all"?"selected":""}>开篇、高潮等关键章</option><option value="all" ${s.candidate_scope==="all"?"selected":""}>全部章节</option></select></label>
      <label>对白演出<select id="qRehearsal"><option value="auto" ${(s.dialogue_rehearsal??"auto")==="auto"?"selected":""}>自动导演时启用</option><option value="always" ${s.dialogue_rehearsal==="always"?"selected":""}>始终</option><option value="off" ${s.dialogue_rehearsal==="off"?"selected":""}>关闭</option></select></label>
      <label title="写正文前让模型用只读工具检索、重读前文和查人物状态，只把原文摘录放进提示词">前文回查<select id="qLookback"><option value="auto" ${(s.lookback_tools??"auto")==="auto"?"selected":""}>云端模型自动</option><option value="always" ${s.lookback_tools==="always"?"selected":""}>始终</option><option value="off" ${s.lookback_tools==="off"?"selected":""}>关闭</option></select></label>
      <label class="toggle-row span-two"><input id="qNearText" type="checkbox" ${s.near_text!==false?"checked":""}><span>带上前两章原文<small>规划和写新的一章时，把读者刚读完的两章全文一起给模型，语气、称呼和没说完的话接得更紧；上下文预算不到 40000 时自动不带，每章约多花一美分</small></span></label>
      <label title="按章节计划一场一场写，每一场都接着前面写好的正文；输入费用约为场数倍">逐场写正文<select id="qSceneWriting">${[["auto","云端模型自动"],["always","始终"],["off","关闭 · 整章一次写完"]].map(([v,t])=>`<option value="${v}" ${(s.scene_writing===true?"always":["always","off"].includes(s.scene_writing)?s.scene_writing:"auto")===v?"selected":""}>${t}</option>`).join("")}</select></label>
    </div></section>
    <section class="quality-group"><h4>审校与路线</h4><p>分类小审校器各看各的上下文，引用以句子编号定位。</p><div class="quality-grid">
      <label>审校方式<select id="qCritic"><option value="focused" ${s.critic_mode!=="single"?"selected":""}>分类小审校器（推荐）</option><option value="single" ${s.critic_mode==="single"?"selected":""}>单次综合审校</option></select></label>
      <label>滚动调整章数<input id="qReplanWindow" type="number" min="1" max="5" value="${s.rolling_replan_window??3}"></label>
      <label class="toggle-row span-two"><input id="qReplan" type="checkbox" ${s.rolling_replan!==false?"checked":""}><span>每章完成后滚动调整后续路线<small>只调整未写、未锁定的章节；每卷动笔前再对着已写正文核对一遍整卷规划；卷契约不变，改动记入导演日志</small></span></label>
      <label>审校预算<select id="qCriticBudget">${[["auto","自动（按风险）"],["full","全量（5 项分审）"],["light","轻量（合并一次）"]].map(([v,t])=>`<option value="${v}" ${(["auto","full","light"].includes(s.critic_budget)?s.critic_budget:"auto")===v?"selected":""}>${t}</option>`).join("")}</select><span class="phrase-hint">自动：低风险章节合并审校，高风险章节逐项细审；开着“核对时先想再答”的 DeepSeek 和智谱合并审一次就够细，花费约为逐项细审的一半。</span></label>
      <label>细审适用范围<select id="qThoroughChapters"><option value="all" ${s.thorough_chapters!=="key"?"selected":""}>全部章节</option><option value="key" ${s.thorough_chapters==="key"?"selected":""}>开篇、高潮等关键章</option></select><span class="phrase-hint">选“关键章”时，其余各章的审校合起来读一遍，核对也不先想，花的钱和时间大约是细审的三分之一。</span></label>
      <label>钩子承接窗口<input id="qHookWindow" type="number" min="1" max="5" value="${Math.max(1,Math.min(5,parseInt(s.hook_window,10)||2))}"><span class="phrase-hint">章末钩子须在之后几章内承接，超出记为钩子欠账。</span></label>
      <label class="toggle-row span-two"><input id="qPlanReview" type="checkbox" ${s.plan_review!==false?"checked":""}><span>写前检查章节计划<small>发现重复、过满或缺少人物选择时，先调整一次场景安排再写</small></span></label>
      <label class="toggle-row span-two"><input id="qPlanFacts" type="checkbox" ${s.plan_facts!==false?"checked":""}><span>写前核对前文<small>动笔前把本章计划和已经发生的事对一遍：东西在谁手里、哪件事已经办完、日期接不接得上；对不上的地方先改计划。你锁定的路线只提醒，不改动。每章多一次调用</small></span></label>
      <label class="toggle-row span-two"><input id="qTellApart" type="checkbox" ${s.tell_apart!==false?"checked":""}><span>分清相像的东西<small>书写长了，两本差不多的册子、两封信容易写成一样。动笔前把本章里写着字的东西一样一样认清楚：是谁的、记着什么，“那一页”写在哪一样里，后来又是在哪一样里翻到的；对不上的先把计划改过来；每样的全名也交给写手和审稿。每章多两次短调用，计划要改时再多一次</small></span></label>
      <label class="toggle-row span-two"><input id="qStandoffs" type="checkbox" ${s.standoffs!==false?"checked":""}><span>重头戏先排一遍<small>计划里一场戏往往只有一次拦、一次让，写出来就泄了气。动笔以前，先替本章最硬的一场把两边怎么一手一手压下去排好：拦的人被顶回去以后再来两手，主角在哪一手丢了什么，对方最后为什么停手。走法有四种，各章换着用。同时列清楚什么话不能当着谁说，再请一个不知情的人听一遍。这一章里要是有人把一直瞒着的事头一回说给了谁听，也先想好听的人怎么接：头一个念头当成什么，追问哪一处，从此待他哪里不同；要是主角自己查到、对上了一件等了很久的事，先排好它怎样一步一步揭开；读者从很早就在等的那一天到了，给它单独一场，先排好人在哪里、它怎样来、带走什么。每章多两到五次调用</small></span></label>
      <label class="toggle-row span-two"><input id="qSecondLook" type="checkbox" ${s.critic_second_look!==false?"checked":""}><span>严重问题复判<small>审校报出的严重问题，对着设定原文再判一次才扣分；判错的列在“复判后不算问题”里</small></span></label>
      <label class="toggle-row span-two"><input id="qProofPages" type="checkbox" ${s.proof_pages!==false?"checked":""}><span>逐段校读<small>第一稿分成几段，每一段请一位读者一句一句地读，专挑东西换了手、站着的人又站起来、照字面读不通的地方；还不该知道一件事的人，有没有当场听了去，也逐条核一遍；每次局部修改以后再读改动的前后几句。只在云端模型上做，审校预算选“轻量”时不做，每章约多花两美分</small></span></label>
      <label class="toggle-row span-two"><input id="qTighten" type="checkbox" ${s.tighten!==false?"checked":""}><span>删去重复和说破<small>一章过审以后，请编辑删掉讲了两遍的、替读者说破的句子，只许删、不许添；不知道哪份是新稿的评委正反各比一次，两次都选短的才删，再读一遍接缝。自动写作和 AI 精修都会做，只在云端模型上做，审校预算选“轻量”时不做，每章约多花两美分</small></span></label>
      <label class="toggle-row span-two"><input id="qWeighChoice" type="checkbox" ${s.weigh_choice===true?"checked":""}><span>关键选择写出代价<small>一章过审以后，看读者在主角做关键选择前后看不看得见他舍不得什么；看不见就在前面补一两句，别的一个字不动，补完照样审，对不上前文就不要。整本书章章这样补，补出来的句子会像一个模子，所以平时关着，想给某一章加分量时再打开。自动写作和 AI 精修都会做，用云端模型时有效。</small></span></label>
      <label class="toggle-row span-two"><input id="qOldDays" type="checkbox" ${s.old_days!==false?"checked":""}><span>给主角备从前的小事<small>人物卡上说主角从前的话往往只有一两句，隔几章提一回，回回都是那一句。写第二章以前把那一两句拆成十来件具体的小事，写在他的人物卡上，往后隔几章想起不一样的一件，用完再备。你可以在人物卡里删改，也可以自己写。</small></span></label>
      <label class="toggle-row span-two"><input id="qThinkChecks" type="checkbox" ${s.think_checks!==false?"checked":""}><span>核对时先想再答<small>DeepSeek 和智谱专用：核对谜底、全书规划、整卷路线、每章计划、正文审校、改稿和记忆时，先让模型思考再给结论，漏掉的错更少。这是开销最大的一项，每章约多花二十美分、多等十来分钟</small></span></label>
      <label class="toggle-row span-two"><input id="qThinkPlans" type="checkbox" ${s.think_plans!==false?"checked":""}><span>规划时先想再写<small>DeepSeek 和智谱专用：写全书规划、分卷梗概、节拍表、逐章路线和每章计划时，先让模型把前因后果想一遍再下笔；每章约多花三四美分、多等三五分钟</small></span></label>
      <label class="toggle-row span-two"><input id="qThinkProse" type="checkbox" ${s.think_prose!==false?"checked":""}><span>写正文时先想再写<small>DeepSeek 和智谱专用：每一场动笔前，先让模型把人在哪里、手里有什么、几时几刻、数目对不对理一遍；每章约多花一美分、多等一分钟</small></span></label>
      <label class="toggle-row span-two"><input id="qLiteraryReview" type="checkbox" ${s.literary_review!==false?"checked":""}><span>文学评审<small>自动写作每章多一次调用，只看人物、张力、节奏和新鲜感；不影响通过，评语供下一章规划参考</small></span></label>
      <label class="toggle-row span-two"><input id="qStoryUpkeep" type="checkbox" ${s.story_upkeep!==false?"checked":""}><span>故事弧整理<small>约每 10 章把各章摘要各缩成一行、和原文核对，并合并、关闭旧伏笔；反复出场的配角到第三章时按正文补一张人物卡</small></span></label>
      <label class="toggle-row span-two"><input id="qSmallIssues" type="checkbox" ${s.small_issues!==false?"checked":""}><span>质量债清单<small>记下没有拦章的小问题；同类问题近十章出现三次，就提醒写手。不额外调用模型</small></span></label>
      <label class="toggle-row span-two"><input id="qCraftStudy" type="checkbox" ${s.craft_study!==false?"checked":""}><span>使用写法卡<small>写作和规划时参考“拆书与写法”里勾选的卡片</small></span></label>
      <label class="toggle-row span-two"><input id="qAuditVotes" type="checkbox" ${+s.audit_votes>=3?"checked":""}><span>初稿三次投票审校<small>同一稿审三遍，两次以上提到的问题才算数，分数取中位数；初审费用约为三倍</small></span></label>
      <label class="toggle-row span-two"><input id="qExperienceBank" type="checkbox" ${s.experience_bank!==false?"checked":""}><span>模型经验库提示<small>把审校中反复出现的问题归纳成提示，写作前提醒模型避开</small></span></label>
    </div></section>
    <section class="quality-group"><h4>时代用语门禁</h4><p>历史题材会统计“数据、算法”等现代术语；穿越或重生主角可放宽叙述部分。</p><div class="quality-grid">
      <div class="span-two field-block"><span class="field-label">主角可使用现代词汇</span><span class="segmented" role="radiogroup" aria-label="主角可使用现代词汇">${(()=>{const g=asObject(project.governance),cur=g.pov_modern_allowed===true?"yes":g.pov_modern_allowed===false?"no":"auto";return [["auto","自动推断"],["yes","允许"],["no","不允许"]].map(([v,t])=>`<label><input type="radio" name="qPovModern" value="${v}" ${cur===v?"checked":""}><span>${t}</span></label>`).join("")})()}</span><span class="phrase-hint">自动推断：设定中出现“穿越、重生、现代人”等字样时视为允许。允许后叙述中的术语按 1/3 计入，对白照常计入。</span></div>
      <label class="span-two">术语白名单<textarea id="qTermAllow" rows="2" placeholder="例如：算筹，模型">${escapeHtml(asArray(project.governance?.term_allowlist).join("，"))}</textarea><span class="phrase-hint">白名单中的词永不计入现代术语。</span></label>
    </div></section>
  </div></details>
  <details class="settings-section" id="usageSection"><summary>用量与成本 <small class="field-hint">本作品的调用次数、缓存命中率与费用</small></summary><div id="usageBody"></div></details>
  <details class="settings-section"><summary>联网检索 <small class="field-hint">写之前查这一章用得上的真实知识</small></summary><div class="form-grid compact-grid"><label class="toggle-row span-two"><input id="qWebLookup" type="checkbox" ${s.web_lookup!=="off"?"checked":""}><span>写之前自动查资料<small>规划每一章以前，先看它用得上哪些真实的行当、制度、器物，最多查三件，对过来源再交给写手和审校。用 DeepSeek 时不用另外申请 Key，每章约多花不到一美分，不用查的章更少；用别家模型时，要在下面选一个检索服务才会自动查。搜索词里不会带本书的人名和书名。断网或查不到时照常写</small></span></label><label>检索服务<select id="mResearchProvider">${[["auto","自动选择（推荐）"],["deepseek","DeepSeek 搜索（用现有 Key）"],["wikipedia","Wikipedia（免费，国内可能连不上）"],["searxng","自建 SearXNG"],["brave","Brave Search"]].map(([v,t])=>`<option value="${v}" ${(s.research?.provider||"auto")===v?"selected":""}>${t}</option>`).join("")}</select></label><label>SearXNG 地址<input id="mSearx" value="${escapeHtml(s.research?.searxng_url||"")}"></label><label class="span-two">Brave Search Key<input id="mBraveKey" type="password" value="" placeholder="${savedBraveKey?"已保存；输入新 Key 可替换":"未配置"}" autocomplete="new-password">${savedBraveKey?'<span class="key-clear"><input id="mClearBraveKey" type="checkbox">清除已保存 Key</span>':""}</label><button type="button" class="ghost" id="mTestSearch">测一下检索</button><p id="mTestSearchResult" class="muted" aria-live="polite"></p></div></details>
  <p class="credential-note">Key 会在本机加密保存，不会写入作品、历史版本、备份或导出文件；也可以通过环境变量 INKFORGE_API_KEY 提供。</p><div class="settings-actions"><button class="ghost" id="mClearAllKeys" type="button">清除所有已保存 Key</button><button class="model-save" id="mSave" type="button">保存设置</button></div>`;
  $("#modal").showModal();
  inkforgeEffort.bind();
  let clearAllRequested=false;
  const MANUAL="__manual__";
  const keyCleared=()=>!!$("#mClearKey")?.checked||clearAllRequested;
  const currentKey=()=>keyCleared()?$("#mKey").value.trim():$("#mKey").value.trim()||savedKey;
  const modelIds=()=>asArray(probe.models).map(m=>typeof m==="string"?m:m?.id).filter(Boolean);
  const fillSelect=(select,manual,value,allowSame=false)=>{
    const ids=modelIds(),known=new Set(ids),options=[];
    if(allowSame)options.push(`<option value="">与写作模型相同</option>`);
    if(value&&!known.has(value))options.push(`<option value="${escapeHtml(value)}">${escapeHtml(value)}（当前）</option>`);
    ids.forEach(id=>options.push(`<option value="${escapeHtml(id)}">${escapeHtml(id)}</option>`));
    if(!allowSame&&!ids.length&&!value)options.push(`<option value="">请先测试连通，或手动输入</option>`);
    options.push(`<option value="${MANUAL}">✎ 手动输入模型 ID…</option>`);
    select.innerHTML=options.join("");
    select.value=value?value:allowSame?"":(ids[0]||"");
    manual.classList.toggle("hidden",select.value!==MANUAL);
  };
  const readModel=(select,manual)=>select.value===MANUAL?manual.value.trim():String(select.value||"").trim();
  const capLabels={top_k:"Top K",min_p:"Min P",repeat_penalty:"重复惩罚",cache_prompt:"前缀缓存",json_schema:"JSON Schema 约束",logit_bias:"短语抑制"};
  const serverNames={llama_cpp:"llama.cpp",vllm:"vLLM",ollama:"Ollama",zhipu:"智谱兼容接口",modelscope:"ModelScope 兼容接口",generic:"通用 OpenAI 兼容服务"};
  const renderCaps=()=>{
    const c=asObject(probe.capabilities),box=$("#mCaps");
    if(!c.server){box.innerHTML="";return}
    const on=Object.entries(capLabels).filter(([k])=>c[k]).map(([,v])=>`<span class="cap on">${v}</span>`).join("");
    box.innerHTML=`<span class="cap server">${escapeHtml(serverNames[c.server]||c.server)}</span>${on||'<span class="cap">仅标准参数</span>'}`;
  };
  const setState=(state,title,detail)=>{const el=$("#mTestState");el.dataset.state=state;el.querySelector("b").textContent=title;el.querySelector("small").textContent=detail};
  const syncSplit=()=>$("#mPlanningWrap").classList.toggle("hidden",!$("#mSplit").checked);
  const bindManual=(select,manual)=>{select.onchange=()=>{manual.classList.toggle("hidden",select.value!==MANUAL);if(select.value===MANUAL)manual.focus()}};
  const refreshSelects=()=>{
    const writing=readModel($("#mModelSelect"),$("#mModelManual"))||s.model||"";
    const planning=readModel($("#mPlanningSelect"),$("#mPlanningManual"))||(s.planning_model!==s.model?s.planning_model:"")||"";
    fillSelect($("#mModelSelect"),$("#mModelManual"),writing);
    fillSelect($("#mPlanningSelect"),$("#mPlanningManual"),planning&&planning!==writing?planning:"",true);
  };
  fillSelect($("#mModelSelect"),$("#mModelManual"),s.model||"");
  fillSelect($("#mPlanningSelect"),$("#mPlanningManual"),s.planning_model&&s.planning_model!==s.model?s.planning_model:"",true);
  bindManual($("#mModelSelect"),$("#mModelManual"));bindManual($("#mPlanningSelect"),$("#mPlanningManual"));
  syncSplit();renderCaps();
  if(caps.detected&&s.base_url)setState("ok","上次测试已通过",`${serverNames[caps.server]||caps.server||""} · 修改地址后请重新测试`);
  $("#mSplit").onchange=syncSplit;
  $("#mBase").oninput=()=>{tested=false;if(probe.ok||asObject(probe.capabilities).server){probe={...probe,ok:false,capabilities:{}};renderCaps()}setState("idle","地址已修改","请重新测试连通")};
  $("#mTest").onclick=async()=>{
    const base=$("#mBase").value.trim();
    if(!base){setState("error","请先填写 Base URL","例如 http://127.0.0.1:8080/v1");$("#mBase").focus();return}
    const button=$("#mTest");button.disabled=true;button.textContent="测试中…";setState("busy","正在连接…",base);
    try{
      const result=await api("/api/models/test",{method:"POST",body:JSON.stringify({base_url:base,api_key:currentKey()})});
      probe=result;tested=!!result.ok;
      if(result.base_url&&result.base_url!==base)$("#mBase").value=result.base_url;
      if(result.ok){
        // 测试只看 Key 能不能用；以为测过就算存好，关掉窗口 Key 就没了。
        const unsaved=!!$("#mKey").value.trim()||$("#mBase").value.trim().replace(/\/+$/,"")!==String(s.base_url||"").replace(/\/+$/,"");
        setState("ok",unsaved?`连通成功，还没有保存 · ${result.latency_ms} ms`:`连通成功 · ${result.latency_ms} ms`,unsaved?"请点下面的“保存设置”，不保存关掉窗口就没了":result.message||"");
        $("#mSaveNow").classList.toggle("hidden",!unsaved);
        refreshSelects();suggestPreset()}
      else setState("error","连接失败",result.message||"未知错误");
      renderCaps();
    }catch(error){setState("error","连接失败",error.message||String(error))}
    finally{button.disabled=false;button.textContent="测试连通"}
  };
  /* Recommended presets: local small model vs DeepSeek vs other cloud. */
  const presetInputs={temperature:"#mTemp",context_budget:"#mCtx",max_tokens:"#mMax",lore_budget:"#mLoreBudget",memory_items:"#mMemory",critic_budget:"#qCriticBudget",dialogue_rehearsal:"#qRehearsal"};
  const presetForm=()=>{
    const values={base_url:$("#mBase").value.trim(),model:readModel($("#mModelSelect"),$("#mModelManual"))||s.model||"",capabilities:tested&&probe.ok?asObject(probe.capabilities):asObject(s.capabilities)};
    Object.entries(presetInputs).forEach(([key,sel])=>{const el=$(sel);values[key]=el.type==="number"?+el.value:el.value});
    values.candidate_count=+(document.querySelector('input[name="qCandidates"]:checked')?.value||1);
    values.enable_thinking=$("#mThinking").checked;
    return values;
  };
  const presetText=(key,value)=>{
    if(typeof value==="boolean")return value?"开启":"关闭";
    if(key==="critic_budget")return {auto:"自动",full:"全量",light:"轻量"}[value]||value;
    if(key==="dialogue_rehearsal")return {auto:"自动导演时",always:"始终",off:"关闭"}[value]||value;
    return String(value);
  };
  const applyPresetValues=values=>{
    Object.entries(presetInputs).forEach(([key,sel])=>{if(key in values)$(sel).value=String(values[key])});
    if("candidate_count" in values){const radio=document.querySelector(`input[name="qCandidates"][value="${+values.candidate_count}"]`);if(radio)radio.checked=true}
    if("enable_thinking" in values)$("#mThinking").checked=!!values.enable_thinking;
    inkforgeEffort.show();
  };
  const fetchPreset=()=>api("/api/model/recommended-settings",{method:"POST",body:JSON.stringify({settings:presetForm(),previous_base_url:s.base_url||""})});
  const showPreset=preset=>{
    const box=$("#mPresetBox"),changes=asArray(preset.changes);
    box.classList.remove("hidden");
    if(!changes.length){box.innerHTML=`<p class="muted"><b>${escapeHtml(preset.label)}</b>：当前参数已与推荐一致。</p>`;return}
    box.innerHTML=`<p><b>推荐参数 · ${escapeHtml(preset.label)}</b><br><small class="field-hint">${escapeHtml(preset.summary||"")}</small></p>
      <div class="workspace-table"><table><thead><tr><th>参数</th><th>当前 → 推荐</th><th>原因</th></tr></thead><tbody>${changes.map(c=>`<tr><td>${escapeHtml(c.label)}</td><td>${escapeHtml(presetText(c.field,c.current))} → <b>${escapeHtml(presetText(c.field,c.recommended))}</b></td><td><small>${escapeHtml(c.reason||"")}</small></td></tr>`).join("")}</tbody></table></div>
      <div class="settings-actions"><button type="button" class="ghost" id="mPresetCancel">暂不修改</button><button type="button" id="mPresetApply">应用这 ${changes.length} 项</button></div>`;
    $("#mPresetCancel").onclick=()=>{box.classList.add("hidden");box.innerHTML=""};
    $("#mPresetApply").onclick=()=>{
      applyPresetValues(Object.fromEntries(changes.map(c=>[c.field,c.recommended])));
      box.innerHTML=`<p class="muted">已填入推荐参数，点击“保存设置”后生效。</p>`;
    };
  };
  const suggestPreset=async()=>{
    try{
      const preset=await fetchPreset();
      if(!preset.kind_changed||!asArray(preset.changes).length)return;
      const box=$("#mPresetBox"),from=preset.previous_kind==="local"?"本地模型":"云端服务",to=preset.kind==="local"?"本地模型":"云端服务";
      box.classList.remove("hidden");
      box.innerHTML=`<p class="muted">接口已从${from}换成${to}，建议改用「${escapeHtml(preset.label)}」参数（${asArray(preset.changes).length} 项不同）。<button type="button" class="ghost" id="mPresetReview">查看并应用</button></p>`;
      $("#mPresetReview").onclick=()=>showPreset(preset);
    }catch{/* suggestion only */}
  };
  $("#mPreset").onclick=async()=>{
    const button=$("#mPreset");button.disabled=true;
    try{showPreset(await fetchPreset())}
    catch(error){toast(`无法获取推荐参数：${error.message||error}`,5000)}
    finally{button.disabled=false}
  };
  const researchChoice=()=>({provider:$("#mResearchProvider").value,searxng_url:$("#mSearx").value.trim(),brave_api_key:$("#mClearBraveKey")?.checked||clearAllRequested?"":$("#mBraveKey").value.trim()||savedBraveKey});
  $("#mTestSearch").onclick=async()=>{
    const button=$("#mTestSearch"),box=$("#mTestSearchResult");button.disabled=true;box.textContent="正在搜“宋代 仵作 验尸 步骤”…";
    try{
      const settings={...s,base_url:$("#mBase").value.trim(),api_key:currentKey(),research:researchChoice()};
      const result=await api("/api/research/search",{method:"POST",body:JSON.stringify({project:{...project,settings},query:"宋代 仵作 验尸 步骤",limit:5})}),rows=asArray(result.results);
      const names={deepseek:"DeepSeek 搜索",wikipedia:"Wikipedia",searxng:"SearXNG",brave:"Brave Search"};
      box.textContent=rows.length?`能用：${names[result.service]||result.service} 找到 ${rows.length} 条，例如《${rows[0].title}》`:`${names[result.service]||result.service} 连得上，但没有搜到相关的内容，建议换一个检索服务`;
    }catch(error){box.textContent=error.message}
    finally{button.disabled=false}
  };
  const usageSection=$("#usageSection");
  usageSection.ontoggle=()=>{if(usageSection.open&&window.inkforgeUsage)window.inkforgeUsage.renderSummary($("#usageBody"),project?.id)};
  $("#mClearAllKeys").onclick=()=>{clearAllRequested=true;$("#mKey").value="";$("#mBraveKey").value="";if($("#mClearKey"))$("#mClearKey").checked=true;if($("#mClearBraveKey"))$("#mClearBraveKey").checked=true;toast("已标记全部 Key；点击保存后生效",4500)};
  $("#mSaveNow").onclick=()=>$("#mSave").click();
  $("#mSave").onclick=async()=>{
    const base=$("#mBase").value.trim(),model=readModel($("#mModelSelect"),$("#mModelManual"));
    const planning=$("#mSplit").checked?readModel($("#mPlanningSelect"),$("#mPlanningManual")):"";
    if(!base&&!clearAllRequested)return toast("请填写模型接口 Base URL",5000);
    if(!model&&!clearAllRequested)return toast("请选择或手动填写写作模型",5000);
    const finalBase=tested&&probe.ok&&probe.base_url?probe.base_url:base;
    const baseChanged=finalBase.replace(/\/+$/,"")!==String(s.base_url||"").replace(/\/+$/,"");
    const capabilities=tested&&probe.ok?asObject(probe.capabilities):baseChanged?{}:asObject(s.capabilities);
    Object.assign(s,{provider:"openai_compatible",base_url:finalBase,api_key:currentKey(),model,planning_model:planning&&planning!==model?planning:"",capabilities,temperature:+$("#mTemp").value,top_p:+$("#mTopP").value,top_k:+$("#mTopK").value,min_p:+$("#mMinP").value,repeat_penalty:+$("#mRepeat").value,enable_thinking:$("#mThinking").checked,max_tokens:+$("#mMax").value,context_budget:+$("#mCtx").value,memory_items:+$("#mMemory").value,lore_budget:+$("#mLoreBudget").value,lore_recursion_steps:+$("#mLoreSteps").value,embedding_model:String($("#mEmbeddingModel")?.value||"").trim()});
    Object.assign(s,{antislop_enabled:$("#qAntislop").checked,antislop_max_rewrites:+$("#qAntislopMax").value,candidate_count:+(document.querySelector('input[name="qCandidates"]:checked')?.value||1),antislop_logit_bias:$("#qLogitBias").checked,candidate_scope:$("#qCandidateScope").value,dialogue_rehearsal:$("#qRehearsal").value,lookback_tools:$("#qLookback")?.value||"auto",critic_mode:$("#qCritic").value,rolling_replan:$("#qReplan").checked,rolling_replan_window:+$("#qReplanWindow").value,critic_budget:$("#qCriticBudget").value,thorough_chapters:$("#qThoroughChapters").value,experience_bank:$("#qExperienceBank").checked,plan_review:$("#qPlanReview").checked,plan_facts:$("#qPlanFacts").checked,tell_apart:$("#qTellApart").checked,critic_second_look:$("#qSecondLook").checked,proof_pages:$("#qProofPages").checked,tighten:$("#qTighten").checked,weigh_choice:$("#qWeighChoice").checked,standoffs:$("#qStandoffs").checked,old_days:$("#qOldDays").checked,think_checks:$("#qThinkChecks").checked,think_plans:$("#qThinkPlans").checked,literary_review:$("#qLiteraryReview").checked,story_upkeep:$("#qStoryUpkeep").checked,scene_writing:$("#qSceneWriting").value,near_text:$("#qNearText").checked,think_prose:$("#qThinkProse").checked,small_issues:$("#qSmallIssues").checked,craft_study:$("#qCraftStudy").checked,audit_votes:$("#qAuditVotes").checked?3:1,hook_window:Math.max(1,Math.min(5,parseInt($("#qHookWindow").value,10)||2))});
    project.governance=asObject(project.governance);
    project.governance.banned_phrases=$("#qBanned").value.split(/[,，\n]/).map(x=>x.trim()).filter(x=>x.length>=2);
    project.governance.term_allowlist=$("#qTermAllow").value.split(/[,，、\n]/).map(x=>x.trim()).filter(Boolean);
    {const pov=document.querySelector('input[name="qPovModern"]:checked')?.value||"auto";if(pov==="auto")delete project.governance.pov_modern_allowed;else project.governance.pov_modern_allowed=pov==="yes";}
    s.web_lookup=$("#qWebLookup").checked?"auto":"off";
    s.research=researchChoice();
    await save("model-settings");$("#modal").close();
    if(clearAllRequested)toast("全部已保存 Key 已清除",5000);
    await checkModel();
  };
}
