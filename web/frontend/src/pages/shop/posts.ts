/** The loaded list with newer copies of some posts laid over it, newest post first. */
export function mergePosts<T extends { id: number }>(loaded: T[] | undefined, newer: T[]): T[] {
  const byId = new Map((loaded ?? []).map((p) => [p.id, p]));
  for (const p of newer) byId.set(p.id, p);
  return [...byId.values()].sort((a, b) => b.id - a.id);
}
