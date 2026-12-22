// Єдиний таймлайн ролика: його читають і рендер (браузер), і синтез звуку (через events.json).
export const LANG = (globalThis.location ? new URLSearchParams(location.search).get('lang') : globalThis.process?.env.PROMO_LANG) || 'uk';
export const FPS = 60, DUR = 32, BPM = 120, W = 1080, H = 1920;
export const COL = { green: '#4BE37A', ink: '#E8EEF7', slate: '#8CA0BE', bg: '#05070B' };

const TXT = {
  uk: {
    prompts: ['потрібна CRM для продажів', 'потрібен лендинг', 'бот для запису клієнтів', 'стеж за цінами конкурентів', 'хто ломиться на сервер?', 'і ще шість задач', 'покажи все'],
    caps: ['CRM-система під ключ', 'Лендинг сервісу кібербезпеки', 'Бот запису до барбершопу', 'Парсер цін зі звітом змін', 'Аналізатор логів веб-сервера', 'Сканер заголовків безпеки', 'Зашифровані нотатки', 'Дашборд продажів мережі', 'Моніторинг сайтів з алертами', 'Звіт Excel за один запуск', 'Рахунки з Excel за один запуск'],
    demo: 'демо-проєкт', all: '11 демо-проєктів', note: 'Компанії вигадані. Код справжній.', slot: 'ваша задача',
    head: ['Опишіть задачу.', 'Решту зроблю я.'], end: ['А яка задача', 'у вас?'], sub: 'сайти, боти, скрипти, таблиці',
  },
  en: {
    prompts: ['I need a CRM for sales', 'I need a landing page', 'a bot for client bookings', 'watch competitor prices', 'who is hitting my server?', 'and six more tasks', 'show me everything'],
    caps: ['Turnkey CRM system', 'Cyber security landing page', 'Barbershop booking bot', 'Price scraper & change report', 'Web server log analyzer', 'Security headers scanner', 'Encrypted notes', 'Café chain sales dashboard', 'Uptime monitor with alerts', 'Excel report in one run', 'Bulk invoices from Excel'],
    demo: 'demo project', all: '11 demo projects', note: 'Fictional companies. Real code.', slot: 'your task',
    head: ['Describe the task.', 'I do the rest.'], end: ['What is', 'your task?'], sub: 'websites, bots, scripts, spreadsheets',
  },
};
export const STR = TXT[LANG];

// Те, що друкує замовник. a: початок набору, b: кінець набору, enter: удар, на якому вилітає результат
export const PROMPTS = [[0.98, 1.80, 2], [5.45, 5.86, 6], [7.38, 7.88, 8], [11.38, 11.88, 12], [13.40, 13.88, 14], [15.48, 15.88, 16], [23.45, 23.86, 24]]
  .map(([a, b, enter], i) => ({ a, b, enter, text: STR.prompts[i] }));

// Шість швидких сцен: початки (ритм 3-3-2-3-3-2 долі)
export const CUTS = [16, 17.5, 19, 20, 21.5, 23];

// Підписи результату. big: великий рядок, q: швидка поява без згасання
export const CAPTIONS = [
  ...[[2.5, 5.9], [6.25, 7.9], [8.25, 11.9], [12.25, 13.9], [14.25, 15.9]].map(([a, b], i) => ({ a, b, l1: STR.caps[i], l2: STR.demo })),
  ...CUTS.map((c, i) => ({ a: c + .02, b: i < 5 ? CUTS[i + 1] : 23.98, l1: STR.caps[5 + i], l2: STR.demo, q: 1 })),
  { a: 24.5, b: 27.45, l1: STR.all, l2: STR.note, big: 1 },
];

// Колір середовища по сценах
export const ACC = [
  [0, '#4BE37A'], [2, '#FFB547'], [6, '#F5B83D'], [8, '#E0915A'], [12, '#B4E34B'], [14, '#38BDF8'], [15, '#FF5C6A'],
  [16, '#FF5C7A'], [16.86, '#2DD4BF'], [17.5, '#DFA94A'], [19, '#E9A66B'], [20, '#2DD4BF'], [21.5, '#3DD68C'], [23, '#6EA8FF'], [24, '#4BE37A'],
];

// Склейки: на них спалах, зсув каналів і хвиля символів
export const HITS = [2, 4, 5, 6, 8, 12, 13, 14, 15, ...CUTS, 24, 28];

// Повідомлення бота (секунди від початку сцени)
export const BOT = [0, .25, .75, 1.25, 1.75, 2.25, 2.75, 3.25];

export const typedCount = (p, t) => {
  const n = [...p.text].length;
  return t < p.a ? 0 : t >= p.b ? n : Math.min(n, 1 + Math.floor((t - p.a) / (p.b - p.a) * n));
};
export const events = () => {
  const keys = [];
  for (const p of PROMPTS) { const ch = [...p.text], n = ch.length; ch.forEach((c, i) => keys.push({ t: p.a + i * (p.b - p.a) / n, space: c === ' ' })); }
  return { fps: FPS, dur: DUR, bpm: BPM, keys, enters: PROMPTS.map(p => p.enter), hits: HITS, bot: BOT.map(x => 8 + x),
    drop: 3.5, dive: [1.0, 2.0], exit: [27.3, 28.0], cards: Array.from({ length: 11 }, (_, i) => 24 + i * .075) };
};
