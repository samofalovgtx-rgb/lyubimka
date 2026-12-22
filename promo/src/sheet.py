import sys, os
from PIL import Image, ImageDraw
# sheet.py out.png cols cellw cellh files...
out, cols, w, h = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
fs = sys.argv[5:]
rows = -(-len(fs)//cols)
s = Image.new('RGB', (cols*w, rows*h), '#444')
d = ImageDraw.Draw(s)
for i, f in enumerate(fs):
    x, y = i % cols*w, i//cols*h
    if not os.path.exists(f):
        d.text((x+5, y+5), 'missing '+f, fill='red'); continue
    m = Image.open(f).convert('RGB'); m.thumbnail((w-6, h-6), Image.LANCZOS)
    s.paste(m, (x, y)); d.text((x+4, y+4), os.path.basename(f), fill='#ff0')
s.save(out)
