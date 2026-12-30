import fs from "node:fs";
import path from "node:path";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import {
  FB_SHOP_OG_IMAGE,
  FB_SHOP_PATH,
  FB_SHOP_SEO,
  fbShopUrl,
  type Lang,
} from "./src/pages/facebookShop/seo";
import { BIZ_OG_IMAGE, BIZ_PATH, BIZ_SEO, bizUrl } from "./src/pages/business/seo";

type PrerenderPage = {
  path: Record<Lang, string>;
  seo: typeof FB_SHOP_SEO;
  url: (lang: Lang) => string;
  ogImage: string;
};

const PRERENDER_PAGES: PrerenderPage[] = [
  { path: FB_SHOP_PATH, seo: FB_SHOP_SEO, url: fbShopUrl, ogImage: FB_SHOP_OG_IMAGE },
  { path: BIZ_PATH, seo: BIZ_SEO, url: bizUrl, ogImage: BIZ_OG_IMAGE },
];

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");

function replaceMeta(html: string, attr: "name" | "property", key: string, content: string) {
  const re = new RegExp(`<meta\\s+${attr}="${key}"\\s+content="[^"]*"\\s*/>`);
  return html.replace(re, `<meta ${attr}="${key}" content="${esc(content)}" />`);
}

function renderLangPageHtml(template: string, page: PrerenderPage, lang: Lang): string {
  const seo = page.seo[lang];
  const other: Lang = lang === "vi" ? "en" : "vi";
  let html = template.replace(/<html lang="[^"]*">/, `<html lang="${seo.htmlLang}">`);
  html = html.replace(/<title>[\s\S]*?<\/title>/, `<title>${esc(seo.title)}</title>`);
  html = replaceMeta(html, "name", "description", seo.description);
  html = replaceMeta(html, "property", "og:title", seo.ogTitle);
  html = replaceMeta(html, "property", "og:description", seo.ogDescription);
  html = replaceMeta(html, "property", "og:url", page.url(lang));
  html = replaceMeta(html, "name", "twitter:card", "summary");
  html = replaceMeta(html, "name", "twitter:title", seo.ogTitle);
  html = replaceMeta(html, "name", "twitter:description", seo.ogDescription);
  const head = [
    `<meta property="og:locale" content="${seo.ogLocale}" />`,
    `<meta property="og:locale:alternate" content="${page.seo[other].ogLocale}" />`,
    `<meta property="og:image" content="${page.ogImage}" />`,
    `<link rel="canonical" href="${page.url(lang)}" />`,
    `<link rel="alternate" hreflang="vi" href="${page.url("vi")}" />`,
    `<link rel="alternate" hreflang="en" href="${page.url("en")}" />`,
    `<link rel="alternate" hreflang="x-default" href="${page.url("vi")}" />`,
  ].join("\n    ");
  html = html.replace(/\s*<\/head>/, `\n    ${head}\n  </head>`);
  const links =
    lang === "vi"
      ? `<a href="/shop">Dùng thử miễn phí</a> · <a href="${page.path.en}">English</a> · <a href="/privacy">Chính sách bảo mật</a> · <a href="/terms">Điều khoản</a> · <a href="/data-deletion">Xóa dữ liệu</a>`
      : `<a href="/shop">Try it free</a> · <a href="${page.path.vi}">Tiếng Việt</a> · <a href="/privacy">Privacy Policy</a> · <a href="/terms">Terms</a> · <a href="/data-deletion">Data deletion</a>`;
  html = html.replace(
    /<p class="static-shell" id="static-shell">[\s\S]*?<\/p>/,
    `<p class="static-shell" id="static-shell"><strong>${esc(seo.ogTitle)}</strong> ${esc(seo.ogDescription)} ${links}</p>`
  );
  html = html.replace(
    /<noscript>[\s\S]*?<\/noscript>/,
    `<noscript>
      <div class="layout-wide" style="padding: 2rem 1rem; max-width: 48rem; margin: 0 auto">
        <h1>${esc(seo.ogTitle)}</h1>
        <p>${esc(seo.description)}</p>
        <p>${links}</p>
        <p>AVA Investment Group JSC dba Nana AI · Vietnam enterprise no. 0110137092 · ed@narna.org</p>
      </div>
    </noscript>`
  );
  return html;
}

/** Emits a static copy of index.html with per-language head tags for the Facebook Shop and multichannel business pages. */
function facebookShopPrerender(): Plugin {
  let outDir = "dist";
  return {
    name: "facebook-shop-prerender",
    apply: "build",
    configResolved(config) {
      outDir = path.resolve(config.root, config.build.outDir);
    },
    closeBundle() {
      const template = fs.readFileSync(path.join(outDir, "index.html"), "utf8");
      for (const page of PRERENDER_PAGES) {
        for (const lang of ["vi", "en"] as const) {
          const dir = path.join(outDir, page.path[lang]);
          fs.mkdirSync(dir, { recursive: true });
          fs.writeFileSync(path.join(dir, "index.html"), renderLangPageHtml(template, page, lang));
        }
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), facebookShopPrerender()],
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes("node_modules")) {
            if (id.includes("framer-motion") || id.includes("/motion/") || id.includes("motion-dom") || id.includes("motion-utils")) return "motion";
            if (id.includes("@dnd-kit") || id.includes("@preact/signals")) return "dnd";
            if (id.includes("react-router") || id.includes("react-dom") || id.includes("/react/")) {
              return "react-vendor";
            }
            if (id.includes("qrcode")) return "qrcode";
          }
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/a/": { target: process.env.VITE_PROXY_TARGET || "http://localhost:8000", changeOrigin: true },
      "/v1": { target: process.env.VITE_PROXY_TARGET || "http://localhost:8000", changeOrigin: true },
    },
  },
});
