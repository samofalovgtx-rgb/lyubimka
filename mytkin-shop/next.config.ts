import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  images: {
    // Images are pre-sized by sharp on upload (lib/images). The loader only picks the closest width.
    loader: "custom",
    loaderFile: "./src/lib/image-loader.ts",
    deviceSizes: [480, 960, 1600],
    imageSizes: [240, 320],
  },
  experimental: {
    serverActions: { bodySizeLimit: "2mb" },
    // загрузка фото до 10 МБ проходит через proxy (проверка сессии)
    proxyClientMaxBodySize: "11mb",
    agentUpgrade: false,
    globalNotFound: true,
  },
  poweredByHeader: false,
  agentRules: false,
};

export default nextConfig;
