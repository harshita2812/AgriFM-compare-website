const apiOrigin = process.env.AGRIFM_API_ORIGIN || "http://127.0.0.1:8000";

/** @type {import("next").NextConfig} */
const nextConfig = {
  // Keep the production output separate so an active local dev server can stay up during builds.
  distDir: process.env.NODE_ENV === "production" ? ".next-build" : ".next",
  experimental: {
    externalDir: true,
    // Registering the AgriFieldNet import verifies ~17,600 files on disk; on a cold cache this exceeds
    // the default 30 s rewrite-proxy timeout, which surfaced as a 500 in the UI.
    proxyTimeout: 600000,
  },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiOrigin}/api/:path*` }];
  },
};

export default nextConfig;
