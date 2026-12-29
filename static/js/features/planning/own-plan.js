/* The plan of a chapter: its scenes stand on the page as lines, the writer goes by the scenes.
   A line the author changed is read back into its scene, and what he planned or changed himself is marked as his. */
(()=>{
  const LABELS=[["想要","want"],["受阻于","obstacle"],["选择：","choice"],["结果：","outcome"],["他凭什么知道：","by"],["代价：","cost"],["让读者弄明白：","tells"]];
  const HEAD=60;
  // The box is filled in by the page itself when the author left it empty.
  const FILLED_IN=["严格执行本章计划","严格承接正文最后一句"];

  /* "时候，地方——想要…；受阻于…；选择：…；结果：…" as a scene; a line in his own words is what happens in it. */
  function sceneOf(line,before){
    const dash=line.indexOf("——"),placed=dash>0&&dash<=HEAD,head=placed?line.slice(0,dash):"",comma=head.indexOf("，");
    const scene={when:comma<0?head:head.slice(0,comma),place:comma<0?"":head.slice(comma+1),want:"",obstacle:"",choice:"",outcome:"",by:"",cost:"",tells:"",
      starts:before?.starts||"",size:before?.size||""};
    const loose=[];
    let field="";
    for(const part of (placed?line.slice(dash+2):line).split("；").map(text=>text.trim()).filter(Boolean)){
      const label=LABELS.find(([word])=>part.startsWith(word));
      if(label){field=label[1];scene[field]=part.slice(label[0].length)}
      else if(field)scene[field]+=`；${part}`;
      else loose.push(part);
    }
    scene.outcome=scene.outcome||loose.join("；")||scene.choice;
    scene.choice=scene.choice||scene.outcome;
    return scene;
  }

  /* The scenes as the lines now have them; one whose line stands as it was stays as it is. */
  const scenesOf=(lines,before,scenes)=>lines.map((line,at)=>{
    const stood=before.indexOf(line);
    return stood>=0&&scenes[stood]?scenes[stood]:sceneOf(line,lines.length===before.length?scenes[at]:null);
  });

  /* Marks the plan as the author's own, with how many chapters before it are written.  He has just made it or read it through:
     whatever a change of the route had against the one before is settled, or it would be planned anew all the same. */
  function mark(plan,chapters,chapterId,{edited=false,wish=""}={}){
    const at=chapters.findIndex(chapter=>chapter.id===chapterId),said=wish.trim(),own=plan.by_author||{};
    const after=chapters.slice(0,Math.max(0,at)).filter(chapter=>String(chapter.content||"").trim()).length;
    if(at>=0)delete chapters[at].plan_stale;
    plan.by_author={after,edited:edited||!!own.edited,wish:said&&!FILLED_IN.some(words=>said.startsWith(words))?said:own.wish||""};
    return plan;
  }

  /* What becomes of it when the director gets here; nothing about a chapter that is written. */
  const notice=(plan,written)=>!plan.by_author?.edited&&!Number.isInteger(plan.by_author?.after)||written?"":`<div class="planning-status success">${
    plan.by_author.edited?"这份计划你改过：自动导演写到这一章时照它写，不重排。":"这份计划是你自己排的：自动导演接着写时照它写，不重排；要是先写了别的章，就带着你的要求再排一次。"}</div>`;

  window.inkforgeOwnPlan={sceneOf,scenesOf,mark,notice};
})();
