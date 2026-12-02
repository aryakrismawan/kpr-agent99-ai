import type { NextConfig } from "next";

/**
 * Two build targets:
 *  - default (`npm run build`): `standalone` server, used by the Docker image.
 *  - static (`npm run build:static`, sets NEXT_OUTPUT=export): plain files in `out/` for static
 *    hosting such as Cloudflare. Security headers then come from `public/_headers`.
 */
const staticExport = process.env.NEXT_OUTPUT === "export";

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
];

const nextConfig: NextConfig = {
  output: staticExport ? "export" : "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  ...(staticExport
    ? {}
    : {
        async headers() {
          return [{ source: "/(.*)", headers: securityHeaders }];
        },
      }),
};

export default nextConfig;
