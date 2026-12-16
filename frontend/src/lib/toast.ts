// Minimal global toast store, usable from React and from query/mutation caches.
export type ToastKind = "info" | "success" | "error";
export interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
  action?: { label: string; onClick: () => void };
  ttl: number;
}

let seq = 1;
let toasts: Toast[] = [];
const listeners = new Set<(t: Toast[]) => void>();
const emit = () => listeners.forEach((l) => l(toasts));

export function toast(message: string, opts: Partial<Omit<Toast, "id" | "message">> = {}) {
  const t: Toast = { id: seq++, kind: opts.kind ?? "info", message, action: opts.action, ttl: opts.ttl ?? (opts.action ? 7000 : 4000) };
  toasts = [...toasts.filter((x) => x.message !== message), t].slice(-3);
  emit();
  setTimeout(() => dismiss(t.id), t.ttl);
  return t.id;
}
toast.error = (m: string) => toast(m, { kind: "error", ttl: 6000 });
toast.success = (m: string, action?: Toast["action"]) => toast(m, { kind: "success", action });

export function dismiss(id: number) {
  toasts = toasts.filter((t) => t.id !== id);
  emit();
}

export function subscribe(fn: (t: Toast[]) => void) {
  listeners.add(fn);
  fn(toasts);
  return () => void listeners.delete(fn);
}
