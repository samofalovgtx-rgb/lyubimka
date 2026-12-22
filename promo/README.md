# Промо портфолио

Два ролика, по 32 секунды каждый:

- `promo-uk.mp4`: украинский;
- `promo-en.mp4`: английский.

Формат 1080×1920, 60 кадров в секунду, музыка и эффекты без голоса. Подходит для TikTok, Reels и Shorts. Последний кадр переходит в первый, поэтому на повторе ролик идёт по кругу. Обложки: `cover-uk.jpg` и `cover-en.jpg`.

В ролике десять демо-проектов из папки `portfolio/`, все, кроме Telegram-бота. Компании в них вымышленные, и это подписано в кадре.

В портфолио часть экранов есть только на украинском: отчёт Excel, счета и данные внутри CRM. Для английского ролика `en_projects.py` переводит их в отдельной копии. Сами проекты в `portfolio/` не меняются.

## Как поменять ролик

Всё собрано кодом: 3D-сцены на three.js, музыка на numpy, без чужих видео и сэмплов. Экраны проектов сняты с работающих приложений.

Нужны Node.js с Playwright, Python с numpy, scipy и pillow, ffmpeg, poppler-utils и шрифт JetBrains Mono. Для английских экранов ещё LibreOffice и пакеты, перечисленные в начале `en_projects.py`.

Картинки и записи экранов:

```bash
cd promo/src
npm install
export PORTFOLIO=<папка portfolio>
python3 prep.py $PORTFOLIO
node cap.js cap1
node cap.js cap2 crmm vault logs
python3 en_projects.py $PORTFOLIO
PROMO_LANG=en node cap.js en1 crm dash crmm land landm vault logs heads upt
```

Сборка ролика, `L` это `uk` или `en`:

```bash
export L=uk PROMO_LANG=uk
node --input-type=module -e "import {events} from './tl.js';import fs from 'fs';fs.writeFileSync('events_'+process.env.L+'.json',JSON.stringify(events()))"
python3 audio.py events_$L.json music_$L.wav .72
node render.js $L 1 12 0-1919
bash mux.sh $L promo-$L.mp4
```

- Тексты на двух языках, тайминг и цвета сцен лежат в `tl.js`.
- Контакт на последнем экране: `CONTACT="@ник" node render.js …`. Он встанет вместо строки «сайти, боти, скрипти, таблиці» или её английской версии.
- Быстрое превью в половину размера: `node render.js prev 0.5 3 0-1919:3`.
- Рендер можно разделить на части: последним аргументом передайте `0/4`, `1/4`, `2/4`, `3/4` в четырёх окнах.
