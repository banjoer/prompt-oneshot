import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { ApiError, api, setCsrfToken } from "../../lib/data/client";
import { keys } from "../../lib/query/keys";

interface AuthValue {
  authenticated: boolean;
  user: string | null;
  csrfToken: string | null;
  ready: boolean;
  error: ApiError | null;
  login: (password: string) => Promise<void>;
  logout: () => Promise<void>;
  retry: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const meQuery = useQuery({
    queryKey: keys.me,
    queryFn: api.me,
    retry: false,
    staleTime: 10 * 60 * 1000,
    gcTime: 30 * 60 * 1000,
  });

  useEffect(() => {
    setCsrfToken(meQuery.data?.csrfToken);
  }, [meQuery.data]);

  const error =
    meQuery.error instanceof ApiError && meQuery.error.status !== 401
      ? meQuery.error
      : null;

  const value = useMemo<AuthValue>(
    () => ({
      authenticated: Boolean(meQuery.data?.authenticated),
      user: meQuery.data?.user ?? null,
      csrfToken: meQuery.data?.csrfToken ?? null,
      ready: !meQuery.isLoading,
      error,
      login: async (password: string) => {
        await api.login(password);
        await queryClient.invalidateQueries({ queryKey: keys.me });
        await queryClient.invalidateQueries({ queryKey: keys.status });
      },
      logout: async () => {
        try {
          await api.logout();
        } finally {
          setCsrfToken("");
          queryClient.clear();
        }
      },
      retry: () => {
        void meQuery.refetch();
      },
    }),
    [meQuery.data, meQuery.isLoading, error, queryClient, meQuery],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
