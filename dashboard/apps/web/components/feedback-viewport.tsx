"use client";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ToastViewport } from "@/components/toast";
import { useFeedback } from "@/hooks/use-dashboard";

/** Renders the Feedback module's pending confirmation and toast, once, at the root. */
export function FeedbackViewport() {
  const { toast, confirmation, dismissToast, answerConfirmation } = useFeedback();
  return (
    <>
      <ConfirmDialog
        options={confirmation}
        onConfirm={() => answerConfirmation(true)}
        onCancel={() => answerConfirmation(false)}
      />
      <ToastViewport toast={toast} onDismiss={dismissToast} />
    </>
  );
}
