/**
 * Lightweight callback registry to reset user-specific Zustand stores on logout
 * or session expiration without introducing circular imports between stores.
 */
type ResetCallback = () => void;

const resetCallbacks = new Set<ResetCallback>();

export function registerSessionReset(callback: ResetCallback): void {
  resetCallbacks.add(callback);
}

export function runSessionResets(): void {
  for (const callback of resetCallbacks) {
    callback();
  }
}
