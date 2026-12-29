import { useEffect } from "react";
import { markShopEntry } from "../../shopAccount";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import { BRAND } from "../../brand";
import { DEFAULT_META, DEFAULT_SEO, FB_SHOP_PATH } from "../facebookShop/seo";
import Reveal, { RevealItem, RevealStagger } from "../../components/effects/Reveal";
import ShinyText from "../../components/fx/ShinyText";
import SpotlightCard from "../../components/fx/SpotlightCard";
import ChannelHub from "./ChannelHub";
import { BIZ_CONTENT } from "./content";
import { BIZ_OG_IMAGE, BIZ_PATH, BIZ_SEO, bizUrl, type Lang } from "./seo";

/** The cyan light that follows the pointer over a card. */
const GLOW = { theme: "light", spotlightColor: "#00c2d7", intensity: 0.6, borderGlow: 1, proximity: 0 } as const;

const MANAGED = "data-biz-seo";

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

function useBusinessSeo(lang: Lang) {
  useEffect(() => {
    const seo = BIZ_SEO[lang];
    document.documentElement.lang = seo.htmlLang;
    document.title = seo.title;
    setMeta("name", "description", seo.description);
    setMeta("property", "og:title", seo.ogTitle);
    setMeta("property", "og:description", seo.ogDescription);
    setMeta("property", "og:url", bizUrl(lang));
    setMeta("property", "og:type", "website");
    setMeta("property", "og:locale", seo.ogLocale);
    setMeta("property", "og:locale:alternate", BIZ_SEO[lang === "vi" ? "en" : "vi"].ogLocale);
    setMeta("property", "og:image", BIZ_OG_IMAGE);
    setMeta("name", "twitter:card", "summary");
    setMeta("name", "twitter:title", seo.ogTitle);
    setMeta("name", "twitter:description", seo.ogDescription);

    document.head
      .querySelectorAll('link[rel="canonical"], link[rel="alternate"][hreflang]')
      .forEach((n) => n.remove());
    const links: [string, string, string?][] = [
      ["canonical", bizUrl(lang)],
      ["alternate", bizUrl("vi"), "vi"],
      ["alternate", bizUrl("en"), "en"],
      ["alternate", bizUrl("vi"), "x-default"],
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
  const c = BIZ_CONTENT[lang];
  return (
    <nav className="fbs-lang" aria-label={c.switchLabel}>
      <Link
        to={BIZ_PATH.vi}
        hrefLang="vi"
        lang="vi"
        className={lang === "vi" ? "active" : ""}
        aria-current={lang === "vi" ? "true" : undefined}
      >
        Tiếng Việt
      </Link>
      <Link
        to={BIZ_PATH.en}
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
  const c = BIZ_CONTENT[lang];
  useBusinessSeo(lang);
  const fbPath = FB_SHOP_PATH[lang];
  const earlyHref = `mailto:${BRAND.contactEmail}?subject=${encodeURIComponent(c.early.subject)}`;

  return (
    <div className="fbs biz" lang={lang}>
      <div className="fbs-topbar">
        <div className="layout-wide fbs-topbar-inner">
          <p className="fbs-topbar-note">{c.topNote}</p>
          <ul className="fbs-anchors">
            <li><a href="#kenh">{c.nav.channels}</a></li>
            <li><a href="#tro-ly">{c.nav.agent}</a></li>
            <li><a href="#bat-dau">{c.nav.how}</a></li>
            <li><a href="#bang-gia">{c.nav.pricing}</a></li>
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
              <ShinyText className="fbs-h1-accent" color="#22d3ee" shineColor="#ecfeff" speed={2.4} delay={3}>{c.hero.accent}</ShinyText>
            </h1>
            <p className="fbs-lede">{c.hero.lede}</p>
            <div className="fbs-cta">
              <Link className="btn btn-primary fbs-btn-lg" to="/shop">
                {c.hero.cta}
              </Link>
              <a className="btn land-btn-ghost fbs-btn-lg" href="#kenh">
                {c.hero.ctaSecondary}
              </a>
            </div>
            <p className="fbs-hero-meta">{c.hero.meta}</p>
          </div>

          <figure className="fbs-demo" aria-label={c.hero.boardLabel}>
            <figcaption className="fbs-demo-label">{c.hero.boardLabel}</figcaption>
            <RevealStagger as="ul" className="biz-board" stagger={0.14}>
              {c.hero.board.map((row) => (
                <RevealItem as="li" key={row.channel + row.text} className="biz-board-row">
                  <span className="biz-board-channel">{row.channel}</span>
                  <span className="biz-board-text">{row.text}</span>
                  <span className="fbs-order-badge biz-board-state">{row.state}</span>
                </RevealItem>
              ))}
            </RevealStagger>
          </figure>
        </div>
      </section>

      <section className="fbs-section">
        <div className="layout-wide">
          <p className="section-label">{c.problem.label}</p>
          <h2 className="fbs-h2">{c.problem.title}</h2>
          <RevealStagger as="ul" className="fbs-trust-grid">
            {c.problem.items.map((p) => (
              <RevealItem as="li" key={p.title}>
                <h3>{p.title}</h3>
                <p>{p.body}</p>
              </RevealItem>
            ))}
          </RevealStagger>
        </div>
      </section>

      <section className="fbs-section fbs-section-alt" id="kenh">
        <div className="layout-wide">
          <p className="section-label">{c.channels.label}</p>
          <h2 className="fbs-h2">{c.channels.title}</h2>
          <p className="fbs-sub">{c.channels.lede}</p>
          <Reveal><ChannelHub lang={lang} channels={c.channels.items} /></Reveal>
          <ul className="fbs-feature-grid biz-channels">
            {c.channels.items.map((ch) => (
              <li key={ch.key} className="biz-cell"><SpotlightCard {...GLOW} className="fbs-feature biz-channel">
                <div className="biz-channel-head">
                  <h3>{ch.name}</h3>
                  <span className={`biz-status biz-status-${ch.status}`}>{c.statusLabel[ch.status]}</span>
                </div>
                <ul className="biz-does">
                  {ch.does.map((d) => (
                    <li key={d}>{d}</li>
                  ))}
                </ul>
                {ch.limit ? <p className="biz-limit">{ch.limit}</p> : null}
              </SpotlightCard></li>
            ))}
          </ul>
          <p className="fbs-soon">{c.channels.legend}</p>
        </div>
      </section>

      <section className="fbs-section" id="tro-ly">
        <div className="layout-wide">
          <p className="section-label">{c.agent.label}</p>
          <h2 className="fbs-h2">{c.agent.title}</h2>
          <p className="fbs-sub">{c.agent.lede}</p>
          <ul className="fbs-feature-grid">
            {c.agent.items.map((f) => (
              <li key={f.title} className="biz-cell"><SpotlightCard {...GLOW} className="fbs-feature">
                <span className="fbs-feature-icon" aria-hidden>
                  {f.icon}
                </span>
                <h3>{f.title}</h3>
                <p>{f.body}</p>
              </SpotlightCard></li>
            ))}
          </ul>

          <aside className="fbs-safety" aria-labelledby="biz-guard-title">
            <span className="fbs-safety-icon" aria-hidden>
              🛡️
            </span>
            <div>
              <h3 id="biz-guard-title">{c.guardrails.title}</h3>
              <ul>
                {c.guardrails.points.map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
          </aside>
        </div>
      </section>

      <section className="fbs-section fbs-section-alt" id="bat-dau">
        <div className="layout-wide">
          <p className="section-label">{c.how.label}</p>
          <h2 className="fbs-h2">{c.how.title}</h2>
          <RevealStagger as="ol" className="fbs-steps">
            {c.how.steps.map((s, i) => (
              <RevealItem as="li" key={s.title} className="fbs-step">
                <span className="fbs-step-n">{String(i + 1).padStart(2, "0")}</span>
                <h3>{s.title}</h3>
                <p>{s.body}</p>
              </RevealItem>
            ))}
          </RevealStagger>
        </div>
      </section>

      <section className="fbs-section" id="bang-gia">
        <div className="layout-wide">
          <p className="section-label">{c.pricing.label}</p>
          <h2 className="fbs-h2">{c.pricing.title}</h2>
          {c.pricing.body.map((b) => (
            <p key={b} className="fbs-sub">
              {b}
            </p>
          ))}
          <div className="fbs-cta">
            <Link className="btn btn-primary" to="/shop">
              {c.pricing.cta}
            </Link>
            <Link className="btn btn-secondary" to={`${fbPath}#bang-gia`}>
              {c.pricing.fbLink}
            </Link>
          </div>

          <aside className="fbs-safety biz-early" aria-labelledby="biz-early-title">
            <span className="fbs-safety-icon" aria-hidden>
              ✉️
            </span>
            <div>
              <h3 id="biz-early-title">{c.early.title}</h3>
              <p>{c.early.body}</p>
              <a className="btn btn-secondary" href={earlyHref}>
                {c.early.cta}
              </a>
            </div>
          </aside>
        </div>
      </section>

      <section className="fbs-section fbs-section-alt" id="hoi-dap">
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

export function BusinessVi() {
  const [params] = useSearchParams();
  markShopEntry();
  if (params.get("lang") === "en") return <Navigate to={BIZ_PATH.en} replace />;
  return <Page lang="vi" />;
}

export function BusinessEn() {
  return <Page lang="en" />;
}
