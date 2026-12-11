# Fitness Assistant architecture

Fitness Assistant is a mobile-first, single-account app for recording meals, workouts, and recovery check-ins. It also offers chat-based coaching, restaurant menu shortlisting, and a weekly dashboard. PostgreSQL holds the records. Gemini interprets messages and images, and the API validates requests and controls what gets saved.

## System overview

```mermaid
flowchart LR
    User["User"] --> UI["React PWA"]
    UI -->|"HTTPS /api"| API["FastAPI"]
    API -->|"Scoped SQL reads and writes"| DB[("PostgreSQL")]
    API -->|"Text, tools, or image"| AI["Gemini API"]
    AI -->|"Reply, tool request, or structured estimate"| API
```

| Layer | Responsibilities | Entry points |
| --- | --- | --- |
| React and Vite | Chat, review-and-save cards, Meals, Activity, Profile, Fitness, and browser-side photo resizing | [App](../src/App.jsx), [styles](../src/style.css) |
| FastAPI and Pydantic | Sign-in, request validation, account scoping, conversation history, save endpoints, and weekly queries | [API](../api/index.py) |
| Gemini SDK | Routes chat to coaches, extracts activity drafts, analyzes food photos, and shortlists dishes from a menu | [Chat orchestration](../api/fitness_chat.py), [photo routes](../api/index.py) |
| PostgreSQL and psycopg | Persists conversations, confirmed meals, and confirmed activity using parameterized queries | [Schema and data access](../api/index.py) |
| Hosting | Vite serves the UI in development and proxies API calls to Uvicorn. The Vercel config routes deployment API requests to the Python entry point | [Vite config](../vite.config.js), [Vercel config](../vercel.json) |

## How a chat turn works

```mermaid
sequenceDiagram
    participant UI as React Chat
    participant API as FastAPI
    participant DB as PostgreSQL
    participant AI as Gemini
    UI->>API: Send message, conversation ID, and turn ID
    API->>DB: Lock account and check turn ID
    alt Turn already completed
        DB-->>API: Stored turn
    else New coaching message
        API->>DB: Read recent conversation
        API->>AI: Route message with allowed tools
        opt Specialist requested
            API->>DB: Read relevant logs when needed
            API->>AI: Run selected coach with scoped context
            AI-->>API: Coach guidance
            API->>AI: Compose final reply with tool calling disabled
        end
        AI-->>API: Reply candidate
        opt Reply candidate has no usable text
            API->>AI: Retry once with completed results and no tools
            AI-->>API: Written reply
        end
        API->>DB: Store completed turn
    end
    API-->>UI: Markdown reply and completed specialist names
```

1. React sends the message, a conversation ID, a turn ID, and the user's local date to `POST /api/chat`. FastAPI checks the signed bearer token, takes a per-account transaction lock, and checks whether the turn ID already has a result.
2. For ordinary chat, the API loads up to six completed exchanges. The coordinator receives the message and can request the workout, nutrition, or recovery coach. An explicit activity logging request can expose a draft tool. An explicit meal-save command takes the API's confirmation path.
3. Python validates each tool request. The nutrition coach can query logged meal totals for a day. The workout and recovery coaches receive up to 12 recent activity entries. Coaches receive role-specific profile fields. The coordinator has a separate tool for questions about the profile.
4. Python calls Gemini with each selected coach's instructions. When a turn needs synthesis, the final model call runs with tool calling disabled. The API saves the finished turn and returns Markdown, completed coach names, and any structured draft to React.

The coordinator and coaches use the same configured Gemini model. Each role has a distinct prompt and tool access. Direct SDK calls replaced Google ADK to reduce the Vercel dependency footprint. A clean Python runtime dependency install measured about 50 MB during that change. The actual Vercel function bundle size still needs separate verification.

## Photo and confirmation flows

```mermaid
flowchart TD
    Photo["Attach photo in Chat"] --> Intent{"Upload purpose"}
    Intent -->|Meal estimate| Estimate["Gemini estimates calories and macros"]
    Intent -->|Menu shortlist| Menu["Gemini shortlists dishes from the menu"]
    Estimate --> MealDraft["Store estimate in chat"]
    Menu --> MenuReply["Store shortlist in chat"]
    Message["Describe a workout or recovery check-in"] --> Draft["Parse exercise shorthand or validate a Gemini draft"]
    Draft --> ActivityDraft["Store draft in chat"]
    MealDraft -->|Confirm Save meal| MealWrite["Save meal and mark estimate saved in one transaction"]
    ActivityDraft -->|Confirm Save workout or Save check-in| ActivityWrite["Save activity using account and draft ID"]
    MealWrite --> Meals["Meals log"]
    ActivityWrite --> Activity["Activity log"]
```

| Flow | What happens |
| --- | --- |
| **Meal estimate** | The browser resizes a photo before upload. Gemini returns structured nutrition estimates. Chat stores the estimate, and **Save meal** writes it to Meals for the chosen date. The save transaction locks the estimate row and marks it saved, so a retry reuses the original save date. |
| **Menu shortlist** | The same upload endpoint accepts a menu intent. Gemini sees the image, dietary preferences, and logged calorie context when available. The UI shows up to two suggestions and ordering tips. A menu response creates a chat turn. |
| **Workout and recovery** | Gemini proposes a draft that the API validates. **Save workout** or **Save check-in** copies the draft into the activity log. The signed-in account and draft ID form a unique key, so retrying confirmation keeps one entry. |
| **Weekly Fitness** | The API reads confirmed meals and workouts for a Monday–Sunday range. The dashboard shows timed cardio minutes, workout sessions, and grams of protein by day. The rings count days with entries. The protein average uses days with logged meals. |

Chat stores derived photo results and uses temporary browser previews for raw images. The weekly dashboard calculates its numbers directly from PostgreSQL without calling Gemini. Cardio classification uses activity names. Mixed strength/cardio titles are excluded from cardio minutes because the log does not break down duration by activity.

### Weekly Fitness calculations

```mermaid
flowchart LR
    Week["Selected Monday–Sunday week"] --> API["GET /api/fitness/weekly"]
    API --> Meals[("Confirmed meals")]
    API --> Activity[("Confirmed workout entries")]
    Meals --> Protein["Sum protein by day"]
    Activity --> Workouts["Count workouts by day"]
    Activity --> Cardio["Classify cardio; sum recorded minutes"]
    Protein --> Days["Seven daily summaries"]
    Workouts --> Days
    Cardio --> Days
    Days --> Dashboard["Fitness: totals, days-logged rings, and daily breakdown"]
```

## Data model and boundaries

```mermaid
flowchart TD
    Auth["Account from verified bearer token"]
    Auth --> Turns[("fitness_chat_turns<br/>Account + turn ID<br/>Conversation ID, messages, drafts")]
    Auth --> Meals[("meals<br/>Meal ID, account, date<br/>Estimated nutrients")]
    Auth --> Activity[("fitness_activity<br/>Account + draft ID<br/>Date, workout or recovery details")]
    Turns -->|Confirmed meal estimate| Meals
    Turns -->|Confirmed activity draft| Activity
    Profile["Read-only profile configuration"] --> Context["Role-specific coaching context"]
```

- **`fitness_chat_turns`** stores messages, replies, completed specialists, conversation IDs, and optional drafts or estimates. The first completed turn makes a conversation visible in the list.
- **`meals`** stores the date, food items, estimated nutrients, and confidence of each confirmed meal.
- **`fitness_activity`** stores confirmed workouts and recovery check-ins, with structured details and a date.
- **Profile** is a read-only server-side configuration for the single-account demo. Database queries use the identity derived from the signed token.
- **Clear all chats** deletes chat turns. Confirmed meals and activity remain in their own tables.
- The service worker caches the app shell and skips API requests. Gemini credentials and the database connection string stay server-side. Gemini receives the input and relevant context needed for each model request.

## Run and verify

Follow the [development setup](../DEVELOPMENT_PLAN.md). For a local smoke test, sign in, estimate and save a meal, draft and confirm a workout, then check **Fitness**. Retry a confirmation and verify that the entry still appears once. Run the API suite with `python -m pytest -q` and the frontend build with `npm run build`.

For a walkthrough aimed at interviewers, see the [demo video script](DEMO_VIDEO_SCRIPT.md).
