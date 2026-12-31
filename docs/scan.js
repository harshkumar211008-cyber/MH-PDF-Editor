// On-device document detection and four-corner perspective correction.
const $=id=>document.getElementById(id),preview=$('crop'),g=preview.getContext('2d',{willReadFrequently:true});
let source,points,active=-1,scans=[];
const full=()=>[[0,0],[source.width-1,0],[source.width-1,source.height-1],[0,source.height-1]];
function detect(){
  const w=preview.width,h=preview.height;
  g.drawImage(source,0,0,w,h);
  const data=g.getImageData(0,0,w,h).data;
  const light=(x,y)=>{const i=(y*w+x)*4;return (data[i]+2*data[i+1]+data[i+2])/4};
  const edge=[];
  for(let i=0;i<100;i++){
    const x=Math.floor(w*i/100),y=Math.floor(h*i/100);
    edge.push(light(x,0),light(x,h-1),light(0,y),light(w-1,y));
  }
  edge.sort((a,b)=>a-b);
  const threshold=Math.max(95,edge[200]+28);
  const best=[Infinity,Infinity,Infinity,Infinity],corners=[];
  for(let y=2;y<h-2;y++)for(let x=2;x<w-2;x++){
    if(light(x,y)<threshold||light(x-2,y)<threshold||light(x+2,y)<threshold||
       light(x,y-2)<threshold||light(x,y+2)<threshold)continue;
    const d=[x+y,w-x+y,w-x+h-y,x+h-y];
    for(let i=0;i<4;i++)if(d[i]<best[i]){
      best[i]=d[i];corners[i]=[x*source.width/w,y*source.height/h];
    }
  }
  if(!best.every(Number.isFinite)||!valid(corners,.11))return null;
  return corners;
}
function valid(p,min=.01){
  return p.every(([x,y],i)=>{
    const [a,b]=p[(i+1)%4],[c,d]=p[(i+2)%4];
    return (a-x)*(d-y)-(b-y)*(c-x)>source.width*source.height*min;
  });
}
function show(){
  g.drawImage(source,0,0,preview.width,preview.height);
  const xy=points.map(([x,y])=>[x*preview.width/source.width,y*preview.height/source.height]);
  g.beginPath();for(const pt of xy)g.lineTo(...pt);g.closePath();
  g.lineWidth=3;g.strokeStyle='#ff233e';g.stroke();
  for(const pt of xy){
    g.beginPath();g.arc(...pt,11,0,2*Math.PI);g.fillStyle='white';g.fill();g.stroke();
  }
}
function coords(e){
  const r=preview.getBoundingClientRect();
  return [Math.max(0,Math.min(source.width-1,(e.clientX-r.left)*source.width/r.width)),
          Math.max(0,Math.min(source.height-1,(e.clientY-r.top)*source.height/r.height))];
}
preview.onpointerdown=e=>{
  const [x,y]=coords(e),dist=points.map(([a,b])=>Math.hypot(x-a,y-b));
  active=dist.indexOf(Math.min(...dist));preview.setPointerCapture(e.pointerId);
};
preview.onpointermove=e=>{
  if(active<0)return;
  const next=points.slice();next[active]=coords(e);
  if(valid(next)){points=next;show()}
};
preview.onpointerup=preview.onpointercancel=()=>active=-1;
function flatten(){
  const [[x0,y0],[x1,y1],[x2,y2],[x3,y3]]=points;
  const dx=x0-x1+x2-x3,dy=y0-y1+y2-y3,det=(x1-x2)*(y3-y2)-(x3-x2)*(y1-y2);
  const a=(dx*(y3-y2)-dy*(x3-x2))/det,b=(dy*(x1-x2)-dx*(y1-y2))/det;
  const landscape=Math.hypot(x1-x0,y1-y0)>Math.hypot(x3-x0,y3-y0);
  const dims=$('scanSize').value==='letter'?[612,792]:[595.28,841.89];
  if(landscape)dims.reverse();
  const canvas=document.createElement('canvas'),ctx=canvas.getContext('2d');
  const w=canvas.width=Math.round(dims[0]*3),h=canvas.height=Math.round(dims[1]*3);
  const image=ctx.createImageData(w,h),out=image.data;
  const pixels=source.getContext('2d').getImageData(0,0,source.width,source.height).data;
  const sum=new Uint32Array((w+1)*(h+1));
  for(let j=0,k=0;j<h;j++){
    const v=j/h;
    let row=0;
    for(let i=0;i<w;i++,k+=4){
      const u=i/w,z=1+a*u+b*v;
      const x=Math.round((x0+((1+a)*x1-x0)*u+((1+b)*x3-x0)*v)/z);
      const y=Math.round((y0+((1+a)*y1-y0)*u+((1+b)*y3-y0)*v)/z);
      const p=4*(x+y*source.width);
      out[k]=pixels[p];out[k+1]=pixels[p+1];out[k+2]=pixels[p+2];out[k+3]=255;
      row+=(pixels[p]+2*pixels[p+1]+pixels[p+2])>>2;
      sum[(j+1)*(w+1)+i+1]=sum[j*(w+1)+i+1]+row;
    }
  }
  const mode=$('filterScan').value;
  if(mode!=='original')for(let j=0,k=0;j<h;j++)for(let i=0;i<w;i++,k+=4){
    const l=Math.max(0,i-36),r=Math.min(w,i+37),t=Math.max(0,j-36),d=Math.min(h,j+37);
    const mean=(sum[d*(w+1)+r]-sum[d*(w+1)+l]-sum[t*(w+1)+r]+sum[t*(w+1)+l])/((r-l)*(d-t));
    const gray=(out[k]+2*out[k+1]+out[k+2])/4;
    if(mode==='mono')out[k]=out[k+1]=out[k+2]=gray<Math.max(60,mean*.87)?0:255;
    else for(let c=0;c<3;c++)out[k+c]=out[k+c]*265/Math.max(mean,145);
  }
  ctx.putImageData(image,0,0);return {canvas,dims};
}
function refresh(){
  preview.hidden=!source;$('keepScan').disabled=!source;$('fullScan').disabled=!source;
  $('scanSize').disabled=!!scans.length;$('finishScan').disabled=!scans.length||!!source;
  $('removeScan').disabled=!scans.length;$('finishScan').textContent='Create PDF ('+scans.length+')';
  $('scanStrip').replaceChildren(...scans.map(s=>s.thumb));
}
export function setup(writer,start){
  $('scan').onclick=()=>{refresh();$('scanner').showModal()};
  $('take').onclick=()=>$('camera').click();
  $('pickPhoto').onclick=()=>$('photo').click();
  $('fullScan').onclick=()=>{points=full();show()};
  $('removeScan').onclick=()=>{scans.pop();refresh()};
  $('scanBack').onclick=()=>$('scanner').close();
  $('scanner').onclose=()=>{source=null;points=null;scans=[];$('scanStrip').replaceChildren();$('scanStatus').textContent='Use a darker surface and keep all four corners visible.'};
  $('camera').onchange=$('photo').onchange=async e=>{
    const file=e.target.files[0];e.target.value='';if(!file)return;
    $('scanner').inert=true;
    try{
      const photo=await createImageBitmap(file);
      const scale=Math.min(1,3000/Math.max(photo.width,photo.height));
      source=document.createElement('canvas');source.width=Math.max(1,Math.round(photo.width*scale));source.height=Math.max(1,Math.round(photo.height*scale));
      source.getContext('2d').drawImage(photo,0,0,source.width,source.height);photo.close();
      preview.width=Math.round(540*source.width/Math.max(source.width,source.height));
      preview.height=Math.round(540*source.height/Math.max(source.width,source.height));
      points=detect();
      $('scanStatus').textContent=points?'Corners detected. Drag to adjust.':'Check the edges. Drag corners to crop.';
      points=points||full();show();
    }catch(e){source=null;$('scanStatus').textContent='Cannot open this photo. Try JPEG or PNG.'}
    finally{refresh();$('scanner').inert=false}
  };
  $('keepScan').onclick=async()=>{
    $('scanner').inert=true;
    try{
      const {canvas,dims}=flatten(),thumb=document.createElement('canvas');
      thumb.width=90;thumb.height=90*canvas.height/canvas.width;thumb.getContext('2d').drawImage(canvas,0,0,thumb.width,thumb.height);
      const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',.94));
      scans.push({bytes:await blob.arrayBuffer(),dims,thumb});source=null;
      $('scanStatus').textContent='Page added. Take another photo or create the PDF.';
    }catch(e){$('scanStatus').textContent='Unable to process this photo. Try another.'}
    finally{refresh();$('scanner').inert=false}
  };
  $('finishScan').onclick=async()=>{
    $('scanner').inert=true;
    try{
      const {PDFDocument}=await writer(),pdf=await PDFDocument.create();
      for(const {bytes,dims} of scans){
        const [width,height]=dims;
        pdf.addPage(dims).drawImage(await pdf.embedJpg(bytes),{x:0,y:0,width,height});
      }
      const data=await pdf.save();
      await start(data,'Scan.pdf');$('scanner').close();
    }catch(e){$('scanStatus').textContent='Could not make the PDF. Try fewer pages.'}
    finally{$('scanner').inert=false}
  };
}
