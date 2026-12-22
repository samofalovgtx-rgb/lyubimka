# Промо портфолио

`promo-portfolio.mp4`: 26 секунд, 1080×1920, 60 кадров в секунду, со звуком. Подходит для TikTok, Reels и Shorts. Последний кадр переходит в первый, поэтому на повторе ролик идёт по кругу.

`cover.jpg`: обложка.

В ролике одиннадцать демо-проектов из папки `portfolio/`. Компании в них вымышленные, и это подписано в кадре.

## Как поменять ролик

Всё собрано кодом: 3D-сцены на three.js, музыка на numpy, без чужих видео и сэмплов. Экраны проектов сняты с работающих приложений.

Нужны Node.js с Playwright, Python с numpy, scipy и pillow, ffmpeg, poppler-utils и шрифт JetBrains Mono.

```bash
cd promo/src
npm install
python3 prep.py <папка portfolio>
PORTFOLIO=<папка portfolio> node cap.js cap1
PORTFOLIO=<папка portfolio> node cap.js cap2 crmm vault logs
node --input-type=module -e "import {events} from './tl.js';import fs from 'fs';fs.writeFileSync('events.json',JSON.stringify(events()))"
python3 audio.py events.json music.wav .72
node render.js final 1 12 0-1559
ffmpeg -framerate 60 -i final/%04d.jpg -i music.wav -c:v libx264 -crf 17 -pix_fmt yuv420p -c:a aac -b:a 256k -movflags +faststart promo.mp4
```

- Тексты, тайминг и цвета сцен лежат в `tl.js`.
- Контакт на последнем экране: `CONTACT="@ник" node render.js …`. Он встанет вместо строки «сайти, боти, скрипти, таблиці».
- Быстрое превью в половину размера: `node render.js prev 0.5 3 0-1559:3`.
- Рендер можно разделить на части: последним аргументом передайте `0/4`, `1/4`, `2/4`, `3/4` в четырёх окнах.
