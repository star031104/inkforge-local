/* The dividing lines can be dragged: both sides of the writing desk, and the
   spine of the open book on the other pages (one position for all of them).
   Widths are kept on this computer; double-click a line to put it back. */
(function(){
  const KEY="inkforge.splits",ROOT=document.documentElement;
  const LINES={
    desk:{label:"章节目录宽度",prop:"--desk-w",min:160,max:380,unit:"px"},
    ai:{label:"AI 写作栏宽度",prop:"--ai-w",min:250,max:600,unit:"px",fromRight:true},
    spine:{label:"左右两页的宽度",prop:"--spine",min:28,max:72,unit:"%"},
  };
  const EDITOR_MIN=440;
  let saved=read();

  function read(){
    try{const value=JSON.parse(localStorage.getItem(KEY)||"{}");return value&&typeof value==="object"&&!Array.isArray(value)?value:{}}
    catch(_){return {}}
  }
  function write(){try{localStorage.setItem(KEY,JSON.stringify(saved))}catch(_){/* storage may be blocked */}}
  function current(name,bar){
    const box=bar.parentElement.getBoundingClientRect();
    if(name==="spine")return bar.parentElement.querySelector(".page").getBoundingClientRect().width/box.width*100;
    return bar.parentElement.querySelector(name==="desk"?".left-panel":".ai-panel").getBoundingClientRect().width;
  }
  /* the page being written always keeps a readable width */
  function limit(name,value,main=document.querySelector("main")){
    const line=LINES[name];let max=line.max;
    const width=main?.getBoundingClientRect().width||0;
    if(name!=="spine"&&width){
      const other=main.querySelector(name==="desk"?".ai-panel":".left-panel").getBoundingClientRect().width;
      max=Math.min(max,width-other-EDITOR_MIN);
    }
    return Math.round(Math.max(line.min,Math.min(max,value))*10)/10;
  }
  function show(name,value){
    if(value===undefined)ROOT.style.removeProperty(LINES[name].prop);
    else ROOT.style.setProperty(LINES[name].prop,value+LINES[name].unit);
  }
  function apply(){
    for(const name of Object.keys(LINES))show(name,Number.isFinite(saved[name])?limit(name,saved[name]):undefined);
  }
  function set(name,value){saved[name]=limit(name,value);show(name,saved[name])}
  function reset(name){delete saved[name];show(name);write()}

  function attach(host,name){
    const line=LINES[name],bar=document.createElement("div");
    bar.className="splitter";bar.dataset.line=name;bar.tabIndex=0;
    bar.setAttribute("role","separator");bar.setAttribute("aria-orientation","vertical");bar.setAttribute("aria-label",line.label);
    bar.title="左右拖动调整宽度，双击还原";
    const announce=()=>{bar.setAttribute("aria-valuemin",line.min);bar.setAttribute("aria-valuemax",line.max);bar.setAttribute("aria-valuenow",Math.round(current(name,bar)))};
    bar.addEventListener("focus",announce);
    bar.addEventListener("pointerdown",event=>{
      if(event.button)return;
      event.preventDefault();bar.focus({preventScroll:true});bar.setPointerCapture(event.pointerId);
      const startX=event.clientX,start=current(name,bar),width=host.getBoundingClientRect().width;
      let moved=false;
      document.body.classList.add("splitting");bar.classList.add("dragging");
      const move=e=>{
        const dx=e.clientX-startX;
        if(!moved&&Math.abs(dx)<3)return;
        moved=true;set(name,start+(name==="spine"?dx/width*100:line.fromRight?-dx:dx));
      };
      const end=()=>{
        bar.removeEventListener("pointermove",move);bar.removeEventListener("lostpointercapture",end);
        document.body.classList.remove("splitting");bar.classList.remove("dragging");
        if(moved)write();announce();
      };
      bar.addEventListener("pointermove",move);bar.addEventListener("lostpointercapture",end);
    });
    bar.addEventListener("dblclick",()=>{reset(name);announce()});
    bar.addEventListener("keydown",event=>{
      const way={ArrowLeft:-1,ArrowRight:1}[event.key];
      if(way){event.preventDefault();set(name,current(name,bar)+way*(line.fromRight?-1:1)*(name==="spine"?2:16));write();announce()}
      else if(event.key==="Home"){event.preventDefault();reset(name);announce()}
    });
    host.append(bar);
  }

  const main=document.querySelector("main");
  attach(main,"desk");attach(main,"ai");
  document.querySelectorAll(".rooms .spread").forEach(spread=>attach(spread,"spine"));
  apply();
  window.addEventListener("resize",apply);
  /* widths can only be measured while the writing page is on screen */
  new MutationObserver(apply).observe(document.body,{attributes:true,attributeFilter:["data-view"]});
})();
