const LOGO: Record<string, string> = {
  gmail: "/provider-logos/gmail.png",
  drive: "/provider-logos/drive.png",
  calendar: "/provider-logos/calendar.png",
  docs: "/provider-logos/docs.png",
  sheets: "/provider-logos/sheets.png",
  google_contacts: "/provider-logos/google_contacts.png",
  google_forms: "/provider-logos/google_forms.png",
  outlook: "/provider-logos/outlook.svg",
  onedrive: "/provider-logos/onedrive.svg",
  microsoft_calendar: "/provider-logos/microsoft_calendar.svg",
  teams: "/provider-logos/teams.svg",
  excel: "/provider-logos/excel.svg",
  sharepoint: "/provider-logos/sharepoint.svg",
  microsoft_word: "/provider-logos/microsoft_word.svg",
  slack: "/provider-logos/slack.svg",
  notion: "/provider-logos/notion.svg",
  linear: "/provider-logos/linear.svg",
  asana: "/provider-logos/asana.svg",
  hubspot: "/provider-logos/hubspot.svg",
  salesforce: "/provider-logos/salesforce.svg",
  trello: "/provider-logos/trello.svg",
  shopify: "/provider-logos/shopify.svg",
  woocommerce: "/provider-logos/woocommerce.svg",
  meta: "/provider-logos/facebook.svg",
  messenger: "/provider-logos/messenger.svg",
  instagram: "/provider-logos/instagram.svg",
  threads: "/provider-logos/threads.svg",
  zalo: "/provider-logos/zalo.svg",
  whatsapp: "/provider-logos/whatsapp.svg",
  tiktok: "/provider-logos/tiktok.svg",
  linkedin: "/provider-logos/linkedin.svg",
  x: "/provider-logos/x.svg",
  shopee: "/provider-logos/shopee.svg",
  lazada: "/provider-logos/lazada.png",
  tiktok_shop: "/provider-logos/tiktok.svg",
  amazon: "/provider-logos/amazon.svg",
  pipedrive: "/provider-logos/pipedrive.svg",
  zoho: "/provider-logos/zoho.svg",
  discord: "/provider-logos/discord.svg",
  telegram: "/provider-logos/telegram.svg",
  clickup: "/provider-logos/clickup.svg",
  ga4: "/provider-logos/ga4.png",
  search_console: "/provider-logos/search_console.svg",
  google_ads: "/provider-logos/google_ads.svg",
  meta_ads: "/provider-logos/meta_ads.svg",
  tiktok_ads: "/provider-logos/tiktok.svg",
  linkedin_ads: "/provider-logos/linkedin.svg",
  stripe: "/provider-logos/stripe.svg",
  ghn: "/provider-logos/ghn.png",
  ghtk: "/provider-logos/ghtk.png",
  dhl: "/provider-logos/dhl.svg",
  fedex: "/provider-logos/fedex.svg",
  viettelpost: "/provider-logos/viettelpost.png",
  jt: "/provider-logos/jt.png",
};

export function ProviderLogo({ id, name }: { id: string; name: string }) {
  const src = LOGO[id];
  if (!src) {
    return <span className="app-connect-mark" aria-hidden="true">{name.slice(0, 2).toUpperCase()}</span>;
  }
  return (
    <span className="app-connect-mark">
      <img src={src} alt="" />
    </span>
  );
}
