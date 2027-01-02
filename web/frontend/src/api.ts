import { en } from "./i18n/en";
import { vi } from "./i18n/vi";

const API_BASE = import.meta.env.VITE_API_URL || "";

export type RunSummary = {
  runId: string;
  agentId: string;
  agentName: string;
  state: string;
  tipHash: string;
  trustScore: number | null;
  eventCount: number;
  updatedAt: string;
  sessionId?: string | null;
  totalGu?: number;
};

export type RunDetail = RunSummary & {
  events: Array<{
    eventId: string;
    eventType: string;
    sequence: number;
    ts: string;
    payload: Record<string, unknown>;
    eventHash?: string;
    sessionId?: string;
    executionUnitId?: string;
  }>;
  proofBundle?: Record<string, unknown> | null;
};

export type SessionSummary = {
  sessionId: string;
  logicalAgentId: string;
  state: string;
  totalGu: number;
  runCount: number;
  createdAt: string;
  closedAt: string | null;
  terminateReason: string | null;
};

export type SessionDetail = SessionSummary & {
  graph: { nodes?: Array<Record<string, unknown>> };
  runs: RunSummary[];
  units: Array<Record<string, unknown>>;
};

export type BillingStatus = {
  plan: string;
  periodStartAt: string;
  eventsInPeriod: number;
  eventsLimit: number | null;
  guInPeriod?: number;
  guLimit?: number | null;
  billingMode: string;
  cryptoMode?: string;
  mockPlanAllowed?: boolean;
  planExpiresAt?: string | null;
  cancelAtPeriodEnd?: boolean;
  billingName?: string | null;
  billingAddress?: string | null;
  billingTaxId?: string | null;
  payAsset?: string | null;
  payNetwork?: string | null;
  lastPaymentAsset?: string | null;
  lastPaymentNetwork?: string | null;
  lastPaymentTx?: string | null;
  adqaChecksInPeriod?: number;
  adqaSoftCap?: number | null;
  adqaHardCap?: number | null;
  agentTurnsInPeriod?: number;
  agentTurnsHardCap?: number | null;
  agentTurnsSoftCap?: number | null;
  seatCount?: number;
  email?: string | null;
  orgName?: string | null;
  isPro?: boolean;
  features?: Record<string, unknown> | null;
};

export type SignupResponse = {
  ok: boolean;
  orgId: number;
  email: string;
  name: string;
  plan: string;
  apiKey: string;
  keyPrefix: string;
  message: string;
  emailSent?: boolean;
};

export type AccountMe = {
  ok: boolean;
  orgId: number;
  email: string | null;
  name: string;
  plan: string;
  createdAt: string | null;
  planExpiresAt: string | null;
  smtpConfigured?: boolean;
  hasPassword?: boolean;
};

export type LoginResponse = {
  ok: boolean;
  apiKey: string;
  email: string | null;
  plan: string;
  name?: string;
  orgId?: number | null;
  message: string;
};

export type SetPasswordResponse = {
  ok: boolean;
  message: string;
};

export type AuthSocialProvider = {
  id: string;
  name: string;
  available: boolean;
};

export type AuthConfig = {
  ok: boolean;
  smtpConfigured: boolean;
  siteUrl: string;
  paymentRail: string;
  proUsd: number;
  socialProviders?: AuthSocialProvider[];
};

export function socialLoginStartUrl(provider: string, next = "/app", product = ""): string {
  const q = new URLSearchParams({ next });
  if (product) q.set("product", product);
  return `${API_BASE}/v1/auth/oauth/${encodeURIComponent(provider)}/start?${q.toString()}`;
}

export type RecoveryResponse = {
  ok: boolean;
  message: string;
  emailSent: boolean;
  smtpConfigured: boolean;
};

export type RecoveryClaimResponse = {
  ok: boolean;
  apiKey: string;
  email: string | null;
  plan: string;
  message: string;
};

export type BillingCryptoNetwork = {
  id: string;
  name: string;
  chainId: number;
  assets: string[];
  rpcConfigured: boolean;
};

export type BillingCryptoConfig = {
  receiverWallet: string;
  cryptoMode: string;
  assets: string[];
  note?: string;
};

export type BillingCryptoCheckoutResponse = {
  ok: boolean;
  url: string;
  mode: string;
  invoiceId: string;
  plan: string;
  asset: string;
  network: string;
  recipientWallet: string;
  expectedAmount: string;
  expiresAt: string;
  qrPayload: string;
  seatCount?: number;
};

export type BillingInvoice = {
  invoiceId: string;
  kind: string;
  plan: string;
  asset: string;
  network: string;
  recipientWallet: string;
  expectedAmount: string;
  status: string;
  txHash: string | null;
  createdAt: string;
  expiresAt: string | null;
  paidAt: string | null;
};

export type BillingCheckoutResponse = {
  ok: boolean;
  url: string;
  mode: string;
};

function authHeaders(apiKey: string): HeadersInit {
  return {
    Authorization: `Bearer ${apiKey}`,
    "Content-Type": "application/json",
  };
}

export async function fetchRuns(apiKey: string): Promise<RunSummary[]> {
  const res = await fetch(`${API_BASE}/v1/runs`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchRun(apiKey: string, runId: string): Promise<RunDetail> {
  const res = await fetch(`${API_BASE}/v1/runs/${runId}`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchSessions(apiKey: string): Promise<SessionSummary[]> {
  const res = await fetch(`${API_BASE}/v1/sessions`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchSession(apiKey: string, sessionId: string): Promise<SessionDetail> {
  const res = await fetch(`${API_BASE}/v1/sessions/${sessionId}`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function purchasePackage(
  apiKey: string,
  packageId: string
): Promise<{
  packageId: string;
  guCharged: number;
  platformCutUsd: number;
  authorCutUsd: number;
  status: string;
  mode: string;
  checkoutUrl?: string | null;
  message: string;
}> {
  const res = await fetch(`${API_BASE}/v1/packages/purchase`, {
    method: "POST",
    headers: authHeaders(apiKey),
    body: JSON.stringify({ packageId }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export type PackageDetail = {
  packageId: string;
  name: string;
  version: string;
  provider: string;
  packageKind: string;
  license: string;
  disclaimer: string;
  packageHash: string;
  spec: Record<string, unknown>;
  priceUsd?: number;
  takeRateBps?: number;
  stars: number;
  downloads: number;
  publishedAt: string;
};

export async function fetchPackage(packageId: string): Promise<PackageDetail> {
  const res = await fetch(`${API_BASE}/v1/packages/${packageId}`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function verifyPackageSession(
  apiKey: string,
  sessionId: string
): Promise<{ packageId: string; status: string; mode: string; guCharged: number; message: string }> {
  const res = await fetch(`${API_BASE}/v1/packages/verify-session`, {
    method: "POST",
    headers: authHeaders(apiKey),
    body: JSON.stringify({ sessionId }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchBillingStatus(apiKey: string): Promise<BillingStatus> {
  const res = await fetch(`${API_BASE}/v1/billing/status`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export type BillingPlan = {
  plan: string;
  displayName: string;
  usd: number;
  eventLimit: number | null;
  agentTurnsHardCap: number | null;
  adqaHardCap: number | null;
  seats: number | null;
};

export async function fetchBillingEntitlements(): Promise<{ ok: boolean; plans: BillingPlan[] }> {
  const res = await fetch(`${API_BASE}/v1/billing/entitlements`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function signupAccount(
  email: string,
  name?: string,
  product?: "shop",
  password?: string,
): Promise<SignupResponse> {
  const res = await fetch(`${API_BASE}/v1/auth/signup`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      email,
      name: name || "",
      product: product || "",
      ...(password ? { password } : {}),
    }),
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text) as { detail?: string };
      throw new Error(j.detail || text);
    } catch (e) {
      if (e instanceof SyntaxError) throw new Error(text);
      throw e;
    }
  }
  return res.json();
}

export async function loginWithPassword(email: string, password: string): Promise<LoginResponse> {
  const res = await fetch(`${API_BASE}/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text) as { detail?: string };
      throw new Error(j.detail || text);
    } catch (e) {
      if (e instanceof SyntaxError) throw new Error(text);
      throw e;
    }
  }
  return res.json();
}

export async function setAccountPassword(apiKey: string, password: string): Promise<SetPasswordResponse> {
  const res = await fetch(`${API_BASE}/v1/auth/set-password`, {
    method: "POST",
    headers: authHeaders(apiKey),
    body: JSON.stringify({ password }),
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text) as { detail?: string };
      throw new Error(j.detail || text);
    } catch (e) {
      if (e instanceof SyntaxError) throw new Error(text);
      throw e;
    }
  }
  return res.json();
}

export async function fetchAccountMe(apiKey: string): Promise<AccountMe> {
  const res = await fetch(`${API_BASE}/v1/auth/me`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  const res = await fetch(`${API_BASE}/v1/auth/config`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function requestRecovery(email: string, product?: "shop"): Promise<RecoveryResponse> {
  const res = await fetch(`${API_BASE}/v1/auth/recovery`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, product: product || "" }),
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text) as { detail?: string };
      throw new Error(j.detail || text);
    } catch {
      throw new Error(text);
    }
  }
  return res.json();
}

export async function claimRecovery(token: string): Promise<RecoveryClaimResponse> {
  const res = await fetch(`${API_BASE}/v1/auth/recovery/claim`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ token }),
  });
  if (!res.ok) {
    const text = await res.text();
    try {
      const j = JSON.parse(text) as { detail?: string };
      throw new Error(j.detail || text);
    } catch {
      throw new Error(text);
    }
  }
  return res.json();
}

export async function fetchCryptoNetworks(): Promise<BillingCryptoNetwork[]> {
  const res = await fetch(`${API_BASE}/v1/billing/crypto/networks`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchCryptoConfig(): Promise<BillingCryptoConfig> {
  const res = await fetch(`${API_BASE}/v1/billing/crypto/config`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchCryptoInvoices(apiKey: string): Promise<BillingInvoice[]> {
  const res = await fetch(`${API_BASE}/v1/billing/crypto/invoices`, {
    headers: authHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function setBillingPlanMock(apiKey: string, plan: string): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/billing/mock/set-plan`, {
    method: "POST",
    headers: authHeaders(apiKey),
    body: JSON.stringify({ plan }),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function cancelBillingPlan(apiKey: string): Promise<BillingStatus> {
  const res = await fetch(`${API_BASE}/v1/billing/cancel`, {
    method: "POST",
    headers: authHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function resumeBillingPlan(apiKey: string): Promise<BillingStatus> {
  const res = await fetch(`${API_BASE}/v1/billing/resume`, {
    method: "POST",
    headers: authHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function saveBillingProfile(
  apiKey: string,
  body: {
    billingName: string;
    billingAddress: string;
    billingTaxId: string;
    payAsset: "usdc" | "usdt";
    payNetwork: string;
  },
): Promise<BillingStatus> {
  const res = await fetch(`${API_BASE}/v1/billing/profile`, {
    method: "PUT",
    headers: authHeaders(apiKey),
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function downloadInvoiceReceipt(apiKey: string, invoiceId: string): Promise<string> {
  const res = await fetch(`${API_BASE}/v1/billing/crypto/invoices/${encodeURIComponent(invoiceId)}/receipt`, {
    headers: { Authorization: `Bearer ${apiKey}` },
  });
  if (!res.ok) throw new Error(await res.text());
  return res.text();
}

export async function checkoutCrypto(
  apiKey: string,
  plan: string,
  asset: "usdc" | "usdt",
  network: string,
  seats?: number
): Promise<BillingCryptoCheckoutResponse> {
  const res = await fetch(`${API_BASE}/v1/billing/crypto/checkout-session`, {
    method: "POST",
    headers: authHeaders(apiKey),
    body: JSON.stringify({
      plan,
      asset,
      network,
      ...(seats != null ? { seats } : {}),
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function checkoutCard(
  _apiKey: string,
  _plan: string
): Promise<BillingCheckoutResponse> {
  throw new Error(
    "Card / Stripe / Paddle checkout removed. Pay with USDC or USDT via /billing.",
  );
}

export type AgentAskResponse = {
  answer: string;
  dqs: number | null;
  guardian: string | null;
  decisionId: string;
  traceId?: string;
  mode?: string;
  verdict?: string;
  modelsUsed: string[];
  sources: Array<{ type: string; name: string }>;
  usage?: { promptTokens?: number; completionTokens?: number };
  latencyMs?: number;
  contextTrimmed?: boolean;
  structuredValid?: boolean | null;
  turnId?: string;
  recommendedMode?: string;
  recommendedReason?: string;
  sessionId: string;
  plan?: string;
  guest?: { remaining?: number; limit?: number; used?: number };
  agentTurnsInPeriod?: number;
  agentTurnsHardCap?: number | null;
  quota?: { message?: string };
  standard?: string;
  toolsUsed?: Array<{ tool: string; args?: Record<string, unknown>; result?: unknown }>;
  skillSaved?: { skillId?: string; name?: string } | null;
  challenge?: string | null;
  mockMode?: boolean;
  hostedFree?: boolean;
  pendingApprovals?: Array<{ approvalId?: string; level?: number; error?: string; detail?: string }>;
  runStatus?: string;
  workflowId?: string;
  artifactId?: string;
  thinkingRequested?: boolean;
  thinkingApplied?: boolean;
  files?: MadeFile[];
  serviceQuote?: QuoteOptions | null;
  formFill?: { url: string; details: string } | null;
  /** The page inside NARNA that this answer made or changed. */
  space?: { id: string; title: string; icon: string } | null;
  spaceProblem?: string;
};

/** A file the answer made. It is built again from the saved text at each download. */
export type MadeFile = { artifactId: string; title: string; format: string; filename: string };

/** An app that anyone with the link can open. "blocked" means it is paused after reports. */
export type SharedApp = { id: string; title: string; url: string; status: "on" | "off" | "blocked"; opens: number; artifactId: string; updatedAt: string; invitedOnly: boolean; role: AccessRole };
export type AccessRole = "owner" | "edit" | "comment" | "view";

export async function listSharedApps(apiKey: string): Promise<SharedApp[]> {
  return (await osJson<{ apps: SharedApp[] }>("/v1/apps", apiKey)).apps;
}

export async function shareApp(body: { artifactId: string; title: string; appId?: string }, apiKey: string): Promise<SharedApp> {
  return (await osJson<{ app: SharedApp }>("/v1/apps", apiKey, { method: "POST", body: JSON.stringify(body) })).app;
}

export type SharedAppRow = { id: number; list: string; data: Record<string, unknown>; at: string; cancelled?: boolean };

export async function appPhoto(appId: string, ref: string, apiKey: string): Promise<Blob> {
  const res = await fetch(`${API_BASE}/v1/apps/${encodeURIComponent(appId)}/photos/${encodeURIComponent(ref.replace(/^photo:/, ""))}`, { headers: askHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.blob();
}

export type SharedAppVersion = { id: number; title: string; at: string };

export async function listAppVersions(appId: string, apiKey: string): Promise<SharedAppVersion[]> {
  return (await osJson<{ versions: SharedAppVersion[] }>(`/v1/apps/${encodeURIComponent(appId)}/versions`, apiKey)).versions;
}

export async function restoreApp(appId: string, version: number, apiKey: string): Promise<SharedApp> {
  return (await osJson<{ app: SharedApp }>(`/v1/apps/${encodeURIComponent(appId)}/restore`, apiKey, { method: "POST", body: JSON.stringify({ version }) })).app;
}

export type SharedAppLinks = {
  shops: Array<{ id: number; name: string }>;
  shopId: number | null;
  sheets: "ready" | "connect" | "reconnect";
  sheetUrl: string;
  sheetError: "" | "not_connected" | "insufficient_scope" | "failed";
  waiting: number;
};

export async function getAppLinks(appId: string, apiKey: string): Promise<SharedAppLinks> {
  return (await osJson<{ links: SharedAppLinks }>(`/v1/apps/${encodeURIComponent(appId)}/links`, apiKey)).links;
}

export async function setAppLinks(appId: string, body: { shopId?: number | null; sheet?: boolean }, apiKey: string): Promise<SharedAppLinks> {
  return (await osJson<{ links: SharedAppLinks }>(`/v1/apps/${encodeURIComponent(appId)}/links`, apiKey, { method: "PUT", body: JSON.stringify(body) })).links;
}

export async function retryAppLinks(appId: string, apiKey: string): Promise<SharedAppLinks> {
  return (await osJson<{ links: SharedAppLinks }>(`/v1/apps/${encodeURIComponent(appId)}/links/retry`, apiKey, { method: "POST" })).links;
}

export async function listAppRows(appId: string, apiKey: string): Promise<{ rows: SharedAppRow[]; total: number }> {
  return osJson(`/v1/apps/${encodeURIComponent(appId)}/rows`, apiKey);
}

export async function removeAppRow(appId: string, rowId: number, apiKey: string): Promise<void> {
  await osJson(`/v1/apps/${encodeURIComponent(appId)}/rows/${rowId}`, apiKey, { method: "DELETE" });
}

export async function appRowsCsv(appId: string, apiKey: string): Promise<Blob> {
  const res = await fetch(`${API_BASE}/v1/apps/${encodeURIComponent(appId)}/rows.csv`, { headers: askHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.blob();
}

export async function setAppInvitedOnly(appId: string, invitedOnly: boolean, apiKey: string): Promise<SharedApp> {
  return (await osJson<{ app: SharedApp }>(`/v1/apps/${encodeURIComponent(appId)}`, apiKey, { method: "PATCH", body: JSON.stringify({ invitedOnly }) })).app;
}

export type AppAi = { on: boolean; facts: string; perDay: number; usedToday: number; asks: boolean };

export async function getAppAi(appId: string, apiKey: string): Promise<AppAi> {
  return (await osJson<{ ai: AppAi }>(`/v1/apps/${encodeURIComponent(appId)}/ai`, apiKey)).ai;
}

export async function setAppAi(appId: string, body: { on: boolean; facts: string; perDay: number }, apiKey: string): Promise<AppAi> {
  return (await osJson<{ ai: AppAi }>(`/v1/apps/${encodeURIComponent(appId)}/ai`, apiKey, { method: "PUT", body: JSON.stringify(body) })).ai;
}

export type AppTemplate = { id: string; title: string; about: string; ask: string };

export async function listAppTemplates(): Promise<AppTemplate[]> {
  return (await osJson<{ templates: AppTemplate[] }>("/v1/app-templates", undefined)).templates;
}

export async function startAppTemplate(id: string, apiKey: string): Promise<string> {
  return (await osJson<{ sessionId: string }>(`/v1/app-templates/${encodeURIComponent(id)}`, apiKey, { method: "POST" })).sessionId;
}

/** Starts a chat that already holds the page of the app. */
export async function changeAppInChat(appId: string, apiKey: string): Promise<string> {
  return (await osJson<{ sessionId: string }>(`/v1/apps/${encodeURIComponent(appId)}/chat`, apiKey, { method: "POST", body: "{}" })).sessionId;
}

/** Lets this browser open an app that is only for invited people. The cookie belongs to the site, not to the API host. */
export async function getAppPass(appId: string, apiKey: string): Promise<void> {
  const res = await fetch(`/a/${encodeURIComponent(appId)}/pass`, { method: "POST", headers: { Authorization: `Bearer ${apiKey}` } });
  if (!res.ok) throw new Error(String(res.status));
}

export type AccessPerson = { id: number; role: AccessRole; label: string; name: string; joined: boolean; expired: boolean };
export type SharedNote = { id: number; author: string; text: string; spot: string; done: boolean; mine: boolean; at: string };
const access = (kind: string, id: string, rest: string) => `/v1/access/${kind}/${encodeURIComponent(id)}/${rest}`;

export async function listPeople(kind: string, id: string, apiKey: string): Promise<AccessPerson[]> {
  return (await osJson<{ people: AccessPerson[] }>(access(kind, id, "people"), apiKey)).people;
}

export async function invitePerson(kind: string, id: string, body: { role: AccessRole; label: string }, apiKey: string): Promise<{ person: AccessPerson; link: string }> {
  return osJson(access(kind, id, "people"), apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function removePerson(kind: string, id: string, person: number, apiKey: string): Promise<void> {
  await osJson(access(kind, id, `people/${person}`), apiKey, { method: "DELETE" });
}

export async function listNotes(kind: string, id: string, apiKey: string): Promise<SharedNote[]> {
  return (await osJson<{ comments: SharedNote[] }>(access(kind, id, "comments"), apiKey)).comments;
}

export async function addNote(kind: string, id: string, body: { text: string; spot: string }, apiKey: string): Promise<void> {
  await osJson(access(kind, id, "comments"), apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function finishNote(kind: string, id: string, note: number, done: boolean, apiKey: string): Promise<void> {
  await osJson(access(kind, id, `comments/${note}`), apiKey, { method: "PATCH", body: JSON.stringify({ done }) });
}

export async function removeNote(kind: string, id: string, note: number, apiKey: string): Promise<void> {
  await osJson(access(kind, id, `comments/${note}`), apiKey, { method: "DELETE" });
}

export type Invite = { kind: string; title: string; role: AccessRole; from: string; used: boolean };

export async function lookAtInvite(token: string): Promise<Invite> {
  return (await osJson<{ invite: Invite }>("/v1/access/invite", undefined, { method: "POST", body: JSON.stringify({ token }) })).invite;
}

export async function acceptInvite(token: string, apiKey: string): Promise<string> {
  return (await osJson<{ path: string }>("/v1/access/accept", apiKey, { method: "POST", body: JSON.stringify({ token }) })).path;
}

export async function switchSharedApp(appId: string, on: boolean, apiKey: string): Promise<SharedApp> {
  return (await osJson<{ app: SharedApp }>(`/v1/apps/${encodeURIComponent(appId)}`, apiKey, { method: "PATCH", body: JSON.stringify({ on }) })).app;
}

export async function deleteAgentSkill(skillId: string, apiKey?: string): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/skills/${encodeURIComponent(skillId)}`, {
    method: "DELETE",
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
}

function deviceId(): string {
  const key = "narna_device_id";
  let id = localStorage.getItem(key);
  if (!id) {
    id = "dev_" + Math.random().toString(36).slice(2) + Date.now().toString(36);
    localStorage.setItem(key, id);
  }
  return id;
}

export async function askNarna(
  message: string,
  opts?: {
    apiKey?: string;
    guestId?: string;
    sessionId?: string;
    challenge?: boolean;
    files?: Array<{ name: string; text: string }>;
    showModels?: boolean;
    stream?: boolean;
    llmProvider?: string;
    llmApiKey?: string;
    llmBaseUrl?: string;
    llmModel?: string;
    mode?: string;
    skillId?: string;
    projectId?: string;
    /** The page inside NARNA that the person has open. */
    spaceId?: string;
  responseFormat?: string;
  thinking?: boolean;
  signal?: AbortSignal;
    onStatus?: (phase: string) => void;
    onTurn?: (turnId: string) => void;
    onToken?: (text: string) => void;
    /** The text shown so far was not the answer. Clear it. */
    onReset?: () => void;
    onStep?: (tool: string) => void;
  }
): Promise<AgentAskResponse> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Narna-Device": deviceId(),
  };
  if (opts?.apiKey) headers.Authorization = `Bearer ${opts.apiKey}`;
  if (opts?.guestId) headers["X-Narna-Guest"] = opts.guestId;
  if (opts?.showModels) headers["X-Narna-Show-Models"] = "1";
  const askPath = opts?.apiKey ? "/v1/agent/ask/stream" : "/v1/guest/ask/stream";
  const payload: Record<string, unknown> = {
    message,
    sessionId: opts?.sessionId,
    challenge: opts?.challenge ?? false,
    files: opts?.files ?? [],
  };
  try {
    payload.timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
  } catch {
    // The server falls back to the workspace time zone.
  }
  if (opts?.mode) payload.mode = opts.mode;
  if (opts?.skillId) payload.skillId = opts.skillId;
  if (opts?.projectId) payload.projectId = opts.projectId;
  if (opts?.spaceId) payload.spaceId = opts.spaceId;
  if (opts?.responseFormat) payload.responseFormat = opts.responseFormat;
  if (opts?.thinking) payload.thinking = true;
  if (opts?.llmProvider) payload.llmProvider = opts.llmProvider;
  if (opts?.llmModel) payload.llmModel = opts.llmModel;
  if (opts?.llmBaseUrl) payload.llmBaseUrl = opts.llmBaseUrl;
  if (opts?.llmApiKey) {
    payload.llmApiKey = opts.llmApiKey;
    if (!payload.llmProvider) payload.llmProvider = "openrouter";
  }

  if (opts?.stream !== false && typeof EventSource === "undefined") {
    // keep POST path below; EventSource can't POST — use fetch stream
  }

  if (opts?.stream !== false) {
    // Once the server has taken the message, asking again would run and charge it twice.
    let accepted = false;
    try {
      const send = () =>
        fetch(`${API_BASE}${askPath}`, {
          method: "POST",
          headers,
          body: JSON.stringify(payload),
          signal: opts?.signal,
        });
      let res = await send();
      for (let tries = 0; tries < RESTART_TRIES && serverIsRestarting(res) && !opts?.signal?.aborted; tries += 1) {
        await new Promise((resolve) => window.setTimeout(resolve, RESTART_WAIT_MS));
        res = await send();
      }
      if (!res.ok && res.status !== 404 && res.status !== 405) {
        accepted = true;
        throw new Error(await res.text());
      }
      if (res.ok && res.body) {
        accepted = true;
        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buf = "";
        let result: AgentAskResponse | null = null;
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buf += decoder.decode(value, { stream: true });
          const parts = buf.split("\n\n");
          buf = parts.pop() || "";
          for (const block of parts) {
            const lines = block.split("\n");
            let event = "message";
            let data = "";
            for (const line of lines) {
              if (line.startsWith("event:")) event = line.slice(6).trim();
              if (line.startsWith("data:")) data += line.slice(5).trim();
            }
            if (event === "status" && data) {
              try {
                const status = JSON.parse(data) as { phase?: string; turnId?: string };
                if (status.phase) opts?.onStatus?.(status.phase);
                if (status.turnId) opts?.onTurn?.(status.turnId);
              } catch {
                // ignore malformed status frames
              }
            }
            if (event === "token" && data) {
              try {
                const token = JSON.parse(data) as { text?: string };
                if (token.text) opts?.onToken?.(token.text);
              } catch {
                // ignore malformed token frames
              }
            }
            if (event === "reset") opts?.onReset?.();
            if (event === "step" && data) {
              try {
                const step = JSON.parse(data) as { tool?: string };
                if (step.tool) opts?.onStep?.(step.tool);
              } catch {
                // ignore malformed step frames
              }
            }
            if (event === "result" && data) {
              result = JSON.parse(data) as AgentAskResponse;
            }
            if (event === "error" && data) {
              const err = JSON.parse(data) as { error?: string | { message?: string } };
              const message = typeof err.error === "string" ? err.error : err.error?.message;
              throw new Error(message || "stream error");
            }
          }
        }
        if (result) return result;
        throw new Error("The connection closed before the answer finished.");
      }
    } catch (err) {
      if (accepted) throw err;
      if (opts?.signal?.aborted || (err instanceof DOMException && err.name === "AbortError")) {
        throw err;
      }
      // fall through to non-stream Ask
    }
  }

  const res = await fetch(`${API_BASE}${opts?.apiKey ? "/v1/agent/ask" : "/v1/guest/ask"}`, {
    method: "POST",
    headers,
    body: JSON.stringify(payload),
    signal: opts?.signal,
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

const RESTART_TRIES = 12;
const RESTART_WAIT_MS = 5000;

/** An update restarts the API for under a minute. The proxy then answers with its own HTML page, and the message has not reached NARNA. */
export function serverIsRestarting(res: { status: number; headers: { get(name: string): string | null } }): boolean {
  return [502, 503].includes(res.status) && (res.headers.get("content-type") || "").includes("text/html");
}

export async function recordAgentOutcome(
  decisionId: string,
  opts: {
    status?: string;
    lesson?: string;
    apiKey?: string;
  }
): Promise<{ ok: boolean }> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    "X-Narna-Device": deviceId(),
  };
  if (opts.apiKey) headers.Authorization = `Bearer ${opts.apiKey}`;
  const res = await fetch(`${API_BASE}/v1/agent/outcome`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      decisionId,
      status: opts.status ?? "success",
      lesson: opts.lesson,
    }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export type AgentSessionSummary = {
  sessionId: string;
  title: string;
  channel?: string;
  createdAt?: string;
  updatedAt?: string;
  messageCount?: number;
  preview?: string;
  archived?: boolean;
  folder?: string;
  shared?: boolean;
  mine?: boolean;
};

export type AgentSessionDetail = {
  sessionId: string;
  title?: string;
  mine?: boolean;
  messages: Array<{
    role: string;
    content: string;
    meta?: Partial<AgentAskResponse>;
    ts?: string;
  }>;
};

export type AgentTemplate = {
  templateId: string;
  name: string;
  category: string;
  summary: string;
  objectives: string[];
  tools: string[];
  successMetrics: string[];
  disclaimer?: string;
};

function askHeaders(apiKey?: string): Record<string, string> {
  const headers: Record<string, string> = { "X-Narna-Device": deviceId() };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  return headers;
}

export async function listAgentSessions(
  apiKey?: string,
  query?: string,
  archived = false
): Promise<AgentSessionSummary[]> {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (archived) params.set("archived", "true");
  const suffix = params.toString() ? `?${params.toString()}` : "";
  const res = await fetch(`${API_BASE}/v1/agent/sessions${suffix}`, {
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.sessions || [];
}

export async function getAgentSession(
  sessionId: string,
  apiKey?: string
): Promise<AgentSessionDetail> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions/${encodeURIComponent(sessionId)}`, {
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.session;
}

export async function createAgentSession(
  apiKey: string,
  body?: { title?: string; channel?: string }
): Promise<AgentSessionDetail> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.session;
}

export async function appendAgentSessionMessage(
  sessionId: string,
  body: { role: "user" | "assistant"; content: string; meta?: Record<string, unknown> },
  apiKey: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions/${encodeURIComponent(sessionId)}/messages`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function fetchAgentSkillMarkdown(skillId: string, apiKey: string): Promise<string> {
  const res = await fetch(`${API_BASE}/v1/agent/skills/${encodeURIComponent(skillId)}/markdown`, {
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return String(data.markdown || "");
}

export async function renameAgentSession(
  sessionId: string,
  title: string,
  apiKey?: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function organizeAgentSession(
  sessionId: string,
  body: { archived?: boolean; folder?: string; shared?: boolean },
  apiKey?: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions/${encodeURIComponent(sessionId)}`, {
    method: "PATCH",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function deleteAgentSession(sessionId: string, apiKey?: string): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/sessions/${encodeURIComponent(sessionId)}`, {
    method: "DELETE",
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function listAgentTemplates(): Promise<AgentTemplate[]> {
  const res = await fetch(`${API_BASE}/v1/agent/templates`);
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.templates || [];
}

export async function installAgentTemplate(
  templateId: string,
  apiKey?: string
): Promise<{ skill: { skillId: string; name: string }; created: boolean }> {
  const res = await fetch(
    `${API_BASE}/v1/agent/templates/${encodeURIComponent(templateId)}/install`,
    { method: "POST", headers: askHeaders(apiKey) }
  );
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export type AgentProject = {
  projectId: string;
  name: string;
  goal: string;
  instructions?: string;
  status: string;
  memory?: Array<{ text?: string } | string>;
  sessionId?: string | null;
  updatedAt?: string;
};

export type DecisionTraceSummary = {
  traceId: string;
  decisionId?: string;
  goal?: string;
  dqs?: number | null;
  createdAt?: string;
};

export async function listAgentProjects(apiKey?: string): Promise<AgentProject[]> {
  const res = await fetch(`${API_BASE}/v1/agent/projects`, { headers: askHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.projects || [];
}

export async function createAgentProject(
  body: { name: string; goal?: string; instructions?: string },
  apiKey?: string
): Promise<AgentProject> {
  const res = await fetch(`${API_BASE}/v1/agent/projects`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.project;
}

export async function updateAgentProject(
  projectId: string,
  body: { status?: string; sessionId?: string; goal?: string; instructions?: string; memory?: Array<{ text: string }> },
  apiKey?: string
): Promise<AgentProject> {
  const res = await fetch(`${API_BASE}/v1/agent/projects/${encodeURIComponent(projectId)}`, {
    method: "PATCH",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.project;
}

export async function createAgentSkill(
  body: { name: string; body: string; description?: string; whenToUse?: string; tags?: string[] },
  apiKey?: string
): Promise<{ skillId: string; name: string }> {
  const res = await fetch(`${API_BASE}/v1/agent/skills`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.skill;
}

export async function listDecisionTraces(apiKey?: string): Promise<DecisionTraceSummary[]> {
  const res = await fetch(`${API_BASE}/v1/decision/traces?limit=12`, { headers: askHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.traces || [];
}

export async function listAgentJobs(apiKey?: string): Promise<
  Array<{ jobId: string; prompt: string; enabled?: boolean; everyMinutes?: number | null; nextRunAt?: string | null }>
> {
  const res = await fetch(`${API_BASE}/v1/agent/jobs`, { headers: askHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.jobs || [];
}

export async function createAgentJob(
  body: { prompt: string; schedule?: string },
  apiKey?: string
): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/jobs`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function deleteAgentJob(jobId: string, apiKey?: string): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/agent/jobs/${encodeURIComponent(jobId)}`, {
    method: "DELETE",
    headers: askHeaders(apiKey),
  });
  if (!res.ok) throw new Error(await res.text());
}

export async function evaluatePolicy(
  permission: string,
  apiKey?: string
): Promise<{ decision?: string; reasons?: string[] }> {
  const res = await fetch(`${API_BASE}/v1/policy/evaluate`, {
    method: "POST",
    headers: { ...askHeaders(apiKey), "Content-Type": "application/json" },
    body: JSON.stringify({ permission, policyRef: "local-default@0.0.0" }),
  });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.decision || {};
}

export async function importAgentSkillMarkdown(markdown: string, apiKey?: string): Promise<{ skillId: string; name: string }> {
  const data = await osJson<{ skill: { skillId: string; name: string } }>("/v1/agent/skills/import-markdown", apiKey, {
    method: "POST",
    body: JSON.stringify({ markdown }),
  });
  return data.skill;
}

export async function importAgentSkillZip(contentBase64: string, apiKey?: string): Promise<Array<{ skillId: string; name: string }>> {
  const data = await osJson<{ skills?: Array<{ skillId: string; name: string }> }>("/v1/agent/skills/import-zip", apiKey, {
    method: "POST",
    body: JSON.stringify({ contentBase64 }),
  });
  return data.skills || [];
}

export type EmployeeRecord = {
  employeeId: string;
  companyId?: string | null;
  departmentId?: string | null;
  skillId?: string;
  legacySkillId?: string;
  profile?: { name?: string; role?: string; instructions?: string };
};

export async function listEmployees(apiKey?: string, companyId?: string): Promise<EmployeeRecord[]> {
  const headers: Record<string, string> = { "X-Narna-Device": deviceId() };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  const query = companyId ? `?companyId=${encodeURIComponent(companyId)}` : "";
  const res = await fetch(`${API_BASE}/v1/employees${query}`, { headers });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.employees || [];
}

export async function listAgentSkills(apiKey?: string): Promise<
  Array<{ skillId: string; name: string; tags?: string[]; description?: string; whenToUse?: string }>
> {
  const headers: Record<string, string> = { "X-Narna-Device": deviceId() };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  const res = await fetch(`${API_BASE}/v1/agent/skills`, { headers });
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.skills || [];
}

export type AgentModelsConfig = {
  ok: boolean;
  byoLlmAllowed: boolean;
  provider: string;
  baseUrl?: string | null;
  apiKeySet: boolean;
  apiKeyPreview?: string | null;
  modelCheap?: string | null;
  modelReason?: string | null;
  modelChallenge?: string | null;
  plan: string;
};

export type AgentModelChoice = {
  id: string;
  provider: string;
  model: string;
  label: string;
  source: "hosted" | "byok";
  live: boolean;
};

export type AgentModelCatalog = {
  ok: boolean;
  models: AgentModelChoice[];
  liveAvailable: boolean;
  mockFallback: boolean;
};

export async function fetchAgentModelCatalog(apiKey: string): Promise<AgentModelCatalog> {
  const res = await fetch(`${API_BASE}/v1/agent/models/catalog`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchGuestModelCatalog(): Promise<AgentModelCatalog> {
  const res = await fetch(`${API_BASE}/v1/guest/models`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export type GuestQuota = {
  ok: boolean;
  plan: string;
  limit: number;
  used: number;
  remaining: number;
  windowHours: number;
};

export async function fetchGuestQuota(guestId: string): Promise<GuestQuota> {
  const res = await fetch(`${API_BASE}/v1/guest/quota`, { headers: { "X-Narna-Guest": guestId } });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchAgentModels(apiKey: string): Promise<AgentModelsConfig> {
  const res = await fetch(`${API_BASE}/v1/agent/models`, { headers: authHeaders(apiKey) });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function saveAgentModels(
  apiKey: string,
  body: {
    provider: string;
    apiKey?: string;
    baseUrl?: string;
    modelCheap?: string;
    modelReason?: string;
    modelChallenge?: string;
  }
): Promise<{ ok: boolean }> {
  const res = await fetch(`${API_BASE}/v1/agent/models`, {
    method: "PUT",
    headers: authHeaders(apiKey),
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function healthCheck(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/v1/health`);
    return res.ok;
  } catch {
    return false;
  }
}

export type DecisionPackageListing = {
  name: string;
  provider: string;
  version: string;
  kind: string;
  industry?: string | null;
  actions?: string[];
};

export type AdqaResult = {
  dqs?: number;
  attributes?: Record<string, number>;
  guardian?: string;
  constitution?: Record<string, string>;
  lessonsUsed?: unknown[];
  learningPrior?: Record<string, unknown> | null;
  decisionMemoryId?: string;
  standard?: string;
};

export type DecisionResult = {
  decision: string;
  recommendation?: string;
  action: string;
  riskScore?: number;
  riskBand?: string;
  reasons?: string[];
  requiredApprovals?: string[];
  evidence?: string[];
  context?: Record<string, unknown>;
  adqa?: AdqaResult;
  packageId?: string;
  provider?: string;
  evaluatedAt?: string;
};

export async function fetchDecisionPackages(
  industry?: string
): Promise<DecisionPackageListing[]> {
  const q = industry ? `?industry=${encodeURIComponent(industry)}` : "";
  const res = await fetch(`${API_BASE}/v1/dmarket/packages${q}`);
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.packages || [];
}

export async function evaluateDecision(body: {
  action: string;
  provider?: string;
  evidencePresent?: string[];
  context?: Record<string, unknown>;
  question?: string;
}): Promise<{ ok: boolean; result: DecisionResult }> {
  const res = await fetch(`${API_BASE}/v1/decision/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function checkAdqa(body: {
  action: string;
  provider?: string;
  evidencePresent?: string[];
  context?: Record<string, unknown>;
}): Promise<{ ok: boolean; adqa: AdqaResult; decisionResult: DecisionResult }> {
  const res = await fetch(`${API_BASE}/v1/adqa/check`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchGuardianStatus(): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/v1/guardian/status`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function evaluateCapability(capability: string, agentId?: string) {
  const res = await fetch(`${API_BASE}/v1/capability/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ capability, agentId, profile: "guardian" }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function evaluateConstitution(action: string) {
  const res = await fetch(`${API_BASE}/v1/guardian/constitution/evaluate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ action }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchJurisdictions(): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/v1/guardian/jurisdictions`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchIsolationPartners(): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/v1/guardian/isolation/partners`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function certifyIsolationPartner(partner: string, attested = false) {
  const res = await fetch(`${API_BASE}/v1/guardian/isolation/certify`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ partner, attested }),
  });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

export async function fetchPartnerCerts(): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/v1/guardian/isolation/certs`);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

/** The browser says "Failed to fetch" in English when no answer came. People get a sentence they can act on. */
async function fetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  try {
    return await globalThis.fetch(input, init);
  } catch (error) {
    if (!(error instanceof TypeError)) throw error;
    throw new Error(document.documentElement.lang === "en" ? en["app.offline"] : vi["app.offline"]);
  }
}

/** The server asked for a pause. retryAfterMs says how long. */
export class RateLimitError extends Error {
  retryAfterMs: number;

  constructor(retryAfterMs: number) {
    super("Quá nhiều yêu cầu. Thử lại sau một phút.");
    this.retryAfterMs = retryAfterMs;
  }
}

async function osJson<T>(path: string, apiKey: string | undefined, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = { ...askHeaders(apiKey), ...(init?.headers as Record<string, string> | undefined) };
  if (init?.body && !headers["Content-Type"]) headers["Content-Type"] = "application/json";
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    const detail = await res.text();
    if (res.status === 429 || detail.includes("rate_limited")) {
      throw new RateLimitError((Number(res.headers.get("Retry-After")) || 60) * 1000);
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export type AgentTask = {
  taskId: string;
  title: string;
  detail?: string;
  status: string;
  projectId?: string | null;
  priority?: string;
  dueAt?: string | null;
  assignee?: string | null;
  comments?: Array<{ author: string; text: string }>;
  dependsOn?: string[];
  attachments?: string[];
};

export async function listAgentTasks(apiKey?: string): Promise<AgentTask[]> {
  const data = await osJson<{ tasks?: AgentTask[] }>("/v1/agent/tasks", apiKey);
  return data.tasks || [];
}

export async function createAgentTask(
  body: { title: string; detail?: string; priority?: string; dueAt?: string; dependsOn?: string[]; assignee?: string },
  apiKey?: string
): Promise<AgentTask> {
  const data = await osJson<{ task: AgentTask }>("/v1/agent/tasks", apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
  return data.task;
}

export async function updateAgentTask(
  taskId: string,
  body: { status?: string; title?: string; detail?: string; assignee?: string; priority?: string; dueAt?: string },
  apiKey?: string,
): Promise<void> {
  await osJson(`/v1/agent/tasks/${encodeURIComponent(taskId)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function listApprovals(apiKey?: string): Promise<Array<{ approvalId: string; tool: string; status: string; reason?: string; level?: number; adqa?: { dqs?: number }; intendedOutcome?: string; riskLevel?: string; expectedImpact?: string; reversibility?: string; requestingAgent?: string; evidence?: string[] }>> {
  const data = await osJson<{ approvals?: Array<{ approvalId: string; tool: string; status: string; reason?: string; level?: number; adqa?: { dqs?: number } }> }>(
    "/v1/agent/approvals?status=pending",
    apiKey
  );
  return data.approvals || [];
}

export type ApprovalDecision = {
  ok?: boolean;
  ask?: { answer?: string; pendingApprovals?: Array<{ approvalId?: string; level?: number; error?: string; detail?: string }>; runStatus?: string };
  run?: { answer?: string; status?: string };
};

export async function decideApproval(approvalId: string, decision: "approve" | "deny", apiKey?: string): Promise<ApprovalDecision> {
  return osJson(`/v1/agent/approvals/${encodeURIComponent(approvalId)}/${decision}`, apiKey, { method: "POST" });
}

export async function listKnowledgeDocs(
  apiKey?: string,
  q?: string
): Promise<Array<{ docId: string; title: string; snippet?: string; embeddingMode?: string }>> {
  const query = q ? `?q=${encodeURIComponent(q)}` : "";
  const data = await osJson<{
    documents?: Array<{ docId: string; title: string; snippet?: string; embeddingMode?: string }>;
    embeddingMode?: string;
  }>(`/v1/agent/knowledge/documents${query}`, apiKey);
  const documents = data.documents || [];
  if (data.embeddingMode && documents[0]) documents[0] = { ...documents[0], embeddingMode: data.embeddingMode };
  return documents;
}

export async function ingestKnowledgeDoc(
  body: { title: string; text: string; visibility?: string; departmentId?: string },
  apiKey?: string
): Promise<void> {
  await osJson("/v1/agent/knowledge/documents", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function uploadKnowledgeFile(
  body: { filename: string; text?: string; contentBase64?: string; visibility?: string; departmentId?: string },
  apiKey?: string
): Promise<void> {
  await osJson("/v1/agent/knowledge/upload", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function deleteKnowledgeDoc(docId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/knowledge/documents/${encodeURIComponent(docId)}`, apiKey, { method: "DELETE" });
}

export async function listDepartments(apiKey?: string): Promise<Array<{ departmentId: string; name: string }>> {
  const data = await osJson<{ departments?: Array<{ departmentId: string; name: string }> }>("/v1/agent/departments", apiKey);
  return data.departments || [];
}

export async function createDepartment(name: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/departments", apiKey, { method: "POST", body: JSON.stringify({ name }) });
}

export type WorkflowNode = {
  nodeId?: string;
  type: "trigger" | "action" | "condition" | "approval" | "task";
  title: string;
  prompt: string;
  schedule?: string;
  contains?: string;
  event?: string;
  timezone?: string;
  place?: string;
  latitude?: number | null;
  longitude?: number | null;
  radiusMeters?: number | null;
  next?: string;
  otherwise?: string;
  /** A step that reads the shop's own records. The server fills it in. */
  shopData?: string | null;
};

export type ShopRoutine = {
  id: string;
  schedule: string;
  timezone: string;
  nodes: WorkflowNode[];
  workflowId?: string | null;
};

export async function listShopRoutines(apiKey: string): Promise<ShopRoutine[]> {
  const data = await osJson<{ routines?: ShopRoutine[] }>("/v1/shop-routines", apiKey);
  return data.routines || [];
}

export async function tryShopRoutine(routineId: string, apiKey: string): Promise<string> {
  const data = await osJson<{ text: string }>(`/v1/shop-routines/${encodeURIComponent(routineId)}/try`, apiKey, { method: "POST" });
  return data.text;
}

export type WorkflowRecord = {
  workflowId: string;
  name: string;
  status?: string;
  nodes?: WorkflowNode[];
  timezone?: string;
  eventName?: string;
  nextRunAt?: string;
  scheduleJobId?: string;
  paused?: boolean;
  companyId?: string | null;
  sessionId?: string | null;
  sources?: string;
  boundaries?: string;
  locationPlace?: string;
  location?: { place?: string; latitude?: number | null; longitude?: number | null; radiusMeters?: number | null };
  pendingApprovalId?: string | null;
  runs?: Array<{
    runId: string;
    status?: string;
    finishedAt?: string;
    outputs?: Array<{ title?: string; type?: string; answer?: string; error?: string; blockedReason?: string | null }>;
  }>;
};

export async function listWorkflows(apiKey?: string, companyId?: string): Promise<WorkflowRecord[]> {
  const query = companyId ? `?companyId=${encodeURIComponent(companyId)}` : "";
  const data = await osJson<{ workflows?: WorkflowRecord[] }>(`/v1/agent/workflows${query}`, apiKey);
  return data.workflows || [];
}

export async function createWorkflow(
  body: { name: string; steps?: Array<{ title?: string; prompt: string }>; nodes?: WorkflowNode[]; edges?: Array<{ from: string; to: string; when?: string }>; companyId?: string; sources?: string; boundaries?: string },
  apiKey?: string
): Promise<{ workflowId: string }> {
  const data = await osJson<{ workflow: { workflowId: string } }>("/v1/agent/workflows", apiKey, { method: "POST", body: JSON.stringify(body) });
  return data.workflow;
}

export async function updateWorkflow(
  workflowId: string,
  body: { name?: string; nodes?: WorkflowNode[]; edges?: Array<{ from: string; to: string; when?: string }>; paused?: boolean; sources?: string; boundaries?: string },
  apiKey?: string
): Promise<void> {
  await osJson(`/v1/agent/workflows/${encodeURIComponent(workflowId)}`, apiKey, { method: "PATCH", body: JSON.stringify(body) });
}

export async function deleteWorkflow(workflowId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/workflows/${encodeURIComponent(workflowId)}`, apiKey, { method: "DELETE" });
}

export async function arriveWorkflow(workflowId: string, apiKey?: string): Promise<WorkflowRecord> {
  const data = await osJson<{ workflow: WorkflowRecord }>(`/v1/agent/workflows/${encodeURIComponent(workflowId)}/arrive`, apiKey, { method: "POST" });
  return data.workflow;
}

export async function runWorkflow(workflowId: string, apiKey?: string): Promise<WorkflowRecord> {
  const data = await osJson<{ workflow: WorkflowRecord }>(`/v1/agent/workflows/${encodeURIComponent(workflowId)}/run`, apiKey, { method: "POST" });
  return data.workflow;
}

export async function listArtifacts(apiKey?: string): Promise<Array<{ artifactId: string; title: string; kind?: string; sessionId?: string | null; projectId?: string | null }>> {
  const data = await osJson<{ artifacts?: Array<{ artifactId: string; title: string; sessionId?: string | null; projectId?: string | null }> }>("/v1/agent/artifacts", apiKey);
  return data.artifacts || [];
}

export async function saveArtifact(
  body: { title: string; text: string; kind?: string },
  apiKey?: string
): Promise<{ artifactId: string; title: string; text: string; kind?: string }> {
  const data = await osJson<{ artifact: { artifactId: string; title: string; text: string; kind?: string } }>(
    "/v1/agent/artifacts",
    apiKey,
    { method: "POST", body: JSON.stringify(body) }
  );
  return data.artifact;
}

export async function exportArtifactFile(
  artifactId: string,
  format: string,
  apiKey?: string
): Promise<{ blob: Blob; filename: string }> {
  const headers: Record<string, string> = { "X-Narna-Device": deviceId() };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  const res = await fetch(
    `${API_BASE}/v1/agent/artifacts/${encodeURIComponent(artifactId)}/export?format=${encodeURIComponent(format)}`,
    { headers }
  );
  if (!res.ok) throw new Error(await res.text());
  const disposition = res.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || `artifact.${format}`;
  return { blob: await res.blob(), filename };
}

export async function fetchMarketplace(apiKey?: string): Promise<Array<{ id: string; name: string; ready: boolean; status: string }>> {
  const data = await osJson<{ connectors?: Array<{ id: string; name: string; ready: boolean; status: string }> }>(
    "/v1/agent/marketplace",
    apiKey
  );
  return data.connectors || [];
}

export async function fetchAgentControl(apiKey?: string): Promise<{
  agents: Array<{
    skillId: string;
    name: string;
    paused?: boolean;
    disabled?: boolean;
    assignedTasks?: number;
    completedTasks?: number;
    failedTasks?: number;
    successRate?: number | null;
    promptTokens?: number;
    estimatedUsd?: number;
    currentExecution?: string | null;
  }>;
  jobs: Array<{ jobId: string; prompt?: string; lastStatus?: string }>;
}> {
  return osJson("/v1/agent/control", apiKey);
}

export async function updateAgentControl(
  skillId: string,
  body: { paused?: boolean; disabled?: boolean },
  apiKey?: string
): Promise<void> {
  await osJson(`/v1/agent/control/${encodeURIComponent(skillId)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function fetchEvaluations(apiKey?: string): Promise<{
  count: number;
  averageDqs: number | null;
  taskCompletionRate?: number | null;
  humanInterventionRate?: number | null;
  costPerTask?: number | null;
  averageLatencyMs?: number | null;
  userFeedback?: { helpful?: number; notHelpful?: number; rated?: number };
  verifiedOutcomes?: number;
}> {
  return osJson("/v1/agent/evaluations", apiKey);
}

export async function fetchPins(apiKey?: string): Promise<{ agents: string[]; projects: string[] }> {
  const data = await osJson<{ pins: { agents: string[]; projects: string[] } }>("/v1/agent/pins", apiKey);
  return data.pins;
}

export async function savePins(
  pins: { agents?: string[]; projects?: string[] },
  apiKey?: string
): Promise<{ agents: string[]; projects: string[] }> {
  const data = await osJson<{ pins: { agents: string[]; projects: string[] } }>("/v1/agent/pins", apiKey, {
    method: "PUT",
    body: JSON.stringify(pins),
  });
  return data.pins;
}

export async function fetchSecurity(apiKey?: string): Promise<{ encryptionAtRest: boolean; encryptionNote: string }> {
  return osJson("/v1/agent/security", apiKey);
}

export async function fetchAudit(apiKey?: string): Promise<{
  events: Array<{ eventId: string; kind: string; eventHash?: string; ts?: string; payload?: Record<string, unknown> }>;
  verify: { ok: boolean; count: number };
}> {
  return osJson("/v1/agent/audit", apiKey);
}

export async function fetchMembers(apiKey?: string): Promise<{
  principal: string;
  actor: { principal: string; role: string; name?: string };
  members: Array<{ principal: string; name: string; role: string }>;
  permissions: string[];
}> {
  return osJson("/v1/agent/members", apiKey);
}

export async function createMemberInvite(role: string, apiKey?: string): Promise<{ token: string; role: string; expiresAt?: string }> {
  const data = await osJson<{ invite: { token: string; role: string; expiresAt?: string } }>("/v1/agent/members/invites", apiKey, {
    method: "POST",
    body: JSON.stringify({ role }),
  });
  return data.invite;
}

export async function joinOrganization(token: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/members/join", apiKey, { method: "POST", body: JSON.stringify({ token }) });
}

export async function updateMemberRole(principal: string, role: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/members/${encodeURIComponent(principal)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify({ role }),
  });
}

export async function draftAgent(description: string, apiKey?: string): Promise<Record<string, unknown>> {
  const data = await osJson<{ spec: Record<string, unknown> }>("/v1/agent/builder/draft", apiKey, {
    method: "POST",
    body: JSON.stringify({ description }),
  });
  return data.spec;
}

export async function createBuiltAgent(
  body: { description: string; spec?: Record<string, unknown> },
  apiKey?: string
): Promise<{ skill: { skillId: string; name: string } }> {
  return osJson("/v1/agent/builder", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function duplicateAgent(skillId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/builder/${encodeURIComponent(skillId)}/duplicate`, apiKey, { method: "POST" });
}

export async function fetchCosts(apiKey?: string): Promise<{
  count: number;
  estimatedUsd: number;
  actualUsd: number | null;
  actualAvailable: boolean;
  promptTokens: number;
  completionTokens: number;
  monthUsd: number;
}> {
  return osJson("/v1/agent/costs", apiKey);
}

export async function fetchCommandCenter(apiKey?: string): Promise<{
  openTasks: Array<{ taskId: string; title: string; status: string }>;
  alerts: Array<{ kind: string; text: string }>;
  costs: { estimatedUsd: number; count: number };
  layout?: { widgets?: string[] };
  goals?: Array<{ goalId: string; title: string; target?: string; kpi?: string }>;
  notifications?: Array<{ notificationId: string; text: string }>;
  upcomingDeadlines?: Array<{ taskId: string; title: string; dueAt?: string }>;
  overdueTasks?: Array<{ taskId: string; title: string; dueAt?: string }>;
}> {
  return osJson("/v1/agent/command-center", apiKey);
}

export async function saveCommandLayout(widgets: string[], apiKey?: string): Promise<void> {
  await osJson("/v1/agent/command-center", apiKey, { method: "PUT", body: JSON.stringify({ widgets }) });
}

export async function createGoal(body: { title: string; target?: string; kpi?: string }, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/goals", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export type WorkspaceGoal = { goalId: string; title: string; target?: string; kpi?: string; status?: string; progress?: string; companyId?: string; updatedFrom?: string };

export async function listGoals(apiKey?: string): Promise<WorkspaceGoal[]> {
  const data = await osJson<{ goals?: WorkspaceGoal[] }>("/v1/agent/goals", apiKey);
  return data.goals || [];
}

export async function updateGoal(goalId: string, body: { status?: string; progress?: string }, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/goals/${encodeURIComponent(goalId)}`, apiKey, { method: "PATCH", body: JSON.stringify(body) });
}

export async function cancelWorkforce(runId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/workforce/${encodeURIComponent(runId)}/cancel`, apiKey, { method: "POST" });
}

export async function cancelAskTurn(turnId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/ask/turns/${encodeURIComponent(turnId)}/cancel`, apiKey, { method: "POST" });
}

export async function attachAgentTask(taskId: string, docId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/tasks/${encodeURIComponent(taskId)}/attachments`, apiKey, {
    method: "POST",
    body: JSON.stringify({ docId }),
  });
}

export async function fetchArtifact(artifactId: string, apiKey?: string): Promise<{ artifactId: string; title: string; text: string }> {
  const data = await osJson<{ artifact: { artifactId: string; title: string; text: string } }>(
    `/v1/agent/artifacts/${encodeURIComponent(artifactId)}`,
    apiKey
  );
  return data.artifact;
}

export async function backupWorkspace(apiKey?: string): Promise<{ file: string }> {
  return osJson("/v1/agent/backup", apiKey, { method: "POST" });
}

export async function applyRetention(days: number, apiKey?: string): Promise<{ retention: { days: number; removed: number } }> {
  return osJson("/v1/agent/retention", apiKey, { method: "POST", body: JSON.stringify({ days }) });
}

export async function recommendAskModel(message: string, apiKey?: string): Promise<{ mode: string; reason: string }> {
  return osJson("/v1/agent/model-recommend", apiKey, { method: "POST", body: JSON.stringify({ message }) });
}

export async function connectIntegration(connectorId: string, apiKey?: string): Promise<{ ready: boolean; detail?: string; authorizeUrl?: string; missing?: string[] }> {
  return osJson(`/v1/agent/integrations/${encodeURIComponent(connectorId)}/connect`, apiKey);
}

export async function runWorkforce(objective: string, apiKey?: string): Promise<{ runId: string; status: string; reportArtifactId?: string; progress?: Array<{ text: string }> }> {
  const data = await osJson<{ run: { runId: string; status: string; reportArtifactId?: string; progress?: Array<{ text: string }> } }>("/v1/agent/workforce", apiKey, {
    method: "POST",
    body: JSON.stringify({ objective, background: true }),
  });
  return data.run;
}

export async function fetchWorkforce(runId: string, apiKey?: string): Promise<{
  runId: string;
  status: string;
  reportArtifactId?: string;
  progress?: Array<{ text: string }>;
  outputs?: Array<{ role?: string; title?: string; answer?: string }>;
}> {
  const data = await osJson<{ run: {
    runId: string;
    status: string;
    reportArtifactId?: string;
    progress?: Array<{ text: string }>;
    outputs?: Array<{ role?: string; title?: string; answer?: string }>;
  } }>(
    `/v1/agent/workforce/${encodeURIComponent(runId)}`,
    apiKey
  );
  return data.run;
}

export async function commentAgentTask(taskId: string, text: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/tasks/${encodeURIComponent(taskId)}/comments`, apiKey, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
}

export async function ingestKnowledgeUrl(url: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/knowledge/url", apiKey, { method: "POST", body: JSON.stringify({ url }) });
}

export async function listScopedMemory(apiKey?: string, q?: string): Promise<Array<{ memoryId: string; category: string; text: string }>> {
  const query = q ? `?q=${encodeURIComponent(q)}` : "";
  const data = await osJson<{ memories?: Array<{ memoryId: string; category: string; text: string }> }>(
    `/v1/agent/memory${query}`,
    apiKey
  );
  return data.memories || [];
}

export async function saveScopedMemory(
  body: { category: string; text: string; visibility?: string },
  apiKey?: string
): Promise<void> {
  await osJson("/v1/agent/memory", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function updateScopedMemory(memoryId: string, text: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/memory/${encodeURIComponent(memoryId)}`, apiKey, { method: "PATCH", body: JSON.stringify({ text }) });
}

export async function forgetScopedMemory(memoryId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/memory/${encodeURIComponent(memoryId)}`, apiKey, { method: "DELETE" });
}

export type BrowserWatch = { open: boolean; url: string; title: string; text?: string; image?: string; width?: number; height?: number; takeover?: boolean };

export async function watchBrowser(apiKey?: string): Promise<BrowserWatch> {
  return osJson("/v1/agent/browser", apiKey);
}

export async function takeoverBrowser(apiKey: string, active: boolean): Promise<BrowserWatch> {
  return osJson("/v1/agent/browser/takeover", apiKey, { method: "POST", body: JSON.stringify({ active }) });
}

export async function actBrowser(apiKey: string, body: { action: "click" | "type" | "navigate"; x?: number; y?: number; text?: string; url?: string }): Promise<BrowserWatch> {
  return osJson("/v1/agent/browser/act", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function runShopReview(apiKey: string): Promise<{ report: { text: string; available?: boolean }; artifact?: { artifactId?: string } }> {
  return osJson("/v1/agent/shop-review", apiKey, { method: "POST", body: "{}" });
}

export type OwnerChannels = {
  telegramConfigured: boolean;
  telegramMissing?: string[];
  whatsappConfigured: boolean;
  whatsappMissing?: string[];
  zaloConnected: boolean;
  zaloName: string;
  zaloMissing?: string[];
  bound?: Record<string, string>;
};

export async function bindOwnerChannel(apiKey: string, channel: "telegram" | "whatsapp"): Promise<{ code: string; instruction: string; expiresAt: string }> {
  return osJson("/v1/agent/owner-channels/bind", apiKey, { method: "POST", body: JSON.stringify({ channel }) });
}

export async function loadOwnerChannels(apiKey?: string): Promise<OwnerChannels> {
  return osJson("/v1/agent/owner-channels", apiKey);
}

export async function createProductImage(prompt: string, apiKey?: string): Promise<{ text: string; images: string[] }> {
  return osJson("/v1/agent/image", apiKey, { method: "POST", body: JSON.stringify({ prompt }) });
}

export type NetworkShareKind = "schedule" | "question";

export type NetworkConnection = { connectionId: string; peerLabel: string; rule: string; status: string; autoShare?: NetworkShareKind[] };

export async function listNetwork(apiKey?: string): Promise<{ connections: NetworkConnection[]; note: string }> {
  return osJson("/v1/agent/network", apiKey);
}

export async function createNetworkInvite(apiKey?: string): Promise<{ token: string; expiresAt: string }> {
  return osJson("/v1/agent/network/invites", apiKey, { method: "POST", body: "{}" });
}

export async function acceptNetworkInvite(token: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/network/accept", apiKey, { method: "POST", body: JSON.stringify({ token }) });
}

export async function saveNetworkRule(connectionId: string, rule: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/network/${encodeURIComponent(connectionId)}/rule`, apiKey, { method: "PUT", body: JSON.stringify({ rule }) });
}

export async function saveNetworkAutoShare(connectionId: string, kinds: NetworkShareKind[], apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/network/${encodeURIComponent(connectionId)}/auto-share`, apiKey, { method: "PUT", body: JSON.stringify({ kinds }) });
}

export async function endNetworkConnection(connectionId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/network/${encodeURIComponent(connectionId)}/end`, apiKey, { method: "POST", body: "{}" });
}

export type NetworkMessage = { messageId: string; text: string; status: string; reason?: string; reasonCode?: string; fromWorkspace: string; mine?: boolean; repliedBy?: string | null; replyId?: string | null };

export async function listNetworkMessages(connectionId: string, apiKey?: string): Promise<NetworkMessage[]> {
  const data = await osJson<{ messages?: NetworkMessage[] }>(`/v1/agent/network/${encodeURIComponent(connectionId)}/messages`, apiKey);
  return data.messages || [];
}

export async function proposeNetworkMessage(connectionId: string, text: string, apiKey?: string): Promise<NetworkMessage> {
  const data = await osJson<{ message: NetworkMessage }>(`/v1/agent/network/${encodeURIComponent(connectionId)}/messages`, apiKey, {
    method: "POST",
    body: JSON.stringify({ text }),
  });
  return data.message;
}

export async function coordinateNetwork(connectionId: string, text: string, apiKey?: string): Promise<{ draft: string; message: NetworkMessage }> {
  return osJson(`/v1/agent/network/${encodeURIComponent(connectionId)}/coordinate`, apiKey, { method: "POST", body: JSON.stringify({ text }) });
}

export async function replyNetwork(connectionId: string, messageId: string, apiKey?: string): Promise<{ draft: string; message: NetworkMessage }> {
  return osJson(`/v1/agent/network/${encodeURIComponent(connectionId)}/reply`, apiKey, { method: "POST", body: JSON.stringify({ messageId }) });
}

export async function saveNetworkAvailability(text: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/network/availability", apiKey, { method: "PUT", body: JSON.stringify({ text }) });
}

export async function loadNetworkAvailability(apiKey?: string): Promise<string> {
  const data = await osJson<{ availability?: string }>("/v1/agent/network/availability", apiKey);
  return data.availability || "";
}

export async function decideNetworkMessage(messageId: string, approve: boolean, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/network/messages/${encodeURIComponent(messageId)}/decide`, apiKey, {
    method: "POST",
    body: JSON.stringify({ approve }),
  });
}

export async function draftWorkflow(description: string, apiKey?: string): Promise<{ name: string; nodes: WorkflowNode[]; sources?: string; boundaries?: string }> {
  const data = await osJson<{ draft: { name: string; nodes: WorkflowNode[]; sources?: string; boundaries?: string } }>("/v1/agent/workflows/draft", apiKey, {
    method: "POST",
    body: JSON.stringify({ description }),
  });
  return data.draft;
}

export async function modifyApproval(approvalId: string, reason: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/approvals/${encodeURIComponent(approvalId)}/modify`, apiKey, {
    method: "POST",
    body: JSON.stringify({ reason }),
  });
}

export async function branchAgentSession(sessionId: string, apiKey?: string): Promise<{ sessionId: string }> {
  const data = await osJson<{ session: { sessionId: string } }>(
    `/v1/agent/sessions/${encodeURIComponent(sessionId)}/branch`,
    apiKey,
    { method: "POST", body: JSON.stringify({}) }
  );
  return data.session;
}

export async function regenerateAgentSession(
  sessionId: string,
  index: number,
  apiKey?: string
): Promise<{ message: string; sessionId: string }> {
  return osJson(`/v1/agent/sessions/${encodeURIComponent(sessionId)}/regenerate`, apiKey, {
    method: "POST",
    body: JSON.stringify({ index }),
  });
}

export async function editAgentMessage(
  sessionId: string,
  index: number,
  content: string,
  apiKey?: string
): Promise<void> {
  await osJson(`/v1/agent/sessions/${encodeURIComponent(sessionId)}/messages/${index}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify({ content }),
  });
}

export async function updateBuiltAgent(skillId: string, spec: Record<string, unknown>, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/builder/${encodeURIComponent(skillId)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify({ spec }),
  });
}

export async function updateArtifact(artifactId: string, body: { title?: string; text?: string }, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/artifacts/${encodeURIComponent(artifactId)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function ingestConversation(sessionId: string, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/knowledge/conversation", apiKey, {
    method: "POST",
    body: JSON.stringify({ sessionId }),
  });
}

export async function fireWorkflowEvent(name: string, apiKey?: string): Promise<{ count: number }> {
  return osJson("/v1/agent/workflows/events", apiKey, { method: "POST", body: JSON.stringify({ name }) });
}

export async function disconnectIntegration(connectorId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/agent/integrations/${encodeURIComponent(connectorId)}/disconnect`, apiKey, { method: "POST" });
}

export async function saveModelPolicy(body: { defaultMode: string; allowedProviders: string[] }, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/model-policy", apiKey, { method: "PUT", body: JSON.stringify(body) });
}

export async function deleteWorkspaceData(apiKey?: string): Promise<{ removedFiles: number }> {
  return osJson("/v1/agent/workspace/delete", apiKey, { method: "POST", body: JSON.stringify({ confirm: "DELETE" }) });
}

export async function exportWorkspaceData(apiKey?: string): Promise<Blob> {
  const headers: Record<string, string> = { "X-Narna-Device": deviceId() };
  if (apiKey) headers.Authorization = `Bearer ${apiKey}`;
  const res = await fetch(`${API_BASE}/v1/agent/workspace/export`, { headers });
  if (!res.ok) throw new Error(await res.text());
  return res.blob();
}

export async function listWebhooks(apiKey?: string): Promise<Array<{ webhookId: string; name: string; event: string; path?: string }>> {
  const data = await osJson<{ webhooks?: Array<{ webhookId: string; name: string; event: string; path?: string }> }>("/v1/agent/webhooks", apiKey);
  return data.webhooks || [];
}

export async function createWebhook(body: { name: string; event: string }, apiKey?: string): Promise<{ webhookId: string; secret: string; path: string; event: string }> {
  const data = await osJson<{ webhook: { webhookId: string; secret: string; path: string; event: string } }>("/v1/agent/webhooks", apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
  return data.webhook;
}

export async function applyEvaluations(apiKey?: string): Promise<{ note: string; updated: string[] }> {
  return osJson("/v1/agent/evaluations/apply", apiKey, { method: "POST" });
}

export async function fetchOrganization(apiKey?: string): Promise<{
  name: string;
  industry: string;
  about: string;
  timezone: string;
  budgetUsd: number | null;
  updatedAt?: string | null;
}> {
  const data = await osJson<{ organization: { name: string; industry: string; about: string; timezone: string; budgetUsd: number | null; updatedAt?: string | null } }>(
    "/v1/agent/organization",
    apiKey
  );
  return data.organization;
}

export async function saveOrganization(
  body: { name: string; industry: string; about: string; timezone: string; budgetUsd: number | null },
  apiKey?: string
): Promise<void> {
  await osJson("/v1/agent/organization", apiKey, { method: "PUT", body: JSON.stringify(body) });
}

export async function createTaskReport(apiKey?: string): Promise<{ artifact: { artifactId: string; title: string } }> {
  return osJson("/v1/agent/tasks/report", apiKey, { method: "POST" });
}

export async function exportBuiltAgent(skillId: string, apiKey?: string): Promise<{ spec: Record<string, unknown> }> {
  return osJson(`/v1/agent/builder/${encodeURIComponent(skillId)}/export`, apiKey);
}

export async function syncIntegration(connectorId: string, apiKey?: string): Promise<{ sync: { status: string; summary?: string; detail?: string } }> {
  return osJson(`/v1/agent/integrations/${encodeURIComponent(connectorId)}/sync`, apiKey, { method: "POST" });
}

export async function saveIntegrationSettings(
  connectorId: string,
  body: { spreadsheetId?: string; documentId?: string; instanceUrl?: string },
  apiKey?: string
): Promise<void> {
  await osJson(`/v1/agent/integrations/${encodeURIComponent(connectorId)}/settings`, apiKey, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

export async function listOrganizations(apiKey?: string): Promise<{
  activeOrgId: number;
  organizations: Array<{ orgId: number; name: string; home?: boolean; active?: boolean }>;
}> {
  return osJson("/v1/agent/organizations", apiKey);
}

export async function activateOrganization(orgId: number, apiKey?: string): Promise<void> {
  await osJson("/v1/agent/organizations/active", apiKey, { method: "POST", body: JSON.stringify({ orgId }) });
}

export async function fetchActionPolicy(apiKey?: string): Promise<{ requireApprovalFrom: number }> {
  const data = await osJson<{ policy: { requireApprovalFrom: number } }>("/v1/agent/action-policy", apiKey);
  return data.policy;
}

export async function saveActionPolicy(
  requireApprovalFrom: number,
  apiKey?: string,
  limitedAutonomy?: { enabled: boolean; allowedTools: string[]; budgetUsd: number; maxLevel?: number; dataSensitivityMax?: string }
): Promise<void> {
  await osJson("/v1/agent/action-policy", apiKey, {
    method: "PUT",
    body: JSON.stringify({ requireApprovalFrom, ...(limitedAutonomy ? { limitedAutonomy } : {}) }),
  });
}

export function maskApiKey(key: string | null | undefined): string {
  if (!key) return "";
  if (key.length < 20) return key.slice(0, 8) + "…";
  return key.slice(0, 16) + "…";
}

export const PLAN_PRICES: Record<string, string> = {
  free: "$0",
  cloud: "$20",
  personal: "$20",
  pro: "$20",
  team: "$99/seat",
  business: "$199",
};

export type CompanyTemplate = {
  templateId: string;
  version: string;
  name: string;
  industry: string;
  purpose: string;
  summary: string;
  deployable: boolean;
  blockedReason?: string;
  departments: Array<{
    key: string;
    name: string;
    headRoleTemplateId?: string;
    roleTemplateIds?: string[];
    responsibilities?: string[];
  }>;
  roles?: Array<{ templateId: string; name: string; department?: string; kind?: string }>;
  kpis?: Array<{ kpiId: string; name: string; target?: string }>;
  requiredConnectors?: string[];
  optionalConnectors?: string[];
  approvalPolicies?: string[];
  workflows?: string[];
  disclaimer?: string;
};

export type CompanySnapshot = {
  companyId: string;
  name: string;
  about?: string;
  industry?: string;
  templateId?: string;
  default?: boolean;
  custom?: boolean;
  status?: string;
  ceo?: { skillId?: string; name?: string; roleTemplateId?: string };
  departments: Array<{
    departmentId: string;
    name: string;
    headSkillId?: string | null;
    agentIds?: string[];
    employeeIds?: string[];
    headEmployeeId?: string | null;
    availableRoles?: Array<{ roleTemplateId?: string; name: string }>;
    agents?: Array<{ skillId: string; name: string }>;
    responsibilities?: string[];
  }>;
  kpis?: Array<{
    kpiId?: string;
    name: string;
    target?: string;
    measuredValue?: number | null;
    measuredDone?: number;
    measuredTotal?: number;
    measuredCited?: number | null;
    measuredObjectives?: number;
  }>;
  sales?: {
    available: boolean;
    shopCount: number;
    orders: number;
    revenue: number | null;
    currency?: string;
    days?: number;
  };
  objectives?: Array<{ objectiveId: string; title: string; detail?: string; status?: string }>;
  delegations?: Array<{
    delegationId: string;
    objectiveId: string;
    taskIds?: string[];
    workforceRunId?: string | null;
    status?: string;
    blockedReason?: string | null;
    /** Where the posts of the run went: a shop's approval list, the affiliate drafts, or only this report. */
    queued?: { shop: number; affiliate: number; report: number } | null;
    outputs?: Array<{ title?: string; role?: string; answer?: string; blockedReason?: string | null; skipped?: boolean; drafts?: unknown[] }>;
  }>;
  documents?: Array<{ docId?: string; title?: string; source?: string; updatedAt?: string }>;
  business?: {
    workspaceReady?: boolean;
    facebookConnected?: boolean;
    pages?: Array<{ pageId?: string; name?: string; status?: string }>;
    note?: string;
  };
  tasks?: Array<{ taskId: string; title: string; status: string; detail?: string; assignee?: string | null }>;
  workforceRuns?: Array<{ runId: string; objective?: string; status?: string; outputs?: Array<{ role?: string; answer?: string }> }>;
  pendingApprovals?: Array<{ approvalId: string; tool?: string; status?: string }>;
  costs?: { estimatedUsd?: number; count?: number; monthUsd?: number };
  openTaskCount?: number;
  pendingApprovalCount?: number;
  approvalPolicies?: string[];
  disclaimer?: string;
  updatedAt?: string;
};

export async function listCompanyTemplates(): Promise<CompanyTemplate[]> {
  const res = await fetch(`${API_BASE}/v1/company-templates`);
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.templates || [];
}

export async function fetchCompanyTemplate(templateId: string): Promise<CompanyTemplate> {
  const res = await fetch(`${API_BASE}/v1/company-templates/${encodeURIComponent(templateId)}`);
  if (!res.ok) throw new Error(await res.text());
  const data = await res.json();
  return data.template;
}

export async function listCompanies(apiKey?: string): Promise<CompanySnapshot[]> {
  const data = await osJson<{ companies?: CompanySnapshot[] }>("/v1/companies", apiKey);
  return data.companies || [];
}

export async function ensureCompany(apiKey?: string): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>("/v1/companies/ensure", apiKey, { method: "POST", body: "{}" });
  return data.company;
}

export async function deployCompany(
  body: { templateId?: string; name?: string; about?: string; industry?: string; departments?: string[] },
  apiKey?: string
): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>("/v1/companies", apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
  return data.company;
}

export async function fetchCompany(companyId: string, apiKey?: string): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>(`/v1/companies/${encodeURIComponent(companyId)}`, apiKey);
  return data.company;
}

export async function deleteCompany(companyId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/companies/${encodeURIComponent(companyId)}`, apiKey, { method: "DELETE" });
}

export async function createCompanyDepartment(
  companyId: string,
  name: string,
  apiKey?: string,
): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>(
    `/v1/companies/${encodeURIComponent(companyId)}/departments`,
    apiKey,
    { method: "POST", body: JSON.stringify({ name }) },
  );
  return data.company;
}

export async function updateCompanyDepartment(
  companyId: string,
  departmentId: string,
  body: { name?: string; agentIds?: string[]; headSkillId?: string },
  apiKey?: string,
): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>(
    `/v1/companies/${encodeURIComponent(companyId)}/departments/${encodeURIComponent(departmentId)}`,
    apiKey,
    { method: "PATCH", body: JSON.stringify(body) },
  );
  return data.company;
}

export async function deleteCompanyDepartment(
  companyId: string,
  departmentId: string,
  apiKey?: string,
): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>(
    `/v1/companies/${encodeURIComponent(companyId)}/departments/${encodeURIComponent(departmentId)}`,
    apiKey,
    { method: "DELETE" },
  );
  return data.company;
}

export async function updateCompany(
  companyId: string,
  body: { name?: string; about?: string; industry?: string },
  apiKey?: string
): Promise<CompanySnapshot> {
  const data = await osJson<{ company: CompanySnapshot }>(`/v1/companies/${encodeURIComponent(companyId)}`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
  return data.company;
}

export async function createCompanyObjective(
  companyId: string,
  body: { title: string; detail?: string },
  apiKey?: string
): Promise<{ objectiveId: string; title: string }> {
  const data = await osJson<{ objective: { objectiveId: string; title: string } }>(
    `/v1/companies/${encodeURIComponent(companyId)}/objectives`,
    apiKey,
    { method: "POST", body: JSON.stringify(body) }
  );
  return data.objective;
}

export type ConnectAccount = {
  connectorId: string;
  accountId?: string;
  accountLabel: string;
  accountLabels?: string[];
  status: string;
  access: string;
  scopes: string[];
  connectedAt?: string | null;
  lastUsedAt?: string | null;
  lastTestAt?: string | null;
  lastError?: string;
  expiresAt?: string;
};

export type ConnectConnector = {
  id: string;
  name: string;
  category: string;
  description: string;
  implemented: boolean;
  authType: string;
  /** The app has a sign-in page, but a token made in the app works too. */
  ownToken?: boolean;
  /** The sign-in page is open. */
  signIn?: boolean;
  status: string;
  permissions: string[];
  missing?: string[];
  managedIn?: string;
  setupNote?: string;
  popular?: boolean;
  credentialFields?: Array<{ id: string; label: string; secret?: boolean; optional?: boolean }>;
  actions: Array<{ id: string; tool: string; access: string; summary: string }>;
  account?: ConnectAccount;
};

export type ConnectMcpServer = {
  id: string;
  name: string;
  url: string;
  serverName?: string;
  status: string;
  tools: Array<{ name: string; description?: string; readOnly?: boolean; autoRun?: boolean; review?: boolean }>;
  needsReview?: boolean;
  lastError?: string;
};

export type ConnectCatalog = {
  oauthConfigured: boolean;
  connectors: ConnectConnector[];
  accounts: ConnectAccount[];
  mcpServers?: ConnectMcpServer[];
  webhook?: { hookId: string; path: string; secretSet: boolean };
  callbackUrl?: string;
  googleCallbackUrl?: string;
  oauthApps?: string[];
};

export async function saveConnectOauthApp(apiKey: string, body: { provider: string; clientId: string; clientSecret: string }): Promise<void> {
  await osJson("/v1/connect/oauth-app", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function fetchConnectCatalog(apiKey: string): Promise<ConnectCatalog> {
  return osJson<ConnectCatalog>("/v1/connect/catalog", apiKey);
}

export async function authorizeConnector(
  apiKey: string,
  connectorId: string,
  access: "read" | "read_write"
): Promise<{ authorizeUrl: string; detail?: string }> {
  return osJson(`/v1/connect/${encodeURIComponent(connectorId)}/authorize`, apiKey, {
    method: "POST",
    body: JSON.stringify({ access }),
  });
}

export async function testConnector(apiKey: string, connectorId: string): Promise<{ ok: boolean; error?: string; account?: ConnectAccount }> {
  return osJson(`/v1/connect/${encodeURIComponent(connectorId)}/test`, apiKey, { method: "POST", body: "{}" });
}

export async function disconnectConnector(apiKey: string, connectorId: string): Promise<{ ok: boolean; providerRevoked?: boolean; revokeError?: string }> {
  return osJson(`/v1/connect/${encodeURIComponent(connectorId)}/disconnect`, apiKey, { method: "POST", body: "{}" });
}

export async function connectWithCredentials(
  apiKey: string,
  connectorId: string,
  body: Record<string, string>
): Promise<{ ok: boolean; account?: ConnectAccount }> {
  return osJson(`/v1/connect/${encodeURIComponent(connectorId)}/credentials`, apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function fetchConnectGrants(apiKey: string): Promise<{ agents: Record<string, string[]> }> {
  return osJson("/v1/connect/grants", apiKey);
}

export async function saveConnectGrants(apiKey: string, agents: Record<string, string[]>): Promise<{ agents: Record<string, string[]> }> {
  return osJson("/v1/connect/grants", apiKey, { method: "PUT", body: JSON.stringify({ agents }) });
}

export async function connectMcpServer(
  apiKey: string,
  body: { name: string; url: string; token?: string }
): Promise<{ ok: boolean; server: ConnectMcpServer }> {
  return osJson("/v1/connect/mcp", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function testMcpServer(apiKey: string, serverId: string): Promise<{ ok: boolean; error?: string; changed?: string[] }> {
  return osJson(`/v1/connect/mcp/${encodeURIComponent(serverId)}/test`, apiKey, { method: "POST", body: "{}" });
}

export async function acceptMcpTools(apiKey: string, serverId: string): Promise<{ ok: boolean }> {
  return osJson(`/v1/connect/mcp/${encodeURIComponent(serverId)}/accept`, apiKey, { method: "POST", body: "{}" });
}

export async function setMcpAutoRun(apiKey: string, serverId: string, tool: string, on: boolean): Promise<{ ok: boolean }> {
  return osJson(`/v1/connect/mcp/${encodeURIComponent(serverId)}/auto-run`, apiKey, { method: "POST", body: JSON.stringify({ tool, on }) });
}

export async function disconnectMcpServer(apiKey: string, serverId: string): Promise<{ ok: boolean }> {
  return osJson(`/v1/connect/mcp/${encodeURIComponent(serverId)}/disconnect`, apiKey, { method: "POST", body: "{}" });
}

export async function rotateConnectWebhook(apiKey: string): Promise<{ hookId: string; path: string; secret?: string; secretSet: boolean }> {
  return osJson("/v1/connect/webhook", apiKey, { method: "POST", body: "{}" });
}

export async function fetchConnectActivity(apiKey: string): Promise<Array<{ at: string; event: string; connectorId?: string; action?: string; ok?: boolean; accountLabel?: string }>> {
  const data = await osJson<{ events: Array<{ at: string; event: string; connectorId?: string; action?: string; ok?: boolean; accountLabel?: string }> }>(
    "/v1/connect/activity",
    apiKey
  );
  return data.events || [];
}

export async function delegateCompanyObjective(
  companyId: string,
  body: { objectiveId?: string; title?: string; detail?: string; runWorkforce?: boolean; background?: boolean; files?: Array<{ name: string; text: string }> },
  apiKey?: string
): Promise<{ company: CompanySnapshot; delegation?: { delegationId: string; status?: string } }> {
  return osJson(`/v1/companies/${encodeURIComponent(companyId)}/delegate`, apiKey, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export type EmployeeDetail = {
  employee: EmployeeRecord & {
    status?: string;
    publishedVersion?: number;
    profile?: { name?: string; role?: string; tone?: string; instructions?: string };
    rules?: { requireApprovalFrom?: number };
  };
  draftView?: {
    profile?: { name?: string; tone?: string; instructions?: string };
    work?: { schedule?: string };
    rules?: { requireApprovalFrom?: number };
  };
  baseVersion: number;
  effective?: { name?: string };
};

export async function getEmployee(employeeId: string, apiKey: string): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}`, apiKey);
}

export async function patchEmployeeDraft(employeeId: string, apiKey: string, body: Record<string, unknown>): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/draft`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function publishEmployee(employeeId: string, apiKey: string): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/publish`, apiKey, { method: "POST", body: "{}" });
}

export async function previewEmployee(employeeId: string, apiKey: string, message: string): Promise<{
  published: { answer: string };
  draft: { answer: string };
}> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/preview`, apiKey, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}

export async function suggestEmployeeDraft(employeeId: string, apiKey: string, instruction: string): Promise<{
  patch: Record<string, unknown>;
  permissionIncreased: boolean;
}> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/draft/suggest`, apiKey, {
    method: "POST",
    body: JSON.stringify({ instruction }),
  });
}

export async function resetEmployee(employeeId: string, apiKey: string, group: string): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/reset`, apiKey, {
    method: "POST",
    body: JSON.stringify({ group }),
  });
}

export async function duplicateEmployee(employeeId: string, apiKey: string): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/duplicate`, apiKey, { method: "POST", body: "{}" });
}

export async function exportEmployee(employeeId: string, apiKey: string): Promise<Record<string, unknown>> {
  const data = await osJson<{ employee: Record<string, unknown> }>(`/v1/employees/${encodeURIComponent(employeeId)}/export`, apiKey);
  return data.employee;
}

export async function listEmployeeVersions(employeeId: string, apiKey: string): Promise<Array<{ version: number; name?: string }>> {
  const data = await osJson<{ versions: Array<{ version: number; name?: string }> }>(
    `/v1/employees/${encodeURIComponent(employeeId)}/versions`,
    apiKey,
  );
  return data.versions || [];
}

export async function restoreEmployeeVersion(employeeId: string, apiKey: string, version: number): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/versions/${version}/restore`, apiKey, {
    method: "POST",
    body: "{}",
  });
}

export async function archiveEmployee(employeeId: string, apiKey: string): Promise<void> {
  await osJson(`/v1/employees/${encodeURIComponent(employeeId)}`, apiKey, { method: "DELETE" });
}

export async function unarchiveEmployee(employeeId: string, apiKey: string): Promise<EmployeeDetail> {
  return osJson(`/v1/employees/${encodeURIComponent(employeeId)}/unarchive`, apiKey, { method: "POST", body: "{}" });
}

export type CompanyCustomization = {
  baseVersion: number;
  published: { brand?: { voice?: string }; rules?: { blockedTools?: string[]; monthlyBudgetUsd?: number | null } };
  draft?: { brand?: { voice?: string }; rules?: { blockedTools?: string[] } } | null;
  approvalPolicyNotes?: string[];
};

export async function getCompanyCustomization(companyId: string, apiKey: string): Promise<CompanyCustomization> {
  return osJson(`/v1/companies/${encodeURIComponent(companyId)}/customization`, apiKey);
}

export async function patchCompanyDraft(companyId: string, apiKey: string, body: Record<string, unknown>): Promise<CompanyCustomization> {
  return osJson(`/v1/companies/${encodeURIComponent(companyId)}/customization/draft`, apiKey, {
    method: "PATCH",
    body: JSON.stringify(body),
  });
}

export async function publishCompanyCustomization(companyId: string, apiKey: string): Promise<CompanyCustomization> {
  return osJson(`/v1/companies/${encodeURIComponent(companyId)}/customization/publish`, apiKey, { method: "POST", body: "{}" });
}

export async function saveCompanyTemplate(companyId: string, apiKey: string): Promise<void> {
  await osJson(`/v1/companies/${encodeURIComponent(companyId)}/save-as-template`, apiKey, { method: "POST", body: "{}" });
}

export type RunApproval = {
  source: "chat" | "company" | "shop" | string;
  approvalId?: string | number;
  shopId?: number;
  requestedBy?: string;
  action?: string;
  content?: string;
  detail?: string;
  destination?: string;
  risk?: string | number;
  target?: string;
  status?: string;
};

export type WorkRun = {
  runId: string;
  title?: string;
  status?: string;
  goal?: string;
  sessionId?: string | null;
  toolTrace?: Array<{ tool?: string }>;
};

export type RunsBoard = {
  groups: {
    decide: RunApproval[];
    working: WorkRun[];
    upcoming: Array<{ jobId?: string; prompt?: string; nextRunAt?: string | null }>;
    finished: WorkRun[];
  };
  runs: WorkRun[];
};

export async function listRuns(apiKey: string): Promise<RunsBoard> {
  return osJson("/v1/agent/runs", apiKey);
}

export async function decideRunApproval(
  approvalId: string,
  apiKey: string,
  shop?: { shopId?: number; approve?: boolean },
  decision: "approve" | "deny" = "approve",
): Promise<void> {
  const approve = shop?.approve ?? decision === "approve";
  if (shop?.shopId) {
    const res = await fetch(`${API_BASE}/v1/shop/shops/${shop.shopId}/commerce/approvals/${encodeURIComponent(approvalId)}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
      body: JSON.stringify({ approve, note: "" }),
    });
    if (!res.ok) throw new Error(await res.text());
    return;
  }
  await decideApproval(approvalId, approve ? "approve" : "deny", apiKey);
}

export async function cancelWorkRun(runId: string, apiKey: string): Promise<void> {
  await osJson(`/v1/agent/runs/${encodeURIComponent(runId)}/cancel`, apiKey, { method: "POST" });
}

export async function saveRunNotifyPrefs(apiKey: string, channel: string, deliverTo: string): Promise<void> {
  await osJson("/v1/agent/runs/notify-prefs", apiKey, {
    method: "PATCH",
    body: JSON.stringify({ channel, deliverTo }),
  });
}

export async function loadRunNotifyPrefs(apiKey: string): Promise<{ channel: string; deliverTo: string }> {
  return osJson("/v1/agent/runs/notify-prefs", apiKey);
}

export type LearnLesson = {
  id: string;
  title: string;
  titleEn?: string;
  minutes: number;
  level: string;
  status: string;
  steps: { example: string; practice: string; check: string; keep: string };
  practice: { screen: string; sampleLabel: string; sample: string };
};

export async function listLearnLessons(apiKey: string): Promise<LearnLesson[]> {
  const data = await osJson<{ lessons: LearnLesson[] }>("/v1/learn/lessons", apiKey);
  return data.lessons || [];
}

export async function loanStatus(apiKey: string): Promise<{ enabled: boolean }> {
  return osJson("/v1/loans/status", apiKey);
}

export async function loadLearnProgress(apiKey: string): Promise<{ lessons: Record<string, { completed?: boolean; passed?: boolean }> }> {
  const data = await osJson<{ progress: { lessons: Record<string, { completed?: boolean; passed?: boolean }> } }>("/v1/learn/progress", apiKey);
  return data.progress;
}

export async function checkLearnLesson(apiKey: string, lessonId: string): Promise<{ passed: boolean; fix?: string }> {
  return osJson(`/v1/learn/lessons/${encodeURIComponent(lessonId)}/check`, apiKey, { method: "POST", body: "{}" });
}

export async function completeLearnLesson(apiKey: string, lessonId: string): Promise<void> {
  await osJson(`/v1/learn/lessons/${encodeURIComponent(lessonId)}/complete`, apiKey, { method: "POST", body: "{}" });
}

export type LoanJobKind = "write" | "research" | "plan" | "support" | "numbers";

export type LoanTask = {
  id: string; kind: LoanJobKind; brief: string; result: string; createdAt: string;
  status: "running" | "review" | "done" | "dropped" | "failed" | "cancelled";
  grade: "" | "passed" | "failed"; gradeNote: string;
};

export type Loan = {
  id: string; connectionId: string; mine: boolean; status: "offered" | "active" | "revoked" | "expired";
  employeeName: string; employeeRole: string; jobKinds: LoanJobKind[]; reviewResults: boolean;
  dailyTasks: number; usedToday: number; expiresAt: string; tasks: LoanTask[];
};

export async function loadLoanStatus(apiKey?: string): Promise<{ enabled: boolean; jobKinds: LoanJobKind[] }> {
  return osJson("/v1/loans/status", apiKey);
}

export async function listLoans(connectionId: string, apiKey?: string): Promise<Loan[]> {
  const data = await osJson<{ loans?: Loan[] }>(`/v1/loans?connectionId=${encodeURIComponent(connectionId)}`, apiKey);
  return data.loans || [];
}

export async function offerLoan(
  body: { connectionId: string; employeeId: string; jobKinds: LoanJobKind[]; dailyTasks: number; days: number; reviewResults: boolean },
  apiKey?: string,
): Promise<void> {
  await osJson("/v1/loans", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function acceptLoan(loanId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/loans/${encodeURIComponent(loanId)}/accept`, apiKey, { method: "POST", body: "{}" });
}

export async function endLoan(loanId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/loans/${encodeURIComponent(loanId)}/revoke`, apiKey, { method: "POST", body: "{}" });
}

export async function sendLoanTask(loanId: string, kind: LoanJobKind, brief: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/loans/${encodeURIComponent(loanId)}/tasks`, apiKey, { method: "POST", body: JSON.stringify({ kind, brief }) });
}

export async function releaseLoanTask(loanId: string, taskId: string, approve: boolean, apiKey?: string): Promise<void> {
  await osJson(`/v1/loans/${encodeURIComponent(loanId)}/tasks/${encodeURIComponent(taskId)}/release`, apiKey, { method: "POST", body: JSON.stringify({ approve }) });
}

export async function gradeLoanTask(loanId: string, taskId: string, passed: boolean, note: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/loans/${encodeURIComponent(loanId)}/tasks/${encodeURIComponent(taskId)}/grade`, apiKey, { method: "POST", body: JSON.stringify({ passed, note }) });
}

export type ServiceUnit = "hour" | "night" | "day" | "month" | "visit" | "job" | "m2";

export type ServiceListing = {
  id: string; name: string; service: string; about: string; area: string; price: string; phone: string; link: string;
};

export type NewServiceListing = {
  name: string; service: string; about: string; area: string; priceFrom: number | null; priceTo: number | null;
  unit: ServiceUnit; phone: string; link: string; agreePublic: boolean;
};

export async function loadMyServices(apiKey?: string): Promise<{ enabled: boolean; units: ServiceUnit[]; services: ServiceListing[] }> {
  return osJson("/v1/services/mine", apiKey);
}

export async function addService(body: NewServiceListing, apiKey?: string): Promise<void> {
  await osJson("/v1/services", apiKey, { method: "POST", body: JSON.stringify(body) });
}

export async function removeService(serviceId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/services/${encodeURIComponent(serviceId)}`, apiKey, { method: "DELETE" });
}

/** Providers from an answer that can be asked for a quote. */
export type QuoteOptions = {
  service: string; area: string;
  providers: Array<{ name: string; url: string; price: string; phone: string; email: string; form?: boolean }>;
};

export type QuoteItem = {
  id: string; name: string; url: string; price: string; phone: string; zalo: boolean; email: string; message: string;
  status: "draft" | "sending" | "sent"; sentBy: string; reply: string; replyPrices: number[];
};

export type Quote = { id: string; service: string; area: string; items: QuoteItem[] };

export async function loadQuotes(sessionId: string, apiKey?: string): Promise<{ gmail: boolean; quotes: Quote[] }> {
  return osJson(`/v1/quotes?session=${encodeURIComponent(sessionId)}`, apiKey);
}

export async function startQuote(body: QuoteOptions & { sessionId: string; details: string }, apiKey?: string): Promise<Quote> {
  return (await osJson<{ quote: Quote }>("/v1/quotes", apiKey, { method: "POST", body: JSON.stringify(body) })).quote;
}

export async function changeQuoteItem(
  itemId: string, body: { message?: string; sentBy?: "zalo" | "sms" | "call" | "email"; reply?: string; notSent?: boolean }, apiKey?: string,
): Promise<QuoteItem> {
  return (await osJson<{ item: QuoteItem }>(`/v1/quotes/items/${encodeURIComponent(itemId)}`, apiKey, { method: "PATCH", body: JSON.stringify(body) })).item;
}

/** Sends one mail from the person's Gmail, with the address and text they are looking at. */
export async function sendQuoteItem(itemId: string, to: string, message: string, apiKey?: string): Promise<QuoteItem> {
  return (await osJson<{ item: QuoteItem }>(`/v1/quotes/items/${encodeURIComponent(itemId)}/send`, apiKey, { method: "POST", body: JSON.stringify({ to, message }) })).item;
}

export async function checkQuoteReplies(quoteId: string, apiKey?: string): Promise<{ found: number; quote: Quote }> {
  return osJson(`/v1/quotes/${encodeURIComponent(quoteId)}/replies`, apiKey, { method: "POST" });
}

export type FormField = { id: string; type: string; label: string; required: boolean; options: string[]; max: number; consent: boolean };

/** A form on another site. blocked says why the person has to send it themselves. */
export type SiteForm = {
  id: string; url: string; pageUrl: string; title: string; fields: FormField[]; values: Record<string, string | true>; button: string;
  blocked: "" | "payment" | "secret" | "robot" | "file" | "unusual"; status: "draft" | "sending" | "sent" | "unsure"; reply: string; shot: string;
};

export async function loadForms(sessionId: string, apiKey?: string): Promise<SiteForm[]> {
  return (await osJson<{ forms: SiteForm[] }>(`/v1/forms?session=${encodeURIComponent(sessionId)}`, apiKey)).forms;
}

export async function readForm(body: { url: string; details: string; sessionId: string }, apiKey?: string): Promise<SiteForm> {
  return (await osJson<{ form: SiteForm }>("/v1/forms", apiKey, { method: "POST", body: JSON.stringify(body) })).form;
}

/** Sends the values the person is looking at to the other site. */
export async function sendForm(formId: string, values: SiteForm["values"], apiKey?: string): Promise<SiteForm> {
  return (await osJson<{ form: SiteForm }>(`/v1/forms/${encodeURIComponent(formId)}/send`, apiKey, { method: "POST", body: JSON.stringify({ values }) })).form;
}

export async function forgetForm(formId: string, apiKey?: string): Promise<void> {
  await osJson(`/v1/forms/${encodeURIComponent(formId)}`, apiKey, { method: "DELETE" });
}
