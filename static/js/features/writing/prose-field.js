/* Prose as paragraphs.  A textarea cannot indent each paragraph or close up the
   blank lines between them, so #editor and #draft are contenteditable: one <div>
   per line, shown the way a novel is set.  To the rest of the app they still look
   like plain text: value / selectionStart / setRangeText on #editor, textContent
   on #draft.  The stored text keeps its line breaks exactly. */
const proseBlock=node=>node.nodeType===1&&/^(DIV|P)$/.test(node.nodeName);
function proseLineText(node){
  let out="";
  node.childNodes.forEach(n=>{out+=n.nodeType===3?n.data:n.nodeName==="BR"?(n===node.lastChild?"":"\n"):proseLineText(n)});
  return out;
}
function readProse(el){
  const lines=[];let loose=null;
  el.childNodes.forEach(n=>{
    if(proseBlock(n)){if(loose!==null){lines.push(loose);loose=null}lines.push(proseLineText(n))}
    else if(n.nodeName==="BR"){lines.push(loose??"");loose=null}
    else loose=(loose??"")+(n.nodeType===3?n.data:proseLineText(n));
  });
  if(loose!==null)lines.push(loose);
  return lines.join("\n").replace(/\r/g,"");
}
/* Reuses the paragraphs that did not change: a streamed token touches one node. */
function writeProse(el,value){
  const text=String(value??"").replace(/\r\n?/g,"\n");
  if(!text){el.replaceChildren();return}
  const lines=text.split("\n");
  [...el.childNodes].forEach(n=>{if(!proseBlock(n))n.remove()});
  lines.forEach((line,i)=>{
    let p=el.children[i];
    if(!p){p=document.createElement("div");el.append(p)}
    else if(p.childNodes.length===1&&(p.firstChild.nodeType===3?p.firstChild.data===line:!line&&p.firstChild.nodeName==="BR"))return;
    if(line)p.textContent=line;else p.replaceChildren(document.createElement("br"));
    p.classList.toggle("blank",!line.trim());
  });
  while(el.children.length>lines.length)el.lastElementChild.remove();
}
/* Only simple paragraphs, whatever a paste, a drop or the browser left behind. */
function proseIsTidy(el){
  return [...el.childNodes].every(n=>n.nodeName==="DIV"&&n.childNodes.length<=1&&(!n.firstChild||n.firstChild.nodeType===3&&!n.firstChild.data.includes("\n")||n.firstChild.nodeName==="BR"));
}
function proseOffset(el,node,offset){
  let at=0;
  if(node===el){for(let i=0;i<offset&&i<el.childNodes.length;i++)at+=proseLineText(el.childNodes[i]).length+(el.childNodes[i].nodeType===3?0:1);return Math.min(at,readProse(el).length)}
  let top=node;while(top.parentNode!==el)top=top.parentNode;
  for(let n=el.firstChild;n&&n!==top;n=n.nextSibling)at+=(n.nodeType===3?n.data:proseLineText(n)).length+(proseBlock(n)||n.nodeName==="BR"?1:0);
  const range=document.createRange();range.setStart(top,0);range.setEnd(node,offset);
  return at+range.toString().length;
}
function prosePoint(el,offset){
  let left=Math.max(0,offset);
  for(const p of el.children){
    const length=proseLineText(p).length;
    if(left<=length)return p.firstChild?.nodeType===3?[p.firstChild,left]:[p,0];
    left-=length+1;
  }
  const last=el.lastElementChild;
  return last?(last.firstChild?.nodeType===3?[last.firstChild,last.firstChild.data.length]:[last,0]):[el,0];
}
function proseField(el){
  let start=0,end=0,composing=false;
  const length=()=>readProse(el).length;
  const mark=()=>el.classList.toggle("empty",!readProse(el));
  function range(){
    const r=document.createRange();r.setStart(...prosePoint(el,start));r.setEnd(...prosePoint(el,end));return r;
  }
  /* What is selected stays visible after the focus moves to the AI panel. */
  function showKept(){
    if(!globalThis.CSS?.highlights||el.id!=="editor")return;
    if(end>start&&document.activeElement!==el)CSS.highlights.set("kept-selection",new Highlight(range()));
    else CSS.highlights.delete("kept-selection");
  }
  function remember(){
    const s=getSelection();if(!s.rangeCount||composing)return;
    const r=s.getRangeAt(0);if(!el.contains(r.startContainer)||!el.contains(r.endContainer))return;
    start=proseOffset(el,r.startContainer,r.startOffset);end=r.collapsed?start:proseOffset(el,r.endContainer,r.endOffset);
    [...el.children].forEach(p=>p.classList.toggle("here",p.classList.contains("blank")&&p.contains(r.startContainer)));
  }
  function select(from,to=from){
    const max=length();start=Math.min(Math.max(0,from),max);end=Math.min(Math.max(start,to),max);
    if(document.activeElement===el){const s=getSelection();s.removeAllRanges();s.addRange(range())}
    showKept();
  }
  function write(value){writeProse(el,value);const max=length();start=end=max;mark();showKept()}
  function tidy(){
    if(composing)return;
    remember();
    if(!proseIsTidy(el)){const from=start,to=end;writeProse(el,readProse(el));select(from,to)}
    [...el.children].forEach(p=>p.classList.toggle("blank",!p.textContent.trim()));
    mark();
  }
  document.execCommand?.("defaultParagraphSeparator",false,"div");
  el.addEventListener("focus",()=>{
    if(!el.firstChild){const p=document.createElement("div");p.append(document.createElement("br"));el.append(p);start=end=0}
    select(start,end);
  });
  el.addEventListener("blur",()=>{if(!readProse(el))el.replaceChildren();el.querySelectorAll(".here").forEach(p=>p.classList.remove("here"));showKept()});
  el.addEventListener("compositionstart",()=>{composing=true;el.classList.remove("empty")});
  el.addEventListener("compositionend",()=>{composing=false;tidy()});
  /* Capture: listeners that read .value on input always see tidy paragraphs. */
  el.addEventListener("input",tidy,true);
  el.addEventListener("beforeinput",e=>{if(e.inputType.startsWith("format"))e.preventDefault()});
  el.addEventListener("paste",e=>{
    const text=e.clipboardData?.getData("text/plain");e.preventDefault();
    if(text)document.execCommand("insertText",false,text.replace(/\r\n?/g,"\n"));
  });
  for(const kind of ["copy","cut"])el.addEventListener(kind,e=>{
    remember();if(end<=start)return;
    e.clipboardData.setData("text/plain",readProse(el).slice(start,end));e.preventDefault();
    if(kind==="cut")document.execCommand("delete");
  });
  document.addEventListener("selectionchange",()=>{if(document.activeElement===el)remember()});
  mark();
  return {read:()=>readProse(el),write,select,start:()=>start,end:()=>end,range};
}
function bindProseFields(){
  const editor=$("#editor"),text=proseField(editor);
  Object.defineProperties(editor,{
    value:{get:text.read,set:text.write},
    selectionStart:{get:text.start},selectionEnd:{get:text.end},
  });
  editor.setSelectionRange=text.select;
  editor.setRangeText=(insert,from,to,mode)=>{
    const before=text.read();text.write(before.slice(0,from)+insert+before.slice(to));
    if(mode==="end")text.select(from+insert.length);
  };
  editor.revealSelection=()=>{
    const node=text.range().startContainer;(node.nodeType===3?node.parentElement:node).scrollIntoView({block:"center"});
  };
  const draft=$("#draft"),words=proseField(draft);
  Object.defineProperty(draft,"textContent",{get:words.read,set:words.write});
}
if(typeof document!=="undefined"&&$("#editor")?.isContentEditable)bindProseFields();

Inkforge.register("prose",{readProse,writeProse});
