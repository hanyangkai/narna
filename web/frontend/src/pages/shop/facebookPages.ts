/** A Page returned by Facebook Login, and whether this shop can still connect it. */
export type PickPage = { page_id: string; name: string; state: "new" | "connected" | "reconnect" | "taken" };

/** The Pages "Select all" ticks: not connected yet, and not held by another shop. */
export function pagesToTick(pages: PickPage[], done: string[] = []): string[] {
  return pages.filter((p) => (p.state === "new" || p.state === "reconnect") && !done.includes(p.page_id)).map((p) => p.page_id);
}
