import Link from "next/link";

import { RepoLink } from "./repo-link";

// Sections of the home page, then pages of their own
export const NAV_LINKS = [
  { href: "/#live", label: "Live" },
  { href: "/#try", label: "Try it" },
  { href: "/#how-it-works", label: "How it works" },
  { href: "/#evaluations", label: "Evaluations" },
  { href: "/#about", label: "About" },
  { href: "/review", label: "Review" },
] as const;

/** The navbar's links on wide screens; narrower screens use the menu instead. */
export function SiteNav() {
  return (
    <nav aria-label="Main" className="hidden lg:block">
      <ul className="flex items-center gap-1 text-base">
        {NAV_LINKS.map(({ href, label }) => (
          <li key={href}>
            <Link
              href={href}
              className="block whitespace-nowrap rounded-md px-3 py-2 text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
            >
              {label}
            </Link>
          </li>
        ))}
        <li>
          <RepoLink />
        </li>
      </ul>
    </nav>
  );
}
