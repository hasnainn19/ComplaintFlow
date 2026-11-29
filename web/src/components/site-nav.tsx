import Link from "next/link";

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
  return (
    <nav aria-label="Main">
      <ul className="flex flex-wrap text-base sm:gap-1">
        {LINKS.map(({ href, label }) => (
          <li key={href}>
            <Link
              href={href}
              className="block whitespace-nowrap rounded-md px-2 py-2 text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground sm:px-3"
            >
              {label}
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
