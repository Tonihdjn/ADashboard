/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: {
    // The /api rewrite proxy cuts requests after 30 s by default; agent answers (Multi Task,
    // fallback models) can take minutes, so allow 10 minutes.
    proxyTimeout: 10 * 60 * 1000,
  },
  async rewrites() {
    const target = process.env.API_PROXY_TARGET || "http://localhost:8000";
    return [{ source: "/api/:path*", destination: `${target}/api/:path*` }];
  },
};

export default nextConfig;
