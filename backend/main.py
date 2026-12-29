"""PMOS AI Health Tracker - backend (FastAPI + SQLite + JWT).

Run from the project root:  uvicorn backend.main:app --reload
Then open http://127.0.0.1:8000
"""
import json, os, secrets, sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

import bcrypt, jwt
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DB_PATH", ROOT / "pmos.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)
FRONTEND = ROOT.parent / "frontend"
SYMPTOMS = {"acne", "hirs", "hair", "skin", "fatigue", "pelvic", "bloat", "weight", "crave", "head", "spot", "heavy"}
EMAIL = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


def _secret() -> str:
    if os.environ.get("JWT_SECRET"):
        return os.environ["JWT_SECRET"]
    f = DB_PATH.parent / ".jwt_secret"
    if not f.exists():
        f.write_text(secrets.token_hex(32))
    return f.read_text().strip()


SECRET = _secret()


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    try:
        yield c
        c.commit()
    except Exception:
        c.rollback()
        raise
    finally:
        c.close()


with conn() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
        pw_hash BLOB NOT NULL, sample INTEGER NOT NULL DEFAULT 0, onboarded INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS periods(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        start TEXT NOT NULL, UNIQUE(user_id, start));
    CREATE TABLE IF NOT EXISTS check_ins(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day TEXT NOT NULL, mood INTEGER NOT NULL, stress INTEGER NOT NULL, sleep REAL NOT NULL, symptoms TEXT NOT NULL, UNIQUE(user_id, day));
    CREATE TABLE IF NOT EXISTS labs(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        day TEXT NOT NULL, name TEXT NOT NULL, value REAL NOT NULL, unit TEXT NOT NULL);
    """)


def _not_future(v: date) -> date:
    if v > date.today() + timedelta(days=1):
        raise ValueError("date cannot be in the future")
    return v


class Credentials(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=120)
    password: str = Field(min_length=6, max_length=72)


class Signup(Credentials):
    name: str = Field(min_length=1, max_length=30)


class Period(BaseModel):
    start: date
    _v = field_validator("start")(_not_future)


class CheckIn(BaseModel):
    model_config = ConfigDict(extra="allow")  # symptom flags arrive as extra boolean fields
    date: date
    mood: int = Field(ge=1, le=5)
    stress: int = Field(ge=1, le=5)
    sleep: float = Field(ge=0, le=24)
    _v = field_validator("date")(_not_future)


class Lab(BaseModel):
    date: date
    name: str = Field(min_length=1, max_length=80)
    value: float = Field(ge=0)
    unit: str = Field(min_length=1, max_length=20)
    _v = field_validator("date")(_not_future)


class Data(BaseModel):
    periods: List[Period] = Field(default_factory=list, max_length=2000)
    logs: List[CheckIn] = Field(default_factory=list, max_length=5000)
    labs: List[Lab] = Field(default_factory=list, max_length=2000)
    name: Optional[str] = Field(None, max_length=30)
    sample: bool = False
    onboarded: bool = False


def token_for(uid: int) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=7)
    return jwt.encode({"sub": str(uid), "exp": exp}, SECRET, algorithm="HS256")


bearer = HTTPBearer(auto_error=False)


def current_user(cred: Optional[HTTPAuthorizationCredentials] = Depends(bearer)) -> sqlite3.Row:
    if not cred:
        raise HTTPException(401, "Please log in.")
    try:
        uid = int(jwt.decode(cred.credentials, SECRET, algorithms=["HS256"])["sub"])
    except Exception:
        raise HTTPException(401, "Your session has expired. Please log in again.")
    with conn() as c:
        u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        raise HTTPException(401, "Account not found. Please log in again.")
    return u


app = FastAPI(title="PMOS AI Health Tracker API")


@app.post("/api/signup")
def signup(b: Signup):
    email = b.email.lower()
    pw = bcrypt.hashpw(b.password.encode(), bcrypt.gensalt())
    try:
        with conn() as c:
            cur = c.execute("INSERT INTO users(email,name,pw_hash,created_at) VALUES(?,?,?,?)",
                            (email, b.name.strip(), pw, datetime.now(timezone.utc).isoformat()))
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(409, "That email already has an account. Log in instead.")
    return {"token": token_for(uid)}


@app.post("/api/login")
def login(b: Credentials):
    with conn() as c:
        u = c.execute("SELECT * FROM users WHERE email=?", (b.email.lower(),)).fetchone()
    if not u or not bcrypt.checkpw(b.password.encode(), u["pw_hash"]):
        raise HTTPException(401, "Email or password is not right.")
    return {"token": token_for(u["id"])}


@app.get("/api/data")
def get_data(u=Depends(current_user)):
    with conn() as c:
        periods = [{"start": r["start"]} for r in c.execute("SELECT start FROM periods WHERE user_id=? ORDER BY start", (u["id"],))]
        logs = []
        for r in c.execute("SELECT * FROM check_ins WHERE user_id=? ORDER BY day", (u["id"],)):
            e = {"date": r["day"], "mood": r["mood"], "stress": r["stress"], "sleep": r["sleep"]}
            e.update({k: True for k in json.loads(r["symptoms"])})
            logs.append(e)
        labs = [{"date": r["day"], "name": r["name"], "value": r["value"], "unit": r["unit"]}
                for r in c.execute("SELECT * FROM labs WHERE user_id=? ORDER BY day", (u["id"],))]
    return {"email": u["email"], "name": u["name"], "sample": bool(u["sample"]), "onboarded": bool(u["onboarded"]),
            "periods": periods, "logs": logs, "labs": labs}


@app.put("/api/data")
def put_data(d: Data, u=Depends(current_user)):
    uid = u["id"]
    with conn() as c:
        for t in ("periods", "check_ins", "labs"):
            c.execute(f"DELETE FROM {t} WHERE user_id=?", (uid,))
        c.executemany("INSERT OR IGNORE INTO periods(user_id,start) VALUES(?,?)", [(uid, p.start.isoformat()) for p in d.periods])
        for l in d.logs:
            extra = l.model_extra or {}
            syms = sorted(k for k in SYMPTOMS if extra.get(k) is True)
            c.execute("INSERT OR REPLACE INTO check_ins(user_id,day,mood,stress,sleep,symptoms) VALUES(?,?,?,?,?,?)",
                      (uid, l.date.isoformat(), l.mood, l.stress, l.sleep, json.dumps(syms)))
        c.executemany("INSERT INTO labs(user_id,day,name,value,unit) VALUES(?,?,?,?,?)",
                      [(uid, b.date.isoformat(), b.name.strip(), b.value, b.unit.strip()) for b in d.labs])
        name = (d.name or "").strip() or u["name"]
        c.execute("UPDATE users SET name=?, sample=?, onboarded=? WHERE id=?", (name, int(d.sample), int(d.onboarded), uid))
    return {"saved": True}


@app.get("/api/estimate")
def estimate(u=Depends(current_user)):
    """Baseline next-period estimate plus a replay test on the user's own history."""
    with conn() as c:
        starts = sorted(date.fromisoformat(r["start"]) for r in c.execute("SELECT start FROM periods WHERE user_id=?", (u["id"],)))
    L = [(b - a).days for a, b in zip(starts, starts[1:])]
    if len(L) < 3:
        return {"ok": False, "cycles_needed": 3 - len(L)}
    last3, m = L[-3:], round(sum(L[-3:]) / 3)
    out = {"ok": True, "method": "mean_of_last_3_cycles", "cycle_days": m,
           "next_start": (starts[-1] + timedelta(days=m)).isoformat(),
           "window": [(starts[-1] + timedelta(days=min(last3))).isoformat(), (starts[-1] + timedelta(days=max(last3))).isoformat()],
           "note": "Simple baseline estimate, not a validated forecast."}
    if len(L) >= 5:
        methods = {"last_cycle": lambda a: a[-1], "mean_last_3": lambda a: sum(a[-3:]) / 3, "mean_all": lambda a: sum(a) / len(a)}
        out["backtest_mae_days"] = {n: round(sum(abs(f(L[:i]) - L[i]) for i in range(3, len(L))) / (len(L) - 3), 2) for n, f in methods.items()}
    return out


app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="web")
