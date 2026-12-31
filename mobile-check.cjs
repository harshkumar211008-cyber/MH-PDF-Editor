// Run with Node and Playwright. Creates synthetic documents in the QA directory.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
fs.mkdirSync('.qa',{recursive:true});
const out=fs.mkdtempSync(path.resolve('.qa/mobile-')),root=path.resolve('docs');
const server=http.createServer((req,res)=>{
  const key=req.url==='/'?'index.html':req.url.slice(1);
  const file=path.resolve(root,key);
  if(!file.startsWith(root+path.sep)||!fs.existsSync(file)){res.writeHead(404);res.end();return}
  res.setHeader('Content-Type',({'.html':'text/html','.mjs':'text/javascript','.js':'text/javascript','.css':'text/css','.png':'image/png','.webmanifest':'application/manifest+json'})[path.extname(file)]||'text/plain');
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
    await tap('text');await p.tap('#ink',{position:{x:60,y:250}});await p.fill('#entry','Hello mobile');await tap('ok');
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
    for(const [input,format,unit,limit] of [['home.png','JPEG','KB',30],['home.png','PDF','MB',.1],['merged.pdf','PDF','KB',100],['sample.txt','ZIP','KB',5]]){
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
      await shot('compress');await tap('back');
    }
    assert.deepEqual(errors,[]);console.log('Offline phone checks passed');
  }finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);process.exitCode=1});