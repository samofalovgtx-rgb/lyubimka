// node render.js <папка> <масштаб> <подкадров> <список кадров|a-b|a-b:шаг> [воркер/всего]
const {chromium}=require('playwright');const fs=require('fs');
const [,,out,sc='1',sub='10',spec='0-1919',wk='0/1']=process.argv;fs.mkdirSync(out,{recursive:true});
let L=[];for(const s of spec.split(',')){const m=s.match(/^(\d+)(?:-(\d+)(?::(\d+))?)?$/);const a=+m[1],b=m[2]?+m[2]:a,st=+(m[3]||1);for(let i=a;i<=b;i+=st)L.push(i)}
const [wi,wn]=wk.split('/').map(Number);const n=Math.ceil(L.length/wn);L=L.slice(wi*n,(wi+1)*n);
(async()=>{const b=await chromium.launch({args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist','--allow-file-access-from-files']});
const p=await b.newPage();let bad=0;p.on('console',m=>{const s=m.text();if(!/ReadPixels|GPU stall/.test(s)&&bad++<12)console.log(s.slice(0,900))});p.on('pageerror',e=>console.log('ERR',e.message));
await p.goto('file://'+__dirname+`/index.html?sc=${sc}&sub=${sub}&lang=${process.env.PROMO_LANG||'uk'}&contact=${encodeURIComponent(process.env.CONTACT||'')}`);await p.waitForFunction(()=>window.ready,null,{timeout:60000});
const t0=Date.now();let subs=0,done=0;for(const f of L){const fn=`${out}/${String(f).padStart(4,'0')}.jpg`;if(process.env.RESUME&&fs.existsSync(fn))continue;const r=await p.evaluate(f=>frame(f),f);subs+=r.n;done++;fs.writeFileSync(fn+'.tmp',Buffer.from(r.b,'base64'));fs.renameSync(fn+'.tmp',fn);if(process.env.V)console.log(f,'sub',r.n,'px',r.px)}
console.log(`worker ${wi}: ${done} frames, avg sub ${(subs/done).toFixed(1)}, ${((Date.now()-t0)/done).toFixed(0)} ms/frame`);await b.close()})().catch(e=>{console.log('FAIL',e.message);process.exit(1)});
