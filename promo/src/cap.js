// Записує справжні екрани проєктів портфоліо покадрово. node cap.js <папка> [сцени...]
const {chromium}=require('playwright');const path=require('path'),fs=require('fs');
const P='file://'+path.resolve(process.env.PORTFOLIO||'../src/portfolio','Файлы');
// PROMO_LANG=en: перемикає проєкти на англійську; EN_PROJECTS: папка зі звітами й чатом англійською (en_projects.py)
const EN=process.env.PROMO_LANG==='en',E=EN?'file://'+path.resolve(process.env.EN_PROJECTS||'enproj'):P,ex=EN?'examples_en':'examples';
const DIR=process.argv[2]||'cap1';const only=process.argv.slice(3);
const ease=x=>x<0?0:x>1?1:x<.5?4*x*x*x:1-Math.pow(-2*x+2,3)/2, out=x=>x<0?0:x>1?1:1-Math.pow(1-x,3);
const jobs={
 async crm(b){
  const pg=await mk(b,1260,1300,2);await login(pg);await pg.goto(E+'/01-crm/index.html#/deals');await pg.waitForTimeout(700);
  await still(pg);
  await pg.evaluate(()=>{const c=document.createElement('div');c.innerHTML='<svg width="34" height="34" viewBox="0 0 24 24"><path d="M5 2.5l14 11-6.4.9L9 20.5z" fill="#fff" stroke="#05070B" stroke-width="1.6" stroke-linejoin="round"/></svg>';c.style.cssText='position:fixed;z-index:99999;pointer-events:none;left:0;top:0';document.body.append(c);addEventListener('pointermove',e=>{c.style.left=e.clientX-6+'px';c.style.top=e.clientY-3+'px'},true)});
  const cols=await pg.$$('.col');const card=(await cols[3].$$('.deal'))[2];const r=await card.boundingBox();
  const to=await cols[4].boundingBox();const s=seq('crm');
  const x0=r.x+90,y0=r.y+60,x1=to.x+100,y1=r.y-150;
  await pg.mouse.move(x0+60,y0+260);
  for(let i=0;i<12;i++){const k=ease(i/11);await pg.mouse.move(x0+60*(1-k),y0+260*(1-k));await s(pg)}
  await pg.mouse.down();
  const N=48;for(let i=0;i<=N;i++){const k=ease(i/N);await pg.mouse.move(x0+(x1-x0)*k,y0+(y1-y0)*k-Math.sin(k*3.14)*70);
    await pg.evaluate(k=>{const g=document.querySelector('.ghost');if(g)g.style.transform=`rotate(${Math.sin(k*3.1416)*4}deg) scale(1.04)`},k);await s(pg)}
  await pg.mouse.up();await pg.waitForTimeout(60);await still(pg);
  for(let i=0;i<4;i++){await pg.waitForTimeout(80);await s(pg)}
  console.log('sum',await pg.evaluate(()=>[...document.querySelectorAll('.col-head')].map(e=>e.innerText.replace(/\n/g,' ')).join(' | ')), JSON.stringify({x0,y0,x1,y1}));
 },
 async dash(b){
  const pg=await mk(b,1120,1300,2);await login(pg);await pg.goto(E+'/01-crm/index.html#/dashboard');await pg.waitForTimeout(700);await still(pg);
  const s=seq('dash');
  await pg.evaluate(()=>{document.querySelectorAll('.bar').forEach(e=>{e.style.transformBox='fill-box';e.style.transformOrigin='50% 100%'})});
  for(let i=0;i<=40;i++){await pg.evaluate(p=>{const o=x=>x<0?0:x>1?1:1-Math.pow(1-x,3);document.querySelectorAll('.bar').forEach((e,i)=>{e.style.transform=`scaleY(${Math.max(.001,o(p*2-i*.13))})`})},i/40);await s(pg)}
 },
 async crmm(b){const pg=await mk(b,390,844,3);await login(pg);await pg.goto(E+'/01-crm/index.html#/dashboard');await pg.waitForTimeout(700);await still(pg);await pg.mouse.move(0,0);await pg.evaluate(()=>document.activeElement&&document.activeElement.blur());await pg.evaluate(()=>{const t=document.querySelector('#tip');if(t)t.style.display='none'});await one(pg,'crm-phone')},
 async land(b){const pg=await mk(b,1000,1250,2);await pg.goto(P+'/02-sec-landing/index.html');await en(pg);await pg.waitForTimeout(9000);await still(pg);
  const ys=await pg.evaluate(()=>['services','pricing','report'].map(i=>document.getElementById(i).getBoundingClientRect().top+scrollY-70));console.log('land',ys);
  const st=[0,...ys];const s=seq('land');for(let k=0;k<3;k++)for(let i=k?1:0;i<=24;i++){await pg.evaluate(y=>scrollTo(0,y),st[k]+(st[k+1]-st[k])*ease(i/24));await s(pg)}},
 async landm(b){const pg=await mk(b,390,844,3);await pg.goto(P+'/02-sec-landing/index.html');await en(pg);await pg.waitForTimeout(9000);await still(pg);const s=seq('landm');for(let i=0;i<=40;i++){await pg.evaluate(y=>scrollTo(0,y),1500*ease(i/40));await s(pg)}},
 async bot(b){const pg=await mk(b,390,844,3);await pg.goto(E+'/03-telegram-bot/preview/chat.html');await pg.waitForTimeout(1200);
  await pg.evaluate(()=>{const c=document.getElementById('chat');window.R=[...c.children];
   window.picks=R.map(r=>[...r.querySelectorAll('.kb-btn')].find(b=>b.textContent.includes('✅')||['Записатися','Book a visit'].includes(b.textContent.trim())));
   window.lab=picks.map(p=>p&&p.textContent);
   const pad=document.createElement('div');c.prepend(pad);c.style.overflow='hidden';pad.style.height='700px'});
  const T={0:-1,1:.0,2:.25,3:.75,4:1.25,5:1.75,6:2.25,7:2.75,8:3.25,9:3.25};
  const s=seq('bot');
  for(let f=0;f<240;f++){const t=f/60;await pg.evaluate(([t,T])=>{const o=x=>x<0?0:x>1?1:1-Math.pow(1-x,3),back=x=>{x=Math.max(0,Math.min(1,x));const c=1.4;return 1+(c+1)*Math.pow(x-1,3)+c*Math.pow(x-1,2)};
    const c=document.getElementById('chat');let hidden=0;const lab_=(i,press)=>press>0?lab[i]:lab[i].replace('✅ ','');
    R.forEach((r,i)=>{const a=t-T[i];if(a<0){r.style.display='none';return}r.style.display='';const k=back(a/.22);r.style.opacity=o(a/.1);r.style.transformOrigin=r.classList.contains('out')?'100% 100%':'0 100%';r.style.transform=`scale(${.7+.3*k})`;
      const h=r.offsetHeight+8;hidden+=h*(1-o(a/.2));
      const p=picks[i];if(p&&i<7){const next=T[i+1];const press=t-(next-.16);p.querySelector('span').textContent=lab_(i,press);p.style.background=press>0?(press<.3?'#93501a':'#5a3414'):'';p.style.color=press>0?'#fff':'';p.style.transform=press>0&&press<.16?'scale(.94)':''}});
    c.scrollTop=c.scrollHeight-c.clientHeight-hidden},[t,T]);await s(pg)}},
 async vault(b){const pg=await mk(b,640,700,3);await pg.goto(P+'/08-vault/index.html');await pg.waitForTimeout(800);await en(pg);
  await pg.fill('#create-pw','Demo-Pass-2026-portfolio').catch(()=>{});await pg.fill('#create-pw2','Demo-Pass-2026-portfolio').catch(()=>{});await pg.check('#create-ack').catch(()=>{});await pg.click('#create-btn').catch(e=>console.log(e.message.slice(0,200)));await pg.waitForTimeout(2500);
  await pg.click('#open-gen');await pg.waitForTimeout(500);
  const s=seq('vault');for(let i=0;i<14;i++){await pg.evaluate(()=>{const b=[...document.querySelectorAll('button')].find(b=>/Ще варіант|Another one/.test(b.innerText)&&b.offsetParent);b&&b.click()});await pg.waitForTimeout(40);await still(pg);await s(pg)}},
 async sales(b){const pg=await mk(b,900,1100,2);await pg.goto(P+'/09-dashboard/index.html');await pg.waitForTimeout(1200);await still(pg);const s=seq('sales');
  for(let i=0;i<=24;i++){await pg.evaluate(p=>{for(const id of ['#c-trend','#c-loc','#c-heat'])document.querySelectorAll(id+' svg').forEach(e=>e.style.clipPath=`inset(0 ${(1-p)*100}% 0 0)`)},out(i/24));await s(pg)}},
 async logs(b){const pg=await mk(b,900,1125,2);await pg.goto(E+`/06-log-analyzer/${ex}/report.html`);await pg.waitForTimeout(1200);await still(pg);await pg.evaluate(()=>{const e=document.getElementById('h-timeline');scrollTo(0,e.getBoundingClientRect().top+scrollY-330)});const s=seq('logs');
  for(let i=0;i<=40;i++){await pg.evaluate(p=>{const g=document.querySelector('#chart-timeline svg')||document.querySelector('#chart-timeline').firstElementChild;g.style.clipPath=`inset(-20px ${(1-p)*100}% -20px 0)`},ease(i/40));await s(pg)}
  await pg.evaluate(()=>{const e=[...document.querySelectorAll('h2')].find(h=>/Інциденти|Incidents/.test(h.innerText));scrollTo(0,e.getBoundingClientRect().top+scrollY-20)});await one(pg,'logs-inc')},
 async heads(b){const pg=await mk(b,820,1025,2);await pg.goto(E+`/07-headers-scanner/${ex}/report.html`);await pg.waitForTimeout(1000);await still(pg);await one(pg,'heads');console.log(JSON.stringify(await pg.evaluate(()=>[...document.querySelectorAll('.ov')].map(e=>e.getBoundingClientRect().toJSON()))))},
 async upt(b){const pg=await mk(b,820,1025,2);await pg.goto(E+'/05-uptime-monitor/demo/status.html');await pg.waitForTimeout(1000);await still(pg);const s=seq('upt');for(let i=0;i<=24;i++){await pg.evaluate(p=>document.querySelectorAll('.strip').forEach((st,k)=>[...st.children].forEach((d,i)=>{const a=(p*1.5-i/90-k*.08)*6;d.style.transform=`scaleY(${Math.max(.04,Math.min(1,a))})`;d.style.transformOrigin='50% 100%'})),i/24);await s(pg)}},
};
async function mk(b,w,h,d){return b.newPage({viewport:{width:w,height:h},deviceScaleFactor:d,locale:EN?'en-GB':'uk-UA',timezoneId:'Europe/Kyiv'})}
async function still(pg){await pg.addStyleTag({content:'*,*::before,*::after{transition:none!important;animation:none!important;scroll-behavior:auto!important;caret-color:transparent!important}::-webkit-scrollbar{display:none}'})}
async function en(pg){if(EN){await pg.locator('[data-lang="en"]').filter({visible:true}).first().click();await pg.waitForTimeout(400)}}
async function login(pg){await pg.goto(E+'/01-crm/index.html');await pg.waitForTimeout(900);await en(pg);await pg.getByRole('button',{name:/Увійти|Enter the demo/}).click();await pg.waitForTimeout(500)}
function seq(n){fs.mkdirSync(`${DIR}/${n}`,{recursive:true});let i=0;return pg=>pg.screenshot({path:`${DIR}/${n}/${String(i++).padStart(3,'0')}.jpg`,type:'jpeg',quality:93})}
const one=(pg,n)=>pg.screenshot({path:`${DIR}/${n}.png`});
(async()=>{fs.mkdirSync(DIR,{recursive:true});const b=await chromium.launch();await Promise.all((only.length?only:Object.keys(jobs)).map(k=>jobs[k](b).then(()=>console.log('ok',k,fs.existsSync(`${DIR}/${k}`)?fs.readdirSync(`${DIR}/${k}`).length:'')).catch(e=>console.log('ERR',k,e.message.slice(0,400)))));await b.close()})()
