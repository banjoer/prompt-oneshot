import { useCallback, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { commandErrorMessage, isProblemError, waitForCommand } from "../data/client";
import type { CommandView } from "../data/contracts";
import type { RunStatus } from "../../components/CommandBanner";

export function useRunCommand() {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<RunStatus>("idle");
  const [detail, setDetail] = useState<string | null>(null);

  const reset = useCallback(() => {
    setStatus("idle");
    setDetail(null);
  }, []);

  const run = useCallback(
    async (
      request: () => Promise<{ commandId: string }>,
      options?: { onApplied?: (command: CommandView) => void | Promise<void>; label?: string },
    ): Promise<CommandView | null> => {
      setStatus("running");
      setDetail(options?.label ? `${options.label} — queued` : "Queued for atlas-apply…");
      try {
        const response = await request();
        if (!response?.commandId) {
          setStatus("failed");
          setDetail("The server did not return a command id.");
          return null;
        }
        const command = await waitForCommand(response.commandId, (current) => {
          setDetail(
            current.status === "running"
              ? "atlas-apply is applying the command…"
              : `Command ${current.status} — ${current.id.slice(0, 8)}`,
          );
        });
        if (command.status === "applied") {
          setStatus("applied");
          setDetail(`Applied — ${command.id.slice(0, 8)}`);
          await options?.onApplied?.(command);
          await Promise.all([
            queryClient.invalidateQueries({ queryKey: ["devices"] }),
            queryClient.invalidateQueries({ queryKey: ["device"] }),
            queryClient.invalidateQueries({ queryKey: ["forwards"] }),
            queryClient.invalidateQueries({ queryKey: ["collectors"] }),
            queryClient.invalidateQueries({ queryKey: ["audit"] }),
            queryClient.invalidateQueries({ queryKey: ["status"] }),
            queryClient.invalidateQueries({ queryKey: ["lab"] }),
          ]);
        } else {
          setStatus("failed");
          setDetail(commandErrorMessage(command));
        }
        return command;
      } catch (error) {
        setStatus("failed");
        setDetail(isProblemError(error) ? error.problem.detail : (error as Error).message);
        return null;
      }
    },
    [queryClient],
  );

  return { status, detail, run, reset };
}
