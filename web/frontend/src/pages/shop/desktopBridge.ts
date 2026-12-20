type DesktopApi = {
  save_secret: (name: string, value: string) => Promise<unknown>;
  load_secret: (name: string) => Promise<string>;
  notify: (title: string, message: string) => Promise<unknown>;
};

export function desktopApi(): DesktopApi | null {
  const api = (window as unknown as { pywebview?: { api?: DesktopApi } }).pywebview?.api;
  return api ?? null;
}

export async function restoreDesktopKey(storageKey: string): Promise<string> {
  const api = desktopApi();
  if (!api) return "";
  try {
    return (await api.load_secret(storageKey)) || "";
  } catch {
    return "";
  }
}

export async function rememberDesktopKey(storageKey: string, value: string): Promise<void> {
  const api = desktopApi();
  if (!api) return;
  try {
    if (value) await api.save_secret(storageKey, value);
    else await api.save_secret(storageKey, "");
  } catch {
    /* desktop bridge is optional */
  }
}

export async function notifyDesktop(title: string, message: string): Promise<void> {
  const api = desktopApi();
  if (!api) return;
  try {
    await api.notify(title, message);
  } catch {
    /* desktop bridge is optional */
  }
}
