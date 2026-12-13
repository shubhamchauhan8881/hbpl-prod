const fs = require("fs");
const path = require("path");

const root = process.env.HBPL_ROOT || path.resolve(__dirname);
const envPath = process.env.HBPL_ENV_PATH || path.join(root, ".env");
const nextPort = process.env.HBPL_NEXT_PORT || "3001";
const djangoPort = process.env.HBPL_DJANGO_PORT || "8003";

function loadEnv(file) {
  if (!fs.existsSync(file)) {
    throw new Error(`Missing environment file: ${file}`);
  }

  return Object.fromEntries(
    fs
      .readFileSync(file, "utf8")
      .split(/\r?\n/)
      .flatMap((line) => {
        const value = line.trim();
        if (!value || value.startsWith("#")) return [];

        const match = value.match(/^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$/);
        if (!match) return [];

        let [, key, parsed] = match;
        parsed = parsed.trim();
        if (
          (parsed.startsWith('"') && parsed.endsWith('"')) ||
          (parsed.startsWith("'") && parsed.endsWith("'"))
        ) {
          parsed = parsed.slice(1, -1);
        }

        return [[key, parsed]];
      }),
  );
}

const env = {
  ...loadEnv(envPath),
  NEXT_PUBLIC_API_URL: process.env.NEXT_PUBLIC_API_URL || "https://myhbpl.org",
  PRIVATE_MEDIA_ROOT:
    process.env.PRIVATE_MEDIA_ROOT || "/var/www/hbpl/backend/private_media",
};

module.exports = {
  apps: [
    {
      name: "hbpl-prod-nextjs",
      script: "./node_modules/next/dist/bin/next",
      args: `start -p ${nextPort}`,
      cwd: `${root}/frontend`,
      interpreter: "none",
      env: { ...env, NODE_ENV: "production" },
      autorestart: true,
      restart_delay: 5000,
      watch: false,
      max_memory_restart: "300M",
    },
    {
      name: "hbpl-prod-django",
      script: path.join(root, "backend", ".venv", "bin", "gunicorn"),
      args: `hbpl_project.asgi:application -k uvicorn.workers.UvicornWorker --bind 127.0.0.1:${djangoPort} --workers 2 --timeout 120`,
      cwd: `${root}/backend`,
      interpreter: "none",
      env,
      autorestart: true,
      restart_delay: 5000,
      watch: false,
    },
    {
      name: "hbpl-prod-celery",
      script: path.join(root, "backend", ".venv", "bin", "celery"),
      args: "-A hbpl_project worker --loglevel=INFO --concurrency=1",
      cwd: `${root}/backend`,
      interpreter: "none",
      env,
      autorestart: true,
      restart_delay: 5000,
      watch: false,
    },
  ],
};
