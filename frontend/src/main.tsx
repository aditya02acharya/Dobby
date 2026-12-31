import { CSPProvider } from "@base-ui/react/csp-provider";
import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createQueryClient } from "@/api/client";
import { createAppRouter } from "@/app/routes";
import "@/styles/index.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root");

// A browser asks for a face once. The first text of a job may come while the server is away, so this one is asked for now.
document.fonts.load('1em "Faustina"').catch(() => undefined);

const client = createQueryClient();
const router = createAppRouter();

createRoot(root).render(
  <StrictMode>
    {/* The content security policy allows no <style> elements made by scripts. */}
    <CSPProvider disableStyleElements>
      <QueryClientProvider client={client}>
        <RouterProvider router={router} />
      </QueryClientProvider>
    </CSPProvider>
  </StrictMode>,
);
