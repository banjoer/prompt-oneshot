import { useQuery } from "@tanstack/react-query";

import { api } from "../data/client";
import { keys } from "./keys";

export function useClockOffset(): number {
  const { data } = useQuery({
    queryKey: keys.status,
    queryFn: api.status,
    staleTime: 10_000,
    retry: false,
  });
  return data?.demoClockOffsetSeconds ?? 0;
}
