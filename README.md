# PMOS AI Health Tracker

A full-stack web app for tracking menstrual cycles, daily PCOS-related symptoms and optional lab records. B.Tech CSE (Data Science) mini project, Galgotias College of Engineering & Technology.

> **Not a medical device.** It organises what the user enters. It does not diagnose PCOS, interpret lab results or replace a doctor. Estimates are simple statistics and can be wrong.

## Features
- Sign up, log in and log out; records are saved per account on the server (works across devices)
- Period start logging, next-period estimate (mean of last 3 cycles) and a replay test of the estimate on the user's own history
- Daily check-in: mood, stress, sleep and 12 PCOS-related symptoms, with plain-language notes on causes and when to see a doctor
- Charts: cycle length, mood/stress, 30-day symptom tracker
- Diary with delete, and a "Doctor" summary for a chosen date range (copy or print/save as PDF)
- Backup and restore as text, light/dark mode, responsive layout with a phone tab bar

## Tech
| Part | Technology |
|---|---|
| Frontend | HTML, CSS, vanilla JavaScript (inline SVG charts) |
| Backend | Python, FastAPI |
| Database | SQLite (tables: users, periods, check_ins, labs) |
| Auth | bcrypt password hashing, JWT (7-day) bearer tokens |
| Validation | Pydantic (ranges, no future dates, symptom whitelist) |

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt
uvicorn backend.main:app --reload
```
Open http://127.0.0.1:8000. The backend also serves the frontend, so this is the only command needed.

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/signup` | Create account, returns token |
| POST | `/api/login` | Log in, returns token |
| GET | `/api/data` | All of the user's records |
| PUT | `/api/data` | Replace the user's records (validated) |
| GET | `/api/estimate` | Baseline estimate and backtest error in days |

Interactive docs: http://127.0.0.1:8000/docs

## Deploy
GitHub Pages hosts only static files, so it cannot run the backend. Use a Python host (Render, Railway, etc.) with the included `Dockerfile`, and set the `JWT_SECRET` environment variable. SQLite data on free hosts may reset on redeploy unless a persistent disk is attached at `/data`.

## Limitations
- No trained ML model: estimates use a simple baseline.
- No password reset, email verification or login rate limiting.
- The app computes the estimate in the browser; `/api/estimate` is a server-side equivalent.

## Authors
Ritu Chaudhary and Shreya Omer, under the supervision of Ms. Anjali Yadav.
