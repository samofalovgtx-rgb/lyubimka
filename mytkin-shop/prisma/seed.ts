import { PrismaClient } from "@prisma/client";

const prisma = new PrismaClient();

type L = [uk: string, ru: string, en: string];
type Color = { name: L; hex: string };

const C = {
  black: { name: ["Чорний", "Чёрный", "Black"], hex: "#1B1B1A" },
  ecru: { name: ["Екрю", "Экрю", "Ecru"], hex: "#E8E1D3" },
  camel: { name: ["Кемел", "Кэмел", "Camel"], hex: "#B08A61" },
  grey: { name: ["Сірий меланж", "Серый меланж", "Grey melange"], hex: "#9A9895" },
  navy: { name: ["Темно-синій", "Тёмно-синий", "Navy"], hex: "#22283A" },
  olive: { name: ["Оливковий", "Оливковый", "Olive"], hex: "#6B6B4B" },
  chocolate: { name: ["Шоколадний", "Шоколадный", "Chocolate"], hex: "#4A3428" },
  white: { name: ["Білий", "Белый", "White"], hex: "#F1EFEA" },
  sand: { name: ["Пісочний", "Песочный", "Sand"], hex: "#CDBEA6" },
  clay: { name: ["Глиняний", "Глиняный", "Clay"], hex: "#9A5B3F" },
} satisfies Record<string, Color>;

const CARE = {
  wool: [
    "Лише суха чистка. Не прати в машині. Прасувати через вологу тканину при низькій температурі.",
    "Только сухая чистка. Не стирать в машине. Гладить через влажную ткань при низкой температуре.",
    "Dry clean only. Do not machine wash. Iron on low heat through a damp cloth.",
  ],
  knit: [
    "Ручне прання до 30 °C. Сушити горизонтально. Не віджимати.",
    "Ручная стирка до 30 °C. Сушить горизонтально. Не отжимать.",
    "Hand wash at 30 °C. Dry flat. Do not wring.",
  ],
  cotton: [
    "Машинне прання до 30 °C, делікатний режим. Прасувати при середній температурі.",
    "Машинная стирка до 30 °C, деликатный режим. Гладить при средней температуре.",
    "Machine wash at 30 °C, delicate cycle. Iron on medium heat.",
  ],
  silk: [
    "Ручне прання в холодній воді або суха чистка. Не відбілювати.",
    "Ручная стирка в холодной воде или сухая чистка. Не отбеливать.",
    "Hand wash cold or dry clean. Do not bleach.",
  ],
  leather: [
    "Протирати сухою м'якою тканиною. Зберігати в пильнику.",
    "Протирать сухой мягкой тканью. Хранить в пыльнике.",
    "Wipe with a dry soft cloth. Store in the dust bag.",
  ],
} satisfies Record<string, L>;

const categories: { slug: string; name: L }[] = [
  { slug: "coats", name: ["Пальта", "Пальто", "Coats"] },
  { slug: "knitwear", name: ["Трикотаж", "Трикотаж", "Knitwear"] },
  { slug: "shirts", name: ["Сорочки", "Рубашки", "Shirts"] },
  { slug: "dresses", name: ["Сукні", "Платья", "Dresses"] },
  { slug: "trousers", name: ["Штани та спідниці", "Брюки и юбки", "Trousers & skirts"] },
  { slug: "accessories", name: ["Аксесуари", "Аксессуары", "Accessories"] },
];

type Seed = {
  slug: string;
  category: string;
  price: number;
  compareAtPrice?: number;
  name: L;
  description: L;
  composition: L;
  care: L;
  colors: Color[];
  sizes: [string, number][];
  isNew?: boolean;
};

const APPAREL = (s: number[]): [string, number][] =>
  ["XS", "S", "M", "L", "XL"].map((size, i) => [size, s[i] ?? 0]);

const products: Seed[] = [
  {
    slug: "coat-wool-cashmere-straight",
    category: "coats",
    price: 14900,
    name: ["Пальто з вовни та кашеміру", "Пальто из шерсти и кашемира", "Wool and cashmere coat"],
    description: [
      "Пальто прямого крою нижче коліна. Прихована застібка, втачні рукави, два бічні кишені в швах. Підкладка з віскози.",
      "Пальто прямого кроя ниже колена. Потайная застёжка, втачные рукава, два боковых кармана в швах. Подкладка из вискозы.",
      "Straight-cut coat that falls below the knee. Concealed fastening, set-in sleeves, two side seam pockets. Viscose lining.",
    ],
    composition: ["80% вовна, 20% кашемір. Підкладка: 100% віскоза.", "80% шерсть, 20% кашемир. Подкладка: 100% вискоза.", "80% wool, 20% cashmere. Lining: 100% viscose."],
    care: CARE.wool,
    colors: [C.camel, C.black],
    sizes: APPAREL([2, 4, 5, 3, 0]),
    isNew: true,
  },
  {
    slug: "coat-double-breasted-wool",
    category: "coats",
    price: 12400,
    compareAtPrice: 15500,
    name: ["Двобортне пальто з вовни", "Двубортное пальто из шерсти", "Double-breasted wool coat"],
    description: [
      "Двобортне пальто з широкими лацканами та злегка заниженою лінією плеча. Довжина міді.",
      "Двубортное пальто с широкими лацканами и слегка заниженной линией плеча. Длина миди.",
      "Double-breasted coat with wide lapels and a slightly dropped shoulder. Midi length.",
    ],
    composition: ["90% вовна, 10% поліамід. Підкладка: 100% купро.", "90% шерсть, 10% полиамид. Подкладка: 100% купро.", "90% wool, 10% polyamide. Lining: 100% cupro."],
    care: CARE.wool,
    colors: [C.grey, C.navy],
    sizes: APPAREL([0, 2, 3, 2, 1]),
  },
  {
    slug: "trench-cotton-gabardine",
    category: "coats",
    price: 9800,
    name: ["Тренч з бавовняного габардину", "Тренч из хлопкового габардина", "Cotton gabardine trench"],
    description: [
      "Однобортний тренч вільного силуету з поясом. Щільний габардин тримає форму і не мнеться.",
      "Однобортный тренч свободного силуэта с поясом. Плотный габардин держит форму и не мнётся.",
      "Single-breasted relaxed trench with a belt. Dense gabardine that holds its shape.",
    ],
    composition: ["100% бавовна.", "100% хлопок.", "100% cotton."],
    care: CARE.cotton,
    colors: [C.sand, C.olive],
    sizes: APPAREL([3, 4, 4, 2, 1]),
    isNew: true,
  },
  {
    slug: "sweater-merino-crew",
    category: "knitwear",
    price: 4200,
    name: ["Джемпер з мериносу", "Джемпер из мериноса", "Merino crew-neck sweater"],
    description: [
      "Тонкий джемпер з круглим вирізом. Пряма посадка, манжети та низ у резинку.",
      "Тонкий джемпер с круглым вырезом. Прямая посадка, манжеты и низ в резинку.",
      "Fine-gauge crew-neck sweater. Straight fit, ribbed cuffs and hem.",
    ],
    composition: ["100% вовна мериноса екстрафайн.", "100% шерсть мериноса экстрафайн.", "100% extra-fine merino wool."],
    care: CARE.knit,
    colors: [C.ecru, C.black, C.grey],
    sizes: APPAREL([4, 6, 6, 3, 2]),
    isNew: true,
  },
  {
    slug: "cardigan-cashmere-v",
    category: "knitwear",
    price: 7600,
    name: ["Кардиган з кашеміру", "Кардиган из кашемира", "Cashmere cardigan"],
    description: [
      "Кардиган з V-подібним вирізом і перламутровими ґудзиками. Трохи подовжений, м'яка в'язка.",
      "Кардиган с V-образным вырезом и перламутровыми пуговицами. Слегка удлинённый, мягкая вязка.",
      "V-neck cardigan with mother-of-pearl buttons. Slightly longer length, soft knit.",
    ],
    composition: ["100% кашемір.", "100% кашемир.", "100% cashmere."],
    care: CARE.knit,
    colors: [C.camel, C.chocolate],
    sizes: APPAREL([1, 3, 2, 0, 0]),
  },
  {
    slug: "rollneck-wool-ribbed",
    category: "knitwear",
    price: 3900,
    compareAtPrice: 4900,
    name: ["Водолазка в рубчик", "Водолазка в рубчик", "Ribbed roll-neck"],
    description: [
      "Облягаюча водолазка з вовни в дрібний рубчик. Підходить для багатошарових образів.",
      "Облегающая водолазка из шерсти в мелкий рубчик. Подходит для многослойных образов.",
      "Close-fitting roll-neck in a fine wool rib. Made for layering.",
    ],
    composition: ["70% вовна, 30% поліамід.", "70% шерсть, 30% полиамид.", "70% wool, 30% polyamide."],
    care: CARE.knit,
    colors: [C.black, C.ecru],
    sizes: APPAREL([3, 5, 4, 2, 0]),
  },
  {
    slug: "shirt-poplin-oversized",
    category: "shirts",
    price: 3200,
    name: ["Сорочка з поплину", "Рубашка из поплина", "Poplin shirt"],
    description: [
      "Сорочка вільного крою з опущеним плечем і прихованою планкою. Довша ззаду.",
      "Рубашка свободного кроя с опущенным плечом и потайной планкой. Длиннее сзади.",
      "Relaxed shirt with a dropped shoulder and concealed placket. Longer at the back.",
    ],
    composition: ["100% органічна бавовна.", "100% органический хлопок.", "100% organic cotton."],
    care: CARE.cotton,
    colors: [C.white, C.navy],
    sizes: APPAREL([5, 6, 6, 4, 2]),
    isNew: true,
  },
  {
    slug: "shirt-silk-crepe",
    category: "shirts",
    price: 5400,
    name: ["Блуза з шовкового крепу", "Блуза из шёлкового крепа", "Silk crepe blouse"],
    description: [
      "Блуза з матового шовку з коміром-стійкою та манжетами на двох ґудзиках.",
      "Блуза из матового шёлка с воротником-стойкой и манжетами на двух пуговицах.",
      "Matte silk blouse with a band collar and two-button cuffs.",
    ],
    composition: ["100% шовк.", "100% шёлк.", "100% silk."],
    care: CARE.silk,
    colors: [C.ecru, C.chocolate],
    sizes: APPAREL([2, 3, 3, 1, 0]),
  },
  {
    slug: "shirt-linen-relaxed",
    category: "shirts",
    price: 2900,
    name: ["Сорочка з льону", "Рубашка изо льна", "Linen shirt"],
    description: [
      "Сорочка з вимитого льону з накладною кишенею. Пряма, трохи вкорочена.",
      "Рубашка из стираного льна с накладным карманом. Прямая, слегка укороченная.",
      "Washed linen shirt with a patch pocket. Straight, slightly cropped.",
    ],
    composition: ["100% льон.", "100% лён.", "100% linen."],
    care: CARE.cotton,
    colors: [C.sand, C.white],
    sizes: APPAREL([0, 0, 0, 0, 0]),
  },
  {
    slug: "dress-wool-slip",
    category: "dresses",
    price: 6800,
    name: ["Сукня-комбінація з вовни", "Платье-комбинация из шерсти", "Wool slip dress"],
    description: [
      "Сукня довжини максі на тонких бретелях, крій по косій. Носиться окремо або поверх водолазки.",
      "Платье длины макси на тонких бретелях, крой по косой. Носится отдельно или поверх водолазки.",
      "Bias-cut maxi dress on fine straps. Wear on its own or over a roll-neck.",
    ],
    composition: ["100% вовна. Підкладка: 100% купро.", "100% шерсть. Подкладка: 100% купро.", "100% wool. Lining: 100% cupro."],
    care: CARE.wool,
    colors: [C.black],
    sizes: APPAREL([2, 2, 3, 1, 0]),
    isNew: true,
  },
  {
    slug: "dress-knit-midi",
    category: "dresses",
    price: 5900,
    compareAtPrice: 7400,
    name: ["Трикотажна сукня міді", "Трикотажное платье миди", "Knitted midi dress"],
    description: [
      "Сукня з тонкого трикотажу з довгими рукавами та розрізом збоку. Прилягає, не обтягує.",
      "Платье из тонкого трикотажа с длинными рукавами и разрезом сбоку. Прилегает, не обтягивает.",
      "Fine-knit dress with long sleeves and a side slit. Close to the body without clinging.",
    ],
    composition: ["60% віскоза, 40% вовна.", "60% вискоза, 40% шерсть.", "60% viscose, 40% wool."],
    care: CARE.knit,
    colors: [C.olive, C.grey],
    sizes: APPAREL([1, 3, 3, 2, 1]),
  },
  {
    slug: "trousers-wool-pleated",
    category: "trousers",
    price: 4800,
    name: ["Штани з вовни зі складками", "Брюки из шерсти со складками", "Pleated wool trousers"],
    description: [
      "Штани з високою посадкою та двома складками спереду. Широкі, прямі, зі стрілками.",
      "Брюки с высокой посадкой и двумя складками спереди. Широкие, прямые, со стрелками.",
      "High-rise trousers with double front pleats. Wide, straight leg with pressed creases.",
    ],
    composition: ["98% вовна, 2% еластан.", "98% шерсть, 2% эластан.", "98% wool, 2% elastane."],
    care: CARE.wool,
    colors: [C.grey, C.black, C.chocolate],
    sizes: APPAREL([3, 5, 5, 3, 2]),
  },
  {
    slug: "trousers-cotton-straight",
    category: "trousers",
    price: 3600,
    name: ["Прямі штани з бавовни", "Прямые брюки из хлопка", "Straight cotton trousers"],
    description: [
      "Штани прямого крою з середньою посадкою. Щільна бавовняна саржа, застібка на ґудзик.",
      "Брюки прямого кроя со средней посадкой. Плотная хлопковая саржа, застёжка на пуговицу.",
      "Mid-rise straight trousers in dense cotton twill. Button fastening.",
    ],
    composition: ["100% бавовна.", "100% хлопок.", "100% cotton."],
    care: CARE.cotton,
    colors: [C.ecru, C.navy],
    sizes: APPAREL([2, 4, 4, 3, 1]),
    isNew: true,
  },
  {
    slug: "skirt-wool-midi",
    category: "trousers",
    price: 4100,
    name: ["Спідниця міді з вовни", "Юбка миди из шерсти", "Wool midi skirt"],
    description: [
      "Пряма спідниця з розрізом ззаду та потайною блискавкою. Пояс на підкладці.",
      "Прямая юбка с разрезом сзади и потайной молнией. Пояс на подкладке.",
      "Straight skirt with a back vent and concealed zip. Lined waistband.",
    ],
    composition: ["100% вовна. Підкладка: 100% віскоза.", "100% шерсть. Подкладка: 100% вискоза.", "100% wool. Lining: 100% viscose."],
    care: CARE.wool,
    colors: [C.camel, C.black],
    sizes: APPAREL([1, 2, 2, 1, 0]),
  },
  {
    slug: "bag-leather-tote",
    category: "accessories",
    price: 8900,
    name: ["Шкіряна сумка-тоут", "Кожаная сумка-тоут", "Leather tote"],
    description: [
      "Велика сумка з телячої шкіри з необробленими зрізами. Внутрішня кишеня на блискавці. 38 × 30 × 14 см.",
      "Большая сумка из телячьей кожи с необработанными срезами. Внутренний карман на молнии. 38 × 30 × 14 см.",
      "Large calf leather tote with raw edges. Internal zip pocket. 38 × 30 × 14 cm.",
    ],
    composition: ["100% теляча шкіра.", "100% телячья кожа.", "100% calf leather."],
    care: CARE.leather,
    colors: [C.black, C.clay],
    sizes: [["ONE SIZE", 6]],
  },
  {
    slug: "scarf-cashmere",
    category: "accessories",
    price: 3400,
    name: ["Шарф з кашеміру", "Шарф из кашемира", "Cashmere scarf"],
    description: [
      "Широкий шарф з тонкого кашеміру з бахромою по краях. 190 × 60 см.",
      "Широкий шарф из тонкого кашемира с бахромой по краям. 190 × 60 см.",
      "Wide fine cashmere scarf with fringed ends. 190 × 60 cm.",
    ],
    composition: ["100% кашемір.", "100% кашемир.", "100% cashmere."],
    care: CARE.knit,
    colors: [C.grey, C.camel, C.ecru],
    sizes: [["ONE SIZE", 9]],
  },
];

async function main() {
  await prisma.$transaction([
    prisma.orderItem.deleteMany(),
    prisma.order.deleteMany(),
    prisma.featuredProduct.deleteMany(),
    prisma.productImage.deleteMany(),
    prisma.productVariant.deleteMany(),
    prisma.productColor.deleteMany(),
    prisma.product.deleteMany(),
    prisma.category.deleteMany(),
    prisma.editorialBlock.deleteMany(),
    prisma.homeContent.deleteMany(),
  ]);

  const catIds = new Map<string, string>();
  for (const [i, c] of categories.entries()) {
    const row = await prisma.category.create({
      data: { slug: c.slug, nameUk: c.name[0], nameRu: c.name[1], nameEn: c.name[2], position: i },
    });
    catIds.set(c.slug, row.id);
  }

  const created: { id: string; isNew: boolean }[] = [];
  for (const [i, p] of products.entries()) {
    const row = await prisma.product.create({
      data: {
        slug: p.slug,
        categoryId: catIds.get(p.category)!,
        price: p.price,
        compareAtPrice: p.compareAtPrice ?? null,
        nameUk: p.name[0],
        nameRu: p.name[1],
        nameEn: p.name[2],
        descriptionUk: p.description[0],
        descriptionRu: p.description[1],
        descriptionEn: p.description[2],
        compositionUk: p.composition[0],
        compositionRu: p.composition[1],
        compositionEn: p.composition[2],
        careUk: p.care[0],
        careRu: p.care[1],
        careEn: p.care[2],
        isNew: p.isNew ?? false,
        position: i,
        colors: {
          create: p.colors.map((c, j) => ({ nameUk: c.name[0], nameRu: c.name[1], nameEn: c.name[2], hex: c.hex, position: j })),
        },
        variants: { create: p.sizes.map(([size, stock], j) => ({ size, stock, position: j })) },
      },
    });
    created.push({ id: row.id, isNew: p.isNew ?? false });
  }

  const featured = created.filter((p) => p.isNew).slice(0, 4);
  for (const [i, p] of featured.entries()) {
    await prisma.featuredProduct.create({ data: { productId: p.id, position: i } });
  }

  await prisma.homeContent.create({
    data: {
      id: 1,
      heroTitleUk: "Осінь — зима\nдвадцять шість",
      heroTitleRu: "Осень — зима\nдвадцать шесть",
      heroTitleEn: "Autumn — winter\ntwenty-six",
      heroCaptionUk: "Вовна, кашемір і щільна бавовна. Шістнадцять речей, які носять роками.",
      heroCaptionRu: "Шерсть, кашемир и плотный хлопок. Шестнадцать вещей, которые носят годами.",
      heroCaptionEn: "Wool, cashmere and dense cotton. Sixteen pieces made to be worn for years.",
    },
  });

  const editorial = [
    {
      eyebrow: ["01 — Пальта", "01 — Пальто", "01 — Coats"],
      title: ["Прямий крій, без зайвих деталей", "Прямой крой, без лишних деталей", "A straight cut, nothing extra"],
      text: [
        "Пальта шиємо з італійської вовни з додаванням кашеміру. Прихована застібка, втачний рукав, довжина нижче коліна.",
        "Пальто шьём из итальянской шерсти с добавлением кашемира. Потайная застёжка, втачной рукав, длина ниже колена.",
        "Our coats are cut from Italian wool with added cashmere. Concealed fastening, set-in sleeve, below-the-knee length.",
      ],
      link: "/catalog?category=coats",
    },
    {
      eyebrow: ["02 — Трикотаж", "02 — Трикотаж", "02 — Knitwear"],
      title: ["Тонка в'язка на кожен день", "Тонкая вязка на каждый день", "Fine knits for every day"],
      text: [
        "Мериносова вовна та кашемір у тонкій в'язці. Не колеться, тримає тепло, не втрачає форму після прання.",
        "Мериносовая шерсть и кашемир в тонкой вязке. Не колется, держит тепло, не теряет форму после стирки.",
        "Merino wool and cashmere in a fine gauge. Soft against the skin, warm, and keeps its shape after washing.",
      ],
      link: "/catalog?category=knitwear",
    },
    {
      eyebrow: ["03 — Майстерня", "03 — Мастерская", "03 — Atelier"],
      title: ["Пошито в Києві", "Сшито в Киеве", "Made in Kyiv"],
      text: [
        "Кожна річ проходить через одну невелику майстерню. Ми робимо малі тиражі й не повторюємо моделі заради сезону.",
        "Каждая вещь проходит через одну небольшую мастерскую. Мы делаем малые тиражи и не повторяем модели ради сезона.",
        "Every piece passes through one small atelier. We make short runs and never repeat a style just for the season.",
      ],
      link: "/about",
    },
  ];
  for (const [i, e] of editorial.entries()) {
    await prisma.editorialBlock.create({
      data: {
        position: i,
        eyebrowUk: e.eyebrow[0],
        eyebrowRu: e.eyebrow[1],
        eyebrowEn: e.eyebrow[2],
        titleUk: e.title[0],
        titleRu: e.title[1],
        titleEn: e.title[2],
        textUk: e.text[0],
        textRu: e.text[1],
        textEn: e.text[2],
        linkHref: e.link,
      },
    });
  }

  console.log(`Seed: ${categories.length} categories, ${products.length} products, ${featured.length} featured.`);
}

main()
  .catch((e) => {
    console.error(e);
    process.exit(1);
  })
  .finally(() => prisma.$disconnect());
