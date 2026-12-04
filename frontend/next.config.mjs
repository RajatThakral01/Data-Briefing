import { dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = dirname(fileURLToPath(import.meta.url));

/** @type {import('next').NextConfig} */
const nextConfig = {
  // A self-contained server for the Docker image (node server.js).
  output: "standalone",
  // This folder is the project root, whatever lockfiles exist higher up the disk.
  outputFileTracingRoot: root,
  turbopack: { root },
};

export default nextConfig;
