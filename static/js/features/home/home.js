/* Views and the opening page. Exactly one of home / chapters / planning /
   resources / review is on screen. */
const VIEWS=["home","chapters","planning","resources","review"];

function showView(name){
  const view=VIEWS.includes(name)?name:"home";
  if(view==="home"&&project){collect();renderHome();refreshHomeBooks()}
  document.body.dataset.view=view;
  $$(".tabs button").forEach(b=>{const on=b.dataset.tab===view;b.classList.toggle("active",on);on?b.setAttribute("aria-current","page"):b.removeAttribute("aria-current")});
  $$(".tab-page").forEach(page=>page.classList.toggle("active",page.id===`tab-${view}`));
  if(view==="chapters"&&project)fitManuscript();
  if(view==="planning"&&project){collect();renderPlanRoute()}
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
/* Every book keeps the same cover: its id picks one of the bundled ink plates. */
const COVERS=3;
function coverOf(id){return [...String(id||"")].reduce((n,ch)=>(n*31+ch.codePointAt(0))>>>0,7)%COVERS+1}
const cnNumber=n=>{const d="零一二三四五六七八九";return n<10?d[n]:n<20?`十${n%10?d[n%10]:""}`:n<100?`${d[Math.floor(n/10)]}十${n%10?d[n%10]:""}`:String(n)};
/* Volumes with written and still-planned chapters, in reading order. */
function bookOutline(target=project){
  const chapters=asArray(target?.chapters),used=new Set();
  const row=(c,route)=>({id:c?.id||"",title:c?.title||route?.title||"未命名",goal:route?.goal||c?.scene_goal||"",chars:homeChars(c)});
  const volumes=asArray(target?.planning?.volumes).map((v,vi)=>{
    const routes=asArray(v.chapters),rows=routes.map(r=>{
      const c=chapters.find(x=>!used.has(x.id)&&(x.route_id&&x.route_id===r.id))||chapters[(+r.number||0)-1];
      const own=c&&!used.has(c.id)&&(!c.route_id||c.route_id===r.id)?c:null;
      if(own)used.add(own.id);
      return row(own,r);
    });
    if(!routes.length)chapters.slice(Math.max(0,(+v.chapter_start||1)-1),+v.chapter_end||0).forEach(c=>{if(!used.has(c.id)){used.add(c.id);rows.push(row(c))}});
    return {title:`第${cnNumber(vi+1)}卷　${v.title||"未命名"}`,goal:v.goal||"",planned:routes.length>0,rows};
  });
  const loose=chapters.filter(c=>!used.has(c.id)).map(c=>row(c));
  if(loose.length)volumes.push({title:volumes.length?"还没归卷的章节":"目录",goal:"",planned:true,rows:loose});
  return volumes;
}
function openOutlineRow(id){
  if(!id)return planningModal();
  if(id!==activeChapterId)Inkforge.store.selectChapter(id);
  showView("chapters");
}
function outlineRow(row,currentId,goals){
  const b=document.createElement("button"),title=document.createElement("b"),side=document.createElement("span");
  b.type="button";b.className=`outline-row${row.id&&row.id===currentId?" current":""}${row.chars?"":" unwritten"}`;
  title.textContent=row.title;b.append(title);
  if(goals){const drop=document.createElement("i");drop.className=`ink-drop${row.chars?"":" empty"}`;drop.setAttribute("aria-hidden","true");b.prepend(drop);side.textContent=row.goal;side.title=row.goal}
  else{const lead=document.createElement("i");lead.className="lead";lead.setAttribute("aria-hidden","true");b.append(lead);side.textContent=row.chars?`${row.chars.toLocaleString()} 字`:"未写"}
  b.append(side);b.onclick=()=>openOutlineRow(row.id);return b;
}
function renderPlanRoute(){
  if(!project)return;
  const currentId=lastWrittenChapter()?.id||"";
  $("#planRoute").replaceChildren(...bookOutline().map(v=>{
    const s=document.createElement("section"),h=document.createElement("h2");h.textContent=v.title;s.append(h);
    if(v.goal){const p=document.createElement("p");p.textContent=v.goal;s.append(p)}
    s.append(...v.rows.map(row=>outlineRow(row,currentId,true)));
    if(!v.planned)s.append(homeButton("让 AI 拆成章节",()=>planningModal(),"ghost"));
    return s;
  }));
}
/* The contents page: the volume being written is open, the others are one line each. */
function renderContents(){
  const box=$("#homeContents"),currentId=lastWrittenChapter()?.id||"",volumes=bookOutline().filter(v=>v.rows.length);
  const at=Math.max(0,volumes.findIndex(v=>v.rows.some(row=>row.id&&row.id===currentId)));
  box.replaceChildren(...volumes.map((v,i)=>{
    const d=document.createElement("details"),s=document.createElement("summary"),name=document.createElement("b"),count=document.createElement("span");
    const written=v.rows.filter(row=>row.chars).length;
    d.open=i===at;name.textContent=v.title;count.textContent=written&&written<v.rows.length?`${written} / ${v.rows.length} 章`:`${v.rows.length} 章`;
    s.append(name,count);d.append(s,...v.rows.map(row=>outlineRow(row,currentId,false)));return d;
  }));
  const now=box.querySelector(".current");
  if(!now)return;
  /* Start at the open volume's heading, or lower when the current chapter is further down. */
  const open=now.parentElement,top=open.offsetTop-box.offsetTop,need=now.offsetTop+now.offsetHeight*2-box.offsetTop-box.clientHeight;
  if(need<=0)return;
  box.lastElementChild.style.marginBottom=`${Math.max(0,top+box.clientHeight-box.scrollHeight)}px`;
  box.scrollTop=Math.max(top,need);
}
function renderHome(){
  if(!project)return;
  const title=$("#homeTitle"),lines=homeTitleLines(project.title);
  $("#homeCover").dataset.cover=coverOf(project.id);
  title.style.setProperty("--len",Math.max(2,...lines.map(x=>[...x].length)));
  title.replaceChildren(...lines.map(text=>{const s=document.createElement("span");s.textContent=text;return s}));
  const last=lastWrittenChapter(),total=project.chapters.reduce((n,c)=>n+homeChars(c),0),written=project.chapters.filter(homeChars).length;
  const progress=$("#homeProgress"),quote=$("#homeLast"),actions=$("#homeActions");
  if(last){
progress.textContent=`写了 ${written} 章，共 ${total.toLocaleString()} 字`;
    progress.title=project.genre||"";
    quote.textContent=`上次停在：${lastSentence(last.content)}`;
    actions.replaceChildren(homeButton("接着写",resumeWriting,"primary"),homeButton("让 AI 写完全书",()=>fullBookDirectorModal(),"ghost"));
  }else{
    progress.textContent="还没有落笔";
    quote.textContent="可以先给一句灵感，让 AI 搭好人物和大纲；也可以直接写第一章。";
    actions.replaceChildren(homeButton("从灵感开始",()=>incubatorModal(),"primary"),homeButton("直接写第一章",resumeWriting,"ghost"));
  }
  if(!onboardingModelReady())actions.append(homeButton("先连接模型",()=>settingsModal()));
  renderContents();
}
async function refreshHomeBooks(){
  const box=$("#homeBooks");let list=[];
  try{list=asArray(await api("/api/projects"))}catch{return}
  const others=list.filter(p=>p.id!==project?.id);
  const books=others.slice(0,3).map(p=>{
    const name=p.title||"未命名故事",b=homeButton("",async()=>{
      if(saveTimer&&!await save("before-switch"))return;
      $("#projectSelect").value=p.id;await loadProject(p.id);refreshHomeBooks();
    },"home-other");
    const cover=document.createElement("i"),label=document.createElement("span"),count=document.createElement("small");
    cover.dataset.cover=coverOf(p.id);cover.setAttribute("aria-hidden","true");label.textContent=name;count.textContent=`${p.chapter_count} 章`;label.append(count);b.append(cover,label);
    b.title=`打开《${name}》，${p.chapter_count} 章`;return b;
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
      const created=await createBook("未命名故事");
      await loadProjects(created.id);
    }else if(!onboardingModelReady()){
      const settings=await settingsForNewBook();
      if(settings){project.settings=settings;dirty();if(!await save("new-book-settings"))return;await loadProject(project.id)}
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
  $("#homeIdea").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("#homeIdeaForm").requestSubmit()}});
  Inkforge.events.on("project:loaded",()=>{renderHome();renderPlanRoute();if(document.body.dataset.view==="home")refreshHomeBooks()});
  Inkforge.events.on("project:saved",()=>{renderHome();if(document.body.dataset.view==="planning")renderPlanRoute()});
}
bindHome();

Inkforge.register("home",{showView,renderHome,resumeWriting,homeTitleLines,lastSentence,bookOutline,coverOf});
