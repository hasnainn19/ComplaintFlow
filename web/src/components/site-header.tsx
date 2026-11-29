import Link from "next/link";

import { ConnectionStatus } from "./connection-status";
import { SiteNav } from "./site-nav";
import { ThemeToggle } from "./theme-toggle";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-10 border-b border-foreground/10 bg-background/90 backdrop-blur">
      <div className="mx-auto flex w-full max-w-6xl flex-wrap items-center gap-x-4 gap-y-3 px-6 py-4">
        <div className="flex items-baseline gap-3">
          <Link href="/" className="text-2xl font-semibold tracking-tight">
            ComplaintFlow
          </Link>
          <ConnectionStatus />
        </div>

        {/* On narrow screens the toggle stays beside the name and the links move to a row of their own */}
        <div className="order-last w-full sm:order-none sm:ml-auto sm:w-auto">
          <SiteNav />
        </div>
        <div className="ml-auto sm:ml-0">
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
