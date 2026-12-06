# Verified complete live grammar correction project

Production flow: static frontend -> hosted Flask REST API -> NLP package inside backend.

The NLP module is correctly inside `backend/nlp`, so the hosted API directly executes it. The optional demonstration notebook was moved to `backend/notebooks`. It is not required in production and can be excluded from a deployment.

## Render
Root directory: `backend`; build: `pip install -r requirements.txt`; start: `gunicorn --workers 2 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT app:app`; health path: `/health`.

## Frontend
Replace the placeholder URL in `frontend/config.js`, then deploy `frontend` to Cloudflare Pages/Netlify/GitHub Pages or use VS Code Live Server.
