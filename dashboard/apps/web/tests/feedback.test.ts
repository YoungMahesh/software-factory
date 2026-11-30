import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createFeedback } from "@/lib/dashboard/feedback";

beforeEach(() => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-30T10:00:00Z"));
});
afterEach(() => vi.useRealTimers());

describe("Feedback toasts", () => {
  it("shows a toast for 3 seconds, and an error for 6", () => {
    const feedback = createFeedback();
    feedback.notify("Saved");
    expect(feedback.snapshot().toast).toMatchObject({ message: "Saved", type: "info" });
    vi.advanceTimersByTime(2999);
    expect(feedback.snapshot().toast?.message).toBe("Saved");
    vi.advanceTimersByTime(1);
    expect(feedback.snapshot().toast).toBeNull();

    feedback.notify("Boom", "error");
    vi.advanceTimersByTime(5999);
    expect(feedback.snapshot().toast?.type).toBe("error");
    vi.advanceTimersByTime(1);
    expect(feedback.snapshot().toast).toBeNull();
  });

  it("lets a newer toast replace an older one without the older timer clearing it", () => {
    const feedback = createFeedback();
    feedback.notify("first");
    vi.advanceTimersByTime(2000);
    vi.setSystemTime(Date.now() + 2000);
    feedback.notify("second");
    vi.advanceTimersByTime(1500); // the first toast's timer would have fired by now
    expect(feedback.snapshot().toast?.message).toBe("second");
    vi.advanceTimersByTime(1500);
    expect(feedback.snapshot().toast).toBeNull();
  });

  it("can be dismissed early and tells subscribers about each change", () => {
    const feedback = createFeedback();
    const listener = vi.fn();
    const unsubscribe = feedback.subscribe(listener);
    feedback.notify("Hello");
    feedback.dismissToast();
    expect(listener).toHaveBeenCalledTimes(2);
    expect(feedback.snapshot().toast).toBeNull();
    unsubscribe();
    feedback.notify("Ignored");
    expect(listener).toHaveBeenCalledTimes(2);
  });
});

describe("Feedback confirmations", () => {
  const options = { title: "Delete", message: "Really?", destructive: true };

  it.each([true, false])("resolves with the operator's answer (%s) and clears the dialog", async (answer) => {
    const feedback = createFeedback();
    const pending = feedback.confirm(options);
    expect(feedback.snapshot().confirmation).toEqual(options);
    feedback.answerConfirmation(answer);
    await expect(pending).resolves.toBe(answer);
    expect(feedback.snapshot().confirmation).toBeNull();
  });

  it("ignores an answer when nothing is pending", () => {
    const feedback = createFeedback();
    expect(() => feedback.answerConfirmation(true)).not.toThrow();
    expect(feedback.snapshot().confirmation).toBeNull();
  });
});
