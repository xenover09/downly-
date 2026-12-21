import React from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { AlertCircle, CheckCircle2, Info, X } from "lucide-react";
import type { ToastMessage } from "../types/media";

interface ToastContainerProps {
  toasts: ToastMessage[];
  onDismiss: (id: string) => void;
}

const TOAST_STYLES = {
  success: {
    Icon: CheckCircle2,
    iconWrap: "border-emerald-500/30 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
    accent: "from-emerald-400/80 via-emerald-400/20 to-transparent",
  },
  error: {
    Icon: AlertCircle,
    iconWrap: "border-rose-500/30 bg-rose-500/10 text-rose-600 dark:text-rose-400",
    accent: "from-rose-400/80 via-rose-400/20 to-transparent",
  },
  info: {
    Icon: Info,
    iconWrap: "border-downly-accent/30 bg-downly-accent/10 text-downly-accent",
    accent: "from-downly-accent/80 via-downly-accent/20 to-transparent",
  },
} as const;

export const ToastContainer: React.FC<ToastContainerProps> = ({ toasts, onDismiss }) => {
  const prefersReducedMotion = useReducedMotion();

  return (
    <div
      className="pointer-events-none fixed bottom-4 right-4 z-50 flex w-[calc(100vw-2rem)] max-w-sm flex-col gap-2.5"
      aria-live="polite"
      aria-label="Notifications"
    >
      <AnimatePresence mode="popLayout">
        {toasts.map((toast) => {
          const style = TOAST_STYLES[toast.type] ?? TOAST_STYLES.info;
          const Icon = style.Icon;

          return (
            <motion.div
              key={toast.id}
              layout
              initial={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 16, scale: 0.96 }}
              animate={prefersReducedMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
              exit={prefersReducedMotion ? { opacity: 0 } : { opacity: 0, y: 8, scale: 0.96 }}
              transition={{ duration: 0.2 }}
              role="status"
              className="pointer-events-auto relative flex items-start gap-3 overflow-hidden rounded-2xl border border-downly-border bg-downly-card/95 p-3.5 shadow-[0_24px_50px_-24px_rgba(0,0,0,0.75)] backdrop-blur-xl"
            >
              <span
                aria-hidden="true"
                className={`pointer-events-none absolute inset-y-0 left-0 w-[3px] bg-gradient-to-b ${style.accent}`}
              />
              <span
                className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border ${style.iconWrap}`}
              >
                <Icon className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1 pt-0.5">
                <p className="text-[13px] font-semibold text-downly-text">{toast.title}</p>
                {toast.description && (
                  <p className="mt-0.5 break-words text-xs leading-relaxed text-downly-textSecondary [overflow-wrap:anywhere]">
                    {toast.description}
                  </p>
                )}
              </div>
              <button
                type="button"
                onClick={() => onDismiss(toast.id)}
                aria-label="Dismiss notification"
                className="rounded-lg p-1.5 text-downly-textSecondary transition-colors hover:bg-downly-bgSecondary hover:text-downly-text"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </motion.div>
          );
        })}
      </AnimatePresence>
    </div>
  );
};
