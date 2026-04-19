# Fathom → Pipedrive Automation

Automatically translates Fathom meeting summaries to Hebrew and adds them as notes on matching Pipedrive deals.

## How It Works

1. A team member records a meeting with Fathom
2. Fathom sends a webhook with the meeting summary
3. The app extracts the Zoom link from the payload
4. Finds the matching Pipedrive deal (by Zoom link custom field)
5. Translates the summary to Hebrew (via Claude API)
6. Creates a pinned note on the deal with the translated summary

## Setup

### 1. Install dependencies

```bash
cd fathom-pipedrive-automation
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your credentials:

- **FATHOM_API_KEY_1 through _9**: Each team member's Fathom API key (Settings > API Access in Fathom)
- **PIPEDRIVE_API_TOKEN**: From Pipedrive Settings > Personal preferences > API
- **PIPEDRIVE_DOMAIN**: Your Pipedrive subdomain (e.g., `yourcompany` from `yourcompany.pipedrive.com`)
- **PIPEDRIVE_ZOOM_FIELD_KEY**: The hash key of your Zoom link custom field in Pipedrive (find it via `GET /dealFields`)
- **ANTHROPIC_API_KEY**: Your Claude API key
- **WEBHOOK_BASE_URL**: Your server's public URL (e.g., `https://your-domain.com`)

### 3. Find your Pipedrive Zoom field key

```bash
curl "https://YOURDOMAIN.pipedrive.com/api/v1/dealFields?api_token=YOUR_TOKEN" | python3 -m json.tool
```

Look for the field with your Zoom link — note the `key` value (looks like `abc123def...`).

### 4. Start the server

```bash
python main.py
```

The server runs on port 8000 by default. Make sure it's publicly accessible (use ngrok for testing, or deploy to a cloud server).

### 5. Register webhooks

```bash
python register_webhooks.py
```

This registers a webhook for each of the 9 Fathom API keys pointing to your server.

## Testing with ngrok

```bash
ngrok http 8000
```

Set `WEBHOOK_BASE_URL` to the ngrok URL, then run `register_webhooks.py`.

## Deployment

Deploy to any server that can run Python (AWS, GCP, Railway, Render, etc). Make sure:
- Port 8000 is accessible
- HTTPS is enabled (Fathom requires it for webhooks)
- The `.env` file is configured

## Notes in Pipedrive

Each note includes:
- Meeting title (in Hebrew header)
- Who recorded it
- Link to the Fathom recording
- Full translated summary
