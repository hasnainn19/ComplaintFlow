"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Sections of the home page, then pages of their own
const LINKS = [
  { href: "/#live", label: "Live" },
  { href: "/#try", label: "Try it" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#results", label: "Results" },
  { href: "/#about", label: "About" },
  { href: "/review", label: "Review" },
] as const;

export function SiteNav() {
  const pathname = usePathname();

  return (
    <nav aria-label="Main" className="overflow-x-auto">
      <ul className="flex text-sm sm:gap-1">
        {LINKS.map(({ href, label }) => {
          const active = pathname === href;

          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`whitespace-nowrap rounded-md px-2 py-2 transition-colors sm:px-3 ${
                  active
                    ? "bg-foreground text-background"
                    : "text-foreground/70 hover:bg-foreground/5 hover:text-foreground"
                }`}
              >
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
