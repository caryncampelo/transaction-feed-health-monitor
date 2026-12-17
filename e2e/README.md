# End-to-end browser verification

`verify.mjs` drives a real Chrome through the running application. It checks what a user actually sees, so passing tests here also catch problems that build output alone would not.

It runs 67 checks across:

- all six demo walkthroughs in [`demo-files/README.md`](../demo-files/README.md)
- the duplicate-upload path and its "Go to the existing submission" link
- the customer response page in every state: active, confirmed, resend requested, superseded link, escalated, and timed out
- initial and replacement uploads in file history
- errors appearing exactly once, with the detail view open and closed
- a 375px mobile viewport for the dashboard and the customer page, checking for horizontal overflow
- browser console errors and failed requests during the whole run

## Requirements

- Node.js 20+
- Google Chrome or Chromium. The script uses the standard install location on macOS and Linux. Set `CHROME_PATH` to use another one.
- The backend and frontend running **against an empty database**. The script creates its own submissions, with feed dates in May 2027, and refuses to start if any already exist.

## Run

From the repository root, in three terminals:

```bash
# 1. Backend, with a fresh database
cd backend
rm -f feed_monitor.db feed_monitor.db-wal feed_monitor.db-shm   # deletes local demo data
python3 -m uvicorn main:app --port 8000

# 2. Frontend
cd frontend
npm run dev

# 3. Browser checks
cd e2e
npm ci
npm test
```

The command in step 1 deletes your local demo data. To keep it, move the file aside first, for example `mv feed_monitor.db feed_monitor.db.keep`.

A passing run ends with `67/67 checks passed` and exit code 0. Any failure is printed with details, and the exit code is 1. Setup problems, such as a missing browser, an unreachable backend, or a database that is not empty, exit with code 2.

## Options

| Variable | Default | Purpose |
|---|---|---|
| `CHROME_PATH` | standard Chrome location | Browser executable |
| `E2E_DASHBOARD_URL` | `http://localhost:5173` | Frontend URL |
| `E2E_API_URL` | `http://localhost:8000` | Backend URL |
| `HEADLESS` | `true` | Set to `false` to watch the run |

## Screenshots

Each run writes screenshots to `e2e/screenshots/`. This folder is not committed. Three of them are copied into [`docs/screenshots/`](../docs/screenshots/) for the main README:

| File | Shows |
|---|---|
| `dashboard.png` | Internal dashboard at the end of the run, with one feed in Needs attention |
| `submission-history.png` | An expanded submission: attempts, state history, notifications |
| `customer-response.png` | Active customer response page |
