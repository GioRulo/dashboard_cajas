# Industrial Production Dashboard

Real-time manufacturing machine monitoring dashboard. Tracks KPIs (OEE, speed, downtime, shift progress) via Modbus TCP and Azure SQL Server. Includes AI-powered insights via OpenAI.

## Tech Stack

- **Backend**: Python 3.12 + Flask (port 5000)
- **Database**: Azure SQL Server via pyodbc + ODBC Driver 18 for SQL Server
- **Industrial Protocol**: Modbus TCP (pymodbus)
- **AI**: OpenAI API (configurable model/interval)
- **Frontend**: Vanilla JS, HTML/CSS, Jinja2 templates

## Project Structure

```
app.py          - Main Flask app (2100+ lines), background workers, routes
config.py       - Azure SQL connection string builder
services/
  ai_providers.py - OpenAI chat integration
templates/      - Jinja2 HTML templates (dashboard, maquina, infobox, admin)
static/
  css/          - Stylesheets
  js/           - Frontend polling scripts
data/
  ticker.csv    - Ticker/marquee messages for info display
```

## Environment Variables / Secrets Required

- `AZURE_SQL_SERVER` - Azure SQL server hostname
- `AZURE_SQL_DB` - Database name
- `AZURE_SQL_USER` - SQL username
- `AZURE_SQL_PASS` - SQL password
- `SESSION_SECRET` - Flask session secret key
- `INFOBOX_ADMIN_USER` - Admin panel username
- `INFOBOX_ADMIN_PASS` - Admin panel password
- `OPENAI_API_KEY` - OpenAI API key
- `AI_PROVIDER` - AI provider (default: openai)
- `AI_MODEL` - Model name (e.g. gpt-4)
- `AI_ENABLED` - Enable/disable AI (true/false)
- `AI_INTERVAL_SEC` - AI polling interval in seconds

## ODBC Driver Setup

The Microsoft ODBC Driver 18 for SQL Server is installed manually (not via Nix):

- Driver binary: `/home/runner/msodbcsql18/opt/microsoft/msodbcsql18/lib64/libmsodbcsql-18.4.so.1.1`
- Driver config: `/home/runner/.odbc/odbcinst.ini`
- OpenSSL preload path: `/nix/store/5xmcl9wr18g6ym3dh3363hv8hp6jyxqd-openssl-3.4.1/lib`

The workflow command preloads OpenSSL and sets ODBCSYSINI for the driver to work.

## Workflow

`Start application` runs:
```
LD_PRELOAD="<openssl_path>/libssl.so.3:<openssl_path>/libcrypto.so.3" ODBCSYSINI=/home/runner/.odbc python app.py
```
on port 5000 (webview).

## Azure Firewall

The Replit server IP (`34.73.174.94`) must be allowed in the Azure SQL Server firewall rules for database connectivity.

## Key Features

- Real-time machine grid updated every 4 seconds via background worker
- Modbus TCP polling per machine (speed/counter registers)
- OEE calculation (Availability, Performance, Quality)
- AI insight generation loop for production bands
- Admin panel for ticker/info messages (`/infobox/admin`)
- Per-machine detail view (`/maquina/<id>`)
- Media upload support for machine images/videos
