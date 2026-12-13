import { ClerkProvider } from "@clerk/nextjs";
import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { connection } from "next/server";
import "./globals.css";

const hostGrotesk = localFont({ src: "./host-grotesk.woff2", weight: "300 800" });

export const metadata: Metadata = {
  title: "Security Valley: the pentest memory for your coding agent",
  description: "An MCP server and CLI that remember every security assessment, re-test old findings and catch bugs that come back.",
};

export const viewport: Viewport = { themeColor: "#1c1c1d" };

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Rendered per request, because the nonce from proxy.ts is different every time
  await connection();

  return (
    // dynamic lets Clerk read the nonce from proxy.ts for its own scripts
    <ClerkProvider dynamic signInUrl="/sign-in" signUpUrl="/sign-up" appearance={{ variables: { colorPrimary: "#1c1c1d" } }}>
      <html lang="en" data-scroll-behavior="smooth">
        <body className={hostGrotesk.className}>{children}</body>
      </html>
    </ClerkProvider>
  );
}
