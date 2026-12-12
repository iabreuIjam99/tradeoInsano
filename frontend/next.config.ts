import type { NextConfig } from "next";

const isDev = process.env.NODE_ENV === "development";

// The browser talks to the panel (same origin) and to the local FastAPI API.
// If NEXT_PUBLIC_API_URL points at another origin, add it here too or the
// browser will block the requests.
const API_ORIGINS = ["http://127.0.0.1:8000"];

const contentSecurityPolicy = [
  "default-src 'self'",
  // Next.js injects inline bootstrap scripts. `unsafe-eval` is only needed by
  // the dev server (React Refresh / Turbopack HMR); production builds omit it.
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  `connect-src 'self' ${API_ORIGINS.join(" ")}${
    isDev ? " ws://127.0.0.1:3000 ws://localhost:3000" : ""
  }`,
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "object-src 'none'",
].join("; ");

const nextConfig: NextConfig = {
  /* config options here */
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          {
            key: "Content-Security-Policy",
            value: contentSecurityPolicy,
          },
          {
            key: "X-Content-Type-Options",
            value: "nosniff",
          },
          {
            key: "Referrer-Policy",
            value: "no-referrer",
          },
          {
            key: "X-Frame-Options",
            value: "DENY",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
