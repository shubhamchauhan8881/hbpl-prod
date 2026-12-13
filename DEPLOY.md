# Ubuntu deployment

This project runs as a Next.js frontend and a Django API behind Nginx. For a new deployment alongside an existing HBPL site, keep the existing application and database configuration in place until the replacement has been verified.

## Prepare the server

Install Python 3 with venv support, Node.js, PostgreSQL client tools, Redis, Nginx, Git, and PM2. Clone this repository to `/var/www/hbpl-prod`. Keep production credentials outside Git.

The PM2 configuration accepts these deployment settings:

- `HBPL_ROOT`: project directory (defaults to the directory containing `ecosystem.config.js`)
- `HBPL_ENV_PATH`: path to the production environment file
- `HBPL_NEXT_PORT`: frontend port (defaults to `3001`)
- `HBPL_DJANGO_PORT`: API and websocket port (defaults to `8003`)
- `NEXT_PUBLIC_API_URL`: public API origin, for example `https://example.org`
- `PRIVATE_MEDIA_ROOT`: private upload directory

For an existing HBPL installation, point `HBPL_ENV_PATH` at its environment file and configure `PRIVATE_MEDIA_ROOT` and `backend/media` to use the existing upload storage. Confirm the environment file's `DATABASE_URL` targets the intended database before running migrations.

## Install and build

```bash
cd /var/www/hbpl-prod/backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python manage.py check
python manage.py migrate

cd /var/www/hbpl-prod/frontend
npm ci
NEXT_PUBLIC_API_URL=https://example.org npm run build
```

On Ubuntu, WeasyPrint needs Pango, HarfBuzz, GDK Pixbuf, and shared-mime-info runtime libraries. Install the packages listed by the WeasyPrint Linux installation guide before starting Django.

## Start and switch Nginx

Start the PM2 services with `HBPL_ROOT`, `HBPL_ENV_PATH`, `HBPL_NEXT_PORT`, and `HBPL_DJANGO_PORT` set. Verify the frontend, API, and websocket endpoints directly on localhost. Then update the existing Nginx site's upstream ports to the new ports and reload Nginx after `nginx -t` succeeds. Keep the previous app available until the new routes work through the public hostname.

Run Celery against the same broker only after stopping the previous worker, to prevent two code versions from consuming the same task queue. Save the verified PM2 process list with `pm2 save`.
