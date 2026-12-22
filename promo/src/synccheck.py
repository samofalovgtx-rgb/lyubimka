# звук проти подій кадру: чи є атака звуку в момент кожного удару, клавіші та репліки бота
import json, sys, numpy as np
from scipy.io import wavfile
from scipy.signal import butter, sosfilt
ev = json.load(open(sys.argv[1])); sr, x = wavfile.read(sys.argv[2]); x = x.mean(1) / 32768
def on(sig, t, pre=.03, win=.03):
    i = int(t * sr); a = np.sqrt((sig[max(0, i - int(pre * sr)):i] ** 2).mean() + 1e-12) if i else 1e-6; b = np.sqrt((sig[i:i + int(win * sr)] ** 2).mean() + 1e-12); return 20 * np.log10(b / a)
hi = sosfilt(butter(4, 1500 / (sr / 2), 'high', output='sos'), x)
h = [on(x, t) for t in ev['hits']]; k = [on(hi, q['t'], .02, .012) for q in ev['keys']]
print('удари', len(h), 'з атакою >1 дБ:', sum(v > 1 for v in h), [round(v, 1) for v in h]); print('клавіші', len(k), 'з атакою >1 дБ:', sum(v > 1 for v in k), 'медіана', round(float(np.median(k)), 1))
print('тривалість', len(x) / sr, 'кліпінг', int((abs(x) > .995).sum()), 'DC', round(float(x.mean()), 5))
