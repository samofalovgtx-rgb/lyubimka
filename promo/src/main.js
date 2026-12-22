import * as T from './node_modules/three/build/three.module.js';
import { LANG, STR, CUTS, FPS, DUR, W, H, COL, PROMPTS, CAPTIONS, ACC, HITS, LIVE, typedCount } from './tl.js';
import { makeHood } from './hood.js';

const Q = new URLSearchParams(location.search), SC = +(Q.get('sc') || 1), RW = Math.round(W * SC), RH = Math.round(H * SC), MAXSUB = +(Q.get('sub') || 10);
const CONTACT = Q.get('contact') || '';
const canvas = Object.assign(document.createElement('canvas'), { width: RW, height: RH }); document.body.append(canvas);
const R = new T.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true, alpha: false });
R.setSize(RW, RH, false); R.outputColorSpace = T.LinearSRGBColorSpace; R.autoClear = false; T.ColorManagement.enabled = false;
const scene = new T.Scene(), cam = new T.PerspectiveCamera(34, W / H, .04, 80);

// ---------- математика ----------
const cl = (x, a = 0, b = 1) => Math.max(a, Math.min(b, x)), mix = (a, b, k) => a + (b - a) * k;
const eio = x => (x = cl(x), x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2), eo = x => (x = cl(x), x >= 1 ? 1 : 1 - Math.pow(2, -10 * x)), eoc = x => 1 - Math.pow(1 - cl(x), 3), ei = x => Math.pow(cl(x), 3), ss = x => (x = cl(x), x * x * (3 - 2 * x));
const seg = (t, a, b) => cl((t - a) / (b - a));
const E = { io: eio, o: eo, oc: eoc, i: ei, s: ss, l: x => cl(x) };
// ключі: [час, [px,py,pz], [tx,ty,tz], крен, крива до наступного ключа]
function track(t, ks) {
  if (t <= ks[0][0]) return { p: ks[0][1], g: ks[0][2], r: ks[0][3] || 0 };
  for (let i = 0; i < ks.length - 1; i++) { const a = ks[i], b = ks[i + 1]; if (t < b[0]) { const k = E[a[4] || 's']((t - a[0]) / (b[0] - a[0])); return { p: a[1].map((v, j) => mix(v, b[1][j], k)), g: a[2].map((v, j) => mix(v, b[2][j], k)), r: mix(a[3] || 0, b[3] || 0, k) }; } }
  const z = ks[ks.length - 1]; return { p: z[1], g: z[2], r: z[3] || 0 };
}
const acc = t => { let i = 0; while (i < ACC.length - 1 && ACC[i + 1][0] <= t + 1e-6) i++; return new T.Color(ACC[i][1]); };
const hitEnv = (t, k) => HITS.reduce((s, h) => t >= h ? Math.max(s, Math.exp(-(t - h) * k)) : s, 0);
const rnd = i => { const s = Math.sin(i * 91.17 + 3.1) * 43758.5453; return s - Math.floor(s); };

// ---------- текстури ----------
const cache = new Map(); let missing = new Set(), tick = 0;
const blank = new T.DataTexture(new Uint8Array([8, 12, 18, 255]), 1, 1); blank.needsUpdate = true;
async function load(url) {
  const im = new Image(); im.src = url; await im.decode();
  const bmp = await createImageBitmap(im, { imageOrientation: 'flipY' });
  const t = new T.Texture(bmp); t.flipY = false; t.generateMipmaps = true; t.minFilter = T.LinearMipmapLinearFilter; t.magFilter = T.LinearFilter; t.anisotropy = 6; t.colorSpace = T.NoColorSpace; t.needsUpdate = true;
  t.onUpdate = () => { bmp.close && bmp.close(); t.onUpdate = null; };
  cache.set(url, { t, use: tick });
}
const tex = url => { const c = cache.get(url); if (c) { c.use = tick; return c.t; } missing.add(url); return blank; };
function evict() { const l = [...cache].filter(([, c]) => c.use < tick - 3).sort((a, b) => a[1].use - b[1].use); while (cache.size > 26 && l.length) { const [u, c] = l.shift(); c.t.dispose(); cache.delete(u); } }
const S = (dir, n, i) => `${dir}/${n}/${String(cl(Math.round(i), 0, 999)).padStart(3, '0')}.jpg`;

// ---------- атлас символів ----------
const GL = [' ', '·', ':', '-', '~', '=', '+', '*', 'x', '0', '1', '%', '$', '#', '&', '@'];
const atlas = (() => { const c = Object.assign(document.createElement('canvas'), { width: 1024, height: 128 }), x = c.getContext('2d'); x.textAlign = 'center'; x.textBaseline = 'middle'; x.fillStyle = '#fff';
  GL.forEach((g, i) => { x.font = '700 58px "JetBrains Mono"'; x.filter = 'none'; x.fillText(g, i * 64 + 32, 34); x.filter = 'blur(5px)'; x.fillText(g, i * 64 + 32, 98); });
  const t = new T.CanvasTexture(c); t.minFilter = T.LinearMipmapLinearFilter; t.anisotropy = 4; return t; })();

// ---------- вікно з «розшифровкою» ----------
const G = { acc: { value: new T.Color() }, time: { value: 0 }, atlas: { value: atlas } };
const winFrag = `precision highp float;varying vec2 v;varying vec3 wp;
uniform sampler2D map,atlas;uniform vec4 crop;uniform vec2 size;uniform float rad,dec,cells,alpha,dim,glint,time,refl,floorY,rows,edge,dir,pulse;uniform vec3 acc,pulseCol;uniform vec4 focus;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float box(vec2 p,vec2 b,float r){vec2 q=abs(p)-b+r;return length(max(q,0.))+min(max(q.x,q.y),0.)-r;}
void main(){
  vec2 p=(v-.5)*size;float d=box(p,size*.5,rad),aa=fwidth(d)*.9;float a=smoothstep(aa,-aa,d);if(a<=0.)discard;
  vec2 uv=crop.xy+v*crop.zw;
  vec3 real=refl>0.?textureLod(map,uv,2.5).rgb:texture(map,uv).rgb;
  float al=1.;
  if(rows<1.){float y=1.-v.y;float k=smoothstep(rows+.004,rows-.004,y);real=mix(vec3(.040,.055,.085),real,k);}
  if(focus.w>0.){float f=smoothstep(focus.z,focus.z*.35,length((v-focus.xy)*size));real*=mix(1.,.38+.75*f,focus.w);}
  if(dec<1.){
    vec2 n=vec2(cells,floor(cells*size.y/size.x*.62));vec2 c=floor(v*n),f=fract(v*n);vec2 cc=(c+.5)/n;
    vec3 lo=textureLod(map,crop.xy+cc*crop.zw,4.5).rgb;float L=clamp(dot(lo,vec3(.4,.5,.3))*1.9+.10,0.,1.);
    float wv=dir>0.?cc.y:1.-cc.y;float th=h(c)*.42+wv*.58;
    float show=smoothstep(th*.62,th*.62+.04,dec*1.05);float k=smoothstep(.30+th*.62,.36+th*.62,dec*1.05);
    float fl=h(c+floor(time*24.));float gi=floor(clamp(L*.8+fl*.45,0.,.999)*15.)+.0;if(fl>.82)gi=9.+floor(h(c+7.+floor(time*24.))*2.);
    vec2 qq=v*n;float lod=clamp(log2(max(length(dFdx(qq)),length(dFdy(qq)))*50.),0.,3.);float g=textureLod(atlas,vec2((gi+.12+f.x*.76)/16.,.53+f.y*.44),lod).r;
    vec3 gc=acc*g*(.35+1.35*L)+vec3(.012,.018,.028);
    float front=smoothstep(.0,.05,k)*(1.-smoothstep(.5,1.,k));
    real=mix(gc,real,k)+acc*front*.55;al=mix(show*(.55+.45*g),1.,k);
  }
  float line=smoothstep(.013,.0,abs(d+.006));float top=.35+.65*smoothstep(-.5,.5,p.y/size.y+p.x/size.x*.4);
  vec3 c=real*dim+acc*line*edge*top;
  float gx=(p.x+p.y*.55)/size.x;float gb=smoothstep(.16,0.,abs(gx-glint));c+=vec3(.75,.85,1.)*gb*.085+acc*gb*.05;
  c+=pulseCol*pulse*(.10+.9*smoothstep(-.22,0.,d)*.6);
  if(refl>0.){float q=clamp((floorY-wp.y)/1.7,0.,1.);al*=.30*pow(1.-q,2.2);c*=.9;}
  gl_FragColor=vec4(c,a*al*alpha);}`;
const winVert = `varying vec2 v;varying vec3 wp;void main(){v=uv;vec4 w=modelMatrix*vec4(position,1.);wp=w.xyz;gl_Position=projectionMatrix*viewMatrix*w;}`;
const slabFrag = `precision highp float;varying vec3 vN,wp;uniform vec3 acc;uniform float alpha,dec;void main(){vec3 N=normalize(vN);float s=max(dot(N,normalize(vec3(-.5,.8,.3))),0.);vec3 c=vec3(.045,.058,.085)*(.5+1.6*s)+acc*(.10+.55*pow(s,3.));gl_FragColor=vec4(c,alpha*smoothstep(.35,.7,dec));}`;
const slabVert = `varying vec3 vN,wp;void main(){vN=normalize(mat3(modelMatrix)*normal);vec4 w=modelMatrix*vec4(position,1.);wp=w.xyz;gl_Position=projectionMatrix*viewMatrix*w;}`;
const wins = [];
function win(w, h, o = {}) {
  const u = { ...G, map: { value: blank }, crop: { value: new T.Vector4(0, 0, 1, 1) }, size: { value: new T.Vector2(w, h) }, rad: { value: o.r ?? .05 }, dec: { value: 1 }, cells: { value: o.cells || 62 }, alpha: { value: 1 }, dim: { value: 1 }, glint: { value: -9 }, refl: { value: 0 }, floorY: { value: 0 }, rows: { value: 1 }, edge: { value: o.edge ?? .8 }, dir: { value: 1 }, pulse: { value: 0 }, pulseCol: { value: new T.Color('#FF5C6A') }, focus: { value: new T.Vector4(.5, .5, 1, 0) } };
  const g = new T.Group(), geo = new T.PlaneGeometry(w, h);
  const m = new T.Mesh(geo, new T.ShaderMaterial({ uniforms: u, vertexShader: winVert, fragmentShader: winFrag, transparent: true, depthWrite: true })); g.add(m);
  const r = o.r ?? .05, sh = new T.Shape(), x = -w / 2, y = -h / 2; sh.moveTo(x + r, y); sh.lineTo(x + w - r, y); sh.absarc(x + w - r, y + r, r, -Math.PI / 2, 0); sh.lineTo(x + w, y + h - r); sh.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2); sh.lineTo(x + r, y + h); sh.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI); sh.lineTo(x, y + r); sh.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5);
  const dp = o.depth ?? .07, slab = new T.Mesh(new T.ExtrudeGeometry(sh, { depth: dp, bevelEnabled: false, curveSegments: 10 }), new T.ShaderMaterial({ uniforms: u, vertexShader: slabVert, fragmentShader: slabFrag, transparent: true })); slab.position.z = -dp - .004; g.add(slab);
  const hu = { acc: G.acc, a: { value: .3 } }; const halo = new T.Mesh(new T.PlaneGeometry(w * 2.3 + 1, h * 1.9 + 1), new T.ShaderMaterial({ uniforms: hu, transparent: true, depthWrite: false, blending: T.AdditiveBlending, vertexShader: winVert, fragmentShader: `varying vec2 v;uniform vec3 acc;uniform float a;void main(){vec2 p=(v-.5)*2.;float g=exp(-dot(p,p)*3.4)-.034;gl_FragColor=vec4(acc*max(g,0.)*a,1.);}` })); halo.position.z = -.5; halo.renderOrder = -5; g.add(halo);
  const mu = { ...u, refl: { value: 1 } }; const mir = new T.Mesh(geo, new T.ShaderMaterial({ uniforms: mu, vertexShader: winVert, fragmentShader: winFrag, transparent: true, depthWrite: false, side: T.DoubleSide })); mir.matrixAutoUpdate = false; mir.visible = false; mir.renderOrder = -2; scene.add(mir);
  scene.add(g); g.visible = false;
  const o2 = { g, m, u, slab, halo: hu.a, haloM: halo, mir, w, h }; wins.push(o2); return o2;
}
function show(o, url, { p = [0, 0, 0], r = [0, 0, 0], s = 1, dec = 1, crop, dim = 1, glint = -9, rows = 1, halo = .3, floor = null, dir = 1, focus = null, pulse = 0, alpha = 1 } = {}) {
  if (dec <= 0.001) return; o.g.visible = true; o.u.map.value = typeof url === 'string' ? tex(url) : url; o.g.position.set(...p); o.g.rotation.set(...r); o.g.scale.setScalar(s);
  o.u.dec.value = dec; o.u.dim.value = dim; o.u.glint.value = glint; o.u.rows.value = rows; o.u.dir.value = dir; o.u.pulse.value = pulse; o.u.alpha.value = alpha; o.halo.value = halo * ss(dec);
  if (crop) o.u.crop.value.set(...crop); else o.u.crop.value.set(0, 0, 1, 1);
  if (focus) o.u.focus.value.set(...focus); else o.u.focus.value.w = 0;
  if (floor !== null) { o.g.updateMatrixWorld(true); o.mir.visible = true; o.u.floorY.value = floor; o.mir.matrix.copy(new T.Matrix4().set(1, 0, 0, 0, 0, -1, 0, 2 * floor, 0, 0, 1, 0, 0, 0, 0, 1)).multiply(o.m.matrixWorld); }
}
// поява / розчинення
const dec = (t, a, b, i = .42, o = .18) => Math.min(eoc((t - a) / i), 1 - ss((t - (b - o)) / o));

// ---------- фон і частинки ----------
const bgU = { ...G, k: { value: .3 }, c: { value: new T.Vector2(.5, .56) }, bits: { value: 0 }, asp: { value: W / H } };
const bg = new T.Mesh(new T.PlaneGeometry(2, 2), new T.ShaderMaterial({ uniforms: bgU, depthTest: false, depthWrite: false, vertexShader: `varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,1.,1.);}`, fragmentShader: `precision highp float;varying vec2 v;uniform vec3 acc;uniform float k,bits,time,asp;uniform vec2 c;uniform sampler2D atlas;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
void main(){vec2 p=(v-c)*vec2(asp,1.)*2.;float r=length(p);vec3 col=mix(vec3(.062,.092,.150),vec3(.032,.046,.076),smoothstep(0.,.75,r));col=mix(col,vec3(.012,.017,.028),smoothstep(.45,1.35,r));col+=acc*k*exp(-r*r*3.2);
if(bits>0.){vec2 n=vec2(34.,62.);vec2 q=v*n;float cx=floor(q.x);float sp=.6+1.6*h(vec2(cx,3.));q.y+=time*sp;vec2 id=floor(q),f=fract(q);float on=step(.52,h(id));float fr=step(.94,h(id+floor(time*6.)));float gi=9.+step(.5,h(id+13.+fr*floor(time*12.)));float g=textureLod(atlas,vec2((gi+.1+f.x*.8)/16.,.53+f.y*.44),.7).r;float tr=fract(h(vec2(cx,9.))+v.y*.7+time*sp*.10);col+=mix(vec3(.55,.63,.75),acc,.55+.45*pow(tr,6.))*g*on*bits*(.035+.32*pow(tr,9.));}
gl_FragColor=vec4(col,1.);}` })); bg.frustumCulled = false; bg.renderOrder = -100; scene.add(bg);

const PN = 460, pg = new T.InstancedBufferGeometry().copy(new T.PlaneGeometry(1, 1)); pg.instanceCount = PN;
{ const a = new Float32Array(PN * 4), b = new Float32Array(PN * 2); for (let i = 0; i < PN; i++) { a.set([rnd(i) * 6.283, 1.55 + Math.pow(rnd(i + 999), .7) * 5.4, rnd(i + 1999), rnd(i + 2999)], i * 4); b.set([rnd(i + 3999), rnd(i + 4999)], i * 2); } pg.setAttribute('a', new T.InstancedBufferAttribute(a, 4)); pg.setAttribute('b', new T.InstancedBufferAttribute(b, 2)); }
const ptU = { ...G, zo: { value: 0 }, cz: { value: 0 }, cx: { value: new T.Vector2() }, op: { value: 1 } };
const pts = new T.Mesh(pg, new T.ShaderMaterial({ uniforms: ptU, transparent: true, depthWrite: false, blending: T.AdditiveBlending, vertexShader: `attribute vec4 a;attribute vec2 b;uniform float zo,cz,time;uniform vec2 cx;varying vec2 v;varying float al,gi,bl,tn;
void main(){float L=22.;float z=mod(a.z*L+zo,L);float d=L-z;vec3 c=vec3(cx.x+cos(a.x)*a.y*.8,cx.y+sin(a.x)*a.y,cz-d);c.xy+=vec2(sin(time*.5+a.w*30.),cos(time*.4+a.w*50.))*.12;
float s=.055+.075*b.x;vec4 m=viewMatrix*vec4(c,1.);m.xy+=position.xy*vec2(.62,1.)*s*(d<3.?1.6:1.);gl_Position=projectionMatrix*m;v=uv;gi=9.+step(.5,fract(b.y*7.+floor(time*(1.+3.*b.x))*.37));bl=step(d,3.4)+step(16.,d);al=smoothstep(22.,14.,d)*smoothstep(.25,1.6,d)*(.25+.75*b.y);tn=step(.6,b.x);}`,
  fragmentShader: `precision highp float;varying vec2 v;varying float al,gi,bl,tn;uniform sampler2D atlas;uniform vec3 acc;uniform float op;void main(){float g=texture2D(atlas,vec2((gi+.1+v.x*.8)/16.,(bl>.5?.03:.53)+v.y*.44)).r;gl_FragColor=vec4(mix(vec3(.55,.63,.75)*.7,acc,tn)*g*al*op*.85,1.);}` })); pts.frustumCulled = false; pts.renderOrder = 20; scene.add(pts);

// ---------- об'єкти ----------
const hood = makeHood(COL.green); scene.add(hood);
const EN = LANG === 'en', A = EN ? 'en1' : 'cap1', B = EN ? 'en1' : 'cap2', SR = EN ? 'src_en' : 'src', IV = EN ? 'inv_en' : 'inv'; // таблиця змін, термінал і дашборд англійські в обох версіях
const O = {
  crm: win(3, 3 * 1300 / 1260), dash: win(3, 3 * 1300 / 1120), crmP: win(1.05, 1.05 * 844 / 390, { r: .12, cells: 30, depth: .09 }),
  land: win(3, 3.75), landP: win(1.12, 1.12 * 844 / 390, { r: .12, cells: 30, depth: .09 }),
  term: win(3, 3 * 1666 / 2400), sheet: win(3.3, 3.3 * 590 / 2118, { r: .03 }), logs: win(3, 3.75), inc: win(3, 3.75),
  heads: win(3, 3.75), vault: win(3, 3 * 700 / 640), live: win(3, 3 * 782 / 640), upt: win(3, 3.75), xls: win(3.4, 3.4 * 1250 / 2090),
  inv: Array.from({ length: 8 }, () => win(1.5, 1.5 * 1.4142, { r: .015, cells: 30, depth: .012, edge: .25 })),
  cards: Array.from({ length: 11 }, (_, i) => win(i === 10 ? 3.12 : 1.5, 1.125, { r: .035, cells: i === 10 ? 70 : 34, depth: .05, edge: .7 })), // остання, подвійна: «ваша задача»
};
const slotTex = (() => { const c = Object.assign(document.createElement('canvas'), { width: 2080, height: 750 }), x = c.getContext('2d'); x.fillStyle = '#070C12'; x.fillRect(0, 0, 2080, 750); x.strokeStyle = COL.green; x.lineWidth = 7; x.setLineDash([34, 24]); x.strokeRect(50, 50, 1980, 650); x.fillStyle = COL.green; x.font = '800 230px "JetBrains Mono"'; x.textAlign = 'center'; x.fillText('>_', 1030, 400); x.fillStyle = COL.ink; x.font = '700 104px "JetBrains Mono"'; x.fillText(STR.slot, 1040, 590); const t = new T.CanvasTexture(c); t.anisotropy = 6; return t; })();
const CARDS = ['01-crm', '02-security-landing', '04-price-scraper', '05-uptime-monitor', '06-log-analyzer', '07-headers-scanner', '08-vault', '09-dashboard', '10-excel-report', '11-invoices'];
const px = (o, W0, H0) => (x, y) => [(x / W0 - .5) * o.w, (.5 - y / H0) * o.h];

// ---------- сцени ----------
const WZ = -15.6, HC = [0, -.42]; // стіна карток і точка погляду на капюшон
function world(t) {
  wins.forEach(o => { o.g.visible = false; o.mir.visible = false; });
  let c, k = .20, cy = .56, bits = 0, zadd = 0, op = 1;
  hood.visible = t < 1.99 || t > 27.2;
  if (t < 2) { // капюшон → пірнання в обличчя
    const z = t < 1 ? 9.6 - .55 * ei(t / 1 * .9) - .12 * t : track(t, [[1, [0, 0, 9.08], [0, 0, 0], 0, 'i'], [2, [0, 0, -1.75], [0, 0, 0], 0]]).p[2];
    const q = seg(t, 1, 1.75), y = mix(HC[1], -.12, ss(q)); c = { p: [.10 * Math.sin(t * 1.3) * (1 - q), y, z], g: [0, y + .02 * (1 - q), z - 5], r: 0 };
    k = .26 * (1 - .5 * q); bits = 1; hood.userData.vo.material.uniforms.a.value = 1;
    hood.userData.u.glow.value = .85 + .15 * Math.sin(t * 9) + .5 * q + (t > 1 ? .25 * (Math.sin(t * 60) > 0 ? 1 : 0) : 0); hood.userData.u.lit.value = 1; op = .8;
  } else if (t < 6) {
    if (t < 4) { // перетягування угоди
      const P = px(O.crm, 1260, 1300), i = t < 2.45 ? 0 : t < 2.62 ? seg(t, 2.45, 2.62) * 11 : t < 3.5 ? 11 + seg(t, 2.62, 3.5) * 49 : 61 + cl((t - 3.5) * 20, 0, 3);
      const [x0, y0] = P(915, 540), [x1, y1] = P(1080, 350);
      c = track(t, [[2, [-1.6, -1.2, 7.4], [0, 0, 0], .10, 'o'], [2.62, [x0 - 1.15, y0 - .35, 3.7], [x0 + .02, y0 + .12, 0], .035, 'io'], [3.5, [x1 + .55, y1 - .10, 3.25], [x1 - .06, y1 + .0, 0], -.02, 'oc'], [4, [x1 + .75, y1 - .02, 2.9], [x1 - .04, y1 + .04, 0], -.03]]);
      show(O.crm, S(A, 'crm', i), { dec: dec(t, 1.90, 4.2, .55), glint: mix(-1.2, 1.2, seg(t, 2.2, 3)), halo: .35, focus: [.5 + x1 / 3, .5 + (y1 + .2) / O.crm.h, 1.5, .32 * ss(seg(t, 2.6, 3.4))] });
    } else {
      const d = t < 5 ? 0 : 1;
      if (!d) { const P = px(O.dash, 1120, 1300), [bx, by] = P(690, 640); c = track(t, [[4, [bx - 1.5, by - 1.05, 3.1], [bx - .55, by + .1, 0], .10, 'oc'], [5, [bx + .9, by - .55, 3.5], [bx + .37, by + .06, 0], -.02]]); show(O.dash, S(A, 'dash', seg(t, 4.02, 4.75) * 40), { dec: dec(t, 3.86, 9, .3), glint: mix(-1.3, 1.3, seg(t, 4.2, 4.9)) }); }
      else { const a = seg(t, 5, 6); c = track(t, [[5, [.9, -.8, 7.4], [.1, -.35, 0], -.03, 'o'], [5.6, [-.5, -.1, 9.9], [.12, -.36, 0], .012, 'l'], [6, [-.75, -.05, 10.05], [.12, -.36, 0], .016]]);
        show(O.dash, S(A, 'dash', 40), { p: [-.28, .18, -.6], r: [0, .26, 0], s: .93, dec: dec(t, 4, 6), floor: -1.95 }); show(O.crmP, `${B}/crm-phone.png`, { p: [1.0, mix(-1.2, -.52, eo(a * 1.6)), .75], r: [0, -.24 + .05 * a, 0], dec: dec(t, 5, 6, .4), glint: mix(-1.6, 1.6, seg(t, 5.3, 5.9)), floor: -1.95 }); }
    }
  } else if (t < 8) { // лендинг
    const u = t - 6, fr = u < .72 ? 0 : u < 1.02 ? seg(u, .72, 1.02) * 24 : u < 1.22 ? 24 : u < 1.52 ? 24 + seg(u, 1.22, 1.52) * 24 : 48;
    c = track(t, [[6, [-2.2, -.9, 5.6], [-.72, .62, 0], .09, 'o'], [6.7, [-1.0, .45, 6.1], [-.66, .62, 0], .02, 'io'], [7.1, [.9, -.25, 9.6], [.16, -.36, 0], -.02, 'oc'], [8, [.55, -.2, 9.9], [.14, -.34, 0], -.012]]);
    show(O.land, S(A, 'land', fr), { p: [-.22, .1, -.4], r: [0, -.16, 0], dec: dec(t, 5.92, 8, .5), glint: mix(-1.4, 1.4, seg(t, 6.3, 7)), floor: -2.0 });
    show(O.landP, S(A, 'landm', seg(t, 7.1, 7.9) * 40), { p: [1.0, mix(-1.3, -.55, eo(seg(t, 6.98, 7.5))), .7], r: [0, -.28, 0], dec: dec(t, 6.98, 8, .35), floor: -2.0 });
  } else if (t < 12) { // дашборд продажів: живі кліки
    const u = t - 8;
    c = track(t, [[8, [-1.7, -.9, 4.2], [-.66, .25, 0], -.10, 'o'], [8.7, [-.05, .05, 8.4], [-.06, .10, 0], .01, 'io'], [9.25, [-.15, .40, 6.2], [-.48, .60, 0], .02, 's'], [10.25, [-.75, .30, 6.0], [-.50, .56, 0], -.015, 'io'], [10.95, [-.40, -.20, 8.8], [0, -.12, 0], -.02, 'oc'], [12, [-.1, -.25, 8.3], [0, -.12, 0], .006]]);
    const pop = LIVE.reduce((s, b) => u >= b ? Math.max(s, Math.exp(-(u - b) * 11)) : s, 0);
    show(O.live, S('cap1', 'live', cl(u * 60, 0, 239)), { p: [0, pop * .010, pop * .05], r: [0, .12 * Math.cos(u * .9), 0], dec: dec(t, 7.90, 12, .5), halo: .40 + .25 * pop, glint: mix(-1.8, 1.8, seg(u, .2, .75)) });
  } else if (t < 14) { // парсер
    const u = t - 12; c = track(t, [[12, [-1.5, .8, 4.4], [-.50, .80, 0], .08, 'oc'], [12.95, [-.65, .25, 6.0], [-.36, .42, 0], .02, 'io'], [13.3, [-.75, -1.05, 4.5], [-.42, -.83, .7], -.04, 's'], [14, [.55, -1.02, 4.3], [.30, -.83, .7], .025]]);
    show(O.term, 'src/scraper-terminal.jpg', { p: [0, .65, 0], r: [0, .05, 0], dec: dec(t, 11.9, 14, .25), rows: mix(.12, 1.02, Math.floor(seg(u, .05, .95) * 26) / 26), dim: mix(1, .45, ss(seg(u, 1, 1.3))) });
    show(O.sheet, 'src/scraper-changes.jpg', { p: [0, mix(-1.7, -.85, eo(seg(u, 1, 1.5))), .75], r: [-.10, 0, 0], dec: dec(t, 13, 14, .35), glint: mix(-1.1, 1.1, seg(u, 1.35, 1.9)), halo: .4 });
  } else if (t < 16) { // логи
    const u = t - 14;
    if (u < 1) { const P = px(O.logs, 900, 1125), [sx, sy] = P(835, 460); c = track(t, [[14, [-.9, -.9, 6.6], [-.18, -.10, 0], .08, 'io'], [14.78, [sx - .25, -.05, 3.6], [sx - .42, -.08, 0], -.02, 'o'], [15, [sx - .3, .10, 2.9], [sx - .34, .06, 0], -.035]]);
      show(O.logs, S(B, 'logs', (.22 + .78 * seg(u, .0, .74)) * 40), { dec: dec(t, 13.9, 15.3, .25), pulse: .55 * Math.exp(-Math.abs(u - .76) * 9) * (u > .74 ? 1 : 0) }); }
    else { const v = u - 1; c = track(t, [[15, [.8, 1.7, 4.9], [-.50, .95, 0], -.09, 'o'], [15.48, [.0, .75, 5.3], [-.56, .62, 0], -.02, 'io'], [16, [-.75, .05, 5.2], [-.56, -.05, 0], .02]]);
      show(O.inc, `${A}/logs-inc.png`, { dec: dec(t, 14.9, 16, .25), pulse: .75 * Math.exp(-(v % .5) * 6), halo: .5 }); }
  } else if (t < 24) { // п’ять швидких
    const cut = CUTS, i = cut.findLastIndex(x => t >= x), a = cut[i], b = i < 4 ? cut[i + 1] : 24, u = t - a, n = u / (b - a), D = dec(t, a - .06, b, .26, .07);
    if (i === 0) { const P = px(O.heads, 820, 1025), [fx, fy] = P(180, 392), [gx] = P(566, 392); c = track(t, [[16, [fx - .6, fy - .5, 2.8], [fx, fy, 0], .07, 'oc'], [16.74, [fx - .1, fy - .1, 3.3], [fx, fy - .02, 0], .02, 'io'], [16.98, [gx + .15, fy - .08, 3.3], [gx, fy - .02, 0], -.02, 'l'], [17.5, [gx + .25, fy - .06, 3.1], [gx, fy - .02, 0], -.03]]); show(O.heads, `${A}/heads.png`, { dec: D }); }
    if (i === 1) { c = track(t, [[a, [1.6, -.9, 7.4], [.1, -.1, 0], -.08, 'oc'], [a + .5, [.35, -.15, 9.3], [0, -.26, 0], .01, 'io'], [b, [-.75, .15, 6.1], [-.42, .36, 0], .03]]); show(O.vault, S(B, 'vault', Math.min(13, Math.floor(n * 16))), { dec: D, r: [0, -.1, 0], crop: [.05, .06, .9, .9] }); }
    if (i === 2) { const [sx, sy] = px(O.upt, 820, 1025)(300, 230); // моніторинг: стан сервісів, на 20 с склейка на смуги
      if (t < 20) c = track(t, [[19, [sx - 1.1, sy - .7, 3.4], [sx, sy, 0], .08, 'o'], [20, [sx + .35, sy - .25, 4.6], [sx + .22, sy - .12, 0], -.01]]);
      else c = track(t, [[20, [1.3, -.7, 4.4], [.30, -.30, 0], -.08, 'io'], [21.1, [-.2, -.2, 9.5], [0, -.28, 0], .015, 'l'], [21.5, [-.25, -.2, 9.2], [0, -.28, 0], .015]]);
      show(O.upt, S(A, 'upt', t < 20 ? 0 : Math.min(24, (t - 20) * 25)), { dec: D }); }
    if (i === 3) { c = track(t, [[a, [1.6, .5, 5.2], [.75, .2, 0], .07, 'io'], [b, [.35, -.25, 10.4], [0, -.28, 0], -.01]]); show(O.xls, `${SR}/excel-summary.jpg`, { dec: D, s: 1.02, r: [0, .14, 0], glint: mix(-1.2, 1.2, n), floor: -1.3 }); }
    if (i === 4) { c = track(t, [[a, [.4, -1.1, 8.0], [0, -.3, 0], -.05, 'o'], [a + .5, [-.2, -.2, 10.8], [0, -.25, 0], .01, 'io'], [b, [.75, 0, 8.7], [.22, -.2, 0], -.02]]); O.inv.forEach((o, j) => { const q = eo((u - j * .025) / .42), f = (j - 3.5); show(o, `${IV}/${101 + j}.jpg`, { p: [f * .27 * q, -.12 * q * Math.abs(f) * .55 + mix(-1.3, .1, q), j * .06], r: [0, -.18, -f * .085 * q], dec: dec(t, a - .1, b, .2, .07), dim: .60, halo: 0 }); }); }
  } else { // стіна → назад крізь обличчя → капюшон
    // ht: час сцени в координатах першого монтажу; погляд на стіну розтягнуто, далі зсув на 5 с
    const ht = t < 25.25 ? t - 4 : t < 27.3 ? 21.25 + (t - 25.25) * 1.05 / 2.05 : t - 5;
    const q0 = [-1.62, .1 + 1.5 * 1.25, WZ];
    if (ht < 22.3) { c = track(ht, [[20, [q0[0] - .2, q0[1] - .15, WZ + 2.3], [q0[0], q0[1], WZ], .06, 'io'], [21.25, [0, -.36, WZ + 14.7], [0, -.36, WZ], 0, 'l'], [22.3, [0, -.36, WZ + 15.2], [0, -.36, WZ], 0]]); }
    else if (ht < 23.05) { const e = eio(seg(ht, 22.3, 23.05)), z = mix(WZ + 15.2, 8.7, e), y = mix(-.36, HC[1], ss(seg(ht, 22.45, 23.05))); c = { p: [0, y, z], g: [0, y, z - 5], r: 0 }; }
    else { const e = eoc(seg(t, 28.05, 31.95)), z = mix(8.7, 9.6, e); c = { p: [.10 * Math.sin((t - 32) * 1.3), HC[1], z], g: [0, HC[1] + .02, z - 5], r: 0 }; }
    const off = seg(ht, 22.75, 23.0);
    if (ht < 23.05) for (let i = 0; i < 11; i++) { const x = i === 10 ? .81 : (i % 3 - 1) * 1.62, y = .1 + (1.5 - Math.floor(i / 3)) * 1.25, a = i === 10 ? 21.25 : 20 + i * .075 - (i ? 0 : .15); const blink = i === 10 ? .75 + .35 * (Math.sin((t - 25.25) * 12.566) > 0 ? 1 : 0) : 1;
      show(O.cards[i], i === 10 ? slotTex : `${SR}/card-${CARDS[i]}.jpg`, { p: [x, y, WZ + .10 * x * x + (1 - eo((ht - a) / .5)) * 1.4], r: [0, -x * .10, 0], dec: Math.min(eoc((ht - a) / .4), 1 - ss(off * 1.8 - rnd(i) * .8)), dim: blink, glint: mix(-1.4, 1.4, seg(t, 25.3 + i * .03, 26.2 + i * .03)), halo: .10 }); }
    const h = seg(ht, 22.8, 23.1); k = ht < 22.4 ? .12 : mix(.12, .26, h); bits = ss(seg(ht, 22.6, 23.0)); op = mix(1, .8, bits);
    hood.userData.vo.material.uniforms.a.value = ss(seg(ht, 22.85, 23.02)); hood.userData.u.glow.value = .85 + .15 * Math.sin((t - 32) * 9) + .5 * Math.exp(-Math.max(0, ht - 23) * 4); hood.userData.u.lit.value = 1;
  }
  // камера: удар по склейці, легке дихання
  const s1 = hitEnv(t, 9), s2 = Math.sin(t * 61) * s1 * .022, s3 = Math.cos(t * 53) * s1 * .022;
  cam.fov = 34 * (1 - (t > 1.99 && t < 27 ? .05 * hitEnv(t, 6) : 0)); cam.updateProjectionMatrix();
  cam.position.set(c.p[0] + s2 + Math.sin(t * 1.7) * .012, c.p[1] + s3 + Math.cos(t * 1.3) * .012, c.p[2]); cam.up.set(Math.sin(c.r), Math.cos(c.r), 0); cam.lookAt(c.g[0] + s2, c.g[1] + s3, c.g[2]); cam.updateMatrixWorld();
  G.acc.value.copy(acc(t)); G.time.value = t; bgU.k.value = k + .12 * hitEnv(t, 7); bgU.c.value.set(.5, cy); bgU.bits.value = bits; hood.userData.u.time.value = t;
  ptU.zo.value = t * .55 + HITS.reduce((s, h) => s + (t > h ? 5 * eo((t - h) / .7) : 0), 0); ptU.cz.value = cam.position.z; ptU.cx.value.set(cam.position.x, cam.position.y); ptU.op.value = op; pts.visible = !(t > 1.55 && t < 2) ;
  return c;
}

// ---------- HUD ----------
const hc = Object.assign(document.createElement('canvas'), { width: RW, height: RH }), h2 = hc.getContext('2d'); const hudT = new T.CanvasTexture(hc); hudT.minFilter = T.LinearFilter; hudT.generateMipmaps = false; hudT.premultiplyAlpha = true;
const F = (w, s) => `${w} ${s}px "JetBrains Mono"`;
const SCR = '01#%$&@*+=<>/';
function scramble(txt, k, t, seed = 0) { const ch = [...txt], n = ch.length; return ch.map((c, i) => { const q = k * 1.5 - i / n * .5; return c === ' ' ? ' ' : q >= 1 ? c : q <= .12 ? '' : SCR[Math.floor(rnd(i * 7 + seed + Math.floor(t * 30)) * SCR.length)]; }); }
function line(txt, x, y, font, color, k, t, seed, center) { // кожен символ на своєму місці, щоб рядок не стрибав
  if (k <= 0) return; h2.font = font; const cw = h2.measureText('0').width, a = scramble(txt, k, t, seed); let x0 = center ? x - cw * a.length / 2 : x; h2.textAlign = 'left';
  a.forEach((c, i) => { if (!c || c === ' ') return; const done = c === [...txt][i]; h2.fillStyle = done ? color : COL.green; h2.fillText(c, x0 + i * cw, y); });
}
const v3 = new T.Vector3();
function hud(t) {
  h2.setTransform(SC, 0, 0, SC, 0, 0); h2.clearRect(0, 0, W, H); h2.textBaseline = 'alphabetic';
  const inHood = t < 2 || t > 27.3;
  // підкладки під текст
  const sh = t < 2 ? ss(seg(t, 1.7, 2)) : t > 27.3 ? 1 - ss(seg(t, 27.3, 27.7)) : 1;
  if (sh > 0) { let g = h2.createLinearGradient(0, 0, 0, 470); g.addColorStop(0, `rgba(4,6,10,${.96 * sh})`); g.addColorStop(.68, `rgba(4,6,10,${.945 * sh})`); g.addColorStop(1, 'rgba(4,6,10,0)'); h2.fillStyle = g; h2.fillRect(0, 0, W, 470); g = h2.createLinearGradient(0, 1300, 0, H); g.addColorStop(0, 'rgba(4,6,10,0)'); g.addColorStop(.17, `rgba(4,6,10,${.93 * sh})`); g.addColorStop(1, `rgba(4,6,10,${.97 * sh})`); h2.fillStyle = g; h2.fillRect(0, 1300, W, H - 1300); }
  const hb = t < 1.1 ? 1 - seg(t, .95, 1.1) : t > 28.1 ? ss(seg(t, 28.1, 28.6)) : 0; if (hb > 0) { const g = h2.createLinearGradient(0, 1180, 0, H); g.addColorStop(0, 'rgba(4,7,11,0)'); g.addColorStop(.28, `rgba(4,7,11,${.62 * hb})`); g.addColorStop(1, `rgba(4,7,11,${.92 * hb})`); h2.fillStyle = g; h2.fillRect(0, 1180, W, H - 1180); }
  // рядок замовника
  let cur = null, n = 0; for (const p of PROMPTS) if (t >= p.a - .12) { cur = p; }
  let txt = ''; if (cur) { n = typedCount(cur, t); txt = [...cur.text].slice(0, n).join(''); if (t > 27.25) txt = [...cur.text].slice(0, Math.round(cur.text.length * (1 - seg(t, 27.25, 27.4)))).join(''); }
  const home = { x: 70, y: 268, s: 54 };
  v3.set(0, -.255, -.4).project(cam); const fx = (v3.x * .5 + .5) * W, fy = (.5 - v3.y * .5) * H, dist = Math.max(.4, cam.position.z + .4), fs = .54 * H / (2 * dist * Math.tan(17 * Math.PI / 180));
  let k = t < 2 ? eio(seg(t, 1.45, 1.98)) : t > 27.3 ? 1 - eio(seg(t, 27.35, 28.0)) : 1; const ty = t < 2 ? ss(seg(t, .98, 1.16)) : 0;
  const size = mix(mix(fs, 58, ty), home.s, k); h2.font = F(800, size); const cw = h2.measureText('0').width; const full = 2 + (cur ? txt.length : 0), logo = t < .98 || t > 27.4;
  const wNow = logo ? 1.94 * cw : (full + 1) * cw; const cx = fx - (logo ? wNow * .5 : (2 + PROMPTS[0].text.length + 1) * cw * .5 * ty + 1.94 * cw * .5 * (1 - ty)), cy2 = mix(fy, 960, ty * .0);
  const x = mix(cx, home.x, k), y = mix(cy2 + size * .02, home.y, k); const on = (t % .5) < .30 || (cur && t < cur.enter && t > cur.a) || (t < .35);
  const fl = cur && t >= cur.enter ? Math.exp(-(t - cur.enter) * 7) : 0; h2.textAlign = 'left';
  h2.shadowColor = COL.green; h2.shadowBlur = (logo || k < 1 ? size * .22 : 10) * SC; h2.fillStyle = COL.green; h2.fillText('>', x, y);
  const gap = logo ? .94 : mix(.94, 2, t < 2 ? ty : 1), ux = x + (logo || !txt ? gap : 2 + [...txt].length) * cw; if (on) h2.fillRect(ux + cw * .06, y + size * .075, cw * .88, size * .135);
  h2.shadowBlur = fl * 26 * SC; if (txt) { h2.font = F(700, size); h2.fillStyle = fl > .05 ? `rgb(${mix(232, 160, fl)},${mix(238, 255, fl)},${mix(247, 190, fl)})` : COL.ink; [...txt].forEach((c, i) => c !== ' ' && h2.fillText(c, x + (2 + i) * cw, y)); }
  h2.shadowBlur = 0;
  // підписи результату
  for (const c of CAPTIONS) if (t >= c.a && t < c.b) { const kk = c.q ? seg(t, c.a, c.a + .14) : seg(t, c.a, c.a + .32), out = 1 - seg(t, c.b - .1, c.b), q = kk * (c.q ? 1 : out); if (c.big) { line(c.l1, 70, 1490, F(800, 84), COL.ink, Math.min(kk, out), t, 3); line(c.l2, 70, 1558, F(500, 42), COL.slate, Math.min(seg(t, c.a + .45, c.a + .85), out), t, 5); } else { line(c.l1, 70, 1482, F(800, 53), COL.ink, q, t, Math.floor(c.a * 10)); line(c.l2, 70, 1540, F(500, 38), COL.slate, q, t, 9); } }
  // заголовок і фінал
  if (t < 1.1) { const o = 1 - seg(t, .92, 1.08); const hs = Math.min(96, 1580 / Math.max(...STR.head.map(x => x.length))); line(STR.head[0], 540, 1452, F(800, hs), COL.ink, o, t, 1, true); line(STR.head[1], 540, 1566, F(800, hs), COL.green, Math.min(seg(t, .42, .68), o), t, 2, true); }
  if (t > 28.2) { const o = 1 - seg(t, 31.72, 31.92); line(STR.end[0], 540, 1432, F(800, 104), COL.ink, Math.min(seg(t, 28.25, 28.6), o), t, 1, true); line(STR.end[1], 540, 1552, F(800, 104), COL.green, Math.min(seg(t, 28.5, 28.8), o), t, 2, true); line(CONTACT || STR.sub, 540, 1642, F(500, 42), COL.slate, Math.min(seg(t, 29, 29.45), o), t, 4, true); }
  hudT.needsUpdate = true;
}

// ---------- пост ----------
const rt = (w, h, o = {}) => new T.WebGLRenderTarget(w, h, { type: T.HalfFloatType, minFilter: T.LinearFilter, magFilter: T.LinearFilter, depthBuffer: false, ...o });
const RT = { s: rt(RW, RH, { samples: 4, depthBuffer: true }), a: rt(RW, RH), c: rt(RW, RH), b1: rt(RW >> 2, RH >> 2), b2: rt(RW >> 2, RH >> 2), d1: rt(RW >> 4, RH >> 4), d2: rt(RW >> 4, RH >> 4) };
const fsS = new T.Scene(), fsC = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1), fsM = new T.Mesh(new T.PlaneGeometry(2, 2)); fsM.frustumCulled = false; fsS.add(fsM);
const pass = (f, u, o = {}) => new T.ShaderMaterial({ uniforms: u, depthTest: false, depthWrite: false, vertexShader: 'varying vec2 v;void main(){v=uv;gl_Position=vec4(position.xy,0.,1.);}', fragmentShader: 'precision highp float;varying vec2 v;' + f, ...o });
const PA = pass('uniform sampler2D m;uniform float k;void main(){gl_FragColor=vec4(min(texture2D(m,v).rgb,vec3(4.))*k,k);}', { m: { value: null }, k: { value: 1 } }, { blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, blendEquation: T.AddEquation, transparent: true });
const PC = pass('uniform sampler2D m,h;void main(){vec4 q=texture2D(h,v);gl_FragColor=vec4(texture2D(m,v).rgb*(1.-q.a)+q.rgb,1.);}', { m: { value: null }, h: { value: hudT } });
const PB = pass('uniform sampler2D m;uniform vec2 px;uniform float th;void main(){vec3 s=vec3(0.);for(int i=0;i<4;i++)for(int j=0;j<4;j++)s+=texture2D(m,v+(vec2(float(i),float(j))-1.5)*px).rgb;s/=16.;float l=max(s.r,max(s.g,s.b));gl_FragColor=vec4(s*smoothstep(th,th+.5,l),1.);}', { m: { value: null }, px: { value: new T.Vector2(1 / RW, 1 / RH) }, th: { value: .58 } });
const PG = pass('uniform sampler2D m;uniform vec2 d;void main(){vec3 s=texture2D(m,v).rgb*.1633;s+=(texture2D(m,v+d*1.).rgb+texture2D(m,v-d*1.).rgb)*.1531;s+=(texture2D(m,v+d*2.).rgb+texture2D(m,v-d*2.).rgb)*.1225;s+=(texture2D(m,v+d*3.).rgb+texture2D(m,v-d*3.).rgb)*.0836;s+=(texture2D(m,v+d*4.).rgb+texture2D(m,v-d*4.).rgb)*.0592;gl_FragColor=vec4(s,1.);}', { m: { value: null }, d: { value: new T.Vector2() } });
const PF = pass(`uniform sampler2D m,b,w;uniform float t,ab,gl,fl;uniform vec3 acc;uniform vec2 rs;
float h(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
void main(){vec2 u=v;if(gl>.02){float y=floor(v.y*26.+floor(t*30.)*3.);float r=h(vec2(y,floor(t*30.)));u.x+=step(.72,r)*(h(vec2(y,2.))-.5)*.16*gl;}
vec2 e=(u-.5);vec2 o=e*(ab*.016+.0006*dot(e,e)*4.);vec3 c=vec3(texture2D(m,u+o).r,texture2D(m,u).g,texture2D(m,u-o).b);
c+=texture2D(b,u).rgb*.50+texture2D(w,u).rgb*.62;c+=acc*fl*(.05+.13*smoothstep(.15,.75,length(e)));
float vg=smoothstep(1.02,.30,length(e*vec2(.80,1.)));c*=mix(.58,1.,vg);
c=c/(1.+max(max(c.r,max(c.g,c.b))-1.,0.)*.55);c=pow(max(c,0.),vec3(.90))*1.03;
c*=1.-.028*step(.5,fract(v.y*rs.y/4.));
c+=(h(v*rs+fract(t)*91.7)-.5)*.028+(h(v*rs*1.3+fract(t*1.7)*37.)-.5)*.006;gl_FragColor=vec4(clamp(c,0.,1.),1.);}`, { m: { value: null }, b: { value: null }, w: { value: null }, t: { value: 0 }, ab: { value: 0 }, gl: { value: 0 }, fl: { value: 0 }, acc: G.acc, rs: { value: new T.Vector2(W, H) } });
const run = (m, dst, clear = true) => { fsM.material = m; R.setRenderTarget(dst); if (clear) { R.setClearColor(0, 0); R.clear(); } R.render(fsS, fsC); };
const blur = (a, b, n) => { for (let i = 0; i < n; i++) { PG.uniforms.m.value = a.texture; PG.uniforms.d.value.set((1 + i * .6) / a.width, 0); run(PG, b); PG.uniforms.m.value = b.texture; PG.uniforms.d.value.set(0, (1 + i * .6) / a.height); run(PG, a); } };

function speed(t) { // скільки пікселів пролетить картинка за витримку
  const pr = () => { const f = new T.Vector3(); cam.getWorldDirection(f); return f; }; const c0 = world(t); cam.updateMatrixWorld(); const pt = [[0, 0], [.6, .9], [-.6, -.9], [.6, -.9]]; const d = Math.max(1.2, Math.hypot(c0.p[0] - c0.g[0], c0.p[1] - c0.g[1], c0.p[2] - c0.g[2])); const w = pt.map(([x, y]) => new T.Vector3(x, y, .5).unproject(cam).sub(cam.position).normalize().multiplyScalar(d).add(cam.position));
  world(Math.min(DUR - .0005, t + .5 / FPS)); return Math.max(...w.map((q, i) => { const s = q.clone().project(cam); return Math.hypot((s.x - pt[i][0]) * W / 2, (s.y - pt[i][1]) * H / 2); }));
}
const sameCut = (a, b) => ![0, 2, 4, 5, 6, 8, 12, 14, 15, 16, 17.5, 19, 20, 21.5, 23, 24].some(h => a < h - 1e-6 && b >= h - 1e-6);

window.frame = async (f, fmt = 'jpeg') => {
  tick++; const t = f / FPS; const px = speed(t); let N = cl(Math.ceil(px / 4), 1, MAXSUB); if (HITS.some(h => t >= h && t < h + .25)) N = Math.max(N, Math.min(4, MAXSUB));
  const ts = Array.from({ length: N }, (_, i) => t + (N > 1 ? i / N * .5 / FPS : 0)).filter(x => sameCut(t, x));
  for (let g = 0; g < 3; g++) { missing = new Set(); ts.forEach(world); if (!missing.size) break; await Promise.all([...missing].map(load)); }
  R.setRenderTarget(RT.a); R.setClearColor(0, 0); R.clear();
  for (const x of ts) { world(x); R.setRenderTarget(RT.s); R.setClearColor(0x04060a, 1); R.clear(); R.render(scene, cam); PA.uniforms.m.value = RT.s.texture; PA.uniforms.k.value = 1 / ts.length; run(PA, RT.a, false); }
  world(t); hud(t); PC.uniforms.m.value = RT.a.texture; run(PC, RT.c);
  PB.uniforms.m.value = RT.c.texture; run(PB, RT.b1); blur(RT.b1, RT.b2, 1); PG.uniforms.m.value = RT.b1.texture; PG.uniforms.d.value.set(1 / RT.b1.width, 0); run(PG, RT.d1); blur(RT.d1, RT.d2, 3);
  const he = hitEnv(t, 14); Object.assign(PF.uniforms.m, { value: RT.c.texture }); PF.uniforms.b.value = RT.b1.texture; PF.uniforms.w.value = RT.d1.texture; PF.uniforms.t.value = t; PF.uniforms.ab.value = .05 + 1.0 * he + .8 * (t > 1.5 && t < 2 ? ei(seg(t, 1.5, 2)) : 0); PF.uniforms.gl.value = HITS.some(h => t >= h && t < h + .075) ? .8 : (t > 31.9 || (t > .92 && t < .97) ? .35 : 0); PF.uniforms.fl.value = hitEnv(t, 18);
  run(PF, null); evict();
  const bl = await new Promise(r => canvas.toBlob(r, 'image/' + fmt, .975)); const u8 = new Uint8Array(await bl.arrayBuffer()); let s = ''; for (let i = 0; i < u8.length; i += 32768) s += String.fromCharCode(...u8.subarray(i, i + 32768)); return { b: btoa(s), n: ts.length, px: Math.round(px) };
};
window.ready = 1;
