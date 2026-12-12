import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { connection } from "next/server";
import "./globals.css";

const hostGrotesk = localFont({ src: "./host-grotesk.woff2", weight: "300 800" });

export const metadata: Metadata = {
  title: "Security Valley: the pentest CLI that remembers",
  description: "An AI pentesting CLI that remembers every assessment, re-tests old findings and catches bugs that come back.",
};

export const viewport: Viewport = { themeColor: "#1c1c1d" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Rendered per request, because the nonce from proxy.ts is different every time
  await connection();

  return (
    <html lang="en" data-scroll-behavior="smooth">
      <body className={hostGrotesk.className}>{children}</body>
    </html>
  );
}
