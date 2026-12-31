// Run with Node and Playwright. Creates synthetic documents in the QA directory.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
fs.mkdirSync('.qa',{recursive:true});
const out=fs.mkdtempSync(path.resolve('.qa/mobile-')),root=path.resolve('docs');
let upgrade=false;
const server=http.createServer((req,res)=>{
  const key=req.url==='/'?'index.html':req.url.slice(1);
  const file=path.resolve(root,key);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return}
  res.setHeader('Content-Type',({'.html':'text/html','.mjs':'text/javascript','.js':'text/javascript','.css':'text/css','.png':'image/png','.webmanifest':'application/manifest+json'})[path.extname(file)]||'text/plain');
  if(key==='sw.js'&&upgrade)return res.end(fs.readFileSync(file,'utf8').replace('mh-editor-mobile-','mh-editor-mobile-test-'));
  res.end(fs.readFileSync(file));
});
(async()=>{
  console.log(out);
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH});
  try{
    await new Promise(r=>server.listen(0,'127.0.0.1',r));
    const base=process.env.MOBILE_URL||'http://127.0.0.1:'+server.address().port+'/';
    const ctx=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true,deviceScaleFactor:1});
    const p=await ctx.newPage(),errors=[];
    p.on('pageerror',e=>{console.log(e.message);errors.push(e.message)});
    p.on('console',m=>{if(m.type()!=='debug')console.log(m.text().slice(0,150))});
    p.setDefaultTimeout(12000);
    await p.goto(base);await p.getByText('Offline ready').waitFor();
    await ctx.setOffline(true);await p.reload();await p.getByText('Offline ready').waitFor();
    for(const [width,height] of [[320,640],[412,915],[390,844]]){
      await p.setViewportSize({width,height});
      assert(await p.evaluate(()=>document.body.scrollWidth<=innerWidth));
    }
    const shot=async name=>p.screenshot({path:path.join(out,name+'.png')});
    const tap=id=>p.tap('#'+id);
    const save=async(id,file)=>{
      const promise=p.waitForEvent('download');await tap(id);
      await (await promise).saveAs(path.join(out,file));return path.join(out,file);
    };
    for(const scheme of ['dark','light']){
      await p.emulateMedia({colorScheme:scheme});
      const name=scheme==='dark'?'logo-inverse.png':'logo.png';
      await p.waitForFunction(n=>{
        const img=document.querySelector('.logo img');
        return img.currentSrc.endsWith('/'+n)&&img.complete&&img.naturalWidth===2000;
      },name);
      await shot(scheme);
    }
    assert(await p.evaluate(()=>!performance.getEntriesByType('resource').some(e=>e.name.endsWith('/vendor/pdf.mjs')||e.name.endsWith('/vendor/lib.js'))));
    assert((await p.getAttribute('#androidApp','href')).endsWith('/MH-PDF-Editor-Android.apk'));
    await shot('home');await tap('sample');await p.waitForSelector('#ink:visible');
    await shot('editor');
    const client=await ctx.newCDPSession(p);
    const touch=(type,xs)=>client.send('Input.dispatchTouchEvent',{type,touchPoints:xs.map((x,id)=>({x,y:300,id}))});
    const width=async()=> (await p.locator('#ink').boundingBox()).width;
    const before=await width();
    await touch('touchStart',[150,230]);
    for(let d=10;d<=50;d+=10)await touch('touchMove',[150-d,230+d]);
    await touch('touchEnd',[]);
    await p.waitForSelector('#ink:visible');
    assert(await width()>before*1.3,'Pinch must enlarge the sheet');
    assert.equal(await p.evaluate(()=>visualViewport.scale),1);
    await tap('fit');await p.waitForSelector('#ink:visible');
    assert.equal(await width(),before);
    assert((await p.evaluate(()=>{const c=document.querySelector('#paper');return [c.width,c.height,c.getContext('2d').getImageData(0,0,c.width,c.height).data.filter(v=>v<150).length]}))[2]>500);
    const a=await save('save','a.pdf');
    await tap('text');await p.tap('#ink',{position:{x:60,y:250}});await p.fill('#entry','Hello mobile');assert(!await p.isVisible('#modal'));
    assert(await p.evaluate(()=>document.activeElement.id==='entry'));
    await tap('done');
    assert.equal(await p.getAttribute('#text','aria-pressed'),'true');
    await p.tap('#ink',{position:{x:45,y:295}});
    await p.selectOption('#family','Courier');await tap('bold');await tap('italic');await tap('underline');
    await p.fill('#entry','Second label');await tap('done');
    assert.equal(await p.getAttribute('#text','aria-pressed'),'true');
    await tap('table');await tap('addRow');await tap('addCol');
    assert.equal(await p.locator('#grid input').count(),16);
    await p.fill('#grid input:first-child','Quantity');
    await tap('placeGrid');await p.tap('#ink',{position:{x:30,y:340}});
    await tap('table');await p.locator('.gridHit').first().tap();
    assert.equal(await p.inputValue('#grid input:first-child'),'Quantity');
    await tap('dropCol');await tap('dropRow');
    assert.equal(await p.locator('#grid input').count(),9);
    await p.fill('#grid input:first-child','Amount');await tap('placeGrid');
    await tap('undo');await p.waitForSelector('#ink:visible');await tap('redo');await p.waitForSelector('#ink:visible');
    await tap('edit');await p.waitForSelector('.hit');
    await p.locator('.hit').filter({hasText:'Make your first edit'}).tap();
    assert.equal(await p.inputValue('#entry'),'Make your first edit');
    await p.fill('#entry','Updated heading');await tap('done');
    await p.waitForSelector('#ink:visible');
    const changed=await save('save','changed.pdf');
    const content=await p.evaluate(async encoded=>{
      const js=await import('./vendor/pdf.mjs');
      const pdf=await js.getDocument({data:Uint8Array.from(atob(encoded),c=>c.charCodeAt(0))}).promise;
      return (await (await pdf.getPage(1)).getTextContent()).items.map(x=>x.str).join(' ');
    },fs.readFileSync(changed,'base64'));
    assert(content.includes('Updated heading')&&content.includes('Hello mobile')&&!content.includes('Make your first edit'));
    await p.evaluate(()=>window.print=()=>window.printCount=document.querySelectorAll('#printPages canvas').length);
    await tap('print');await shot('printing');await tap('systemPrint');await p.waitForFunction(()=>window.printCount===2);
    await p.evaluate(()=>window.dispatchEvent(new Event('afterprint')));
    await p.evaluate(()=>{
      window.jobs=[];window.usbEnd=0;
      Object.defineProperty(navigator,'usb',{configurable:true,value:{requestDevice:async opt=>{
        if(opt.filters[0].classCode!==7)throw Error('Wrong USB class');
        const device={productName:'HP LaserJet 1022',open:async()=>{},close:async()=>{window.usbEnd++},
          configuration:{interfaces:[{interfaceNumber:2,alternates:[{interfaceClass:7,interfaceSubclass:1,interfaceProtocol:2,alternateSetting:0,endpoints:[{direction:'out',type:'bulk',endpointNumber:3}]}]}]},
          claimInterface:async n=>{if(n!==2)throw Error('Wrong interface')},
          transferOut:async(n,chunk)=>{
            if(n!==3)throw Error('Wrong endpoint');
            window.jobs.push(chunk.slice());
            return {status:'ok',bytesWritten:chunk.length};
          }};
        return device;
      }}});
    });
    for(const driver of ['pcl','ps']){
      await tap('print');await p.selectOption('#language',driver);await tap('usbPrint');
      await p.waitForFunction(()=>document.querySelector('#usbStatus').textContent.includes('Sent'));
      const result=await p.evaluate(()=>{
        const bytes=window.jobs.reduce((n,b)=>n+b.length,0);
        const text=new TextDecoder().decode(window.jobs[0]);
        const last=new TextDecoder().decode(window.jobs.at(-1).slice(-60));
        window.jobs=[];return {bytes,text:text.slice(0,120),last};
      });
      assert(result.bytes>500000);
      if(driver==='pcl'){
        assert(result.text.startsWith('\x1bE')&&result.text.includes('*t300R'));
        assert(result.last.includes('\x0c'));
      }else assert(result.text.startsWith('%!PS')&&result.last.includes('showpage'));
      await tap('printBack');
    }
    assert.equal(await p.evaluate(()=>window.usbEnd),2);
    await tap('pen');const b=await p.locator('#ink').boundingBox();
    await p.mouse.move(b.x+45,b.y+375);await p.mouse.down();await p.mouse.move(b.x+160,b.y+393,{steps:12});await p.mouse.up();
    await tap('mark');await p.mouse.move(b.x+45,b.y+140);await p.mouse.down();await p.mouse.move(b.x+180,b.y+140,{steps:10});await p.mouse.up();
    await tap('rotate');await tap('undo');await tap('redo');
    await p.waitForSelector('#ink:visible');await shot('edits');
    const edited=await save('save','edited.pdf');await tap('close');
    await p.setInputFiles('#sources',[a,edited]);await p.waitForSelector('#join:enabled');
    await tap('all');assert(await p.isDisabled('#join'));
    for(const n of [1,2])await p.locator('#list label').nth(n).tap();
    await shot('merge');await tap('join');await p.waitForSelector('#ink:visible');
    await save('save','merged.pdf');await tap('close');
    const fixture=await p.evaluate(async()=>{
      const d=await PDFLib.PDFDocument.create(),page=d.addPage([400,600]);
      const c=document.createElement('canvas');c.width=1200;c.height=900;
      const g=c.getContext('2d'),pixels=g.createImageData(1200,900);
      for(let i=0;i<pixels.data.length;i++)pixels.data[i]=i%4===3?255:i*31%251;
      g.putImageData(pixels,0,0);
      page.drawImage(await d.embedJpg(c.toDataURL('image/jpeg',.97)),{x:0,y:100,width:400,height:300});
      page.drawText('Keep searchable',{x:40,y:500});
      const field=d.getForm().createTextField('city');field.addToPage(page);field.setText('Delhi');
      page.setRotation(PDFLib.degrees(90));
      return await d.saveAsBase64();
    });
    fs.writeFileSync(path.join(out,'photo.pdf'),Buffer.from(fixture,'base64'));
    for(const [input,format,unit,limit] of [['photo.pdf','PDF','KB',100],['home.png','JPEG','KB',30],['home.png','PDF','MB',.1],['merged.pdf','PDF','KB',100],['sample.txt','ZIP','KB',5]]){
      if(input==='sample.txt')fs.writeFileSync(path.join(out,input),'Generated text '.repeat(500));
      await p.setInputFiles('#media',path.join(out,input));
      if(await p.isEnabled('#format'))await p.selectOption('#format',format);
      await p.fill('#target',String(limit));await p.selectOption('#unit',unit);
      const started=Date.now();
      await tap('run');
      try{await p.waitForSelector('#download:visible')}
      catch(error){console.error(input,format,await p.textContent('#result'));throw error}
      console.log('Compression ms',Date.now()-started);
      const name=input+'.'+format.toLowerCase();
      const bytes=fs.statSync(await save('download',name)).size;
      console.log(name,bytes);assert(bytes<=limit*(unit==='KB'?1e3:1e6));
      if(input==='photo.pdf'){
        assert(fs.statSync(path.join(out,input)).size>100000);
        const info=await p.evaluate(async encoded=>{
          const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
          const d=await PDFLib.PDFDocument.load(bytes),page=d.getPage(0);
          const js=await import('./vendor/pdf.mjs'),pdf=await js.getDocument({data:bytes}).promise;
          const text=await (await pdf.getPage(1)).getTextContent();
          return [page.getWidth(),page.getHeight(),page.getRotation().angle,d.getForm().getTextField('city').getText(),text.items[0].str];
        },fs.readFileSync(path.join(out,name),'base64'));
        assert.deepEqual(info,[400,600,90,'Delhi','Keep searchable']);
      }
      await shot('compress');await tap('back');
    }
    const photo=await p.evaluate(()=>{
      const c=document.createElement('canvas');c.width=740;c.height=900;
      const g=c.getContext('2d');g.fillStyle='#393939';g.fillRect(0,0,740,900);
      g.beginPath();g.moveTo(97,90);g.lineTo(620,60);g.lineTo(670,800);g.lineTo(60,830);g.closePath();
      g.fillStyle='#ddd';g.fill();g.fillStyle='#222';g.font='bold 45px Arial';g.translate(160,240);g.rotate(-.055);g.fillText('Scan check',0,0);
      return c.toDataURL().split(',')[1];
    });
    await tap('scan');
    for(let i=0;i<2;i++){
      await p.setInputFiles('#camera',{name:'scan.png',mimeType:'image/png',buffer:Buffer.from(photo,'base64')});
      await p.waitForSelector('#keepScan:enabled');
      assert((await p.textContent('#scanStatus')).includes('Corners detected'));
      if(!i)await shot('crop');
      await tap('keepScan');await p.waitForSelector('#keepScan:disabled');
    }
    await tap('finishScan');await p.waitForSelector('#ink:visible');
    assert.equal(await p.textContent('#page'),'1 / 2');
    const clean=await p.evaluate(()=>{
      const c=document.querySelector('#paper'),g=c.getContext('2d');
      const pixels=g.getImageData(0,0,c.width,c.height).data;
      let dark=0,edges=0;
      for(let i=0;i<pixels.length;i+=4){
        if(pixels[i]<100){
          dark++;
          const x=(i/4)%c.width,y=Math.floor(i/4/c.width);
          if(x<8||x>=c.width-8||y<8||y>=c.height-8)edges++;
        }
      }
      return [c.width/c.height,dark,edges];
    });
    assert(Math.abs(clean[0]-210/297)<.003);
    assert(clean[1]>400&&clean[1]<25000&&clean[2]<100);
    await shot('scan');await save('save','scan.pdf');await tap('close');
    if(!process.env.MOBILE_URL){
      await ctx.setOffline(false);await tap('sample');await p.waitForSelector('#ink:visible');
      await tap('text');await p.tap('#ink',{position:{x:60,y:250}});await p.fill('#entry','Keep draft');
      upgrade=true;
      await p.evaluate(async()=>{
        const reg=await navigator.serviceWorker.ready;
        const changed=new Promise(resolve=>navigator.serviceWorker.addEventListener('controllerchange',()=>resolve(true),{once:true}));
        await reg.update();await changed;
      });
      assert.equal(await p.inputValue('#entry'),'Keep draft');
      await tap('discardText');
      await Promise.all([p.waitForEvent('load'),tap('close')]);
      await p.waitForSelector('#home:visible');
      assert(await p.evaluate(async()=>(await caches.keys()).some(k=>k.startsWith('mh-editor-mobile-test-'))));
    }
    assert.deepEqual(errors,[]);console.log('Offline phone checks passed');
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);process.exitCode=1});