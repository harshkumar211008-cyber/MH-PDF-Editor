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
function ask(title,desc,ok='Done',input=false){
  $('title').textContent=title;$('desc').textContent=desc;$('ok').textContent=ok;
  $('fields').hidden=!input;$('entry').value='';$('cancel').hidden=ok==='Done';
  const modal=$('modal');modal.returnValue='';modal.showModal();if(input)$('entry').focus();
  return new Promise(resolve=>modal.onclose=()=>resolve(modal.returnValue==='ok'));
}
$('size').oninput=()=>$('pt').textContent=$('size').value+' pt';
$('install').onclick=$('help').onclick=()=>ask('Keep MH on your phone','iPhone • Open in Safari, tap Share, then Add to Home Screen.\n\nAndroid • Open in Chrome, tap ⋮ and choose Install app or Add to Home screen.\n\nWait for “Offline ready” before disconnecting. Save a copy before leaving. Files stay in memory while you edit.');
if('serviceWorker' in navigator){
  navigator.serviceWorker.register('./sw.js').then(()=>navigator.serviceWorker.ready).then(()=>{
    $('status').lastChild.textContent='Offline ready';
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
  tool=name;stroke=null;
  for(const b of document.querySelectorAll('nav button'))b.setAttribute('aria-pressed',b.id===tool);
  ink.style.touchAction=tool==='move'?'pan-x pan-y':'none';
  $('hint').textContent={move:'Pinch to zoom or choose a tool',pen:'Draw on the page',text:'Tap to place text',mark:'Swipe to highlight'}[name];
  $('colors').replaceChildren();
  for(const [i,c] of (palettes[name]||[]).entries()){
    const b=document.createElement('button');b.innerHTML='<span style="background:'+c+'"></span>';
    b.setAttribute('aria-label','Ink '+c);
    b.onclick=()=>{color=c;for(const x of $('colors').children)x.setAttribute('aria-pressed',x===b)};
    $('colors').append(b);if(!i)b.click();
  }
}
for(const id of ['move','pen','text','mark'])$(id).onclick=()=>mode(id);
const turn=n=>actions.filter(a=>a.page===n&&a.rotate).length*90%360;
function paint(){
  if(!view)return;
  ctx.clearRect(0,0,ink.width,ink.height);
  ctx.save();ctx.scale(ink.width/view.width,ink.height/view.height);
  for(const a of [...actions,stroke]){
    if(!a||a.page!==page||a.rotate)continue;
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
    const p=await doc.getPage(page);
    if(ticket!==serial)return;
    const rotation=(p.rotate+turn(page))%360,v=p.getViewport({scale:1,rotation});
    const w=Math.min(840,$('stage').clientWidth-20)*zoom;
    const s=Math.min(w*Math.max(2,devicePixelRatio)/v.width,Math.sqrt(6000000/v.width/v.height),4096/Math.max(v.width,v.height));
    const temp=document.createElement('canvas'),vp=p.getViewport({scale:s,rotation});
    temp.width=vp.width;temp.height=vp.height;
    await p.render({canvasContext:temp.getContext('2d'),viewport:vp}).promise;
    if(ticket!==serial)return;
    const paper=$('paper');paper.width=temp.width;paper.height=temp.height;paper.getContext('2d').drawImage(temp,0,0);view=v;
    sheet.style.width=w+'px';sheet.style.height=w*v.height/v.width+'px';
    ink.width=temp.width;ink.height=temp.height;paint();sheet.style.visibility='visible';
    $('page').textContent=page+' / '+doc.numPages;$('prev').disabled=page===1;$('next').disabled=page===doc.numPages;
    $('in').disabled=zoom>=3;$('out').disabled=zoom<=.5;
  }catch(e){console.error(e.message);if(ticket===serial)toast('This page could not be displayed.')}
}
window.onresize=()=>{if(doc&&!$('modal').open)render()};
function change(a){actions.push(a);future=[];dirty=true;a.rotate?render():paint()}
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
  if(tool==='text'){
    if(!await ask('Add text','Place a new text label on this page.','Add text',true))return;
    const value=$('entry').value.trim();if(!value||!view)return;
    const size=+$('size').value,lines=value.split('\n'),image=document.createElement('canvas'),g=image.getContext('2d');
    const font=size*2+'px sans-serif';g.font=font;
    const w=Math.ceil(Math.max(...lines.map(l=>g.measureText(l).width))/2)+6,h=Math.ceil(lines.length*size*1.35)+4;
    if(w>view.width||h>view.height||Math.max(w,h)>2048)return toast('Text too large. Use smaller text or more line breaks.');
    image.width=w*2;image.height=h*2;g.font=font;g.fillStyle=color;g.textBaseline='top';
    lines.forEach((l,i)=>g.fillText(l,4,4+i*size*2.7));
    change({page,image,w,h,angle:view.rotation,points:[view.convertToPdfPoint(Math.min(x,view.width-w),Math.min(y+h,view.height))]});return;
  }
  ink.setPointerCapture(e.pointerId);
  stroke={page,color,width:tool==='mark'?15:2.3,opacity:tool==='mark'?.38:1,points:[view.convertToPdfPoint(x,y)]};
};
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
$('save').onclick=async()=>{
  $('editor').inert=true;toast('Preparing copy…',60000);
  try{
    const {PDFDocument,degrees,rgb}=await writer();
    const out=await PDFDocument.load(original);
    for(const a of actions){
      const p=out.getPage(a.page-1);
      if(a.rotate){p.setRotation(degrees((p.getRotation().angle+90)%360));continue}
      const [x,y]=a.points[0];
      if(a.image){
        p.drawImage(await out.embedPng(a.image.toDataURL()),{x,y,width:a.w,height:a.h,rotate:degrees(a.angle)});
      }else{
        const c=rgb(...a.color.slice(1).match(/../g).map(n=>parseInt(n,16)/255));
        const path=a.points.map(([u,v],i)=>(i?'L':'M')+u+' '+(-v)).join(' ');
        p.drawSvgPath(path,{x:0,y:0,borderColor:c,borderWidth:a.width,borderOpacity:a.opacity,borderLineCap:1});
      }
    }
    const data=await out.save();
    download(new Blob([data],{type:'application/pdf'}),$('filename').textContent.replace(/\.pdf$/i,'')+'-edited.pdf');
    dirty=false;toast('Copy ready. Check your downloads.');
  }catch(e){console.error(e.message);toast('Could not save this PDF. Your original is unchanged.')}
  finally{$('editor').inert=false}
};
async function start(bytes,name){
  $('home').inert=true;toast('Opening PDF…',60000);
  try{
    doc=await loadPDF(bytes);original=bytes;actions=[];future=[];dirty=false;page=zoom=1;
    $('filename').textContent=name;$('home').hidden=true;$('editor').hidden=false;
    mode('move');$('toast').hidden=true;await render();
  }catch(e){console.error(e.message);toast('Choose a readable, unlocked PDF.')}
  finally{$('home').inert=false}
}
$('close').onclick=async()=>{
  if(dirty&&!await ask('Close this PDF?','Any changes you haven’t saved will be lost.','Discard'))return;
  ++serial;doc.destroy();doc=original=view=stroke=null;dirty=false;actions=[];future=[];
  $('editor').hidden=true;$('home').hidden=false;$('toast').hidden=true;
};
window.onbeforeunload=e=>{if(dirty){e.preventDefault();e.returnValue=''}};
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
    const lines=i?['1   Rotate this page.','2   Undo the change.','3   Save a copy and open it again.']:['1   Highlight this sentence.','2   Tap Text, then tap below to add your name.','3   Sign inside the box with Draw / sign.'];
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
