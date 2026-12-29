import type { TranslationKey } from "../../i18n";

export type SocialGroupId = "start" | "overview" | "teach" | "inbox" | "care" | "content" | "affiliate" | "commerce" | "channels";

export type SocialView = {
  tab: string;
  label: TranslationKey;
};

export type SocialGroup = {
  id: SocialGroupId;
  label: TranslationKey;
  home: string;
  views: SocialView[];
};

export const SOCIAL_GROUPS: SocialGroup[] = [
  {
    id: "start",
    label: "social.start",
    home: "start",
    views: [{ tab: "start", label: "social.start" }],
  },
  {
    id: "overview",
    label: "social.overview",
    home: "overview",
    views: [
      { tab: "overview", label: "social.overview" },
      { tab: "billing", label: "social.topup" },
    ],
  },
  {
    id: "teach",
    label: "social.teach",
    home: "knowledge",
    views: [
      { tab: "knowledge", label: "social.knowledge" },
      { tab: "playground", label: "social.tryBot" },
    ],
  },
  {
    id: "inbox",
    label: "social.inbox",
    home: "sc-inbox",
    views: [
      { tab: "sc-inbox", label: "social.inboxUnified" },
      { tab: "comments", label: "social.comments" },
      { tab: "approvals", label: "social.approvals" },
    ],
  },
  {
    id: "care",
    label: "social.care",
    home: "care-rules",
    views: [
      { tab: "care-rules", label: "social.careRules" },
      { tab: "care-menu", label: "social.careMenu" },
      { tab: "care-vouchers", label: "social.careVouchers" },
      { tab: "care-points", label: "social.carePoints" },
      { tab: "care-quick", label: "social.careQuick" },
      { tab: "care-appointments", label: "social.careAppointments" },
      { tab: "care-orders", label: "social.careOrders" },
      { tab: "care-followup", label: "social.careFollowup" },
      { tab: "care-campaigns", label: "social.careCampaigns" },
    ],
  },
  {
    id: "content",
    label: "social.content",
    home: "sc-studio",
    views: [
      { tab: "sc-studio", label: "social.studio" },
      { tab: "videos", label: "social.videos" },
      { tab: "sc-calendar", label: "social.calendar" },
      { tab: "sc-campaigns", label: "social.campaigns" },
      { tab: "ads", label: "social.ads" },
    ],
  },
  {
    id: "affiliate",
    label: "social.affiliate",
    home: "af-today",
    views: [
      { tab: "af-today", label: "social.afToday" },
      { tab: "af-create", label: "social.afCreate" },
      { tab: "af-money", label: "social.afMoney" },
      { tab: "af-connect", label: "social.afConnect" },
    ],
  },
  {
    id: "commerce",
    label: "social.commerce",
    home: "sc-orders",
    views: [
      { tab: "sc-stores", label: "social.stores" },
      { tab: "sc-products", label: "social.products" },
      { tab: "sc-inventory", label: "social.inventory" },
      { tab: "sc-orders", label: "social.orders" },
      { tab: "shipping", label: "social.shipping" },
      { tab: "fulfillment", label: "social.fulfillment" },
      { tab: "sc-customers", label: "social.customers" },
    ],
  },
  {
    id: "channels",
    label: "social.channels",
    home: "channels",
    views: [
      { tab: "sc-accounts", label: "social.accounts" },
      { tab: "channels", label: "social.channelList" },
      { tab: "sc-integrations", label: "social.integrations" },
      { tab: "business", label: "social.performance" },
      { tab: "sc-analytics", label: "social.profit" },
    ],
  },
];

const TAB_TO_GROUP: Record<string, SocialGroupId> = {};
const CANONICAL: Record<string, string> = {
  chat: "overview",
  home: "overview",
  inbox: "sc-inbox",
  affiliate: "af-today",
  social: "sc-studio",
  content: "sc-studio",
  calendar: "sc-calendar",
  stores: "sc-stores",
  products: "sc-products",
  inventory: "sc-inventory",
  orders: "sc-orders",
  customers: "sc-customers",
  accounts: "sc-accounts",
  health: "sc-integrations",
  sales: "business",
  marketing: "business",
  finance: "sc-analytics",
  social_stats: "business",
};

for (const group of SOCIAL_GROUPS) {
  for (const view of group.views) TAB_TO_GROUP[view.tab] = group.id;
}
for (const [from, to] of Object.entries(CANONICAL)) {
  TAB_TO_GROUP[from] = TAB_TO_GROUP[to] || "overview";
}

const REMOVED = new Set([
  "company", "company_mine", "company_build", "company_inspect", "company_command", "company_org", "company_ceo",
  "helpers", "agents", "templates", "skills", "tasks", "command", "automations", "runs", "agent",
  "sc-agents", "sc-command", "faq", "policies", "workspace", "members",
  "audit", "jobs", "data", "security", "addons", "assistant",
]);

export function canonicalSocialTab(raw: string | null | undefined): string {
  const key = (raw || "").trim();
  if (!key || REMOVED.has(key)) return "overview";
  if (CANONICAL[key]) return CANONICAL[key];
  if (TAB_TO_GROUP[key]) return key;
  return "overview";
}

export function socialGroupFor(tab: string): SocialGroup {
  const id = TAB_TO_GROUP[tab] || "overview";
  return SOCIAL_GROUPS.find((group) => group.id === id) || SOCIAL_GROUPS[0];
}
