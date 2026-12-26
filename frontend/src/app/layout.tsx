import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import type { ReactNode } from "react";
import { AppProviders } from "@/components/providers/AppProviders";
import { Navbar } from "@/components/layout/Navbar";
import "./globals.css";

const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-jetbrains-mono",
  display: "swap",
});

export const metadata: Metadata = {
  title: "KRICKBUZZ LIVE — Real-Time Cricket Match Centre",
  description:
    "Live ball-by-ball cricket scorecards, AI commentary, over predictions, fan chat, and grounded match intelligence.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${inter.variable} ${jetbrainsMono.variable}`}>
      <body className="min-h-screen bg-[#080a0c] font-sans text-[#f4f6f8] antialiased">
        <AppProviders>
          <div className="flex min-h-screen flex-col">
            <Navbar />
            <main className="flex-1">{children}</main>
            <footer className="border-t border-[#1c2228] bg-[#080a0c] py-5 text-xs text-[#7c8793]">
              <div className="mx-auto flex max-w-7xl flex-col gap-2 px-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
                <p className="font-medium tracking-wide text-[#9aa4af]">
                  KRICKBUZZ LIVE
                </p>
                <p>
                  Real-time Django Channels &amp; Gemini Match Centre · All stats sourced from PostgreSQL.
                </p>
              </div>
            </footer>
          </div>
        </AppProviders>
      </body>
    </html>
  );
}
