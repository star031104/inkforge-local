/* The manuscript page. The AI's words arrive directly after the author's, in
   ember; keeping them lets them dry to black. This file only watches #draft and
   #editor, so generation, revision and acceptance stay unaware of the layout. */
let draftInkText="";

/* Titles are one-line textareas so a long name can wrap in brush script. */
function fitTitle(el){
  if(!el)return;
  if(/[\r\n]/.test(el.value))el.value=el.value.replace(/[\r\n]+/g,"");
  el.style.setProperty("--len",Math.max(2,[...el.value].length));
  growField(el);
}
function growField(el){
  if(!el||CSS.supports("field-sizing","content"))return;
  const page=$("#manuscript"),top=page?.scrollTop;
  el.style.height="auto";el.style.height=`${el.scrollHeight}px`;
  if(page)page.scrollTop=top;
}
/* Called by renderWordCount(): every path that shows or edits prose ends there. */
function fitManuscript(){growField($("#editor"));fitTitle($("#chapterTitle"));fitTitle($("#titleInput"));renderDraftInk()}

function renderDraftInk(){
  const draft=$("#draft"),editor=$("#editor");if(!draft||!editor)return;
  const text=draft.textContent,has=!!text.trim(),writing=!$("#stopBtn").classList.contains("hidden");
  const elsewhere=has&&!!draftTarget&&draftTarget.chapterId!==activeChapterId;
  const replacing=has&&!!draftTarget&&["rewrite","expand"].includes(draftTarget.mode);
  document.body.classList.toggle("has-draft",has&&!elsewhere);
  document.body.classList.toggle("is-writing",writing);
  draft.classList.toggle("elsewhere",elsewhere);
  draft.classList.toggle("replacing",replacing);
  draft.classList.toggle("opening",!editor.value.trim());
  $("#draftCard").classList.toggle("hidden",!has&&!writing);
  const count=text.replace(/\s/g,"").length;
  $("#draftHeadline").textContent=elsewhere?"还有一段没决定去留":writing?(count?`正在写，${count.toLocaleString()} 字`:"正在研墨"):`这 ${count.toLocaleString()} 个字墨还没干`;
}
/* Keep the newest line in view while the AI writes, unless the author scrolled away. */
function followDraft(before){
  const page=$("#manuscript");
  if(document.body.classList.contains("is-writing")&&before)page.scrollTop=page.scrollHeight;
}
/* The kept words now sit in the textarea; an ember copy on top fades away. */
function dryInk(text){
  const editor=$("#editor");
  if(!text||!editor.value.endsWith(text)||matchMedia("(prefers-reduced-motion:reduce)").matches)return;
  const ghost=document.createElement("div");
  ghost.className="draft ink-drying";ghost.setAttribute("aria-hidden","true");ghost.textContent=text;
  editor.insertAdjacentElement("afterend",ghost);
  ghost.style.top=`${editor.offsetTop+editor.scrollHeight-ghost.offsetHeight-parseFloat(getComputedStyle(editor).paddingBottom)}px`;
  ghost.style.left=`${editor.offsetLeft}px`;ghost.style.width=`${editor.offsetWidth}px`;
  ghost.addEventListener("animationend",()=>ghost.remove(),{once:true});
}
function bindManuscript(){
  const draft=$("#draft"),page=$("#manuscript");
  let nearEnd=true;
  page.addEventListener("scroll",()=>{nearEnd=page.scrollHeight-page.scrollTop-page.clientHeight<160},{passive:true});
  new MutationObserver(()=>{
    const text=draft.textContent,kept=draftInkText;draftInkText=text;
    renderDraftInk();followDraft(nearEnd);
    if(!text&&kept){growField($("#editor"));dryInk(kept)}
  }).observe(draft,{childList:true,characterData:true,subtree:true});
  new MutationObserver(()=>{nearEnd=true;renderDraftInk()}).observe($("#stopBtn"),{attributes:true,attributeFilter:["class"]});
  for(const el of [$("#chapterTitle"),$("#titleInput")]){
    el.addEventListener("input",()=>fitTitle(el));
    el.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.isComposing){e.preventDefault();el.id==="chapterTitle"?$("#editor").focus():el.blur()}});
  }
  Inkforge.events.on("chapter:selected",()=>{page.scrollTop=0;fitManuscript()});
  renderDraftInk();
}
bindManuscript();

Inkforge.register("manuscript",{fitManuscript,renderDraftInk});
