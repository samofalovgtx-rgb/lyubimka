# Готовит текстуры из папки портфолио: python3 prep.py <путь к portfolio>
import glob, os, subprocess, sys
from PIL import Image
P = sys.argv[1]; S = os.path.join(P, 'Скрины'); os.makedirs('src', exist_ok=True); os.makedirs('inv', exist_ok=True)
def j(a, b, w=None):
    m = Image.open(a).convert('RGB')
    if w: m = m.resize((w, round(m.height * w / m.width)), Image.LANCZOS)
    m.save(b, quality=94)
j(f'{S}/Скриншоты проектов/04-price-scraper/scraper-terminal.png', 'src/scraper-terminal.jpg')
j(f'{S}/Скриншоты проектов/04-price-scraper/scraper-changes.png', 'src/scraper-changes.jpg')
j(f'{S}/Скриншоты проектов/10-excel-report/excel-summary.png', 'src/excel-summary.jpg')
for f in glob.glob(f'{S}/Карточки UA/*.png'): j(f, 'src/card-' + os.path.basename(f)[:-4] + '.jpg', 1400)
# первые страницы восьми счетов из 11-doc-generator
pdf = [p for p in sorted(glob.glob(f'{P}/Файлы/11-*/**/*.pdf', recursive=True)) if any(str(n) in os.path.basename(p) for n in range(101, 109))][:8]
for n, p in zip(range(101, 109), pdf): subprocess.run(['pdftoppm', '-r', '110', '-singlefile', '-jpeg', p, f'inv/{n}'], check=True)
print(len(os.listdir('src')), 'текстур,', len(os.listdir('inv')), 'счетов')
