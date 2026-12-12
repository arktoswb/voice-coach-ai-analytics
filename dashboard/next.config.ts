import type { NextConfig } from "next";

// uv run dev sets BACKEND_URL from configs/system/server.json. The page calls
// the backend through /api/, so the browser needs no CORS and no backend URL.
const backendUrl = process.env.BACKEND_URL;

const nextConfig: NextConfig = {
  async rewrites() {
    if (!backendUrl) {
      return [];
    }
    return [{ source: "/api/:path*", destination: `${backendUrl}/:path*` }];
  },
};

export default nextConfig;
