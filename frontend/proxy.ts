import { clerkMiddleware } from "@clerk/nextjs/server";
import { NextResponse } from "next/server";

/**
 * Clerk reads who is signed in for every page; each page that needs an account checks it.
 * This also sets the page's security policy, with a new nonce for every view, so only
 * scripts that Next.js and Clerk rendered can run.
 */
export default clerkMiddleware(async (auth, req) => {
  // Someone signed in who arrives at the home page from outside goes to their dashboard.
  // A click from inside the site still reaches the home page.
  if (req.nextUrl.pathname !== "/") return;
  const from = req.headers.get("referer");
  if (from && URL.canParse(from) && new URL(from).host === req.nextUrl.host) return;
  if ((await auth()).userId) return NextResponse.redirect(new URL("/dashboard", req.url));
}, {
  signInUrl: "/sign-in",
  signUpUrl: "/sign-up",
  // Checks sessions with the instance's public key, without a network call, when it is set
  jwtKey: process.env.CLERK_JWT_KEY,
  contentSecurityPolicy: {
    strict: true,
    directives: {
      "font-src": ["self"],
      "base-uri": ["none"],
      "object-src": ["none"],
      "frame-ancestors": ["none"],
    },
  },
});

export const config = {
  matcher: [
    // Pages, but not Next.js internals, static files or /api, which goes on to the backend
    "/((?!_next|api|[^?]*\\.(?:html?|css|js(?!on)|jpe?g|webp|png|gif|svg|ttf|woff2?|ico|csv|docx?|xlsx?|zip|webmanifest)).*)",
  ],
};
