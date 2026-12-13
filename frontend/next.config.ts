import type { NextConfig } from "next";

const nextConfig: NextConfig = {
	experimental: {
		cpus: 1,
		staticGenerationMaxConcurrency: 1,
		preloadEntriesOnStart: false,
	},
	allowedDevOrigins: [
		"da4d-2409-40e3-17e-f7a3-6d82-b023-77b7-c338.ngrok-free.app",
	],
};

export default nextConfig;
