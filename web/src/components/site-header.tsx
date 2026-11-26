import Link from "next/link";

import { ConnectionStatus } from "./connection-status";
import { SiteNav } from "./site-nav";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-10 border-b border-foreground/10 bg-background/90 backdrop-blur">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center justify-between gap-4 px-6 py-4">
        <div className="flex items-center gap-3">
          <Link href="/" className="font-semibold tracking-tight">
            ComplaintFlow
          </Link>
          <ConnectionStatus />
        </div>
        <SiteNav />
      </div>
    </header>
  );
}
