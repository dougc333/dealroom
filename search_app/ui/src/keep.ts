/** Remembers how you left a page, in this browser only. If the browser refuses, the page simply starts fresh. */
export function recall<T extends object>(page: string): Partial<T> { try { const x = JSON.parse(localStorage.getItem('left:' + page) ?? '{}'); return x && typeof x === 'object' ? x : {} } catch { return {} } }
export function keep(page: string, x: object) { try { localStorage.setItem('left:' + page, JSON.stringify({ ...recall(page), ...x })) } catch { /* private window */ } }
export const oneOf = <T,>(x: unknown, list: readonly T[], other: T): T => (list.includes(x as T) ? x as T : other)
