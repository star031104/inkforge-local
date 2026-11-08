/* Event bus and store facade (loaded right after namespace.js).
   Features used to refresh each other by calling render functions directly,
   which made every new panel another place to remember.  Core code now emits
   events at the points where shared state changes, and features subscribe:

     Inkforge.events.on("project:saved", ({project}) => refreshMyPanel());
     Inkforge.store.selectChapter(id);   // collect, switch, render, emit

   Events: project:loaded, project:changed, project:saved,
           chapters:rendered, chapter:selected, director:task.
   A listener that throws is logged and never stops the others. */
(function(){
  const listeners=new Map();
  function on(name,fn){
    if(typeof fn!=="function")throw new TypeError("Inkforge.events.on(name, fn)");
    if(!listeners.has(name))listeners.set(name,new Set());
    listeners.get(name).add(fn);
    return ()=>off(name,fn);
  }
  function off(name,fn){listeners.get(name)?.delete(fn)}
  function once(name,fn){const stop=on(name,payload=>{stop();fn(payload)});return stop}
  function emit(name,payload){
    const set=listeners.get(name);if(!set)return 0;
    let count=0;
    for(const fn of [...set]){
      try{fn(payload);count+=1}
      catch(error){console.error(`[Inkforge] listener for ${name} failed`,error)}
    }
    return count;
  }
  function listenerCount(name){return listeners.get(name)?.size||0}
  const events={on,off,once,emit,listenerCount};

  // Read-through facade over the classic globals declared in core/state.js.
  // ``typeof`` guards keep it usable in isolated tests.
  const read=getter=>{try{return getter()}catch{return undefined}};
  let lastSelected=null;
  const store={
    get project(){return read(()=>project)},
    get activeChapterId(){return read(()=>activeChapterId)},
    chapter(id){
      const p=read(()=>project);const target=id??read(()=>activeChapterId);
      return Array.isArray(p?.chapters)?p.chapters.find(c=>c.id===target)||null:null;
    },
    selectChapter(id){
      const p=read(()=>project);
      if(!id||!Array.isArray(p?.chapters)||!p.chapters.some(c=>c.id===id))return false;
      if(typeof collect==="function")collect();
      activeChapterId=id;
      if(typeof renderChapters==="function")renderChapters();
      if(typeof renderCurrent==="function")renderCurrent();
      return true;
    },
    // Called by renderCurrent(); emits only when the chapter really changed.
    noteChapterShown(){
      const p=read(()=>project),id=read(()=>activeChapterId);
      const key=`${p?.id||""}:${id||""}`;
      if(key===lastSelected)return;
      lastSelected=key;
      emit("chapter:selected",{projectId:p?.id||"",chapterId:id||"",chapter:store.chapter(id)});
    },
    resetSelection(){lastSelected=null},
  };
  if(window.Inkforge&&typeof window.Inkforge.register==="function"){
    window.Inkforge.register("events",events);
    window.Inkforge.register("store",store);
  }else{
    window.Inkforge=Object.assign(window.Inkforge||{},{events,store});
  }
})();
