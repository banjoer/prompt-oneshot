import { useQuery } from "@tanstack/react-query";
import { api, setCsrfToken } from "../data/client";
import type { AuthMe, StatusResponse } from "../data/contracts";
import { keys } from "./keys";

export function useStatus() {
  return useQuery({
    queryKey: keys.status,
    queryFn: () => api.get<StatusResponse>("/status"),
    refetchInterval: 15000,
  });
}

export function useMe() {
  return useQuery({
    queryKey: keys.me,
    queryFn: async (): Promise<AuthMe | null> => {
      try {
        const me = await api.get<AuthMe>("/auth/me");
        setCsrfToken(me.csrfToken);
        return me;
      } catch {
        setCsrfToken(null);
        return null;
      }
    },
    retry: false,
    staleTime: 30000,
  });
}

export function useClockOffset(): number {
  const { data } = useStatus();
  return data?.demoClockOffsetSeconds ?? 0;
}
