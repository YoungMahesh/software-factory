import { createStore, type Observable } from "./store";

export type ToastKind = "info" | "error" | "success";

export interface ToastMessage {
  id: number;
  message: string;
  type: ToastKind;
}

export interface ConfirmOptions {
  title: string;
  message: string;
  confirmLabel?: string;
  cancelLabel?: string;
  destructive?: boolean;
}

export type Notify = (message: string, type?: ToastKind) => void;
export type Confirm = (options: ConfirmOptions) => Promise<boolean>;

export interface FeedbackState {
  toast: ToastMessage | null;
  confirmation: ConfirmOptions | null;
}

/**
 * The one place every domain module reports to the operator: a single toast at a time and a
 * single pending confirmation. Domain modules take `notify` and `confirm` as dependencies and
 * never render anything themselves.
 */
export interface Feedback extends Observable<FeedbackState> {
  notify: Notify;
  dismissToast(): void;
  /** Resolves with the operator's answer once `answerConfirmation` is called. */
  confirm: Confirm;
  answerConfirmation(accepted: boolean): void;
}

const ERROR_TOAST_MS = 6000;
const TOAST_MS = 3000;

export function createFeedback(initial: Partial<FeedbackState> = {}): Feedback {
  const store = createStore<FeedbackState>({ toast: null, confirmation: null, ...initial });
  let toastTimer: ReturnType<typeof setTimeout> | null = null;
  let resolveConfirmation: ((accepted: boolean) => void) | null = null;

  const notify: Notify = (message, type = "info") => {
    if (toastTimer) clearTimeout(toastTimer);
    const id = Date.now();
    store.set({ toast: { id, message, type } });
    toastTimer = setTimeout(
      () => {
        if (store.snapshot().toast?.id === id) store.set({ toast: null });
      },
      type === "error" ? ERROR_TOAST_MS : TOAST_MS,
    );
  };

  const confirm: Confirm = (options) =>
    new Promise((resolve) => {
      resolveConfirmation = resolve;
      store.set({ confirmation: options });
    });

  return {
    snapshot: store.snapshot,
    subscribe: store.subscribe,
    notify,
    dismissToast: () => store.set({ toast: null }),
    confirm,
    answerConfirmation(accepted) {
      const resolve = resolveConfirmation;
      resolveConfirmation = null;
      store.set({ confirmation: null });
      resolve?.(accepted);
    },
  };
}
