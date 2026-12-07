import type { NextConfig } from "next";

// Statischer Export für GitHub Pages. Unter https://<user>.github.io/<repo>/ braucht es einen basePath,
// den der Workflow als NEXT_PUBLIC_BASE_PATH setzt (lokal leer).
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || "";

const nextConfig: NextConfig = {
  output: "export",
  basePath,
  trailingSlash: true,
  images: { unoptimized: true },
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
