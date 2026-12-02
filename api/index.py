import base64
import hashlib
import hmac
import logging
import os
import time
from datetime import date, datetime
from uuid import UUID

import psycopg
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from google import genai
from google.genai import types
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel

from api.fitness_chat import LEGACY_CONVERSATION, ChatRequest, ChatTurn, ChatTurnRequest, run_chat
from api.profile import ACCOUNT_PROFILE, FitnessProfile

app = FastAPI()
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MAX_BYTES = 4_000_000  # Vercel request body cap is 4.5MB; client shrinks images well below this
TOKEN_DAYS = 30

PROMPT = (
    "You are a nutrition expert. Identify the food in this photo and estimate the "
    "nutrition for the whole portion shown. If it is not food, return calories 0 and "
    "confidence 0. Be realistic, not precise: round sensibly."
)


class Meal(BaseModel):
    name: str
    items: list[str]
    calories: int
    protein_g: float
    carbs_g: float
    fat_g: float
    fiber_g: float
    sugar_g: float
    confidence: float  # 0..1


class SavedMeal(Meal):
    id: UUID
    day: date
    created_at: datetime


# ---- auth: one hard-coded user from env, stateless signed token ----
# ponytail: single user from env; swap for a users table when real signup is needed


def _sign(msg: str) -> str:
    return hmac.new(os.environ["AUTH_SECRET"].encode(), msg.encode(), hashlib.sha256).hexdigest()


def make_token(user: str) -> str:
    p = f"{user}|{int(time.time()) + TOKEN_DAYS * 86400}"
    return base64.urlsafe_b64encode(p.encode()).decode() + "." + _sign(p)


def read_token(tok: str) -> str | None:
    try:
        b, sig = tok.split(".")
        p = base64.urlsafe_b64decode(b).decode()
        user, exp = p.rsplit("|", 1)
        if hmac.compare_digest(sig, _sign(p)) and int(exp) > time.time():
            return user
    except Exception:
        pass
    return None


def current_user(authorization: str = Header("")) -> str:
    user = read_token(authorization.removeprefix("Bearer "))
    if not user or user != os.getenv("APP_USER"):
        raise HTTPException(401, "Sign in required")
    return user


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(b: Login):
    u, p = os.environ.get("APP_USER", ""), os.environ.get("APP_PASSWORD", "")
    ok = u and p and hmac.compare_digest(b.username.encode(), u.encode()) and hmac.compare_digest(
        b.password.encode(), p.encode()
    )
    if not ok:
        raise HTTPException(401, "Wrong username or password")
    return {"token": make_token(u)}


# ---- db: plain SQL, Postgres everywhere (use Neon's pooled URL on Vercel) ----

SCHEMA = """
create table if not exists meals (
  id uuid primary key default gen_random_uuid(),
  user_id text not null,
  day date not null,
  created_at timestamptz not null default now(),
  name text not null,
  items jsonb not null,
  calories int not null,
  protein_g real not null, carbs_g real not null, fat_g real not null,
  fiber_g real not null, sugar_g real not null,
  confidence real not null
);
create index if not exists meals_user_day on meals (user_id, day);
create table if not exists fitness_chat_turns (
  user_id text not null,
  id uuid not null,
  sequence bigint generated always as identity,
  message text not null,
  reply text not null,
  specialists text[] not null,
  primary key (user_id, id)
);
create index if not exists fitness_chat_user_sequence on fitness_chat_turns (user_id, sequence desc);
alter table fitness_chat_turns add column if not exists conversation_id uuid not null
  default '00000000-0000-0000-0000-000000000000';
create index if not exists fitness_chat_conversation_sequence
  on fitness_chat_turns (user_id, conversation_id, sequence desc);
"""
COLS = "id, day, created_at, name, items, calories, protein_g, carbs_g, fat_g, fiber_g, sugar_g, confidence"
_ready = False


async def db():
    global _ready
    # ponytail: connection per request; add a pool if latency shows up
    c = await psycopg.AsyncConnection.connect(os.environ["DATABASE_URL"], row_factory=dict_row, autocommit=True)
    if not _ready:
        try:
            async with c.transaction():
                await c.execute("select pg_advisory_xact_lock(hashtextextended('fitness_schema', 0))")
                await c.execute(SCHEMA)
        except BaseException:
            await c.close()
            raise
        _ready = True
    return c


async def save_meal(user: str, day: date, m: Meal) -> dict:
    async with await db() as c:
        cur = await c.execute(
            f"insert into meals (user_id, day, name, items, calories, protein_g, carbs_g, fat_g,"
            f" fiber_g, sugar_g, confidence) values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning {COLS}",
            (user, day, m.name, Jsonb(m.items), m.calories, m.protein_g, m.carbs_g, m.fat_g,
             m.fiber_g, m.sugar_g, m.confidence),
        )
        return await cur.fetchone()


async def list_meals(user: str, day: date) -> list[dict]:
    async with await db() as c:
        cur = await c.execute(
            f"select {COLS} from meals where user_id = %s and day = %s order by created_at desc", (user, day)
        )
        return await cur.fetchall()


async def delete_meal(user: str, id: UUID) -> bool:
    async with await db() as c:
        cur = await c.execute("delete from meals where id = %s and user_id = %s", (id, user))
        return cur.rowcount > 0


# ---- routes ----


async def recent_turns(connection, user: str, conversation: UUID, limit: int):
    cursor = await connection.execute(
        "select id, message, reply, specialists from fitness_chat_turns "
        "where user_id = %s and conversation_id = %s order by sequence desc limit %s",
        (user, conversation, limit),
    )
    return list(reversed(await cursor.fetchall()))


@app.get("/api/chat", response_model=list[ChatTurn])
async def chat_history(conversation_id: UUID = LEGACY_CONVERSATION, user: str = Depends(current_user)):
    try:
        async with await db() as connection:
            return await recent_turns(connection, user, conversation_id, 100)
    except (psycopg.Error, KeyError):
        raise HTTPException(503, "Chat history is temporarily unavailable. Try again.") from None


@app.get("/api/profile", response_model=FitnessProfile)
def profile(user: str = Depends(current_user)):
    return ACCOUNT_PROFILE


class Conversation(BaseModel):
    id: UUID
    title: str


@app.get("/api/conversations", response_model=list[Conversation])
async def conversations(user: str = Depends(current_user)):
    try:
        async with await db() as connection:
            cursor = await connection.execute(
                "select conversation_id as id, (array_agg(left(message, 100) order by sequence))[1] as title "
                "from fitness_chat_turns where user_id = %s group by conversation_id order by max(sequence) desc",
                (user,),
            )
            return await cursor.fetchall()
    except (psycopg.Error, KeyError):
        raise HTTPException(503, "Saved conversations are temporarily unavailable. Try again.") from None


@app.post("/api/chat", response_model=ChatTurn)
async def chat(request: ChatTurnRequest, user: str = Depends(current_user)):
    if not os.getenv("GEMINI_API_KEY"):
        raise HTTPException(503, "Chat needs a Gemini API key. Set GEMINI_API_KEY on the server.")
    try:
        async with await db() as connection, connection.transaction():
            lock = await connection.execute(
                "select pg_try_advisory_xact_lock(hashtextextended(%s, 0)) as acquired",
                ("fitness_chat:" + user,),
            )
            if not (await lock.fetchone())["acquired"]:
                raise HTTPException(409, "A reply is already in progress. Try again shortly.")
            cursor = await connection.execute(
                "select id, message, reply, specialists, conversation_id from fitness_chat_turns "
                "where user_id = %s and id = %s",
                (user, request.id),
            )
            previous = await cursor.fetchone()
            if previous:
                if previous["message"] != request.message or previous["conversation_id"] != request.conversation_id:
                    raise HTTPException(409, "This message ID is already in use.")
                return previous
            history = await recent_turns(connection, user, request.conversation_id, 6)

            async def get_meal_totals(day: str) -> dict:
                """Read estimated calorie and macro totals for a logged day in YYYY-MM-DD format."""
                try:
                    meal_day = date.fromisoformat(day)
                    if day != meal_day.isoformat():
                        raise ValueError
                except (TypeError, ValueError):
                    return {"error": "Specify the date as YYYY-MM-DD."}
                cursor = await connection.execute(
                    "select count(*) as meal_count, coalesce(sum(calories), 0) as calories, "
                    "coalesce(sum(protein_g), 0) as protein_g, coalesce(sum(carbs_g), 0) as carbs_g, "
                    "coalesce(sum(fat_g), 0) as fat_g from meals where user_id = %s and day = %s",
                    (user, meal_day),
                )
                return {"day": day, **await cursor.fetchone()}

            answer = await run_chat(
                user, ChatRequest(message=request.message, history=history, local_day=request.local_day),
                os.getenv("CHAT_GEMINI_MODEL") or MODEL, meal_totals=get_meal_totals, profile=ACCOUNT_PROFILE,
            )
            await connection.execute(
                "insert into fitness_chat_turns (user_id, id, conversation_id, message, reply, specialists) "
                "values (%s, %s, %s, %s, %s, %s)",
                (user, request.id, request.conversation_id, request.message, answer.reply, answer.specialists),
            )
            return ChatTurn(id=request.id, message=request.message, **answer.model_dump())
    except HTTPException:
        raise
    except (psycopg.Error, KeyError):
        raise HTTPException(503, "Chat storage is temporarily unavailable. Try again.") from None
    except TimeoutError:
        raise HTTPException(504, "The assistant took too long. Try sending your message again.") from None
    except Exception as error:
        logging.getLogger(__name__).warning("Chat turn failed (%s)", type(error).__name__)
        raise HTTPException(502, "The assistant couldn’t respond. Try sending your message again.") from None


@app.get("/api/meals", response_model=list[SavedMeal])
async def meals(day: date, user: str = Depends(current_user)):
    return await list_meals(user, day)


@app.delete("/api/meals/{id}", status_code=204)
async def remove(id: UUID, user: str = Depends(current_user)):
    if not await delete_meal(user, id):
        raise HTTPException(404, "Meal not found")


@app.post("/api/analyze", response_model=SavedMeal)
async def analyze(image: UploadFile = File(...), day: date = Form(...), user: str = Depends(current_user)):
    if not (image.content_type or "").startswith("image/"):
        raise HTTPException(415, "Upload an image")
    data = await image.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Image too large")
    try:
        client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        r = await client.aio.models.generate_content(
            model=MODEL,
            contents=[types.Part.from_bytes(data=data, mime_type=image.content_type), PROMPT],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Meal,
                temperature=0.2,
            ),
        )
    except Exception as e:
        raise HTTPException(502, f"Gemini error: {e}")
    meal = r.parsed
    if meal is None:
        raise HTTPException(502, "Gemini returned no result")
    if meal.calories == 0 and meal.confidence == 0:
        raise HTTPException(422, "No food found in that photo. Try again with the meal in frame.")
    return await save_meal(user, day, meal)
