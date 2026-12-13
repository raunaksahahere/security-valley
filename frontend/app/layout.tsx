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

// Clerk's sign-in card in the site's flat orange and cream, with no gradients or glows
const clerkLook = {
  variables: { colorPrimary: "#ff8a1f", colorPrimaryForeground: "#1d0c00", colorBackground: "#f8f4ee", colorForeground: "#111112", borderRadius: "14px", fontFamily: "inherit" },
  elements: {
    formButtonPrimary: { boxShadow: "none !important", fontWeight: 700, "&::after": { display: "none" } },
    cardBox: { boxShadow: "none" },
  },
};
const clerkWords = {
  signIn: { start: { title: "Sign in to Security Valley", subtitle: "Welcome back. Sign in to continue." } },
  signUp: { start: { title: "Create your Security Valley account" } },
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Rendered per request, because the nonce from proxy.ts is different every time
  await connection();

  return (
    // dynamic lets Clerk read the nonce from proxy.ts for its own scripts
    <ClerkProvider dynamic signInUrl="/sign-in" signUpUrl="/sign-up" appearance={clerkLook} localization={clerkWords}>
      <html lang="en" data-scroll-behavior="smooth">
        <body className={hostGrotesk.className}>{children}</body>
      </html>
    </ClerkProvider>
  );
}
