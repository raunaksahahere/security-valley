import { clerkMiddleware } from "@clerk/nextjs/server";

/**
 * Clerk reads who is signed in for every page; each page that needs an account checks it.
 * This also sets the page's security policy, with a new nonce for every view, so only
 * scripts that Next.js and Clerk rendered can run.
 */
export default clerkMiddleware({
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
