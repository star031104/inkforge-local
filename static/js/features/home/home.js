/* Views and the opening page. Exactly one of home / chapters / planning /
   resources / review is on screen; the ink plume follows the view (shell.css). */
const VIEWS=["home","chapters","planning","resources","review"];

function showView(name){
  const view=VIEWS.includes(name)?name:"home";
  if(view==="home"&&project){collect();renderHome();refreshHomeBooks()}
  document.body.dataset.view=view;
  $$(".tabs button").forEach(b=>{const on=b.dataset.tab===view;b.classList.toggle("active",on);on?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current")});
  $$(".tab-page").forEach(page=>page.classList.toggle("active",page.id===`tab-${view}`));
  if(view==="chapters"&&project)fitManuscript();
}

const homeChars=c=>String(c?.content||"").replace(/\s/g,"").length;
function lastWrittenChapter(target=project){return [...asArray(target?.chapters)].reverse().find(c=>homeChars(c))||null}
/* The sentence the author left off at, short enough to read at a glance. */
function lastSentence(text,limit=64){
  const line=String(text||"").trim().split(/\n+/).pop()?.trim()||"";
  if(line.length<=limit)return line;
  const parts=line.match(/[^。！？…]+[。！？…]+[”’」』]*/g)||[line];
  let out="";
  for(const part of parts.reverse()){if(out&&(part+out).length>limit)break;out=part+out}
  return out.length>limit?`${out.slice(0,limit)}……`:out;
}
/* Break a long name into two even brush lines instead of shrinking it. */
function homeTitleLines(title){
  const chars=[...String(title||"").trim()||"未命名故事"];
  if(chars.length<=5)return [chars.join("")];
  const at=chars.findIndex((c,i)=>i>1&&i<chars.length-1&&/[\s：:，,·—-]/.test(c));
  if(at>0)return [chars.slice(0,at).join(""),chars.slice(at+1).join("").trim()].filter(Boolean);
  const half=Math.ceil(chars.length/2);
  return [chars.slice(0,half).join(""),chars.slice(half).join("")];
}
function homeButton(label,run,kind="quiet"){
  const b=document.createElement("button");b.type="button";b.textContent=label;b.className=kind;b.onclick=run;return b;
}
function resumeWriting(){
  const last=lastWrittenChapter();
  if(last&&last.id!==activeChapterId)Inkforge.store.selectChapter(last.id);
  showView("chapters");
  const page=$("#manuscript"),editor=$("#editor");
  editor.focus({preventScroll:true});editor.setSelectionRange(editor.value.length,editor.value.length);
  if(last)page.scrollTop=page.scrollHeight;
}
function renderHome(){
  if(!project)return;
  const title=$("#homeTitle"),lines=homeTitleLines(project.title);
  title.style.setProperty("--len",Math.max(2,...lines.map(x=>[...x].length)));
  title.style.setProperty("--lines",lines.length);
  title.replaceChildren(...lines.map(text=>{const s=document.createElement("span");s.textContent=text;return s}));
  const last=lastWrittenChapter(),total=project.chapters.reduce((n,c)=>n+homeChars(c),0);
  const progress=$("#homeProgress"),actions=$("#homeActions");
  if(last){
    const at=project.chapters.indexOf(last)+1,quote=document.createElement("q");
    quote.textContent=lastSentence(last.content);
    progress.replaceChildren(`写到第 ${at} 章，共 ${total.toLocaleString()} 字。`,document.createElement("br"),quote);
    actions.replaceChildren(homeButton("接着写",resumeWriting,"primary"),homeButton("让 AI 写完全书",()=>fullBookDirectorModal()));
  }else{
    progress.textContent="还没有落笔。可以先给一句灵感，让 AI 搭好人物和大纲；也可以直接写第一章。";
    actions.replaceChildren(homeButton("从灵感开始",()=>incubatorModal(),"primary"),homeButton("直接写第一章",resumeWriting));
  }
  if(!onboardingModelReady())actions.append(homeButton("先连接模型",()=>settingsModal()));
}
async function refreshHomeBooks(){
  const box=$("#homeBooks");let list=[];
  try{list=asArray(await api("/api/projects"))}catch{return}
  const others=list.filter(p=>p.id!==project?.id);
  const books=others.slice(0,3).map(p=>{
    const b=homeButton(p.title||"未命名故事",async()=>{
      if(saveTimer&&!await save("before-switch"))return;
      $("#projectSelect").value=p.id;await loadProject(p.id);refreshHomeBooks();
    },"home-other");
    b.title=`打开《${p.title||"未命名故事"}》，${p.chapter_count} 章`;return b;
  });
  if(others.length>3)books.push(homeButton(`全部 ${list.length} 本`,()=>{showView("chapters");$("#bookMenu").open=true;$("#projectSelect").focus()}));
  books.push(homeButton("导入旧稿",()=>importManuscriptModal()));
  box.replaceChildren(...books);
}
/* One sentence becomes a new book, or fills the current one while it is blank. */
async function startFromIdea(event){
  event.preventDefault();
  const input=$("#homeIdea"),seed=input.value.trim();
  if(!seed){input.focus();return}
  try{
    if(wizardProjectHasWork(project)){
      if(saveTimer&&!await save("before-new-project"))return;
      const created=await api("/api/projects",{method:"POST",body:JSON.stringify({title:"未命名故事"})});
      await loadProjects(created.id);
    }
    incubatorModal(true);
    const field=$("#incubatorSeed");field.value=seed;field.dispatchEvent(new Event("input",{bubbles:true}));
    input.value="";
  }catch(e){toast(e.message,6000)}
}
function bindHome(){
  $$(".tabs button").forEach(b=>b.onclick=()=>showView(b.dataset.tab));
  $("#homeBtn").onclick=()=>showView("home");
  $("#homeIdeaForm").addEventListener("submit",startFromIdea);
  Inkforge.events.on("project:loaded",()=>{renderHome();if(document.body.dataset.view==="home")refreshHomeBooks()});
  Inkforge.events.on("project:saved",renderHome);
}
bindHome();

Inkforge.register("home",{showView,renderHome,resumeWriting,homeTitleLines,lastSentence});
