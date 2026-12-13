import { QueryClient } from "@tanstack/react-query";
import { isProblemError } from "../data/client";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 4000,
      gcTime: 5 * 60 * 1000,
      retry: (failureCount, error) => {
        if (isProblemError(error) && error.status < 500) return false;
        return failureCount < 1;
      },
      refetchOnWindowFocus: true,
    },
    mutations: {
      retry: false,
    },
  },
});
