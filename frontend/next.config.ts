import type { NextConfig } from "next";

const backend = process.env.BACKEND_URL ?? "https://security-valley-showcase.onrender.com";

const config: NextConfig = {
  poweredByHeader: false,
  // Lets `next dev` serve its scripts and live reload through an ngrok tunnel as well as localhost
  allowedDevOrigins: ["*.ngrok-free.dev", "*.ngrok-free.app", "*.ngrok.app", "*.ngrok.dev"],
  agentRules: false,
  experimental: { agentUpgrade: false },
  // The browser only ever talks to this site. /api is passed on to the showcase API in backend/.
  rewrites: async () => [{ source: "/api/:path*", destination: `${backend}/api/:path*` }],
  headers: async () => [
    {
      source: "/(.*)",
      headers: [
        { key: "X-Content-Type-Options", value: "nosniff" },
        { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
      ],
    },
  ],
};

export default config;
