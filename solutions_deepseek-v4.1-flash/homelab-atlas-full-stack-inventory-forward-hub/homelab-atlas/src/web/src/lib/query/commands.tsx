import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQueryClient } from "@tanstack/react-query";

import { api } from "../data/client";
import type { Command } from "../data/contracts";

interface ToastState {
  id: string;
  status: string;
  label: string;
  detail?: string;
  error: boolean;
}

interface CommandsValue {
  runCommand: (commandId: string, label: string) => Promise<Command>;
  lastCommand: Command | null;
  busy: boolean;
}

const CommandsContext = createContext<CommandsValue | null>(null);

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function CommandsProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [toast, setToast] = useState<ToastState | null>(null);
  const [lastCommand, setLastCommand] = useState<Command | null>(null);
  const [busyIds, setBusyIds] = useState<string[]>([]);
  const clearTimer = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (clearTimer.current) window.clearTimeout(clearTimer.current);
    };
  }, []);

  const show = useCallback((next: ToastState) => {
    setToast(next);
    if (clearTimer.current) window.clearTimeout(clearTimer.current);
    if (!next.error) {
      clearTimer.current = window.setTimeout(() => setToast(null), 3200);
    }
  }, []);

  const runCommand = useCallback(
    async (commandId: string, label: string): Promise<Command> => {
      setBusyIds((ids) => (ids.includes(commandId) ? ids : [...ids, commandId]));
      let command: Command | null = null;
      for (let attempt = 0; attempt < 180; attempt += 1) {
        command = await api.command(commandId);
        setLastCommand(command);
        if (command.status === "queued") {
          show({ id: commandId, status: "queued", label, error: false });
        } else if (command.status === "running") {
          show({ id: commandId, status: "running", label, error: false });
        } else {
          break;
        }
        await sleep(400);
      }
      setBusyIds((ids) => ids.filter((id) => id !== commandId));
      if (!command) {
        throw new Error("command vanished");
      }
      if (command.status === "applied") {
        const note =
          typeof command.result?.message === "string"
            ? command.result.message
            : undefined;
        show({
          id: commandId,
          status: "applied",
          label,
          detail: note,
          error: false,
        });
        await queryClient.invalidateQueries();
      } else {
        show({
          id: commandId,
          status: command.status,
          label,
          detail: command.problem?.detail || "The command did not apply.",
          error: true,
        });
        await queryClient.invalidateQueries();
      }
      return command;
    },
    [queryClient, show],
  );

  const value: CommandsValue = {
    runCommand,
    lastCommand,
    busy: busyIds.length > 0,
  };

  return (
    <CommandsContext.Provider value={value}>
      {children}
      <div
        className={`toast${toast?.error ? " toast-error" : ""}`}
        role="status"
        aria-live="polite"
        aria-atomic="true"
        style={{ display: toast ? undefined : "none" }}
      >
        {toast ? (
          <>
            <span aria-hidden="true">
              {toast.error ? "✕" : toast.status === "applied" ? "✓" : "•"}
            </span>
            <span>
              <strong>{toast.label}</strong> — {toast.status}
              {toast.detail ? `. ${toast.detail}` : ""}
            </span>
          </>
        ) : null}
      </div>
    </CommandsContext.Provider>
  );
}

export function useCommands(): CommandsValue {
  const value = useContext(CommandsContext);
  if (!value) throw new Error("useCommands must be used inside CommandsProvider");
  return value;
}
