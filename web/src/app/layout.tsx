import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";

import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { ThemeProvider } from "@/components/theme-provider";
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
      // next-themes sets the theme class on <html> before React hydrates
      suppressHydrationWarning
      // Leaves room for the sticky header when jumping to a section
      className={`${geistSans.variable} ${geistMono.variable} h-full scroll-pt-36 antialiased sm:scroll-pt-24`}
    >
      <body className="flex min-h-full flex-col font-sans">
        <ThemeProvider>
          <LiveStreamProvider>
            <SiteHeader />

            <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-10">{children}</main>

            <SiteFooter />
          </LiveStreamProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
