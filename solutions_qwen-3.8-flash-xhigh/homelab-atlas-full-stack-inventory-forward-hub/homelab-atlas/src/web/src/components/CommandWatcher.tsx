import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/data/client";
import type { CommandView } from "../lib/data/contracts";
import { keys } from "../lib/query/keys";

interface Props {
  commandId: string | null;
  onSettled?: (command: CommandView) => void;
  label?: string;
}

const STATUS_LABEL: Record<string, string> = {
  queued: "Queued — waiting for a worker seat…",
  running: "Running…",
  applied: "Applied.",
  failed: "Failed.",
};

export function CommandWatcher({ commandId, onSettled, label }: Props) {
  const settledRef = useRef<string | null>(null);
  const query = useQuery({
    queryKey: keys.command(commandId ?? "none"),
    queryFn: () => api.get<CommandView>(`/commands/${commandId}`),
    enabled: Boolean(commandId),
    refetchInterval: (q) => {
      const status = q.state.data?.status;
      if (status === "applied" || status === "failed") return false;
      return 400;
    },
  });

  useEffect(() => {
    if (!commandId) {
      settledRef.current = null;
      return;
    }
    const data = query.data;
    if (!data) return;
    if ((data.status === "applied" || data.status === "failed") && settledRef.current !== commandId) {
      settledRef.current = commandId;
      onSettled?.(data);
    }
  }, [commandId, query.data, onSettled]);

  if (!commandId) return null;
  const status = query.data?.status;
  const text = status ? STATUS_LABEL[status] ?? status : "Submitting…";
  return (
    <div aria-live="polite" className="small muted" style={{ minHeight: 20 }}>
      {label ? `${label} ` : ""}
      {text}
      {status === "failed" && query.data?.problem?.detail
        ? ` ${query.data.problem.detail}`
        : ""}
    </div>
  );
}
