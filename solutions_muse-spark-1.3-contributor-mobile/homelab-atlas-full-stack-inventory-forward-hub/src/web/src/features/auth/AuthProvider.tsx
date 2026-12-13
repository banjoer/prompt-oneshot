import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  type ReactNode,
} from "react";
import { useQuery } from "@tanstack/react-query";
import type { AuthMe } from "../../lib/data/contracts";
import * as api from "../../lib/data/client";
import { queryKeys } from "../../lib/query/keys";
import { queryClient } from "../../lib/query/client";

interface AuthContextValue {
  user: string | null;
  csrfToken: string;
  loading: boolean;
  error: Error | null;
  signIn: (password: string) => Promise<AuthMe>;
  signOut: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const query = useQuery({
    queryKey: queryKeys.me,
    queryFn: api.fetchMe,
    staleTime: Infinity,
    retry: false,
    refetchOnMount: "always",
  });

  useEffect(() => {
    if (query.data) api.setCsrfToken(query.data.csrfToken);
    else if (query.data === null) api.setCsrfToken("");
  }, [query.data]);

  useEffect(() => {
    const onUnauthorized = () => {
      api.setCsrfToken("");
      queryClient.setQueryData(queryKeys.me, null);
    };
    window.addEventListener("atlas:unauthorized", onUnauthorized);
    return () => window.removeEventListener("atlas:unauthorized", onUnauthorized);
  }, []);

  const signIn = useCallback(async (password: string) => {
    const me = await api.login("admin", password);
    api.setCsrfToken(me.csrfToken);
    queryClient.setQueryData(queryKeys.me, me);
    return me;
  }, []);

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      /* the cookie may already be gone */
    }
    api.setCsrfToken("");
    queryClient.setQueryData(queryKeys.me, null);
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== "auth" });
  }, []);

  const refresh = useCallback(async () => {
    const me = await api.fetchMe();
    api.setCsrfToken(me?.csrfToken || "");
    queryClient.setQueryData(queryKeys.me, me);
  }, []);

  const value = useMemo<AuthContextValue>(
    () => ({
      user: query.data?.user ?? null,
      csrfToken: query.data?.csrfToken ?? "",
      loading: query.isPending,
      error: (query.error as Error) || null,
      signIn,
      signOut,
      refresh,
    }),
    [query.data, query.isPending, query.error, signIn, signOut, refresh],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used inside AuthProvider");
  return context;
}
