/* Settings: how much work goes into one chapter, a single choice over the switches further down. */
(()=>{
  // Thinking before a check costs more than everything else together, so that is what the middle level leaves out.
  const LEVELS=[
    {id:"spare",label:"省着写",about:"直接写，审校合起来读一遍。用 DeepSeek-Flash 平时价格量过，一章约 0.07 美元、两三分钟。情节走得通，对白和人物会平一些，适合先看故事往哪里走。",
      set:{qCriticBudget:"light",qThoroughChapters:"all",qThinkPlans:false,qThinkProse:false,qThinkChecks:false,qStandoffs:false,qLiteraryReview:false}},
    {id:"usual",label:"标准",about:"规划和正文先想再写，重头戏先排一遍；审校合起来读一遍，不先想。用 DeepSeek-Flash 平时价格量过，一章约 0.12 美元、七八分钟。",
      set:{qCriticBudget:"light",qThoroughChapters:"all",qThinkPlans:true,qThinkProse:true,qThinkChecks:false,qStandoffs:true,qLiteraryReview:true}},
    {id:"key",label:"重点细写",about:"开篇、卷末、高潮、揭开谜底和结尾的几章照“细写”，其余的章照“标准”；全书和分卷的规划照样先想再核对。按量过的数估，三十章的书一章平均约 0.2 美元、十二三分钟。",
      set:{qCriticBudget:"auto",qThoroughChapters:"key",qThinkPlans:true,qThinkProse:true,qThinkChecks:true,qStandoffs:true,qLiteraryReview:true}},
    {id:"thorough",label:"细写",about:"审校、改稿和记忆也都先想再答，第一稿逐段校读，过审以后删去重复。用 DeepSeek-Flash 平时价格量过，一章平均约 0.4 美元、二十分钟，难写的章到过 0.8 美元、四十多分钟。",
      set:{qCriticBudget:"auto",qThoroughChapters:"all",qThinkPlans:true,qThinkProse:true,qThinkChecks:true,qStandoffs:true,qLiteraryReview:true}},
  ];
  const OWN="“写作质量”里的开关是自己搭配的，和这四档都不一样。";
  const read=key=>{const el=document.getElementById(key);return el.type==="checkbox"?el.checked:el.value};
  const write=(key,value)=>{const el=document.getElementById(key);if(typeof value==="boolean")el.checked=value;else el.value=value};
  /* The level whose every switch stands as `held` says, or none. */
  const levelOf=held=>LEVELS.find(level=>Object.entries(level.set).every(([key,value])=>held(key)===value));
  const html=()=>`<div class="field-block"><span class="segmented" role="radiogroup" aria-label="每章下多少功夫">${LEVELS.map(level=>`<label><input type="radio" name="qEffort" value="${level.id}"><span>${level.label}</span></label>`).join("")}</span><span class="phrase-hint" id="qEffortHint"></span></div>`;
  const show=()=>{
    const level=levelOf(read);
    document.querySelectorAll('input[name="qEffort"]').forEach(radio=>{radio.checked=radio.value===level?.id});
    document.getElementById("qEffortHint").textContent=level?level.about:OWN;
  };
  const bind=()=>{
    document.querySelectorAll('input[name="qEffort"]').forEach(radio=>radio.addEventListener("change",()=>{
      Object.entries(LEVELS.find(level=>level.id===radio.value).set).forEach(([key,value])=>write(key,value));
      show();
    }));
    document.getElementById("qualitySection").addEventListener("change",show);
    show();
  };
  window.inkforgeEffort={LEVELS,levelOf,html,bind,show};
})();
