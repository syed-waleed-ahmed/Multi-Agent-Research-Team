import { Suspense } from "react";
import { Outlet, ScrollRestoration } from "react-router";
import { usePageFocus } from "../../hooks/usePageFocus";
import { Footer } from "./Footer";
import { Header } from "./Header";
import { PageFallback } from "./PageFallback";
import { ServerStatusBanner } from "./ServerStatusBanner";
import { SkipLink } from "./SkipLink";

/** The public pages: what this is, before anybody works with it. */
export function Layout() {
  const mainRef = usePageFocus();
  return (
    <div className="flex min-h-dvh flex-col">
      <SkipLink />
      <Header />
      <ServerStatusBanner />
      <main ref={mainRef} id="main" tabIndex={-1} className="flex-1 focus:outline-none">
        <Suspense fallback={<PageFallback />}>
          <Outlet />
        </Suspense>
      </main>
      <Footer />
      <ScrollRestoration />
    </div>
  );
}
