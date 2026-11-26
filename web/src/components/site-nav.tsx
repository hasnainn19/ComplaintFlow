"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

// Sections of the home page, then pages of their own
const LINKS = [
  { href: "/#live", label: "Live" },
  { href: "/#try", label: "Try it" },
  { href: "/#results", label: "Results" },
  { href: "/review", label: "Review" },
] as const;

export function SiteNav() {
  const pathname = usePathname();

  return (
    <nav aria-label="Main">
      <ul className="flex gap-1 text-sm">
        {LINKS.map(({ href, label }) => {
          const active = pathname === href;

          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? "page" : undefined}
                className={`rounded-md px-3 py-2 transition-colors ${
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
