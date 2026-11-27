import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { explorerApi } from "../../lib/api";
import { isStaleApi } from "../../lib/apiStatus";

export function useHealth() {
  return useQuery({
    queryKey: ["api-health"],
    queryFn: () => explorerApi.getHealth(),
    staleTime: 30_000,
    refetchOnWindowFocus: true,
  });
}

export const StaleApiNotice: React.FC = () => {
  const health = useHealth();
  const [dismissed, setDismissed] = useState<string | null>(null);
  const running = health.data?.api_build ?? "";
  if (!isStaleApi(health.data) || dismissed === running) return null;
  return (
    <div role="status" className="api-notice" data-testid="stale-api-notice">
      <span>The API server is running older code. Restart it to see current data.</span>
      <button type="button" className="quiet-btn" onClick={() => setDismissed(running)}>
        Dismiss
      </button>
    </div>
  );
};
