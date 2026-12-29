/* Remove every credential-looking field (api_key, brave_api_key, legacy
   *_api_key, tokens, secrets) from an exported settings object, at any depth. */
function stripSecrets(value){
  if(!value||typeof value!=="object")return value;
  Object.keys(value).forEach(key=>{
    if(/(^|_)(api_?key|key|token|secret|password)$/i.test(key)&&typeof value[key]!=="object")value[key]="";
    else stripSecrets(value[key]);
  });
  return value;
}
/* The 导出 panel: the book itself first, then project files, imports and backups. */
function downloadFile(name,content,type="text/plain;charset=utf-8"){const blob=new Blob([content],{type}),url=URL.createObjectURL(blob),a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),60000)}
function exportModal(){
  collect();$("#modalTitle").textContent="导出与备份";
  $("#modalBody").innerHTML=`${manuscriptExportForm()}
    <section class="export-more"><h3>改编</h3><p>把写好的章节改成剧本、漫剧分镜或互动故事。</p><div class="export-actions"><button type="button" class="ghost" id="exportAdaptation">打开改编</button></div></section>
    <section class="export-more"><h3>导入</h3><p>旧稿会拆成章节接着写；项目 JSON 会成为一部新作品，不影响现有的。</p><div class="export-actions"><button type="button" class="ghost" id="importManuscript">导入旧稿（TXT / DOCX / EPUB）</button><button type="button" class="ghost" id="importJson">导入项目 JSON</button><input id="importJsonFile" class="hidden" type="file" accept="application/json,.json"></div></section>
    <section class="export-more"><h3>备份</h3><p>项目 JSON 含全部设定与故事记忆，可以重新导入；数据库备份存在“备份恢复中心”设定的位置。</p><div class="export-actions"><button type="button" class="ghost" id="exportJson">导出项目 JSON</button><button type="button" class="ghost" id="backupDatabase">立即备份数据库</button><button type="button" class="ghost" id="openBackupCenter">备份恢复中心</button></div></section>`;
  if(!$("#modal").open)$("#modal").showModal();
  bindManuscriptExport();
  $("#exportJson").onclick=()=>{const exported=JSON.parse(JSON.stringify(project));stripSecrets(exported.settings);downloadFile(`${project.title||"inkforge"}.json`,JSON.stringify(exported,null,2),"application/json;charset=utf-8");toast("项目已导出；全部 API Key 已自动移除")};
  $("#exportAdaptation").onclick=adaptationModal;$("#importManuscript").onclick=importManuscriptModal;
  $("#importJson").onclick=()=>$("#importJsonFile").click();
  $("#importJsonFile").onchange=async event=>{const file=event.target.files?.[0];if(!file)return;if(file.size>20*1024*1024)return toast("文件超过 20MB，请确认是否选错文件",6000);try{const raw=JSON.parse(await file.text()),created=await api("/api/projects/import",{method:"POST",body:JSON.stringify(raw)});$("#modal").close();await loadProjects(created.id);toast(`已导入《${created.title}》为新作品`,5000)}catch(e){toast(`导入失败：${e.message}`,7000)}};
  $("#backupDatabase").onclick=async()=>{try{const result=await api("/api/backup",{method:"POST"});toast(`数据库备份已创建：${result.filename}`,6000)}catch(e){toast(e.message,6000)}};
  $("#openBackupCenter").onclick=backupRecoveryCenter;
}
