import { useEffect, useState } from "react";
import { markShopEntry } from "../../shopAccount";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { BRAND } from "../../brand";
import { API_BASE } from "../shop/shopApi";
import { CONTENT } from "./content";
import { featuresForPaymentsState, pricingForPaymentsState, pricingWithLivePlans, type LivePlan } from "./topupCopy";
import {
  DEFAULT_META,
  DEFAULT_SEO,
  FB_SHOP_OG_IMAGE,
  FB_SHOP_PATH,
  FB_SHOP_SEO,
  fbShopUrl,
  type Lang,
} from "./seo";

const MANAGED = "data-fbs-seo";

function setMeta(attr: "name" | "property", key: string, content: string) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${key}"]`);
  if (!el) {
    el = document.createElement("meta");
    el.setAttribute(attr, key);
    el.setAttribute(MANAGED, "1");
    document.head.appendChild(el);
  }
  el.setAttribute("content", content);
}

function useFacebookShopSeo(lang: Lang) {
  useEffect(() => {
    const seo = FB_SHOP_SEO[lang];
    document.documentElement.lang = seo.htmlLang;
    document.title = seo.title;
    setMeta("name", "description", seo.description);
    setMeta("property", "og:title", seo.ogTitle);
    setMeta("property", "og:description", seo.ogDescription);
    setMeta("property", "og:url", fbShopUrl(lang));
    setMeta("property", "og:type", "website");
    setMeta("property", "og:locale", seo.ogLocale);
    setMeta("property", "og:locale:alternate", FB_SHOP_SEO[lang === "vi" ? "en" : "vi"].ogLocale);
    setMeta("property", "og:image", FB_SHOP_OG_IMAGE);
    setMeta("name", "twitter:card", "summary");
    setMeta("name", "twitter:title", seo.ogTitle);
    setMeta("name", "twitter:description", seo.ogDescription);

    document.head
      .querySelectorAll('link[rel="canonical"], link[rel="alternate"][hreflang]')
      .forEach((n) => n.remove());
    const links: [string, string, string?][] = [
      ["canonical", fbShopUrl(lang)],
      ["alternate", fbShopUrl("vi"), "vi"],
      ["alternate", fbShopUrl("en"), "en"],
      ["alternate", fbShopUrl("vi"), "x-default"],
    ];
    for (const [rel, href, hreflang] of links) {
      const l = document.createElement("link");
      l.rel = rel;
      l.href = href;
      if (hreflang) l.hreflang = hreflang;
      l.setAttribute(MANAGED, "1");
      document.head.appendChild(l);
    }

    return () => {
      document.documentElement.lang = "en";
      document.title = DEFAULT_SEO.title;
      for (const [attr, key, content] of DEFAULT_META) setMeta(attr, key, content);
      document.head
        .querySelectorAll(
          'meta[property="og:locale"], meta[property="og:locale:alternate"], meta[property="og:image"]'
        )
        .forEach((n) => n.remove());
      document.head
        .querySelectorAll('link[rel="canonical"], link[rel="alternate"][hreflang]')
        .forEach((n) => n.remove());
    };
  }, [lang]);
}

function LangSwitch({ lang }: { lang: Lang }) {
  const c = CONTENT[lang];
  return (
    <nav className="fbs-lang" aria-label={c.switchLabel}>
      <Link
        to={FB_SHOP_PATH.vi}
        hrefLang="vi"
        lang="vi"
        className={lang === "vi" ? "active" : ""}
        aria-current={lang === "vi" ? "true" : undefined}
      >
        Tiếng Việt
      </Link>
      <Link
        to={FB_SHOP_PATH.en}
        hrefLang="en"
        lang="en"
        className={lang === "en" ? "active" : ""}
        aria-current={lang === "en" ? "true" : undefined}
      >
        English
      </Link>
    </nav>
  );
}

function Page({ lang }: { lang: Lang }) {
  const base = CONTENT[lang];
  const [paymentsOpen, setPaymentsOpen] = useState(false);
  const [livePlans, setLivePlans] = useState<LivePlan[] | null>(null);
  useFacebookShopSeo(lang);

  useEffect(() => {
    let cancelled = false;
    fetch(`${API_BASE}/v1/shop/plans`)
      .then((r) => (r.ok ? r.json() : null))
      .then((body: { payments_open?: boolean; plans?: LivePlan[] } | null) => {
        if (cancelled || !body) return;
        if (body.payments_open) setPaymentsOpen(true);
        if (Array.isArray(body.plans)) setLivePlans(body.plans);
      })
      .catch(() => {
        /* keep paused checkout copy when plans cannot be loaded */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const priced = pricingWithLivePlans(base.pricing, livePlans, lang === "vi");
  const gated = { ...base, pricing: priced };
  const c = {
    ...base,
    features: featuresForPaymentsState(base, paymentsOpen),
    pricing: pricingForPaymentsState(gated, paymentsOpen),
  };

  return (
    <div className="fbs" lang={lang}>
      <div className="fbs-topbar">
        <div className="layout-wide fbs-topbar-inner">
          <p className="fbs-topbar-note">{c.skipNote}</p>
          <ul className="fbs-anchors">
            <li><a href="#tinh-nang">{c.nav.features}</a></li>
            <li><a href="#cach-hoat-dong">{c.nav.how}</a></li>
            <li><a href="#bang-gia">{c.nav.pricing}</a></li>
            <li><a href="#an-toan">{c.nav.trust}</a></li>
            <li><a href="#hoi-dap">{c.nav.faq}</a></li>
          </ul>
          <LangSwitch lang={lang} />
        </div>
      </div>

      <section className="fbs-hero">
        <div className="layout-wide fbs-hero-grid">
          <div className="fbs-hero-copy">
            <p className="fx-status-pill">
              <span className="fx-status-dot" />
              {c.hero.pill}
            </p>
            <h1 className="fbs-h1">
              {c.hero.title}
              <br />
              <span className="fbs-h1-accent">{c.hero.accent}</span>
            </h1>
            <p className="fbs-lede">{c.hero.lede}</p>
            <div className="fbs-cta">
              <Link className="btn btn-primary fbs-btn-lg" to="/shop">
                {c.hero.cta}
              </Link>
              <a className="btn land-btn-ghost fbs-btn-lg" href="#tinh-nang">
                {c.hero.ctaSecondary}
              </a>
            </div>
            <p className="fbs-hero-meta">{c.hero.meta}</p>
          </div>

          <figure className="fbs-demo" aria-label={c.hero.demoLabel}>
            <figcaption className="fbs-demo-label">{c.hero.demoLabel}</figcaption>
            <div className="fbs-chat">
              <p className="fbs-bubble fbs-bubble-customer">{c.hero.demo.customer}</p>
              <p className="fbs-bubble fbs-bubble-bot">
                <span className="fbs-bubble-who">Nana</span>
                {c.hero.demo.bot}
              </p>
              <div className="fbs-order">
                <span className="fbs-order-title">{c.hero.demo.order}</span>
                <span className="fbs-order-badge">{c.hero.demo.orderNote}</span>
              </div>
            </div>
          </figure>
        </div>
      </section>

      <section className="fbs-section" id="tinh-nang">
        <div className="layout-wide">
          <p className="section-label">{c.features.label}</p>
          <h2 className="fbs-h2">{c.features.title}</h2>
          <p className="fbs-sub">{c.features.lede}</p>
          <ul className="fbs-feature-grid">
            {c.features.items.map((f) => (
              <li key={f.title} className="fbs-feature">
                <span className="fbs-feature-icon" aria-hidden>
                  {f.icon}
                </span>
                <h3>{f.title}</h3>
                {f.tag ? <span className="fbs-tag">{f.tag}</span> : null}
                <p>{f.body}</p>
              </li>
            ))}
          </ul>
          <p className="fbs-soon">{c.features.soon}</p>

          <aside className="fbs-safety" aria-labelledby="fbs-safety-title">
            <span className="fbs-safety-icon" aria-hidden>
              🛡️
            </span>
            <div>
              <h3 id="fbs-safety-title">{c.safety.title}</h3>
              <p>{c.safety.body}</p>
              <ul>
                {c.safety.points.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
          </aside>
        </div>
      </section>

      <section className="fbs-section fbs-section-alt" id="cach-hoat-dong">
        <div className="layout-wide">
          <p className="section-label">{c.how.label}</p>
          <h2 className="fbs-h2">{c.how.title}</h2>
          <ol className="fbs-steps">
            {c.how.steps.map((s, i) => (
              <li key={s.title} className="fbs-step">
                <span className="fbs-step-n">{String(i + 1).padStart(2, "0")}</span>
                <h3>{s.title}</h3>
                <p>{s.body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="fbs-section" id="bang-gia">
        <div className="layout-wide">
          <p className="section-label">{c.pricing.label}</p>
          <h2 className="fbs-h2">{c.pricing.title}</h2>
          <p className="fbs-sub">{c.pricing.lede}</p>
          <div className="fbs-plans">
            {c.pricing.plans.map((p) => (
              <article key={p.id} className={`fbs-plan${p.featured ? " fbs-plan-featured" : ""}`}>
                <h3>{p.name}</h3>
                <p className="fbs-plan-price">
                  {p.price}
                  {p.period ? <span>{p.period}</span> : null}
                </p>
                <p className="fbs-plan-replies">{p.replies}</p>
                <ul>
                  {p.perks.map((perk) => (
                    <li key={perk}>{perk}</li>
                  ))}
                </ul>
                <Link to="/shop" className={`btn ${p.featured ? "btn-primary" : "btn-secondary"}`}>
                  {p.cta}
                </Link>
              </article>
            ))}
          </div>
          <ul className="fbs-notes">
            {c.pricing.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      </section>

      <section className="fbs-section fbs-section-alt" id="an-toan">
        <div className="layout-wide">
          <p className="section-label">{c.trust.label}</p>
          <h2 className="fbs-h2">{c.trust.title}</h2>
          <p className="fbs-sub">{c.trust.lede}</p>
          <ul className="fbs-trust-grid">
            {c.trust.items.map((t) => (
              <li key={t.title}>
                <h3>{t.title}</h3>
                <p>{t.body}</p>
              </li>
            ))}
          </ul>
          <div className="fbs-legal">
            <span className="fbs-legal-label">{c.trust.linksLabel}:</span>
            <Link to="/privacy">{c.links.privacy}</Link>
            <Link to="/terms">{c.links.terms}</Link>
            <Link to="/data-deletion">{c.links.deletion}</Link>
            <Link to="/support">{c.links.support}</Link>
          </div>
          <p className="fbs-disclaimer">{c.trust.disclaimer}</p>
        </div>
      </section>

      <section className="fbs-section" id="hoi-dap">
        <div className="layout-wide fbs-faq-wrap">
          <p className="section-label">{c.faq.label}</p>
          <h2 className="fbs-h2">{c.faq.title}</h2>
          <div className="fbs-faq">
            {c.faq.items.map((item, i) => (
              <details key={item.q} open={i === 0}>
                <summary>{item.q}</summary>
                <p>{item.a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      <section className="fbs-final">
        <div className="layout-wide fbs-final-inner">
          <h2>{c.final.title}</h2>
          <p>{c.final.body}</p>
          <Link className="btn btn-primary fbs-btn-lg" to="/shop">
            {c.final.cta}
          </Link>
          <p className="fbs-final-contact">
            <a href={`mailto:${BRAND.contactEmail}`}>{BRAND.contactEmail}</a>
          </p>
        </div>
      </section>
    </div>
  );
}

export function FacebookShopVi() {
  const [params] = useSearchParams();
  markShopEntry();
  if (params.get("lang") === "en") return <Navigate to={FB_SHOP_PATH.en} replace />;
  return <Page lang="vi" />;
}

export function FacebookShopEn() {
  return <Page lang="en" />;
}
