import React from "react";
import ReactDOM from "react-dom/client";
import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import "@fontsource/figtree/400.css";
import "@fontsource/figtree/500.css";
import "@fontsource/figtree/700.css";
import "@fontsource/figtree/800.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/components.css";
import "./styles/pages.css";
import App from "./App";
import { ApiError, isMock } from "./api/client";
import { toast } from "./lib/toast";

const queryClient = new QueryClient({
  queryCache: new QueryCache({
    // Background refetch failures shouldn't spam; only toast when there's cached data to fall back on.
    onError: (err, query) => {
      if (query.state.data !== undefined) toast.error(err.message);
    },
  }),
  mutationCache: new MutationCache({
    onError: (err, _v, _c, m) => {
      if (!m.options.onError) toast.error(err.message);
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: (n, err) => !(err instanceof ApiError && err.status >= 400 && err.status < 500) && n < 2,
      refetchOnWindowFocus: true,
    },
  },
});

isMock(); // latch ?mock=1 into sessionStorage before the router rewrites the URL

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  });
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </React.StrictMode>,
);
