import {setup} from './scan.js';
import icons from './icons.js';
// The service worker caches both engines, but the home screen doesn't parse them.
async function writer(){
  await import('./vendor/lib.js');
  return window.PDFLib;
}
const $=id=>document.getElementById(id);
for(const el of document.querySelectorAll('[data-i]')){
  el.insertAdjacentHTML('afterbegin','<svg width="21" height="21" viewBox="0 0 24 24" stroke="currentColor" fill="none" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+icons[el.dataset.i]+'</svg>');
}
let timer;
function toast(s,ms=3500){
  clearTimeout(timer);$('toast').textContent=s;$('toast').hidden=false;
  timer=setTimeout(()=>$('toast').hidden=true,ms);
}
function ask(title,desc,ok='Done'){
  $('title').textContent=title;$('desc').textContent=desc;$('ok').textContent=ok;
  const modal=$('modal');modal.returnValue='';modal.showModal();
  return new Promise(resolve=>modal.onclose=()=>resolve(modal.returnValue==='ok'));
}
$('install').onclick=$('help').onclick=()=>ask('Keep MH on your phone','iPhone • Open in Safari, tap Share, then Add to Home Screen.\n\nAndroid • Choose Download Android app on Home for the native APK. You can also keep using this browser version.\n\nWait for “Offline ready” before disconnecting. Save a copy before leaving. Files stay in memory while you edit.');
let updateReady=false;
function applyWhenHome(){
  if(updateReady&&!doc&&!$('home').inert&&!document.querySelector('dialog[open]'))location.reload();
}
if('serviceWorker' in navigator){
  let controlled=!!navigator.serviceWorker.controller;
  navigator.serviceWorker.addEventListener('controllerchange',()=>{
    if(controlled){
      updateReady=true;
      toast('Update ready. It will load when you return home.');
      applyWhenHome();
    }
    controlled=true;
  });
  for(const d of document.querySelectorAll('dialog'))d.addEventListener('close',applyWhenHome);
  navigator.serviceWorker.register('./sw.js',{updateViaCache:'none'}).then(async registration=>{
    await navigator.serviceWorker.ready;
    $('status').lastChild.textContent='Offline ready';
    const check=()=>{
      if(navigator.onLine&&!document.hidden)registration.update().catch(e=>console.warn('Update check deferred',e.message));
    };
    document.addEventListener('visibilitychange',check);
    window.addEventListener('online',check);
    setInterval(check,30*60*1000);
  }).catch(()=>toast('Offline setup unavailable. Stay connected to reopen.'));
}
async function loadPDF(bytes){
  const pdfjs=await import('./vendor/pdf.mjs');
  pdfjs.GlobalWorkerOptions.workerSrc='./vendor/worker.mjs';
  return pdfjs.getDocument({data:bytes.slice(),isEvalSupported:false,useSystemFonts:true}).promise;
}
let doc,original,page=1,zoom=1,tool,view,actions=[],future=[],stroke,serial=0,dirty=false;
const ink=$('ink'),ctx=ink.getContext('2d'),sheet=$('sheet');
const palettes={pen:['#193c9d','#111827','#dc2234'],text:['#111827','#193c9d','#dc2234'],mark:['#ffce19','#66e791','#f98bbb']};
let color;
function mode(name){
  tool=name;stroke=null;pendingGrid=null;
  $('newGrid').hidden=name!=='table';
  for(const b of document.querySelectorAll('nav button'))b.setAttribute('aria-pressed',b.id===tool);
  ink.style.touchAction=tool==='move'?'pan-x pan-y':'none';
  $('hint').textContent={table:'Tap a table to edit',move:'Pinch to zoom or choose a tool',pen:'Draw on the page',text:'Tap to place text',mark:'Swipe to highlight'}[name];
  targets();$('colors').replaceChildren();
  for(const [i,c] of (palettes[name]||[]).entries()){
    const b=document.createElement('button');b.innerHTML='<span style="background:'+c+'"></span>';
    b.setAttribute('aria-label','Ink '+c);
    b.onclick=()=>{color=c;for(const x of $('colors').children)x.setAttribute('aria-pressed',x===b)};
    $('colors').append(b);if(!i)b.click();
  }
}
for(const id of ['move','pen','text','edit','mark'])$(id).onclick=()=>mode(id);
const turn=n=>actions.filter(a=>a.page===n&&a.rotate).length*90%360;
function paint(){
  if(!view)return;
  ctx.clearRect(0,0,ink.width,ink.height);
  ctx.save();ctx.scale(ink.width/view.width,ink.height/view.height);
  for(const a of [...visible(),stroke]){
    if(!a||a.page!==page||a.rotate||a.old)continue;
    ctx.save();
    const [x,y]=view.convertToViewportPoint(...a.points[0]);
    if(a.image){
      ctx.translate(x,y);ctx.rotate((view.rotation-a.angle)*Math.PI/180);
      ctx.drawImage(a.image,0,-a.h,a.w,a.h);
    }else{
      ctx.beginPath();ctx.moveTo(x,y);
      for(const pt of a.points)ctx.lineTo(...view.convertToViewportPoint(...pt));
      ctx.lineCap=ctx.lineJoin='round';ctx.lineWidth=a.width*view.scale;
      ctx.strokeStyle=a.color;ctx.globalAlpha=a.opacity;ctx.stroke();
    }
    ctx.restore();
  }
  ctx.restore();
  $('undo').disabled=!actions.length;$('redo').disabled=!future.length;
}
async function render(){
  if(!doc)return;
  const ticket=++serial;stroke=null;view=null;sheet.style.visibility='hidden';
  try{
    const key=JSON.stringify(actions.filter(a=>a.old));
    if(snapshot!==key){
      const next=await loadPDF(await (await rewritten()).save());
      if(ticket!==serial){await next.destroy();return}
      const last=doc;doc=next;snapshot=key;await last.destroy();
    }
    const p=await doc.getPage(page);
    if(ticket!==serial)return;
    const rotation=(p.rotate+turn(page))%360,v=p.getViewport({scale:1,rotation});
    const w=Math.min(840,$('stage').clientWidth-20)*zoom;
    const s=Math.min(w*Math.max(2,devicePixelRatio)/v.width,Math.sqrt(6000000/v.width/v.height),4096/Math.max(v.width,v.height));
    const temp=document.createElement('canvas'),vp=p.getViewport({scale:s,rotation});
    temp.width=vp.width;temp.height=vp.height;
    await p.render({canvasContext:temp.getContext('2d'),viewport:vp}).promise;
    const text=await p.getTextContent();
    if(ticket!==serial)return;
    items=text.items;
    const paper=$('paper');paper.width=temp.width;paper.height=temp.height;paper.getContext('2d').drawImage(temp,0,0);view=v;
    sheet.style.width=w+'px';sheet.style.height=w*v.height/v.width+'px';
    ink.width=temp.width;ink.height=temp.height;paint();targets();positionEntry();sheet.style.visibility='visible';
    $('page').textContent=page+' / '+doc.numPages;$('prev').disabled=page===1;$('next').disabled=page===doc.numPages;
    $('in').disabled=zoom>=3;$('out').disabled=zoom<=.5;
  }catch(e){console.error(e.message);if(ticket===serial){
    if(actions.at(-1)?.old&&snapshot!==JSON.stringify(actions.filter(a=>a.old))){
      actions.pop();toast(e.message);return render();
    }
    toast('This page could not be displayed.')
  }}
}
window.onresize=()=>{if(doc&&!draft&&!$('modal').open)render()};
function change(a){actions.push(a);future=[];dirty=true;if(a.rotate||a.old)render();else{paint();targets()}}
$('rotate').onclick=()=>change({page,rotate:true});
for(const [id,src,dst] of [['undo',()=>actions,()=>future],['redo',()=>future,()=>actions]]){
  $(id).onclick=()=>{const a=src().pop();if(!a)return;dst().push(a);page=a.page;dirty=true;render()};
}
for(const [id,delta] of [['prev',-1],['next',1]])$(id).onclick=()=>{page+=delta;$('stage').scrollTop=0;render()};
for(const [id,d] of [['in',.5],['out',-.5],['fit',0]])$(id).onclick=()=>{zoom=d?Math.min(3,Math.max(.5,zoom+d)):1;render()};
const stage=$('stage');
let pinch;
function fingers(e){
  const [a,b]=e.touches;
  return {x:(a.clientX+b.clientX)/2,y:(a.clientY+b.clientY)/2,
    gap:Math.max(1,Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY))};
}
stage.addEventListener('touchstart',e=>{
  if(e.touches.length!==2||!view)return;
  e.preventDefault();stroke=null;paint();
  const f=fingers(e),r=sheet.getBoundingClientRect();
  pinch={zoom,gap:f.gap,u:(f.x-r.left)/r.width,v:(f.y-r.top)/r.height,width:r.width,height:r.height};
},{passive:false});
stage.addEventListener('touchmove',e=>{
  if(!pinch||e.touches.length!==2)return;
  e.preventDefault();
  const f=fingers(e);
  zoom=Math.max(.5,Math.min(3,pinch.zoom*f.gap/pinch.gap));
  sheet.style.width=pinch.width*zoom/pinch.zoom+'px';
  sheet.style.height=pinch.height*zoom/pinch.zoom+'px';
  const r=sheet.getBoundingClientRect();
  stage.scrollBy(r.left+r.width*pinch.u-f.x,r.top+r.height*pinch.v-f.y);
},{passive:false});
function release(e){
  if(pinch&&e.touches.length<2){pinch=null;render()}
}
stage.addEventListener('touchend',release);
stage.addEventListener('touchcancel',release);
function point(e){
  const r=ink.getBoundingClientRect();
  return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))*view.width,Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))*view.height];
}
ink.onpointerdown=async e=>{
  if(!view||!e.isPrimary||tool==='move')return;
  const [x,y]=point(e);
  if(tool==='text'){if(finishText())beginText(x,y);return}
  if(tool==='table')return;
  if(tool==='edit')return;
  ink.setPointerCapture(e.pointerId);
  stroke={page,color,width:tool==='mark'?15:2.3,opacity:tool==='mark'?.38:1,points:[view.convertToPdfPoint(x,y)]};
};
ink.onclick=e=>{if(view&&tool==='table')placeTable(...point(e))};
ink.onpointermove=e=>{
  if(!stroke||!e.isPrimary)return;
  stroke.points.push(view.convertToPdfPoint(...point(e)));paint();
};
ink.onpointerup=e=>{
  if(!stroke||!e.isPrimary)return;
  const a=stroke;stroke=null;if(a.points.length>1)change(a);
};
ink.onpointercancel=()=>{stroke=null;paint()};
function download(blob,name){
  const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000);
}
let pendingGrid,editingGrid,gridData;
function drawInputs(){
  $('grid').replaceChildren();
  $('grid').style.gridTemplateColumns='repeat('+gridData[0].length+',minmax(94px,1fr))';
  gridData.forEach((row,r)=>row.forEach((value,c)=>{
    const cell=document.createElement('input');cell.value=value;cell.maxLength=100;
    cell.setAttribute('aria-label','Row '+(r+1)+' column '+(c+1));
    cell.oninput=()=>row[c]=cell.value;$('grid').append(cell);
  }));
  $('gridSize').textContent=gridData.length+' rows × '+gridData[0].length+' columns';
  $('dropRow').disabled=gridData.length===1;$('dropCol').disabled=gridData[0].length===1;
  $('addRow').disabled=gridData.length>=20;$('addCol').disabled=gridData[0].length>=10;
}
function gridDialog(a){
  editingGrid=a;pendingGrid=null;
  gridData=a?a.grid.map(r=>r.slice()):Array.from({length:3},()=>Array(3).fill(''));
  $('shade').checked=a?.shade??true;drawInputs();$('tableEditor').showModal();
}
$('addRow').onclick=()=>{gridData.push(Array(gridData[0].length).fill(''));drawInputs()};
$('addCol').onclick=()=>{gridData.forEach(row=>row.push(''));drawInputs()};
$('dropRow').onclick=()=>{gridData.pop();drawInputs()};
$('dropCol').onclick=()=>{gridData.forEach(row=>row.pop());drawInputs()};
$('cancelGrid').onclick=()=>$('tableEditor').close();
$('table').onclick=()=>{
  mode('table');
  if(!hits.children.length)gridDialog();
};
$('newGrid').onclick=()=>gridDialog();
$('placeGrid').onclick=()=>{
  $('tableEditor').close();
  pendingGrid={grid:gridData,shade:$('shade').checked};
  if(editingGrid){
    const [x,y]=view.convertToViewportPoint(...editingGrid.points[0]);
    placeTable(x,y-editingGrid.h,editingGrid);
  }else $('hint').textContent='Tap the page to place your table';
};
function placeTable(x,y,previous){
  if(!pendingGrid)return gridDialog();
  const {grid,shade}=pendingGrid;
  const w=view.width*.86,h=Math.min(view.height*.8,grid.length*30);
  const image=document.createElement('canvas');image.width=Math.ceil(w*2);image.height=Math.ceil(h*2);
  const g=image.getContext('2d');g.scale(2,2);g.textBaseline='middle';
  const cw=w/grid[0].length,ch=h/grid.length;
  grid.forEach((row,r)=>row.forEach((value,c)=>{
    const left=c*cw,top=r*ch,header=shade&&r===0;
    g.fillStyle=header?'#ffe7e9':'white';g.fillRect(left,top,cw,ch);
    g.strokeStyle='#48576b';g.strokeRect(left,top,cw,ch);g.fillStyle='#152035';
    g.font=(header?'bold ':'')+Math.min(13,ch*.6)+'px sans-serif';
    g.fillText(value,left+4,top+ch/2,cw-8);
  }));
  pendingGrid=null;
  change({page,image,grid,shade,w,h,previous,angle:view.rotation,
    points:[view.convertToPdfPoint(Math.min(x,view.width-w),Math.min(y+h,view.height))]});
  $('hint').textContent='Tap a table to edit';
}
const styleKeys=['bold','italic','underline','strike'];
function styleValues(){
  return {family:$('family').value,...Object.fromEntries(styleKeys.map(k=>[k,$(k).getAttribute('aria-pressed')==='true']))};
}
for(const k of styleKeys)$(k).onclick=()=>{
  $(k).setAttribute('aria-pressed',$(k).getAttribute('aria-pressed')!=='true');positionEntry();
};
$('family').onchange=positionEntry;
function typeface(s){
  return {Helvetica:'Arial, sans-serif',Times:'"Times New Roman", serif',Courier:'"Courier New", monospace',Script:'cursive',Display:'fantasy',System:'system-ui'}[s.family];
}
function fontKey(a){
  if(a.family==='Times')return 'Times'+(a.bold?'Bold':'')+(a.italic?'Italic':a.bold?'':'Roman');
  return a.family+(a.bold?'Bold':'')+(a.italic?'Oblique':'');
}
let draft,items=[],snapshot='';
const entry=$('entry'),hits=$('hits');
function targets(){
  hits.replaceChildren();
  if(!view||draft)return;
  function add(label,x,y,w,h,callback){
    const b=document.createElement('button');b.textContent=label;b.className='hit';
    Object.assign(b.style,{left:x/view.width*100+'%',top:y/view.height*100+'%',
      width:w/view.width*100+'%',height:h/view.height*100+'%'});
    b.onclick=callback;hits.append(b);
  }
  if(tool==='table'){
    for(const a of visible()){
      if(!a.grid||a.page!==page||a.angle!==view.rotation)continue;
      const [x,y]=view.convertToViewportPoint(...a.points[0]);
      add('Edit table',x,y-a.h,a.w,a.h,()=>gridDialog(a));
      hits.lastChild.classList.add('gridHit');
    }
    return;
  }
  if(tool!=='edit')return;
  for(const item of items){
    if(!item.str.trim())continue;
    const [a,b,,,u,v]=item.transform,[x,y]=view.convertToViewportPoint(u,v);
    const [end,base]=view.convertToViewportPoint(u+a,v+b);
    if(end<=x||Math.abs(base-y)>.1)continue;
    const size=Math.hypot(a,b);
    add(item.str,x,y-size,item.width,size*1.25,()=>beginText(x,y-size,item.str,size,item));
  }
  for(const a of visible()){
    if(!a.value||a.page!==page||a.angle!==view.rotation)continue;
    const [x,y]=view.convertToViewportPoint(...a.points[0]);
    add(a.value,x,y-a.h,a.w,a.h,()=>beginText(x,y-a.h,a.value,a.size,null,a));
  }
  $('hint').textContent=hits.children.length?'Tap outlined text to change it':'No horizontal text here. Try Add text.';
}
function visible(){
  const replaced=new Set(actions.map(a=>a.previous));
  return actions.filter(a=>!replaced.has(a)&&!a.deleted);
}
function beginText(x,y,value='',size=+$('size').value,item=null,previous=null){
  $('styles').hidden=!!item;
  if(previous){
    $('family').value=previous.family;
    for(const k of styleKeys)$(k).setAttribute('aria-pressed',previous[k]);
  }
  draft={x,y,size,item,previous,ink:previous?.color||color||'#111827'};
  hits.replaceChildren();entry.hidden=false;entry.value=value;
  $('typing').hidden=false;$('options').hidden=true;
  $('sizing').hidden=!!item;
  $('size').value=size;$('pt').textContent=size+' pt';
  positionEntry();entry.focus();entry.select();
}
function positionEntry(){
  if(!draft||!view)return;
  const s=styleValues();
  Object.assign(entry.style,{fontFamily:typeface(s),fontWeight:s.bold?'bold':'normal',fontStyle:s.italic?'italic':'normal',
    textDecoration:[s.underline?'underline':'',s.strike?'line-through':''].join(' ').trim()||'none'});
  const scale=sheet.clientWidth/view.width;
  const left=Math.min(draft.x*scale,Math.max(0,sheet.clientWidth-72));
  Object.assign(entry.style,{left:left+'px',top:draft.y*scale+'px',
    width:(sheet.clientWidth-left)+'px',fontSize:Math.max(16,draft.size*scale)+'px',
    color:draft.ink,height:'auto'});
  entry.style.height=entry.scrollHeight+4+'px';
}
entry.oninput=positionEntry;
$('size').oninput=()=>{
  draft.size=+$('size').value;$('pt').textContent=draft.size+' pt';positionEntry();
};
function cancelText(){
  draft=null;entry.hidden=true;$('styles').hidden=true;$('typing').hidden=true;$('options').hidden=false;targets();
}
$('discardText').onclick=cancelText;
entry.onkeydown=e=>{
  if(e.key==='Escape')cancelText();
  if(e.key==='Enter'&&(e.ctrlKey||e.metaKey))finishText();
};
function finishText(){
  if(!draft)return true;
  if(!view)return false;
  const {x,y,item,previous,size,ink:shade}=draft,value=entry.value.trimEnd();
  if(item){
    if(item.str!==value&&items.filter(other=>other.str===item.str).length>1){
      toast('Multiple identical text runs. Cancel and use a unique line.');return false;
    }
    if(item.str===value){cancelText();return true}
    if(!/^[ -~]*$/.test(value)){toast('Use a single line of basic Latin text for this font.');return false}
    const old=item.str;
    cancelText();change({page,old,replacement:value});return true;
  }
  if(!value){
    cancelText();if(previous)change({page,previous,deleted:true});return true;
  }
  const lines=value.split('\n'),image=document.createElement('canvas'),g=image.getContext('2d');
  const style=styleValues(),font=(style.bold?'bold ':'')+(style.italic?'italic ':'')+size*2+'px '+typeface(style);g.font=font;
  const w=Math.ceil(Math.max(...lines.map(l=>g.measureText(l).width))/2)+6,h=Math.ceil(lines.length*size*1.35)+4;
  if(w>view.width||h>view.height||Math.max(w,h)>2048){toast('Use smaller text or more line breaks.');return false}
  image.width=w*2;image.height=h*2;g.font=font;g.fillStyle=shade;g.textBaseline='top';
  lines.forEach((l,i)=>g.fillText(l,4,4+i*size*2.7));
  for(const [i,line] of lines.entries()){
    const width=g.measureText(line).width;
    if(style.underline)g.fillRect(4,4+i*size*2.7+size*2,width,2);
    if(style.strike)g.fillRect(4,4+i*size*2.7+size,width,2);
  }
  cancelText();
  change({page,image,w,h,...style,value,size,previous,color:shade,angle:view.rotation,
    points:[view.convertToPdfPoint(Math.min(x,view.width-w),Math.min(y+h,view.height))]});
  return true;
}
$('done').onclick=finishText;
$('editor').addEventListener('click',e=>{
  if(draft&&!e.target.closest('#typing,#entry,#styles')&&!finishText()){e.stopPropagation();e.preventDefault()}
},true);

// Only change a unique, standalone text operand in a supported standard font.
function substitute(p,old,value){
  const {PDFName,PDFArray,PDFRawStream,decodePDFRawStream,PDFHexString,PDFString}=window.PDFLib;
  const contents=p.node.Contents(),context=p.doc.context;
  const streams=contents instanceof PDFArray?contents.asArray().map(x=>context.lookup(x)):[contents];
  const matches=[],name=PDFName.of;
  for(const [i,obj] of streams.entries()){
    if(!(obj instanceof PDFRawStream))continue;
    const bytes=decodePDFRawStream(obj).decode();
    if(bytes.length>4000000)continue;
    let src='';
    for(let j=0;j<bytes.length;j+=8192)src+=String.fromCharCode(...bytes.subarray(j,j+8192));
    if(/(?:^|\s)BI\s/.test(src))continue;
    const tokens=/\/([^\s/]+)\s+[-.\d]+\s+Tf\b|(\[?\s*(<[a-fA-F0-9]+>|\((?:\\.|[^()\\])*\))\s*\]?)\s*T[jJ]\b/g;
    let font;
    for(const m of src.matchAll(tokens)){
      if(m[1]){font=p.node.Resources()?.lookup(name('Font'))?.lookup(name(m[1]));continue}
      const str=m[3],decoded=str[0]==='<'?PDFHexString.of(str.slice(1,-1)):PDFString.of(str.slice(1,-1));
      if(decoded.decodeText()!==old)continue;
      if(!/^\/(Helvetica|Times|Courier)(-[A-Za-z]+)?$/.test(font?.lookup(name('BaseFont'))?.toString())||
         ![undefined,'/WinAnsiEncoding','/StandardEncoding'].includes(font?.lookup(name('Encoding'))?.toString()))continue;
      const start=m.index+m[0].indexOf(str);
      matches.push({i,src,start,end:start+str.length});
    }
  }
  if(matches.length!==1)throw Error('This text is repeated, split or uses a custom font. Try Add text.');
  const {i,src,start,end}=matches[0];
  const next=src.slice(0,start)+'<'+Array.from(value,c=>c.charCodeAt(0).toString(16).padStart(2,'0')).join('')+'>'+src.slice(end);
  const copy=context.register(context.flateStream(Uint8Array.from(next,c=>c.charCodeAt(0))));
  if(contents instanceof PDFArray){
    const array=contents.clone();array.set(i,copy);p.node.set(name('Contents'),array);
  }else p.node.set(name('Contents'),copy);
}
async function rewritten(){
  const {PDFDocument}=await writer(),out=await PDFDocument.load(original);
  for(const a of actions)if(a.old)substitute(out.getPage(a.page-1),a.old,a.replacement);
  return out;
}

async function exportBytes(){
    const {degrees,rgb}=await writer();
    const out=await rewritten();
    for(const a of visible()){
      if(a.old)continue;
      const p=out.getPage(a.page-1);
      if(a.rotate){p.setRotation(degrees((p.getRotation().angle+90)%360));continue}
      const [x,y]=a.points[0];
      if(a.image){
        if(a.value&&['Helvetica','Times','Courier'].includes(a.family)&&/^[ -~\n]+$/.test(a.value)){
          const rad=a.angle*Math.PI/180,c=Math.cos(rad),s=Math.sin(rad);
          const dist=a.h-a.size-2;
          const font=await out.embedFont(window.PDFLib.StandardFonts[fontKey(a)]);
          const color=rgb(...a.color.slice(1).match(/../g).map(n=>parseInt(n,16)/255));
          const pos=(dx,dy)=>({x:x+dx*c-dy*s,y:y+dx*s+dy*c});
          p.drawText(a.value,{...pos(2,dist),size:a.size,lineHeight:a.size*1.35,font,rotate:degrees(a.angle),color});
          for(const [i,line] of a.value.split('\n').entries()){
            for(const offset of [a.underline?-.12:null,a.strike?.32:null]){
              if(offset===null)continue;
              const y0=dist+(offset-i*1.35)*a.size;
              p.drawLine({start:pos(2,y0),end:pos(2+font.widthOfTextAtSize(line,a.size),y0),color,thickness:a.size/16});
            }
          }
        }else p.drawImage(await out.embedPng(a.image.toDataURL()),{x,y,width:a.w,height:a.h,rotate:degrees(a.angle)});
      }else{
        const c=rgb(...a.color.slice(1).match(/../g).map(n=>parseInt(n,16)/255));
        const path=a.points.map(([u,v],i)=>(i?'L':'M')+u+' '+(-v)).join(' ');
        p.drawSvgPath(path,{x:0,y:0,borderColor:c,borderWidth:a.width,borderOpacity:a.opacity,borderLineCap:1});
      }
    }
    return out.save();
}
$('save').onclick=async()=>{
  $('editor').inert=true;toast('Preparing copy…',60000);
  try{
    const data=await exportBytes();
    download(new Blob([data],{type:'application/pdf'}),$('filename').textContent.replace(/\.pdf$/i,'')+'-edited.pdf');
    dirty=false;toast('Copy ready. Check your downloads.');
  }catch(e){console.error(e.message);toast('Could not save this PDF. Your original is unchanged.')}
  finally{$('editor').inert=false}
};
window.addEventListener('afterprint',()=>$('printPages').replaceChildren());
$('print').onclick=()=>{
  $('printer').showModal();
  $('usbStatus').textContent=navigator.usb?'Connect your printer with a USB OTG cable. Choose the language your printer supports.':'Direct USB needs a compatible browser such as Chrome on Android.';
  $('usbPrint').disabled=!navigator.usb;
};
$('printBack').onclick=()=>$('printer').close();
$('usbPrint').onclick=async()=>{
  const status=text=>$('usbStatus').textContent=text;
  let pdf;
  $('printer').inert=true;
  $('printer').oncancel=e=>e.preventDefault();
  try{
    const device=await navigator.usb.requestDevice({filters:[{classCode:7}]});
    status('Preparing edited copy…');
    const {send}=await import('./usb.js');
    pdf=await loadPDF(await exportBytes());
    const numbers=$('scope').value==='one'?[page]:Array.from({length:pdf.numPages},(_,i)=>i+1);
    await send(device,pdf,numbers,$('language').value,$('paperSize').value==='letter',status);
    status('Sent '+numbers.length+' page(s) to the printer. Check the tray.');
  }catch(e){
    status(e.name==='NotFoundError'?'No printer chosen.':e.message+' Check USB permission and close other print apps.');
  }finally{
    $('printer').inert=false;$('printer').oncancel=null;await pdf?.destroy();
  }
};
$('systemPrint').onclick=async()=>{
  $('printer').close();
  const pages=$('printPages');pages.replaceChildren();
  $('editor').inert=true;
  let pdf;
  try{
    if(!window.print)throw Error('Printing unavailable. Save a copy and print from Files.');
    pdf=await loadPDF(await exportBytes());
    if(pdf.numPages>80)throw Error('For over 80 pages, save a copy and print from Files.');
    for(let i=1;i<=pdf.numPages;i++){
      toast('Preparing print · '+i+' / '+pdf.numPages,60000);
      const p=await pdf.getPage(i),v=p.getViewport({scale:1});
      const scale=Math.min(2,3000/Math.max(v.width,v.height),Math.sqrt(20000000/pdf.numPages/v.width/v.height));
      const canvas=document.createElement('canvas'),viewport=p.getViewport({scale});
      canvas.width=viewport.width;canvas.height=viewport.height;
      await p.render({canvasContext:canvas.getContext('2d'),viewport}).promise;
      pages.append(canvas);p.cleanup();
    }
    $('toast').hidden=true;window.print();
  }catch(e){pages.replaceChildren();toast(e.message||'Unable to print. Save a copy and print from Files.')}
  finally{$('editor').inert=false;await pdf?.destroy()}
};
async function start(bytes,name){
  $('home').inert=true;toast('Opening PDF…',60000);
  try{
    doc=await loadPDF(bytes);original=bytes;snapshot='[]';actions=[];items=[];hits.replaceChildren();future=[];dirty=false;page=zoom=1;
    $('filename').textContent=name;$('home').hidden=true;$('editor').hidden=false;
    mode('move');$('toast').hidden=true;await render();
  }catch(e){console.error(e.message);toast('Choose a readable, unlocked PDF.')}
  finally{$('home').inert=false}
}
$('close').onclick=async()=>{
  if(dirty&&!await ask('Close this PDF?','Any changes you haven’t saved will be lost.','Discard'))return;
  ++serial;doc.destroy();doc=original=view=stroke=null;dirty=false;actions=[];future=[];
  $('editor').hidden=true;$('home').hidden=false;$('toast').hidden=true;applyWhenHome();
};
window.onbeforeunload=e=>{if(dirty||draft){e.preventDefault();e.returnValue=''}};
setup(writer,async(bytes,name)=>{
  await start(bytes,name);
  if(!doc)throw Error('Cannot display scan');
  dirty=true;
});
$('open').onclick=()=>$('file').click();
$('file').onchange=async e=>{
  const f=e.target.files[0];e.target.value='';if(!f)return;
  try{await start(new Uint8Array(await f.arrayBuffer()),f.name)}catch{toast('File unavailable. Try another PDF.')}
};
async function create(sample){
  const {PDFDocument,rgb}=await writer();
  const out=await PDFDocument.create();
  for(let i=0;i<(sample?2:1);i++){
    const p=out.addPage([595,842]);
    if(!sample)break;
    p.drawText('MH    /    QUICK START                                           0'+(i+1),{x:50,y:773,size:14,color:rgb(.8,.13,.19)});
    p.drawText(i?'Save a copy':'Make your first edit',{x:50,y:675,size:36});
    const lines=i?['1   Rotate this page.','2   Undo the change.','3   Save a copy and open it again.']:['1   Highlight this sentence.','2   Tap Add text, then tap below to add your name.','3   Sign inside the box with Draw / sign.'];
    lines.forEach((l,j)=>p.drawText(l,{x:50,y:600-j*55,size:21}));
    p.drawRectangle({x:50,y:135,width:495,height:180,borderWidth:1,borderColor:rgb(.6,.65,.72)});
  }
  await start(await out.save(),sample?'Quick start.pdf':'Untitled.pdf');
}
for(const name of ['blank','sample']){
  $(name).onclick=async()=>{
    $('home').inert=true;
    try{await create(name==='sample')}
    catch(e){console.error(e.message);toast('Could not start the PDF editor. Reconnect and try again.')}
    finally{$('home').inert=false}
  };
}

// KB and MB use decimal units, matching file upload limits.
const sizeOf=n=>n>=1e6?(n/1e6).toFixed(2)+' MB':(n/1000).toFixed(2)+' KB';
let media,kind,job=0;
function resetOutput(){
  ++job;
  if($('download').hasAttribute('href'))URL.revokeObjectURL($('download').href);
  $('download').removeAttribute('href');$('download').hidden=true;
  $('result').textContent='';$('run').disabled=false;
}
$('compress').onclick=()=>$('media').click();
$('media').onchange=e=>{
  media=e.target.files[0];e.target.value='';if(!media)return;
  kind=media.type==='application/pdf'||/\.pdf$/i.test(media.name)?'PDF':
       /^image\/(jpeg|png|webp)$/.test(media.type)?'image':'ZIP';
  resetOutput();
  $('about').textContent=media.name+' · '+sizeOf(media.size)+'\n'+(kind==='PDF'?
    'Keeps PDF text, forms and page layout. Photo quality may decrease. Changes can invalidate digital signatures.':
    kind==='image'?'Quality and dimensions adjust to fit. JPEG and PDF use a white background.':
    'Lossless ZIP keeps your original file intact. A smaller size isn’t always possible.');
  $('format').disabled=kind!=='image';$('format').value=kind==='image'?({'image/png':'PNG','image/webp':'WebP'}[media.type]||'JPEG'):kind;
  $('format').lastElementChild.disabled=kind!=='ZIP';
  $('shrink').showModal();
};
$('shrink').onclose=()=>{if(!$('shrink').open){resetOutput();media=null}};
$('back').onclick=()=>$('shrink').close();
for(const id of ['format','target','unit'])$(id).oninput=resetOutput;
async function zip(file){
  if(!window.CompressionStream)throw Error('ZIP requires a newer browser.');
  const bytes=new Uint8Array(await file.arrayBuffer());
  let crc=0xffffffff;
  for(const n of bytes){
    crc^=n;
    for(let k=0;k<8;k++)crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  const compressed=await new Response(file.stream().pipeThrough(new CompressionStream('deflate-raw'))).blob();
  const name=new TextEncoder().encode(file.name.replace(/[\\/:]/g,'_'));
  const header=(...fields)=>{
    const bytes=[];
    for(const [n,width] of fields)for(let j=0;j<width;j++)bytes.push((n>>>(j*8))&255);
    return Uint8Array.from(bytes);
  };
  const info=header([20,2],[2048,2],[8,2],[0,2],[33,2],[~crc,4],[compressed.size,4],[file.size,4],[name.length,2],[0,2]);
  const local=new Blob([header([0x04034b50,4]),info,name,compressed]);
  const index=new Blob([header([0x02014b50,4],[20,2]),info,new Uint8Array(14),name]);
  return new Blob([local,index,header([0x06054b50,4],[0,4],[1,2],[1,2],[index.size,4],[local.size,4],[0,2])],{type:'application/zip'});
}
// Rewrite only simple RGB image streams. Keep page content, fields and geometry.
async function smallerPDF(file,limit,id){
  const {PDFDocument,PDFName,PDFRawStream,decodePDFRawStream}=await writer();
  const out=await PDFDocument.load(await file.arrayBuffer(),{updateMetadata:false});
  if(file.size<=limit)return file;
  const name=s=>PDFName.of(s),images=[];
  for(const [ref,obj] of out.context.enumerateIndirectObjects()){
    if(!(obj instanceof PDFRawStream))continue;
    const get=k=>obj.dict.lookup(name(k))?.toString();
    const filter=get('Filter'),w=+get('Width'),h=+get('Height');
    if(get('Subtype')!=='/Image'||get('ColorSpace')!=='/DeviceRGB'||get('BitsPerComponent')!=='8'||
       !['/DCTDecode','/FlateDecode'].includes(filter)||!(w*h>0&&w*h<=16000000)||
       ['Mask','SMask','Decode','DecodeParms','ImageMask','Alternates'].some(k=>get(k)))continue;
    images.push({ref,obj,w,h,filter});
  }
  let best=file;
  const canvas=document.createElement('canvas'),g=canvas.getContext('2d');
  for(let i=0;i<=5;i++){
    if(id!==job)return;
    if(i){
      const factor=Math.min(1,Math.sqrt(limit/file.size)*2)*.78**(i-1);
      for(const {ref,obj,w,h,filter} of images){
        if(id!==job)return;
        $('result').textContent='Optimizing photos · '+i+' / 5';
        let bitmap;
        if(filter==='/DCTDecode')bitmap=await createImageBitmap(new Blob([obj.contents],{type:'image/jpeg'}),{imageOrientation:'none'});
        else{
          const bytes=decodePDFRawStream(obj).decode();
          if(bytes.length!==w*h*3)continue;
          const raw=new ImageData(w,h);
          for(let j=0,k=0;j<bytes.length;j+=3,k+=4){
            raw.data[k]=bytes[j];raw.data[k+1]=bytes[j+1];raw.data[k+2]=bytes[j+2];raw.data[k+3]=255;
          }
          bitmap=await createImageBitmap(raw);
        }
        canvas.width=Math.max(1,Math.round(w*factor));canvas.height=Math.max(1,Math.round(h*factor));
        g.drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
        const blob=await new Promise(r=>canvas.toBlob(r,'image/jpeg',.94-i*.11));
        if(!blob||blob.size>=out.context.lookup(ref).contents.length)continue;
        const dict=obj.dict.clone();
        dict.set(name('Filter'),name('DCTDecode'));
        dict.set(name('Width'),out.context.obj(canvas.width));dict.set(name('Height'),out.context.obj(canvas.height));
        out.context.assign(ref,PDFRawStream.of(dict,new Uint8Array(await blob.arrayBuffer())));
      }
    }
    const copy=new Blob([await out.save({updateFieldAppearances:false})],{type:'application/pdf'});
    if(copy.size<best.size)best=copy;
    if(best.size<=limit||!images.length)break;
  }
  return best;
}
async function compress(file,limit,format,id){
  if(kind==='PDF')return smallerPDF(file,limit,id);
  if(kind==='ZIP')return zip(file);
  const asPdf=format==='PDF';
  const {PDFDocument}=asPdf?await writer():{};
  let source;
  try{
    source=await createImageBitmap(file);
    const canvas=document.createElement('canvas'),g=canvas.getContext('2d');
    let edge=2400,q=.92,best;
    for(let i=0;i<9;i++){
      const out=asPdf?await PDFDocument.create():null;
      let blob;
      if(id!==job)return;
      $('result').textContent='Optimizing · '+(i+1)+' / 9';
      const {width,height}=source;
      const scale=Math.min(1,edge/Math.max(width,height));
      canvas.width=Math.max(1,Math.round(width*scale));canvas.height=Math.max(1,Math.round(height*scale));
      if(asPdf||format==='JPEG'){g.fillStyle='white';g.fillRect(0,0,canvas.width,canvas.height)}
      g.drawImage(source,0,0,canvas.width,canvas.height);
      const mime='image/'+(asPdf?'jpeg':format.toLowerCase());
      blob=await new Promise(r=>canvas.toBlob(r,mime,q));
      if(!blob||blob.type!==mime)throw Error('This format is unavailable. Try JPEG.');
      if(asPdf){
        const image=await out.embedJpg(await blob.arrayBuffer());
        out.addPage([width,height]).drawImage(image,{x:0,y:0,width,height});
      }
      if(asPdf)blob=new Blob([await out.save()],{type:'application/pdf'});
      if(!best||blob.size<best.size)best=blob;
      if(best.size<=limit)break;
      edge=Math.max(160,Math.floor(edge*Math.min(.9,Math.max(.48,Math.sqrt(limit/blob.size)*1.06))));
      q=Math.max(.32,q-.09);
    }
    return best;
  }finally{source?.close()}
}
$('run').onclick=async()=>{
  resetOutput();
  const limit=Math.floor(Number($('target').value)*($('unit').value==='KB'?1000:1000000));
  if(!Number.isSafeInteger(limit)||limit<1){$('result').textContent='Enter a positive size.';return}
  if(media.size>50000000){$('result').textContent='Choose a file up to 50 MB on mobile.';return}
  const id=job,fmt=$('format').value;
  $('run').disabled=true;$('result').textContent='Preparing…';
  try{
    const blob=await compress(media,limit,fmt,id);
    if(id!==job)return;
    $('result').textContent=(blob.size<=limit?'Within target':'Above target · Try a larger limit')+'\n'+sizeOf(media.size)+' → '+sizeOf(blob.size)+' ('+blob.size.toLocaleString()+' bytes)';
    const link=$('download');link.href=URL.createObjectURL(blob);
    link.download=media.name.replace(/\.[^.]+$/,'')+'-copy.'+fmt.toLowerCase();
    link.textContent='Download '+fmt+' copy';link.hidden=false;
  }catch(e){if(id===job)$('result').textContent=e.message||'This file could not be compressed.'}
  finally{if(id===job)$('run').disabled=false}
};

let inputs=[],reviewId=0,loaded=false;
$('combine').onclick=()=>$('sources').click();
$('sources').onchange=async e=>{
  const files=Array.from(e.target.files);e.target.value='';
  if(files.length<2)return toast('Select two or more PDFs together.');
  const id=++reviewId;loaded=false;
  $('list').replaceChildren();inputs=[];$('join').disabled=true;
  $('review').showModal();$('progress').textContent='Reading PDFs…';
  try{
    for(const f of files){
      if(id!==reviewId)return;
      const bytes=new Uint8Array(await f.arrayBuffer());
      const src=await loadPDF(bytes);
      try{
        const input={bytes,boxes:[]};inputs.push(input);
        const name=document.createElement('strong');name.textContent=f.name;$('list').append(name);
        for(let n=1;n<=src.numPages;n++){
          if(id!==reviewId)return;
          const label=document.createElement('label'),check=document.createElement('input'),canvas=document.createElement('canvas');
          check.type='checkbox';check.checked=true;check.onchange=count;input.boxes.push(check);
          label.append(check,canvas,'Page '+n);$('list').append(label);
          const p=await src.getPage(n),v=p.getViewport({scale:1});
          const vp=p.getViewport({scale:190/Math.max(v.width,v.height)});
          canvas.width=vp.width;canvas.height=vp.height;
          await p.render({canvasContext:canvas.getContext('2d'),viewport:vp}).promise;
          p.cleanup();
        }
      }finally{await src.destroy()}
    }
    if(id===reviewId){loaded=true;count();}
  }catch(e){if(id===reviewId){$('review').close();toast('Choose readable, unlocked PDFs. No files changed.');}}
};
function count(){
  const boxes=inputs.flatMap(i=>i.boxes),n=boxes.filter(b=>b.checked).length;
  $('progress').textContent=n+' of '+boxes.length+' pages selected';
  $('join').disabled=!n||!loaded;
}
$('review').onclose=()=>{++reviewId;inputs=[];$('list').replaceChildren()};
$('dismiss').onclick=()=>$('review').close();
$('all').onclick=()=>{
  const boxes=inputs.flatMap(i=>i.boxes),state=!boxes.every(b=>b.checked);
  for(const b of boxes)b.checked=state;
  count();
};
$('join').onclick=async()=>{
  const id=reviewId;
  $('review').inert=true;
  try{
    const {PDFDocument}=await writer();
    const merged=await PDFDocument.create();
    for(const src of inputs){
      const pages=src.boxes.flatMap((box,i)=>box.checked?[i]:[]);
      if(!pages.length)continue;
      const source=await PDFDocument.load(src.bytes);
      for(const p of await merged.copyPages(source,pages))merged.addPage(p);
    }
    const bytes=await merged.save();
    if(id!==reviewId)return;
    $('review').close();await start(bytes,'Merged.pdf');dirty=true;
  }catch(e){$('progress').textContent='Could not merge. Check the PDFs and try again.'}
  finally{$('review').inert=false}
};
