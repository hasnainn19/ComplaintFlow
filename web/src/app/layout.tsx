import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";

import { ConnectionStatus } from "@/components/connection-status";
import { SiteNav } from "@/components/site-nav";
import { LiveStreamProvider } from "@/lib/live-stream";

import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: {
    template: "%s · ComplaintFlow",
    default: "ComplaintFlow",
  },
  description: "A live AI complaint-triage pipeline on real CFPB consumer complaints.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      // Leaves room for the sticky header when jumping to a section
      className={`${geistSans.variable} ${geistMono.variable} h-full scroll-pt-28 antialiased sm:scroll-pt-20`}
    >
      <body className="flex min-h-full flex-col font-sans">
        <LiveStreamProvider>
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

          <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">{children}</main>
        </LiveStreamProvider>
      </body>
    </html>
  );
}
