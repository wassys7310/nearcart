# NearCart

**A digital layer for local markets.** Search once, compare nearby shops, reserve the item and collect it from the right shop.

A team project by Team Zyro, started at the TEJAS Hackathon in September 2026.

![NearCart home page](docs/screenshots/home.png)

## What it is

Finding one product in a local market often means visiting several shops, with no way to know who has it or at what price. NearCart is a web app that shows which nearby shops list a product, what it costs, how fresh the stock information is and how far away the shop is. Customers can then reserve it for pickup or ask for delivery.

Stock counts depend on updates from shopkeepers, so NearCart shows how recently each one was confirmed and does not promise live stock.

## Features

**Customers**
- Search in everyday words, with typo handling, price limits and "near me"
- Filters, sorting and a match score that explains its reasons
- Map of nearby shops, with travel time and cost by foot, bike or car
- Price comparison between local shops and sample online listings
- Reservations with a countdown, 6-digit pickup code and receipt
- Delivery, chat with shops, reviews, saved items, alerts and product requests

**Shopkeepers**
- Today page, order handling and pickup code check
- Products, services, offers and opening holidays
- Stock counts with full history, barcode entry and low-stock advice
- Replies to reviews, and a view of what people nearby search for

**Business owners**
- All branches on one page, branch comparison, best sellers and staff activity

**Delivery partners**
- Accept deliveries and complete them step by step

**Administrators**
- Shop approval, user roles, product moderation and reports
- Price monitoring, search trends and stock reliability
- PDF and Excel exports, activity log and daily SQLite backup

See [docs/feature-check.md](docs/feature-check.md) for what has been tested.

![Search results with demo data](docs/screenshots/search.png)

## Tech stack

| Part | Technology |
| --- | --- |
| Backend | Python, Flask 3.0 |
| Database | SQLite by default, MySQL through PyMySQL; SQLAlchemy ORM |
| Login and forms | Flask-Login, Flask-WTF (CSRF protection) |
| Live chat | Flask-SocketIO, Socket.IO |
| Pages | Jinja2, Tailwind CSS, JavaScript |
| Maps | Leaflet, OpenStreetMap |
| Reports and QR codes | ReportLab, openpyxl, qrcode |

Tailwind, Leaflet and Socket.IO load from a CDN, so the pages need an internet connection.

## Set up and run

You need Python 3 and Git. The app has been run on Python 3.14.

1. Clone this repository and open its folder in a terminal.

2. Create and activate a virtual environment.

   Windows PowerShell:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

   macOS or Linux:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install the packages, add the demo data and start the app.

   ```bash
   pip install -r requirements.txt
   python seed.py
   python run.py
   ```

4. Open <http://localhost:3000>.

`python seed.py` creates `nearcart.db` on your computer. That file is not stored in Git, so each computer has its own data.

### Demo accounts

Open the login page and choose **Try a demo account**. `python seed.py` also prints the logins. They are for local demos only.

## Settings

The app runs without any settings. To change them, copy `.env.example` to `.env` and edit it. Never commit `.env`.

| Setting | Purpose |
| --- | --- |
| `SECRET_KEY` | Signs login sessions. Set a long random value for real use. |
| `DATABASE_URL` | Leave unset for SQLite, or use `mysql+pymysql://USER:PASSWORD@HOST:3306/nearcart` |
| `PORT` | Port to run on. The default is 3000. |
| `SHOW_DEMO_ACCOUNTS` | Set to `0` to hide demo accounts on the login page |
| `BACKUP_FOLDER` | Where SQLite backups are saved. The default is `backups/`. |
| `MAP_PROVIDER`, `MAP_API_KEY` | Optional map settings. The default map needs no key. |
| `AI_API_KEY` | Optional. The app works without it. |

`run.py` starts a development server with debug mode on. Do not put it on the public internet as it is.

## Project structure

```text
app/
  controllers/   Pages and form handling for each role
  models/        Database tables
  services/      Search, scoring, stock, delivery, reports and other logic
  sockets/       Live chat events
  templates/     HTML pages
  static/        CSS, JavaScript and images
docs/            Feature check
config.py        Settings
run.py           Starts the app
seed.py          Adds demo data
migrate.py       Adds missing database columns (also runs at startup)
backup.py        Makes a SQLite backup
```

## Making changes

```bash
git pull
git checkout -b my-change
# edit and test
git add .
git commit -m "Describe the change"
git push -u origin my-change
```

Then open a pull request on GitHub. You can also edit a file directly on GitHub with the pencil button.

## Team and credits

- The hackathon version is in the [team repository](https://github.com/24f2006368/tejas26-team-zyro), made by [these contributors](https://github.com/24f2006368/tejas26-team-zyro/graphs/contributors).
- My part ([Waseem Akram](https://github.com/wassys7310)) in that version: 30+ commits, mainly the customer pages, which are login, dashboard, search results, comparison, reservations and chat.
- In December 2026 I continued the project in this repository. The missing files, extra features and new design were made with a lot of help from an AI coding assistant (Claude).

## Current limits

- Online shop prices are sample listings, not live prices.
- Online payment is a demo. No money moves.
- "Add by photo" saves the photo but does not recognise the product.
- Camera scanning, voice search and browser location need device permission. On a phone they also need HTTPS.

Planned for later: demand prediction, billing machine (POS) connection, a real payment gateway, city dashboards, a mobile app and live marketplace prices.
