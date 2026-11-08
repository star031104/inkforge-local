/* Series of books: list the series, start a sequel from this book's end state,
   or pull stable character traits and world entries from the previous book. */
async function seriesModal(){
  if(!project)return;
  collect();
  if(editVersion!==savedVersion)await save("before-series");
  const projectId=project.id;
  $("#modalTitle").textContent="系列作品";
  $("#modalBody").innerHTML='<p class="muted">正在读取系列信息…</p>';
  $("#modal").showModal();
  let data;
  try{data=await api(`/api/series/${projectId}`)}catch(e){$("#modalBody").innerHTML=`<div class="planning-status warning">${escapeHtml(e.message)}</div>`;return}
  const info=asObject(data.series),books=asArray(data.books);
  const list=books.length?`<ol class="series-books">${books.map(book=>`<li${book.id===projectId?' class="current"':""}><b>${escapeHtml(book.title)}</b> · ${book.chapter_count} 章${book.id===projectId?" · 当前":""}</li>`).join("")}</ol>`:'<p class="muted">这本书还不属于任何系列。创建续作后，两本书会自动归入同一系列。</p>';
  $("#modalBody").innerHTML=`<p class="workspace-intro">续作会继承本书结尾时的人物状态、世界书、仍然有效的事实、未回收的线索和全书规则，并把它们当作“开篇之前已发生”的设定；写作时附带前作梗概。前作之后的修改可随时同步过来，你在续作里改过的条目不会被覆盖。</p>
    ${list}
    <div class="form-grid compact-grid"><label class="span-two">续作书名<input id="sequelTitle" value="${escapeAttr((project.title||"未命名故事")+"·续")}" maxlength="120"></label></div>
    <div class="audit-actions"><button type="button" id="createSequelBtn">以本书结尾创建续作</button>${info.previous_project_id?`<button type="button" class="ghost" id="syncSeriesBtn">从前作《${escapeHtml(info.previous_title||"")}》同步设定</button>`:""}</div>
    <div id="seriesResult"></div>`;
  $("#createSequelBtn").onclick=async()=>{
    const button=$("#createSequelBtn");button.disabled=true;
    try{
      const created=await api("/api/series/sequel",{method:"POST",body:JSON.stringify({project_id:projectId,title:$("#sequelTitle").value.trim()})});
      $("#modal").close();await loadProjects(created.id);toast("续作已创建，已载入前作结尾的设定与线索",5000);
    }catch(e){button.disabled=false;$("#seriesResult").innerHTML=`<div class="planning-status warning">${escapeHtml(e.message)}</div>`}
  };
  const sync=$("#syncSeriesBtn");
  if(sync)sync.onclick=async()=>{
    sync.disabled=true;
    try{
      const result=await api("/api/series/sync",{method:"POST",body:JSON.stringify({project_id:projectId})});
      const r=asObject(result.report),line=(label,items)=>asArray(items).length?`<li>${label}：${asArray(items).map(escapeHtml).join("、")}</li>`:"";
      const body=[line("更新人物",r.characters_updated),line("新增人物",r.characters_added),line("新增设定",r.entries_added),line("更新设定",r.entries_updated),line("保留本书改动",r.kept_local)].join("");
      $("#seriesResult").innerHTML=`<ul class="series-report">${body||"<li>没有需要同步的内容</li>"}</ul>`;
      if(project?.id===projectId&&result.project?.updated_at){project=normalizeProject(result.project);savedVersion=editVersion;renderChapters();renderCurrent()}
    }catch(e){$("#seriesResult").innerHTML=`<div class="planning-status warning">${escapeHtml(e.message)}</div>`}
    finally{sync.disabled=false}
  };
}
if($("#seriesBtn"))$("#seriesBtn").onclick=seriesModal;
Inkforge.register("series",{seriesModal});
