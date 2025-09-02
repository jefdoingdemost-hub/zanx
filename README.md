# Zanx Records — Full-Stack Flask App

Features:
- Public site with news/alerts and an application CTA
- $2 application fee via Stripe Checkout
- Post-payment application form (name, email, links, demo upload)
- Admin panel (owner + up to 3 members) to manage news and view applications
- File uploads stored at `/uploads`
- SQLite database by default

## Quick Start (Local)

1. Install Python 3.11+
2. Clone/unzip this folder, then:
   ```bash
   cd zanx-records-site
   python -m venv .venv && source .venv/bin/activate  # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   cp .env.example .env
   # Open .env and fill FLASK_SECRET, ADMIN_EMAIL, ADMIN_PASSWORD, STRIPE_SECRET
   flask --app app db-init  # create DB and owner user
   flask --app app run --debug
   ```
3. Visit http://localhost:5000
4. Admin login: http://localhost:5000/admin/login

## Deploy

- **Render**: Create a Web Service from this repo/zip. Add environment variables from `.env.example`. Set build command: `pip install -r requirements.txt`. Start command is in `Procfile`.
- **Railway/Heroku/Dokku/VPS**: Use `Procfile` or `Dockerfile`. Add env vars.
- Set `APP_BASE_URL` to your public domain (e.g. `https://zanxrecords.onrender.com`).

## Stripe Setup

- Create a product/price in Stripe for $2, or use on-the-fly amount via env `APPLICATION_AMOUNT`/`APPLICATION_CURRENCY`.
- Put your **Secret Key** in `STRIPE_SECRET` env var.
- Add your domain as `APP_BASE_URL` in `.env` for success/cancel redirects.

## Roles & Limits

- On first run, `flask db-init` seeds the owner user from `ADMIN_EMAIL`/`ADMIN_PASSWORD`.
- You can add/remove up to **3** members in the Admin panel.
- Only staff (owner + members) can post/edit/delete news and view applications.

## Security Notes

- Change `FLASK_SECRET` and **admin password** before deploying.
- Consider using S3/Supabase for file storage in production.
- Set `MAX_CONTENT_LENGTH` if you want smaller uploads.
