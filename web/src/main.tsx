import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.tsx";
import { startBrowserEngine } from "./engine";
import "./index.css";
import { useDesign } from "./store";

// ?preset=<id> opens that device (a shareable link); the server rejects an unknown id
const asked = new URLSearchParams(location.search).get("preset");
if (asked) useDesign.getState().setPreset(asked);

const queryClient = new QueryClient({
  defaultOptions: { queries: { refetchOnWindowFocus: false } },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);

// once the first screen is up, load the engine into the browser so later edits need no round trip
const idle = window.requestIdleCallback ?? ((cb: () => void) => setTimeout(cb, 300));
idle(() => startBrowserEngine(import.meta.env.BASE_URL));
