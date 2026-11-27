import React, { useEffect } from "react";
import { logApiError, userMessage } from "../../lib/errors";

/** Compact load failure for panels: a short message and a retry. */
export const LoadError: React.FC<{ error: unknown; onRetry: () => void; testId?: string }> = ({
  error,
  onRetry,
  testId = "load-error",
}) => {
  useEffect(() => logApiError(error), [error]);
  return (
    <div
      role="alert"
      data-testid={testId}
      className="p-3.5 rounded-[8px] bg-[var(--pill-negative-bg)] text-xs text-[var(--pill-negative-ink)] flex items-center justify-between gap-3"
    >
      <span>{userMessage(error)}</span>
      <button type="button" className="quiet-btn" onClick={onRetry}>
        Try again
      </button>
    </div>
  );
};
