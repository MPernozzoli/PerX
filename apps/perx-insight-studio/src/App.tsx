"use client";

import { Toaster } from "@perx/ui/components/ui/toaster";
import { Toaster as Sonner } from "@perx/ui/components/ui/sonner";
import { TooltipProvider } from "@perx/ui/components/ui/tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import Index from "./screens/Index";
import ComeFunziona from "./screens/ComeFunziona";
import NotFound from "./screens/NotFound";
import Unsubscribe from "./screens/Unsubscribe";
import Legal from "./screens/Legal";
import type { Locale, MarketingPage } from "./i18n/marketing";

const queryClient = new QueryClient();

type AppProps = {
  locale: Locale;
  page: MarketingPage;
};

const App = ({ locale, page }: AppProps) => (
  <QueryClientProvider client={queryClient}>
    <TooltipProvider>
      <Toaster />
      <Sonner />
      {page === "home" && <Index locale={locale} />}
      {page === "journey" && <ComeFunziona locale={locale} />}
      {page === "unsubscribe" && <Unsubscribe locale={locale} />}
      {(page === "privacy" || page === "cookies") && <Legal locale={locale} page={page} />}
      {page === "not-found" && <NotFound locale={locale} />}
    </TooltipProvider>
  </QueryClientProvider>
);

export default App;
