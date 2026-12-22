# Синтез саундтреку з нуля (без семплів). python3 audio.py events.json out.wav
import json, sys
import numpy as np
from scipy.signal import butter, sosfilt, fftconvolve
from scipy.io import wavfile

ev = json.load(open(sys.argv[1])); SR = 48000; DUR = ev['dur']; N = int(SR * DUR); PAD = SR * 3
rng = np.random.default_rng(7)
bus = {k: np.zeros((N + PAD, 2)) for k in ('kick', 'drum', 'bass', 'mus', 'pad', 'fx', 'key')}
send = np.zeros((N + PAD, 2)); dly = np.zeros((N + PAD, 2))
def midi(m): return 440 * 2 ** ((m - 69) / 12)
def tt(d): return np.arange(int(SR * d)) / SR
def flt(x, kind, f, o=2): return sosfilt(butter(o, np.array(f) / (SR / 2), kind, output='sos'), x, axis=0)
def put(b, t, x, g=1., pan=0., rv=0., dl=0.):
    i = int(round(t * SR))
    if i < 0: x = x[-i:]; i = 0
    if x.ndim == 1: x = np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], 1) * 1.414
    n = min(len(x), N + PAD - i)
    if n <= 0: return
    bus[b][i:i + n] += x[:n] * g
    if rv: send[i:i + n] += x[:n] * g * rv
    if dl: dly[i:i + n] += x[:n] * g * dl
def noise(d): return rng.standard_normal(int(SR * d))
def fade(x, a=.002, r=.01):
    n, m = int(SR * a), int(SR * r); x = x.copy()
    sh = (-1,) + (1,) * (x.ndim - 1)
    if n: x[:n] *= np.linspace(0, 1, n).reshape(sh)
    if m: x[-m:] *= np.linspace(1, 0, m).reshape(sh)
    return x
def harm(f, d, k=24, a=3., b=.9, odd=False, det=0., bright=1.):  # щипок: гармоніки гаснуть тим швидше, чим вони вищі
    t = tt(d); o = np.zeros_like(t); ph = rng.random() * 6.28
    for i in range(1, k + 1):
        if odd and i % 2 == 0: continue
        if f * i > 15000: break
        o += np.sin(2 * np.pi * f * i * (1 + det) * t + ph * i) / i * np.exp(-t * (a + b * i / bright))
    return o
def pads(fs, d, cut=1400, k=14):  # широкий хор розстроєних пилок
    t = tt(d); out = np.zeros((len(t), 2))
    for f in fs:
        for j, dt in enumerate((-.007, -.003, .002, .006)):
            p = rng.random() * 6.28; v = np.zeros_like(t); lf = 1 + .0012 * np.sin(2 * np.pi * (.21 + .07 * j) * t + p)
            ph = 2 * np.pi * np.cumsum(f * (1 + dt) * lf) / SR + p
            for i in range(1, k + 1):
                h = f * i
                if h > 9000: break
                v += np.sin(ph * i) / i / (1 + (h / cut) ** 2)
            pn = (-.8, .5, -.4, .8)[j]; out[:, 0] += v * np.cos((pn + 1) * np.pi / 4); out[:, 1] += v * np.sin((pn + 1) * np.pi / 4)
    return out / len(fs) / 2

# ---- удари ----
def kick(p=1.):
    t = tt(.42); f = 46 + 150 * np.exp(-t * 38) + 900 * np.exp(-t * 420); x = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 7.5)
    c = flt(noise(.42), 'high', 2500) * np.exp(-t * 420) * .35
    return fade(np.tanh((x * 1.7 + c) * 1.25) * p, .0004, .05)
def clap():
    t = tt(.35); e = sum(np.exp(-np.maximum(t - o, 0) * 160) * (t >= o) for o in (0, .011, .023)) * .5 + np.exp(-np.maximum(t - .03, 0) * 17) * (t >= .03) * .8
    body = np.sin(2 * np.pi * (185 + 60 * np.exp(-t * 60)) * t) * np.exp(-t * 26) * .5
    return fade(flt(noise(.35), 'band', [900, 7500]) * e * .8 + body, .0004, .05)
def hat(d=.05, dec=75.): t = tt(d); return fade(flt(noise(d), 'high', 7800, 4) * np.exp(-t * dec), .0004, .006)
def impact():
    t = tt(2.2); s = np.sin(2 * np.pi * np.cumsum(30 + 70 * np.exp(-t * 5.5)) / SR) * np.exp(-t * 2.1)
    n = flt(noise(2.2), 'low', 1700) * np.exp(-t * 6) * .9 + flt(noise(2.2), 'high', 3000) * np.exp(-t * 9) * .28
    return fade(np.tanh(1.7 * (s * 1.2 + n * .6)), .0005, .3)
def riser(d, a=300, b=9000):
    t = tt(d); k = t / d; x = noise(d); o = np.zeros_like(x); B = 1024
    for i in range(0, len(x), B):  # смуга повзе вгору
        f = a * (b / a) ** (i / len(x)); seg = x[max(0, i - 2048):i + B]; o[i:i + B] = flt(seg, 'band', [f * .7, min(f * 1.5, 20000)])[-len(x[i:i + B]):]
    tone = np.sin(2 * np.pi * np.cumsum(110 * 2 ** (k * 3)) / SR) * .18
    return fade((o * .9 + tone) * k ** 2.2, .01, .004)
def whoosh(d=.5, up=False):
    t = tt(d); c = d * (.72 if up else .22); e = np.exp(-((t - c) / (d * .2)) ** 2); x = flt(noise(d), 'band', [350, 5200]); y = flt(noise(d), 'band', [350, 5200]); p = np.linspace(-1, 1, len(t)) if rng.random() > .5 else np.linspace(1, -1, len(t))
    return np.stack([x * e * np.sqrt((1 - p) / 2), y * e * np.sqrt((1 + p) / 2)], 1)
def key(space=False):
    d = .06; t = tt(d); f = rng.uniform(2300, 3400) * (.55 if space else 1)
    x = np.sin(2 * np.pi * f * t) * np.exp(-t * 260) * .45 + flt(noise(d), 'band', [1800, 9500]) * np.exp(-t * 330) * .8 + np.sin(2 * np.pi * rng.uniform(170, 230) * t) * np.exp(-t * 110) * .55
    r = int(SR * .022); x[r:] += flt(noise(d), 'high', 4000)[:len(x) - r] * np.exp(-t[:len(x) - r] * 480) * .22
    return fade(x, .0002, .01)
def enter():
    t = tt(.16); return fade(np.sin(2 * np.pi * (120 + 60 * np.exp(-t * 90)) * t) * np.exp(-t * 34) + flt(noise(.16), 'band', [900, 6500]) * np.exp(-t * 170) * .9, .0002, .02)
def bits(d=.34, hi=1.):  # екран збирається з символів
    o = np.zeros(int(SR * (d + .05)))
    for i in range(30):
        s = rng.random() ** 1.25 * d; q = tt(.016); f = midi(rng.choice([74, 77, 81, 86, 89, 93, 98])) * hi; g = np.sign(np.sin(2 * np.pi * f * q)) * np.exp(-q * 190) * (1 - s / d * .7); a = int(s * SR); o[a:a + len(g)] += g
    return flt(o, 'low', 7500) * .5

# ---- партитура: такт = 2 с ----
B = .5; S = .125
CH = [(2, [50, 57, 60, 65], 26), (4, [50, 57, 60, 64], 26), (6, [46, 53, 58, 62], 22), (8, [43, 55, 58, 62], 31), (10, [50, 57, 60, 65], 26), (12, [46, 53, 58, 65], 22), (14, [51, 55, 58, 63], 27), (16, [50, 57, 60, 65], 26), (18, [46, 53, 58, 62], 22), (20, [43, 55, 58, 62], 31), (22, [45, 52, 55, 61], 33), (24, [46, 53, 58, 62], 34), (25, [48, 55, 60, 64], 36), (26, [50, 57, 60, 65], 38), (27, [48, 55, 60, 67], 36)]
def chord(t): return [c for c in CH if c[0] <= t + 1e-6][-1]
kicks = []
def K(t, g=1.): kicks.append((t, g)); put('kick', t, kick(), .92 * g)
# вступ: серцебиття, гул, підйом
for t, g in ((0, .75), (.25, .35), (1.0, .75), (1.25, .35)): put('kick', t, flt(kick(), 'low', 260), g)
put('pad', 0, fade(pads([midi(26), midi(38), midi(45)], 2.05, 420), .01, .05), .85, rv=.25)
put('fx', .55, riser(1.45, 260, 9500), .34, rv=.12); put('fx', 1.62, whoosh(.42, True), .55, rv=.1)
# основний біт
for i in range(int((24 - 2) / B)):
    t = 2 + i * B
    if t in (13.5, 15.5) or 23.5 <= t: continue
    K(t)
    if 15 <= t < 15.5: continue
    if i % 2 == 1: put('drum', t, clap(), .50, rv=.22)
for i in range(int((24 - 2) / S)):
    t = 2 + i * S; k = i % 4
    if 13.5 <= t < 14 or 15.5 <= t < 16: continue
    put('drum', t + (.006 if i % 2 else 0), hat(), (.10, .13, .20, .13)[k] * (1 if t >= 4 else .7), pan=(-.35, .3, 0, .45)[k])
    if k == 2 and t >= 4: put('drum', t, hat(.22, 16), .13, pan=.15, rv=.05)
for t in (5.75, 7.75, 11.75, 17.25, 21.25): [put('drum', t + j * .0625, clap() * (.4 + .2 * j), .22, rv=.15) for j in range(4)]
for j in range(8): put('drum', 13.5 + j * .0625, clap(), .10 + .035 * j, rv=.15)   # дріб перед логами
for j in range(8): put('drum', 15.5 + j * .0625, hat(.04), .12 + .03 * j)
for j in range(8): put('drum', 23.5 + j * .0625, clap(), .10 + .035 * j, rv=.15)   # дріб перед стіною
# бас шістнадцятими
PT = [1, 0, 1, 1, 0, 1, 0, 1, 1, 0, 1, 1, 0, 1, 1, 0]; OC = [0, 0, 0, 12, 0, 0, 0, 12, 0, 0, 0, 0, 0, 12, 0, 7]
for i in range(int((24 - 2) / S)):
    t = 2 + i * S
    if not PT[i % 16] or 13.5 <= t < 14 or 15.5 <= t < 16 or t >= 23.5: continue
    r = chord(t)[2] + 12; f = midi(r + OC[i % 16]); br = 1.0 + 1.3 * min(1, max(0, (t - 2) / 12)) + (.8 if 14 <= t < 16 else 0)
    x = harm(f, .22, 30, 5, .75, bright=br) + .5 * harm(f, .22, 30, 5, .75, det=.006, bright=br); put('bass', t, fade(np.tanh(x * 1.5), .002, .03), .40)
    if OC[i % 16] == 0: q = tt(.2); put('bass', t, fade(np.sin(2 * np.pi * f * q) * np.exp(-q * 6), .003, .04), .42)
# арпеджіо
AR = [0, 2, 1, 3, 2, 0, 3, 1, 2, 3, 0, 2, 1, 3, 2, 3]
for i in range(int((27.25 - 4) / S)):
    t = 4 + i * S
    if 13.5 <= t < 14 or 15.5 <= t < 16 or 23.5 <= t < 24: continue
    c = chord(t)[1]; m = c[AR[i % 16]] + 12 + (12 if i % 8 in (3, 7) else 0)
    lv = .085 if t < 6 else .125 if t < 24 else .15; put('mus', t, fade(harm(midi(m), .3, 14, 9, 1.5, odd=True, bright=1.2 + .8 * (t > 12)), .001, .03), lv * (1.15 if i % 4 == 0 else .85), pan=.55 * np.sin(i * 1.7), rv=.16, dl=.34)
# акорди-удари (3-3-2 у швидкій шістці) і пад
def stab(t, g=.3, d=.5):
    c = chord(t)[1]; L = sum(harm(midi(n + 12), d, 18, 5, .8, det=-.004) for n in c); R = sum(harm(midi(n + 12), d, 18, 5, .8, det=.004) for n in c); put('mus', t, np.stack([fade(L, .001, .05), fade(R, .001, .05)], 1) / 3, g, rv=.35, dl=.15)
for t in (2, 4, 6, 8, 12, 14, 15, 16, 17.5, 19, 20, 21.5, 23): stab(t, .42 if t >= 16 or t == 2 else .30)
ends = [c[0] for c in CH[1:]] + [28]
for (a, c, r), b in zip(CH, ends):
    if a < 6: continue
    d = b - a + .12; g = .26 if a < 24 else .62; put('pad', a, fade(pads([midi(n) for n in c], d, 900 if a < 24 else 2400), .06 if a < 24 else .01, .14), g, rv=.2)
    if a >= 24: q = tt(b - a); put('bass', a, fade(np.tanh(1.4 * np.sin(2 * np.pi * midi(r) * q)) * np.exp(-q * .5), .004, .05), .50)
# тривога в логах
for i in range(4): q = tt(.2); put('mus', 15 + i * .25, fade(np.sign(np.sin(2 * np.pi * (622 if i % 2 == 0 else 466) * q)) * np.exp(-q * 9), .002, .04), .05, pan=-.3 + .6 * (i % 2), rv=.3, dl=.3)
# розкриття стіни: половинний темп
for t, g in ((24, 1), (25, .9), (25.75, .6), (26, .9), (27, .9)): K(t, g)
for t in (24.5, 25.5, 26.5): put('drum', t, clap(), .52, rv=.5)
for i in range(26): put('drum', 24 + i * .125, hat(), .07 + .05 * (i % 4 == 2), pan=.4 * (-1) ** i)
# вихід крізь обличчя і фінал
put('fx', 27.0, riser(1.0, 500, 11000), .30, rv=.1); put('fx', 27.45, whoosh(.62, True), .85, rv=.2)
fin = [midi(n) for n in (38, 45, 50, 53, 57, 64)]; q = tt(4.0); p = pads(fin, 4.0, 1500) * np.exp(-q * .62)[:, None]; put('pad', 28, fade(p, .004, .4), .85, rv=.5)
q = tt(2.4); put('bass', 28, fade(np.sin(2 * np.pi * midi(26) * q) * np.exp(-q * 1.5), .004, .3), .62)
for i, m in enumerate((74, 81, 77, 86, 81, 89, 84, 93)): put('mus', 28.5 + i * .25, fade(harm(midi(m), .6, 8, 5, 2, odd=True), .001, .1), .10 * .88 ** i, pan=.6 * (-1) ** i, rv=.6, dl=.5)
for t, g in ((29, .55), (29.25, .25), (30, .6), (30.25, .28), (31, .65), (31.25, .3)): put('kick', t, flt(kick(), 'low', 260), g)
# синхронні ефекти
for h in ev['hits']:
    big = h in (2, 24, 28); put('fx', h, impact(), .72 if big else .30, rv=.30 if big else .10); put('fx', h - .16, whoosh(.36), .26, rv=.06)
    if h != 28: put('fx', h, bits(.4 if h < 16 or h == 24 else .22), .085, pan=rng.uniform(-.4, .4), rv=.15)
for k in ev['keys']: put('key', k['t'], key(k['space']), .30 * rng.uniform(.82, 1.1), pan=rng.uniform(-.25, .25), rv=.05)
for e in ev['enters']: put('key', e - .012, enter(), .55, rv=.08)
for i, b in enumerate(ev['live']): q = tt(.13); put('key', b, fade(np.sin(2 * np.pi * np.cumsum(520 * 2 ** (min(i, 7) / 12) * (1 + .7 * (1 - np.exp(-q * 60)))) / SR) * np.exp(-q * 32), .001, .02), .30, pan=.2, rv=.12)
for i, m in enumerate((81, 86)): put('key', 11.25 + i * .09, fade(harm(midi(m), .4, 5, 8, 2), .001, .1), .20, rv=.4)   # дзвіночок нагадування
q = tt(.12); put('key', ev['drop'], fade(np.sin(2 * np.pi * (150 + 90 * np.exp(-q * 70)) * q) * np.exp(-q * 36), .0005, .02), .55, rv=.1)
for i, m in enumerate((74, 81, 86, 93)): put('mus', ev['drop'] + i * .0625, fade(harm(midi(m), .35, 6, 7, 1.6), .001, .08), .14, pan=.3, rv=.35, dl=.25)  # угоду виграно
for i, c in enumerate(ev['cards']): q = tt(.05); put('key', c, fade(np.sin(2 * np.pi * midi(74 + [0, 3, 7, 10, 12, 15, 19, 22, 24, 27, 31][i]) * q) * np.exp(-q * 75), .0005, .01), .12, pan=(i % 3 - 1) * .6, rv=.35)

put('fx', 16.72, whoosh(.34), .5, rv=.1)                                                  # ривок від F до A
for i, m in enumerate((81, 88)): put('key', 16.98 + i * .07, fade(harm(midi(m), .35, 5, 8, 2), .001, .1), .16, rv=.35)

# ---- зведення ----
sc = np.ones(N + PAD)
for t, g in kicks:
    i = int(t * SR); d = tt(.34); e = 1 - .78 * g * np.exp(-(d / .12) ** 2.2) * np.minimum(1, d / .003 + .3); sc[i:i + len(d)] = np.minimum(sc[i:i + len(d)], e)
sc = sc[:, None]
ir_t = tt(2.4); ir = np.stack([flt(flt(rng.standard_normal(len(ir_t)), 'low', 6500), 'high', 260) * np.exp(-ir_t * 2.9) for _ in range(2)], 1); ir[:int(.012 * SR)] *= .2; ir /= np.sqrt((ir ** 2).sum(0))
wet = np.stack([fftconvolve(send[:, c], ir[:, c])[:N + PAD] for c in (0, 1)], 1)
echo = np.zeros_like(dly); src = flt(flt(dly, 'high', 400), 'low', 5200)
for n in range(1, 7):
    s = int(.375 * SR * n); o = src[:-s] * .52 ** n; echo[s:] += o if n % 2 == 0 else o[:, ::-1]
mix = bus['kick'] + bus['drum'] * (.35 + .65 * sc) + flt(bus['bass'], 'low', 5200) * sc + bus['mus'] * (.25 + .75 * sc) + bus['pad'] * (.12 + .88 * sc) + bus['fx'] + bus['key'] + wet * .85 * (.3 + .7 * sc) + echo * .8 * sc
mix = flt(mix, 'high', 26)
low = flt(mix, 'low', 130, 2); mono = low.mean(1, keepdims=True); mix = mix - low + mono           # бас у моно
# полиця: менше мулу внизу, більше повітря, щоб читалось і на динаміку телефона
mix = mix - .38 * flt(mix, 'low', 110, 1) + .60 * flt(mix, 'high', 3200, 1) + .50 * flt(mix, 'band', [700, 2600], 1)
# гучність за сценами: вступ тихий, дроп повний, дихання перед логами, фінал спадає
at = np.arange(N + PAD) / SR
auto = np.interp(at, [0, 1.0, 1.93, 1.985, 2.0, 13.48, 13.52, 13.98, 14, 23.48, 23.52, 23.98, 24, 27.2, 27.97, 28.0, 32], [.40, .46, .62, .20, 1, 1, .8, .8, 1, 1, .85, .7, 1.0, .92, .80, .95, .8])
mix = mix * auto[:, None]
mix = mix / np.percentile(np.abs(mix), 99.9) * .80; mix = np.tanh(mix * .9) / np.tanh(.9)
# лімітер із випередженням
L = 240; pk = np.abs(mix).max(1); from numpy.lib.stride_tricks import sliding_window_view as sw
pk = np.concatenate([pk, np.zeros(L)]); w = sw(pk, L + 1).max(1)[:len(mix)]; g = np.minimum(1, .86 / np.maximum(w, 1e-9)); g = flt(np.concatenate([np.ones(L), g]), 'low', 90, 1)[L:]
mix = np.clip(mix * g[:, None], -.89, .89)[:N]
GAIN = float(sys.argv[3]) if len(sys.argv) > 3 else 1.
n = int(.12 * SR); mix[-n:] *= np.linspace(1, 0, n)[:, None]
mix = mix * GAIN
wavfile.write(sys.argv[2], SR, (mix * 32767).astype(np.int16))
for a, b in ((0, 2), (2, 6), (6, 12), (12, 16), (16, 24), (24, 28), (28, 32)):
    s = mix[int(a * SR):int(b * SR)]; print(f'{a:>2}-{b:<2} rms {20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-9):6.1f} dB  peak {np.abs(s).max():.2f}')

from scipy.signal import welch
f, p = welch(mix.mean(1), SR, nperseg=8192); tot = p[(f > 20) & (f < 18000)].sum()
print('смуги, дБ:', '  '.join(f'{a}-{b}: {10 * np.log10(p[(f >= a) & (f < b)].sum() / tot):.1f}' for a, b in ((20, 60), (60, 150), (150, 400), (400, 1200), (1200, 4000), (4000, 10000), (10000, 18000))))
L_, R_ = mix[:, 0], mix[:, 1]; print('моно-сумісність (кореляція):', round(float(np.corrcoef(L_, R_)[0, 1]), 2))
