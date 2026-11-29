import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Auth pages call cookies()/Supabase at request time. Cache Components
  // (PPR) would force Suspense/"instant=false" on every such route; keep
  // the POC deploy simple and opt out until we adopt that model.
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
