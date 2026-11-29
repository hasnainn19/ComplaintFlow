"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { LuMenu, LuX } from "react-icons/lu";

import { RepoLink } from "./repo-link";
import { NAV_LINKS } from "./site-nav";

/** A menu button for narrow screens, opening the navbar's links in a panel below the header. */
export function MobileMenu() {
  const [open, setOpen] = useState(false);

  useEffect(() => {
    if (!open) {
      return;
    }

    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
      }
    };

    window.addEventListener("keydown", closeOnEscape);
    return () => window.removeEventListener("keydown", closeOnEscape);
  }, [open]);

  const label = open ? "Close menu" : "Open menu";

  return (
    <div className="lg:hidden">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        aria-expanded={open}
        aria-controls="mobile-menu"
        aria-label={label}
        title={label}
        className="grid size-10 place-items-center rounded-md text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
      >
        {open ? <LuX className="size-6" /> : <LuMenu className="size-6" />}
      </button>

      {open && (
        // Positioned against the sticky header, so it opens just below it
        <nav
          id="mobile-menu"
          aria-label="Main"
          className="absolute inset-x-0 top-full border-b border-foreground/10 bg-background px-6 pb-4"
        >
          <ul className="flex flex-col text-base">
            {NAV_LINKS.map(({ href, label }) => (
              <li key={href}>
                <Link
                  href={href}
                  onClick={() => setOpen(false)}
                  className="block rounded-md py-3 text-foreground/80 transition-colors hover:text-foreground"
                >
                  {label}
                </Link>
              </li>
            ))}
          </ul>
          <div className="-ml-2 mt-1">
            <RepoLink />
          </div>
        </nav>
      )}
    </div>
  );
}
