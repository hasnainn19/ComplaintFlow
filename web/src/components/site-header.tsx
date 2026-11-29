import Link from "next/link";

import { ConnectionStatus } from "./connection-status";
import { MobileMenu } from "./mobile-menu";
import { SiteNav } from "./site-nav";
import { ThemeToggle } from "./theme-toggle";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-10 border-b border-foreground/10 bg-background/90 backdrop-blur">
      <div className="mx-auto flex w-full max-w-6xl items-center gap-4 px-6 py-4">
        {/* The status's text lines up with the name's text; with only its dot showing, it is centred */}
        <div className="flex items-center gap-3 sm:items-baseline">
          <Link href="/" className="text-xl font-semibold tracking-tight lg:text-2xl">
            ComplaintFlow
          </Link>
          <ConnectionStatus />
        </div>

        <div className="ml-auto flex items-center gap-1">
          <SiteNav />
          <ThemeToggle />
          <MobileMenu />
        </div>
      </div>
    </header>
  );
}
