# One Week Fitness and Nutrition Assistant Plan

Ship a demo-ready chat in the existing React PWA. Keep the daily meal log accessible and connect it to the same conversation as workouts, nutrition, recovery, and supplements. Follow the [constitution](CONSTITUTION.md) and the [MVP specification](specs/fitness-chat-mvp.md).

## First demo

Start with the account configured by `APP_USER` and `APP_PASSWORD`. Set `AUTH_SECRET`, `GEMINI_API_KEY`, and `DATABASE_URL` in `.env`. Start `npm run api` and `npm run dev` after installing the baseline dependencies. Sign in and select the workout and vegetarian dinner prompt. Read **Agent activity** above the reply to see the completed specialist calls. Reload, reopen the chat from **Conversations**, and ask a follow-up to check persisted context.

In Chat, attach and send a meal photo to get an estimate. Select a date and choose **Save meal**, or immediately reply “Save it for today.” Open **Meals** for that date to verify the entry. The conversation stores the estimate and saved date.

Ask Chat to log a completed workout or a recovery check-in, review the draft, and confirm it. Open **Activity** to review saved entries. Ask for workout or recovery advice and check that the coaches use the relevant recent entries. For restaurant suggestions, attach a photo, select **Menu shortlist**, optionally add a preference, and send. Menu suggestions stay in chat without creating meal entries.

## Daily delivery plan

| Day | Work | Exit check |
| --- | --- | --- |
| 1 | Run the existing API tests and frontend build. Smoke-test login and the meal flow. Pin the Gemini SDK. Run an authenticated FastAPI chat spike with a root agent, one delegated specialist, and durable PostgreSQL sessions. Measure a real turn on the intended hosting setup. | Two turns share context after a process restart. The hosting target and request budget are recorded. |
| 2 | Build the mobile chat screen and authenticated session, history, and turn endpoints. Add loading, errors, and retry. Enforce ownership and serialize in-flight turns per session. | A user can start, reload, and continue a conversation. A different identity cannot access it. |
| 3 | Wire the calorie tracker to existing meal operations. Add the workout log and its typed read/write tools. Exercise date handling, write intent, and idempotency. | Chat can log a meal from a photo and a workout on the intended date. A retry creates one record. The existing meal screen displays the saved meal. |
| 4 | Add workout and diet nutrition specialists. Give them only the context and read tools they need. Implement root delegation across topics. | One conversation can use recorded activity and meal totals to answer a follow-up with both workout and diet guidance. |
| 5 | Add recovery and supplement specialists. Use a small reviewed source set for supplement responses and implement wellness scope boundaries. | Both agents respond in the same thread. Clinical and high-risk prompts trigger the expected redirection without writes. |
| 6 | Run API and integration tests, Gemini conversation evaluations, and mobile end-to-end checks. Exercise provider failure, ambiguous requests, retry, and cross-user isolation. | All required acceptance scenarios pass, with results recorded against the spec. |
| 7 | Deploy the demo build, verify live persistence and the existing meal flow, and rehearse the end-to-end demo. Address release blockers and document setup, rollback, and known limitations. | A signed-in user can complete the demo in one conversation, and the meal tracker works independently. |

## Working agreement

Before each slice, confirm its acceptance scenarios and map them to implementation and verification. Keep each slice runnable through the existing app. Use mocked Gemini and storage boundaries for routine tests and run a small live Gemini evaluation set before the demo.

Start with a complete JSON response per turn and a visible pending state. Defer streaming, long-term profile memory, voice, wearable integrations, and autonomous scheduling. Retain all six specialists and their core scenarios if time tightens. Prioritize fixes that affect the demo and preserve the existing tracker. The previous daily navigation reliability work stays in the backlog unless it blocks a shared meal flow.

## Baseline commands

- Create and activate a Python virtual environment. Run `python -m pip install -r requirements.txt pytest httpx uvicorn python-dotenv` and `python -m pytest -q`.
- Run `npm ci` and `npm run build`.
- Create `.env` from `.env.example` with development credentials. Run `npm run api` and `npm run dev` in separate terminals. Sign in, save a meal, reload the selected day, and remove the test meal.
