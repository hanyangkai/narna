const LOGO: Record<string, string> = {
  gmail: "/connections/logos/gmail.png",
  drive: "/connections/logos/drive.png",
  calendar: "/connections/logos/calendar.png",
  docs: "/connections/logos/docs.png",
  sheets: "/connections/logos/sheets.png",
  google_contacts: "/connections/logos/google_contacts.png",
  google_forms: "/connections/logos/google_forms.png",
  outlook: "/connections/logos/outlook.svg",
  onedrive: "/connections/logos/onedrive.svg",
  microsoft_calendar: "/connections/logos/microsoft_calendar.svg",
  teams: "/connections/logos/teams.svg",
  excel: "/connections/logos/excel.svg",
  sharepoint: "/connections/logos/sharepoint.svg",
  microsoft_word: "/connections/logos/microsoft_word.svg",
  slack: "/connections/logos/slack.svg",
  notion: "/connections/logos/notion.svg",
  linear: "/connections/logos/linear.svg",
  asana: "/connections/logos/asana.svg",
  hubspot: "/connections/logos/hubspot.svg",
  salesforce: "/connections/logos/salesforce.svg",
  trello: "/connections/logos/trello.svg",
  shopify: "/connections/logos/shopify.svg",
  woocommerce: "/connections/logos/woocommerce.svg",
  meta: "/connections/logos/facebook.svg",
  messenger: "/connections/logos/messenger.svg",
  instagram: "/connections/logos/instagram.svg",
  threads: "/connections/logos/threads.svg",
  zalo: "/connections/logos/zalo.svg",
  whatsapp: "/connections/logos/whatsapp.svg",
  tiktok: "/connections/logos/tiktok.svg",
  linkedin: "/connections/logos/linkedin.svg",
  x: "/connections/logos/x.svg",
  shopee: "/connections/logos/shopee.svg",
  lazada: "/connections/logos/lazada.png",
  tiktok_shop: "/connections/logos/tiktok.svg",
  amazon: "/connections/logos/amazon.svg",
  pipedrive: "/connections/logos/pipedrive.svg",
  zoho: "/connections/logos/zoho.svg",
  discord: "/connections/logos/discord.svg",
  telegram: "/connections/logos/telegram.svg",
  clickup: "/connections/logos/clickup.svg",
  ga4: "/connections/logos/ga4.png",
  search_console: "/connections/logos/search_console.svg",
  google_ads: "/connections/logos/google_ads.svg",
  meta_ads: "/connections/logos/meta_ads.svg",
  tiktok_ads: "/connections/logos/tiktok.svg",
  linkedin_ads: "/connections/logos/linkedin.svg",
  stripe: "/connections/logos/stripe.svg",
  ghn: "/connections/logos/ghn.png",
  ghtk: "/connections/logos/ghtk.png",
  dhl: "/connections/logos/dhl.svg",
  fedex: "/connections/logos/fedex.svg",
  viettelpost: "/connections/logos/viettelpost.png",
  jt: "/connections/logos/jt.png",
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
