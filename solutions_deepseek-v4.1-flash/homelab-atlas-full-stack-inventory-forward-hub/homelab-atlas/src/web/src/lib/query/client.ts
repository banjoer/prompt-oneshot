import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "../data/client";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: (attempt, error) => {
        if (error instanceof ApiError && error.status < 500) return false;
        return attempt < 2;
      },
      refetchOnWindowFocus: false,
      staleTime: 4_000,
    },
  },
});
