# Deploy for free on Render

The Docker image builds the React UI and serves it from FastAPI, so you deploy one service.

## Before you start
- You've run `scripts/crawl.py` and `scripts/build_index.py`, and **`data/index/` is pushed to GitHub**
  (the server uses this index; it doesn't crawl).
- You have your Gemini API key.

## Steps
1. On **dashboard.render.com** click **New + → Web Service** and pick the **adelaide-uni-assistant** repo.
2. Settings:
   - **Name:** `adelaide-uni-assistant` (or `compass-uni`)
   - **Language:** Docker
   - **Root Directory:** leave empty
   - **Instance type:** Free
3. **Environment Variables → Add:** `GEMINI_API_KEY` = your key. This keeps the key out of GitHub.
4. **Advanced → Health Check Path:** `/api/health`
5. Click **Deploy web service**. The first build takes about 5 minutes. When it says **Live**, open the link.

## Good to know
- The free service sleeps after 15 minutes without visitors; the first visit after that takes about a minute.
- The app limits each visitor to 8 questions a minute and 400 a day in total, so a busy day can't use up your free
  Gemini quota. Change these with the `COMPASS_RATE_PER_MINUTE` and `COMPASS_RATE_PER_DAY` environment variables.
- **Keeping the knowledge up to date is automatic.** `.github/workflows/refresh-knowledge.yml` re-downloads the
  university pages on the 1st of every month, rebuilds the index and commits it; Render then redeploys by itself.
  It needs no API key (embeddings are computed for free on GitHub's machine). To refresh right now:
  **Actions → Refresh university knowledge → Run workflow**.
