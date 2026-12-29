/** Only a rejected key means the person is signed out. */
export function sessionEnded(status: number | null): boolean {
  return status === 401;
}

/** Wait before asking the server again: 3s, 6s, 12s, 24s, then every 30s. */
export function retryDelay(attempt: number): number {
  return Math.min(3000 * 2 ** attempt, 30000);
}
