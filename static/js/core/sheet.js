/* Dialogs share a few words and one habit: a field keeps its name in sight.
   Editing cards were written with placeholders only, and a placeholder is gone
   as soon as the field is filled in. */
const FIELD_NAMES={
  "mem-text":"事实","mem-importance":"重要度","mem-confidence":"确认程度","mem-visibility":"谁知道","mem-title":"线索","mem-status":"进展",
  "mem-thread-type":"类型","mem-thread-window":"回收时机","mem-note":"备注","mem-note-state":"状态","mem-description-phrase":"原文措辞",
  "w-match":"触发方式","w-logic":"二级筛选方式","w-content":"设定内容","w-keys":"触发词","w-characters":"只对这些人物生效","w-group":"互斥组","w-rule-forbidden":"不得同句出现的词",
  "c-desc":"身份与经历","c-canon-work":"原作","c-canon-not":"绝不能发生的事","c-canon-emotion":"情绪怎么流露","c-canon-abilities":"能力","c-canon-limitations":"能力边界与代价",
  "c-voice":"说话的声音","c-examples":"对白示例","c-values":"价值观与底线","c-knowledge":"知道什么","c-secrets":"藏着的秘密",
  kgRelDimension:"关系维度",kgRelLevel:"强度",
};
function fieldName(el){
  const known=[el.id,...el.classList].map(x=>FIELD_NAMES[x]).find(Boolean);
  return known||el.getAttribute("aria-label")||String(el.placeholder||"").split(/[：；（，]/)[0].trim()||el.title||"";
}
function nameFields(root){
  const focused=document.activeElement;
  root.querySelectorAll(".entry-card :is(input,select,textarea)").forEach(el=>{
    if(["checkbox","radio","hidden","file","range"].includes(el.type)||el.closest("label,.tool-actions"))return;
    const name=fieldName(el);if(!name)return;
    const label=document.createElement("label");label.className="named-field";label.append(name);
    el.replaceWith(label);label.append(el);
  });
  if(focused&&focused!==document.activeElement&&root.contains(focused))focused.focus({preventScroll:true});
}
new MutationObserver(()=>nameFields($("#modalBody"))).observe($("#modalBody"),{childList:true,subtree:true});

const SAVE_REASONS={
  autosave:"自动保存","manual-save":"手动保存",resume:"继续写作",generation:"AI 写作","switch-project":"换书前","before-switch":"换书前","rename-project":"改书名","delete-chapter":"删除章节",
  "chapter-plan":"细化本章","auto-chapter-plan":"细化本章","apply-volume-routes":"建立章节","master-planning":"全书规划","volume-planning":"分卷拆解","planning-review":"规划检查","editorial-draft":"登记候选稿",
  "repair-queue-rebuilt":"更新精修清单","incubator-selected-option":"采用孵化方案","new-book-wizard":"新书向导","new-book-settings":"新书设置","style-analysis":"学习文风","manuscript-import":"导入旧稿","volume-review":"分卷回顾",
};
function saveReason(reason){
  const key=String(reason||"");
  if(SAVE_REASONS[key])return SAVE_REASONS[key];
  if(/[\u4e00-\u9fff]/.test(key))return key;
  if(/^(director|planned)/.test(key))return "自动导演";
  if(/refine/.test(key))return "AI 精修";
  if(/^calibration|^judge|^blind/.test(key))return "评分校准";
  if(/^before-/.test(key))return "改动前的备份";
  return "自动保存";
}
function shortTime(value){const date=new Date(value);return Number.isNaN(date.getTime())?"时间未知":date.toLocaleString("zh-CN",{month:"long",day:"numeric",hour:"2-digit",minute:"2-digit",hour12:false})}
