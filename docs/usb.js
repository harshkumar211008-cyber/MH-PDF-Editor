// Printer-class USB only. Never send the original document or embedded printer commands.
const encode=s=>new TextEncoder().encode(s);
export function raster(g,w,h){
  const pixels=g.getImageData(0,0,w,h).data,stride=Math.ceil(w/8);
  const bits=new Uint8Array(stride*h);
  const dither=[0,8,2,10,12,4,14,6,3,11,1,9,15,7,13,5];
  for(let y=0,j=0;y<h;y++){
    for(let x=0;x<w;x++,j+=4){
      const gray=(pixels[j]*3+pixels[j+1]*6+pixels[j+2])/10;
      if(gray<8+16*dither[(y%4)*4+x%4])bits[y*stride+(x>>3)]|=128>>(x%8);
    }
  }
  return bits;
}
function pcl(bits,w,h,letter){
  const stride=Math.ceil(w/8),row=encode('\x1b*b'+stride+'W');
  const head=encode('\x1bE\x1b&l'+(letter?2:26)+'A\x1b&l0O\x1b&l0E\x1b*t300R\x1b*r'+w+'S\x1b*r'+h+'T\x1b*p45X\x1b*p110Y\x1b*r1A\x1b*b0M');
  const tail=encode('\x1b*rB\f\x1bE');
  const bytes=new Uint8Array(head.length+(row.length+stride)*h+tail.length);
  bytes.set(head);
  let pos=head.length;
  for(let y=0;y<h;y++){
    bytes.set(row,pos);pos+=row.length;
    bytes.set(bits.subarray(y*stride,(y+1)*stride),pos);pos+=stride;
  }
  bytes.set(tail,pos);return bytes;
}
function postscript(bits,w,h,letter){
  const head=encode('%!PS-Adobe-3.0\n<< /PageSize ['+(letter?'612 792':'595 842')+'] >> setpagedevice\n24 24 translate\n'+
    w*.24+' '+h*.24+' scale\n'+w+' '+h+' 1 ['+w+' 0 0 -'+h+' 0 '+h+']\n{currentfile '+Math.ceil(w/8)+' string readhexstring pop} image\n');
  const tail=encode('\nshowpage\n%%EOF\n'),hex=encode('0123456789ABCDEF');
  const bytes=new Uint8Array(head.length+bits.length*2+tail.length);
  bytes.set(head);let pos=head.length;
  for(const byte of bits){const n=255-byte;bytes[pos++]=hex[n>>4];bytes[pos++]=hex[n&15]}
  bytes.set(tail,pos);return bytes;
}
export async function send(device,pdf,numbers,language,letter,progress){
  await device.open();
  try{
    if(!device.configuration)await device.selectConfiguration(device.configurations[0].configurationValue);
    let endpoint;
    for(const face of device.configuration.interfaces){
      for(const alt of face.alternates){
        if(alt.interfaceClass!==7||alt.interfaceSubclass!==1||![1,2].includes(alt.interfaceProtocol))continue;
        const bulk=alt.endpoints.find(e=>e.direction==='out'&&e.type==='bulk');
        if(!bulk)continue;
        await device.claimInterface(face.interfaceNumber);
        if(alt.alternateSetting)await device.selectAlternateInterface(face.interfaceNumber,alt.alternateSetting);
        endpoint=bulk.endpointNumber;break;
      }
      if(endpoint)break;
    }
    if(!endpoint)throw Error('No compatible USB printer port. Use system print.');
    const canvas=document.createElement('canvas');
    const w=canvas.width=letter?2350:2280,h=canvas.height=letter?3100:3308;
    const g=canvas.getContext('2d',{willReadFrequently:true});
    for(const n of numbers){
      progress('Preparing page '+n+'…');
      const page=await pdf.getPage(n),v=page.getViewport({scale:1});
      const viewport=page.getViewport({scale:Math.min(w/v.width,h/v.height)});
      await page.render({canvasContext:g,viewport,transform:[1,0,0,1,(w-viewport.width)/2,(h-viewport.height)/2]}).promise;
      page.cleanup();
      const bytes=(language==='ps'?postscript:pcl)(raster(g,w,h),w,h,letter);
      progress('Sending page '+n+'…');
      for(let offset=0;offset<bytes.length;offset+=16384){
        const chunk=bytes.subarray(offset,offset+16384);
        const result=await device.transferOut(endpoint,chunk);
        if(result.status!=='ok'||result.bytesWritten!==chunk.length)throw Error('Incomplete USB transfer. Check the printer before retrying.');
      }
    }
  }finally{await device.close()}
}
