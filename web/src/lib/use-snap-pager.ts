"use client";

import { useEffect, useRef, useState } from "react";

/**
 * Follows which page of a horizontal snap scroller is in view and how tall it is,
 * so the scroller can be exactly as tall as the page being shown.
 */
export function useSnapPager() {
  const scrollerRef = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);
  const [height, setHeight] = useState<number>();

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;

    // The page whose left edge is nearest the scroller's is the one in view
    const follow = () => {
      const left = scroller.getBoundingClientRect().left;
      const offsets = [...scroller.children].map((page) => Math.abs(page.getBoundingClientRect().left - left));
      setActive(offsets.indexOf(Math.min(...offsets)));
    };

    scroller.addEventListener("scroll", follow, { passive: true });

    return () => scroller.removeEventListener("scroll", follow);
  }, []);

  useEffect(() => {
    const page = scrollerRef.current?.children[active];
    if (!page) return;

    // Cards arriving or leaving change the page's height while it is shown
    const observer = new ResizeObserver(([entry]) => setHeight(entry.borderBoxSize[0].blockSize));
    observer.observe(page);

    return () => observer.disconnect();
  }, [active]);

  const show = (index: number) => {
    scrollerRef.current?.children[index]?.scrollIntoView({ block: "nearest", inline: "start" });
  };

  return { scrollerRef, active, height, show };
}
