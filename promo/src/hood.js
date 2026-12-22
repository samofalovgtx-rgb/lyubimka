// Капюшон з аватарки, але об'ємний: сітки натягнуті на контури з avatar.html
import * as T from './node_modules/three/build/three.module.js';

const U = 256, X = x => (x - 512) / U, Y = y => (470 - y) / U;
function poly(cmds, n = 160) { // [[x,y],[c1x,c1y,c2x,c2y,x,y],...] або [x,y] для прямої
  const out = []; let [px, py] = cmds[0]; out.push([px, py]);
  for (const c of cmds.slice(1)) {
    if (c.length === 2) { for (let i = 1; i <= n / 4; i++) out.push([px + (c[0] - px) * i / (n / 4), py + (c[1] - py) * i / (n / 4)]);[px, py] = c; continue; }
    const [a, b, d, e, x, y] = c;
    for (let i = 1; i <= n; i++) { const t = i / n, s = 1 - t; out.push([s * s * s * px + 3 * s * s * t * a + 3 * s * t * t * d + t * t * t * x, s * s * s * py + 3 * s * s * t * b + 3 * s * t * t * e + t * t * t * y]); }
    [px, py] = [x, y];
  }
  return out;
}
const OUTER = poly([[512, 140], [660, 140, 772, 246, 792, 398], [806, 516, 780, 612, 742, 684], [724, 690], [664, 740, 594, 770, 512, 812], [430, 770, 360, 740, 300, 690], [282, 684], [244, 612, 218, 516, 232, 398], [252, 246, 364, 140, 512, 140]]);
const FACE = poly([[512, 292], [604, 292, 662, 376, 668, 470], [674, 566, 626, 648, 512, 700], [398, 648, 350, 566, 356, 470], [362, 376, 420, 292, 512, 292]]);
function radial(pl, cx, cy) { // r(θ), θ від верху за годинниковою
  const a = pl.map(([x, y]) => [(Math.atan2(x - cx, cy - y) + Math.PI * 2) % (Math.PI * 2), Math.hypot(x - cx, y - cy)]).sort((p, q) => p[0] - q[0]);
  return th => { th = ((th % (Math.PI * 2)) + Math.PI * 2) % (Math.PI * 2); let lo = 0, hi = a.length - 1; if (th <= a[0][0] || th >= a[hi][0]) return a[0][1]; while (hi - lo > 1) { const m = (lo + hi) >> 1; a[m][0] < th ? lo = m : hi = m; } const [t0, r0] = a[lo], [t1, r1] = a[hi]; return r0 + (r1 - r0) * (t1 > t0 ? (th - t0) / (t1 - t0) : 0); };
}
const hash = (x, y) => { const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453; return s - Math.floor(s); };
const noise = (x, y) => { const i = Math.floor(x), j = Math.floor(y), f = x - i, g = y - j, u = f * f * (3 - 2 * f), v = g * g * (3 - 2 * g); return (hash(i, j) * (1 - u) + hash(i + 1, j) * u) * (1 - v) + (hash(i, j + 1) * (1 - u) + hash(i + 1, j + 1) * u) * v; };
const fbm = (x, y) => noise(x, y) * .5 + noise(x * 2.1, y * 2.1) * .25 + noise(x * 4.3, y * 4.3) * .125;

function grid(nu, nv, f, closed) {
  const pos = [], uv = [], idx = [];
  for (let j = 0; j <= nv; j++) for (let i = 0; i <= nu; i++) { const p = f(i / nu, j / nv); pos.push(p[0], p[1], p[2]); uv.push(i / nu, j / nv); }
  for (let j = 0; j < nv; j++) for (let i = 0; i < nu; i++) { const a = j * (nu + 1) + i, b = a + 1, c = a + nu + 1, d = c + 1; idx.push(a, c, b, b, c, d); }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(pos, 3)); g.setAttribute('uv', new T.Float32BufferAttribute(uv, 2)); g.setIndex(idx); g.computeVertexNormals();
  if (closed) { const n = g.attributes.normal; for (let j = 0; j <= nv; j++) { const a = j * (nu + 1), b = a + nu; const v = new T.Vector3(n.getX(a) + n.getX(b), n.getY(a) + n.getY(b), n.getZ(a) + n.getZ(b)).normalize(); n.setXYZ(a, v.x, v.y, v.z); n.setXYZ(b, v.x, v.y, v.z); } }
  return g;
}

const vert = `varying vec3 vN,vP;varying vec2 vUv;void main(){vUv=uv;vec4 w=modelMatrix*vec4(position,1.);vP=w.xyz;vN=normalize(mat3(modelMatrix)*normal);gl_Position=projectionMatrix*viewMatrix*w;}`;
const common = `precision highp float;varying vec3 vN,vP;varying vec2 vUv;uniform vec3 acc;uniform float glow,lit,time;
float h(vec2 p){return fract(sin(dot(p,vec2(127.1,311.7)))*43758.5453);}
float n2(vec2 p){vec2 i=floor(p),f=fract(p);f=f*f*(3.-2.*f);return mix(mix(h(i),h(i+vec2(1,0)),f.x),mix(h(i+vec2(0,1)),h(i+vec2(1,1)),f.x),f.y);}
vec3 cloth(vec3 N,vec3 V,float under){
  vec2 q=vP.xy*vec2(150.,150.);float weave=(sin(q.x+q.y*.5)*sin(q.y-q.x*.5));
  float grain=n2(vP.xy*3.)*.35+n2(vP.xy*60.)*.65;
  vec3 base=mix(vec3(.050,.066,.100),vec3(.082,.105,.155),grain)*(1.+.10*weave);
  vec3 L=normalize(vec3(-.45,.85,.75));vec3 L2=normalize(vec3(.8,.25,.35));
  float d=max(dot(N,L),0.),d2=max(dot(N,L2),0.);
  vec3 c=base*(.34+1.95*d*d+.55*d2);
  vec3 Hh=normalize(L+V);c+=vec3(.55,.66,.85)*.045*pow(max(dot(N,Hh),0.),14.);
  float fr=pow(1.-max(dot(N,V),0.),2.6);
  c+=acc*fr*.55*(.35+.65*smoothstep(-1.4,.9,vP.y));
  c+=acc*under*(.05+.20*pow(max(dot(N,normalize(vec3(.25,-.75,.6))),0.),2.));
  return c;}`;
const headFrag = common + `void main(){vec3 N=normalize(vN),V=normalize(cameraPosition-vP);if(dot(N,V)<0.)N=-N;
  float under=smoothstep(-.55,-1.5,vP.y);
  vec3 c=cloth(N,V,under);
  float rim=pow(1.-vUv.y,26.)*smoothstep(-.95,-.35,vP.y);c+=acc*rim*1.5;
  float seam=smoothstep(.010,.0,abs(vP.x))*step(.3,vP.y);c*=1.-.45*seam;
  float edge=smoothstep(.80,1.,vUv.y);c=mix(c,c*.55+vec3(.030,.042,.066),smoothstep(.80,.84,vUv.y));
  float st=smoothstep(.835,.845,vUv.y)*smoothstep(.862,.852,vUv.y);c+=vec3(.10,.13,.19)*st*step(.35,fract(vUv.x*150.));
  c+=acc*glow*edge*edge*.42*(.6+.4*N.z);
  gl_FragColor=vec4(min(c*lit,vec3(1.02)),1.);}`;
const bodyFrag = common + `void main(){vec3 N=normalize(vN),V=normalize(cameraPosition-vP);if(dot(N,V)<0.)N=-N;
  float under=smoothstep(-.9,-2.5,vP.y);vec3 c=cloth(N,V,under*.8);
  c*=mix(.35,1.,smoothstep(-.55,-1.55,vP.y+abs(vP.x)*.35));
  c+=acc*glow*.10*exp(-dot(vP.xy-vec2(0.,-1.5),vP.xy-vec2(0.,-1.5))*1.2);
  float z=abs(vP.x);c*=1.-.6*smoothstep(.030,.0,z)*step(vP.y,-1.3);c+=vec3(.16,.2,.27)*smoothstep(.012,.006,z)*step(.5,fract(vP.y*22.))*step(vP.y,-1.36);
  gl_FragColor=vec4(c*lit,1.);}`;
const tunFrag = common + `void main(){float d=vUv.y;vec3 N=normalize(vN);
  vec3 c=vec3(.020,.028,.044)*(1.-d)*(.7+.3*n2(vec2(vUv.x*60.,d*8.)));
  c+=acc*glow*.34*pow(1.-d,1.6)*(.55+.45*n2(vec2(vUv.x*42.,d*5.)));
  gl_FragColor=vec4(c*lit,1.);}`;

export function makeHood(green) {
  const g = new T.Group();
  const u = { acc: { value: new T.Color(green) }, glow: { value: 1 }, lit: { value: 1 }, time: { value: 0 } };
  const mat = f => new T.ShaderMaterial({ vertexShader: vert, fragmentShader: f, uniforms: u, side: T.DoubleSide });
  const Ro = radial(OUTER, 512, 480), Ri = radial(FACE, 512, 480);
  const at = (th, r, z) => [X(512 + Math.sin(th) * r), Y(480 - Math.cos(th) * r), z];
  const head = grid(420, 90, (a, v) => {
    const th = a * Math.PI * 2, r = Ro(th) + (Ri(th) - Ro(th)) * v;
    let z = v < .68 ? .40 - 1.15 * Math.pow((.68 - v) / .68, 2.2) : .40 - .27 * Math.pow((v - .68) / .32, 2);
    const neck = Math.exp(-Math.pow((th - Math.PI) / .75, 2)), fade = Math.sin(Math.min(1, v * 1.25) * Math.PI);
    const c = Math.cos(th), s = Math.sin(th);
    z += (fbm(s * 2.2 + 7, c * 2.2 + v * 3.2) - .43) * .26 * Math.max(0, fade);            // великі м'які складки
    z += Math.sin(v * 15 + s * 3.5 + fbm(s * 3, c * 3) * 5) * .030 * Math.max(0, fade) * (.25 + neck * 1.3); // зібгана тканина біля шиї
    z += -.05 * Math.exp(-Math.pow(s / .05, 2)) * (c > 0 ? 1 : 0) * fade;                    // шов зверху
    return at(th, r, z);
  }, true);
  g.add(new T.Mesh(head, mat(headFrag)));
  const tun = grid(200, 30, (a, v) => { const th = a * Math.PI * 2; const p = at(th, Ri(th) * (1 - v * .10), .13 - v * 2.0); return p; }, true);
  g.add(new T.Mesh(tun, mat(tunFrag)));
  const side = poly([[742, 684], [846, 724, 936, 800, 966, 1024]], 200);
  const hw = y => { if (y >= 1024) return 454 + (y - 1024) * .13; for (let i = 1; i < side.length; i++) if (side[i][1] >= y) return side[i][0] - 512; return 230; };
  const body = grid(200, 160, (a, v) => {
    const uu = a * 2 - 1, y0 = 596 + 170 * Math.pow(1 - Math.abs(uu), .6), y = y0 + v * (1540 - y0), w = hw(Math.max(690, y)), x = 512 + uu * w;
    let z = -.95 + .95 * Math.pow(Math.max(0, 1 - uu * uu), .55) * Math.min(1, .45 + v * 1.2);
    z += (fbm(uu * 2.6 + 3, v * 3.2) - .43) * .62 * (1 - uu * uu) + Math.sin(uu * 9 + v * 7 + fbm(uu * 2.2, v * 2.6) * 8) * .055 * (1 - uu * uu) - .05 * Math.exp(-Math.pow(uu / .03, 2)) - .42 * Math.exp(-v * 22) * (1 - uu * uu);
    return [X(x), Y(y), z];
  });
  g.add(new T.Mesh(body, mat(bodyFrag)));
  for (const s of [-1, 1]) { // шнурки
    const c = new T.CatmullRomCurve3([[72, 778, .16], [66, 850, .20], [58, 950, .16], [55, 1035, .13]].map(([x, y, z]) => new T.Vector3(X(512 + s * x), Y(y), z)));
    const m = new T.ShaderMaterial({ vertexShader: vert, uniforms: u, fragmentShader: common + `void main(){vec3 N=normalize(vN),V=normalize(cameraPosition-vP);vec3 c=vec3(.13,.16,.22)*(.35+.9*max(dot(N,normalize(vec3(-.4,.7,.7))),0.))*(.8+.2*sin((vUv.x*90.+vUv.y*2.)*6.283));c+=acc*.25*pow(1.-max(dot(N,V),0.),2.);gl_FragColor=vec4(c*lit,1.);}` });
    g.add(new T.Mesh(new T.TubeGeometry(c, 60, .021, 10), m));
    const tip = new T.Mesh(new T.CylinderGeometry(.026, .022, .11, 14), m); tip.position.copy(c.getPoint(1)).add(new T.Vector3(0, -.05, 0)); g.add(tip);
  }
  const capGeo = () => { const sh = new T.Shape(); for (let i = 0; i <= 160; i++) { const p = at(i / 160 * Math.PI * 2, Ri(i / 160 * Math.PI * 2) * .915, 0); i ? sh.lineTo(p[0], p[1]) : sh.moveTo(p[0], p[1]); } const g = new T.ShapeGeometry(sh, 1), p = g.attributes.position, u = g.attributes.uv; for (let i = 0; i < p.count; i++) u.setXY(i, (p.getX(i) + 1.5) / 3, (p.getY(i) + 2) / 4); return g; };
  const vo = new T.Mesh(capGeo(), new T.ShaderMaterial({ uniforms: { a: { value: 1 }, acc: u.acc, glow: u.glow }, transparent: true, depthWrite: false, vertexShader: `varying vec2 v;void main(){v=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`, fragmentShader: `varying vec2 v;uniform float a,glow;uniform vec3 acc;void main(){float g=exp(-pow(distance(v,vec2(.5,.24))*7.,2.));gl_FragColor=vec4(vec3(.004,.006,.010)+acc*g*.16*glow,a);}` }));
  vo.position.z = -1.86; g.add(vo);
  g.userData = { u, vo };
  return g;
}
