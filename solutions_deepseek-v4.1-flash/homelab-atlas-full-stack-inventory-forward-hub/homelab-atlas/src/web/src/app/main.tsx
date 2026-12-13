import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router";

import "./../styles/tokens.css";
import "./../styles/global.css";
import { queryClient } from "../lib/query/client";
import { CommandsProvider } from "../lib/query/commands";
import { AuthProvider } from "../features/auth/AuthProvider";
import { AppRoutes } from "./router";

const root = document.getElementById("root");
if (!root) throw new Error("root element missing");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <CommandsProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </CommandsProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
