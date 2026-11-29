"use client";

import { useTheme } from "next-themes";
import { useSyncExternalStore } from "react";
import { LuMoon, LuSun } from "react-icons/lu";

const subscribe = () => () => {};

/** False during server rendering and hydration, true once running in the browser. */
function useHasMounted(): boolean {
  return useSyncExternalStore(subscribe, () => true, () => false);
}

export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const hasMounted = useHasMounted();

  // The theme is only known in the browser, so the icon waits until then
  const isDark = hasMounted && resolvedTheme === "dark";
  const label = isDark ? "Switch to light mode" : "Switch to dark mode";

  return (
    <button
      type="button"
      onClick={() => setTheme(isDark ? "light" : "dark")}
      aria-label={label}
      title={label}
      className="grid size-10 place-items-center rounded-md text-foreground/70 transition-colors hover:bg-foreground/5 hover:text-foreground"
    >
      {hasMounted && (isDark ? <LuSun className="size-6" /> : <LuMoon className="size-6" />)}
    </button>
  );
}
