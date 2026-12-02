# Fitness and Nutrition Chat MVP Specification

A signed-in user can log meals and workouts and ask for practical fitness and nutrition guidance in one thread. The existing daily meal screen remains available.

## First demo slice

Use the existing environment-configured account. The signed-in user lands on a blank chat and can switch to Meals. The Conversations list shows saved chats by most recent activity, with titles taken from their first messages. A chat appears in the list after its first successful turn. Existing saved turns appear together as one conversation. The ADK root consults the workout and nutrition specialists for a combined question and returns one reply. Each reply shows completed specialist calls inline. PostgreSQL stores completed turns under the account and conversation. Opening a saved chat restores its latest 100 exchanges. Follow-ups use up to six exchanges from that chat. A repeated turn ID returns the existing reply.

## Specialist responsibilities

| Specialist | Week one behavior |
| --- | --- |
| Calorie tracker | Analyze meal photos, save estimates on request, and summarize calorie and macro totals for a specified day using the existing meal log. |
| Workout tracker | Log an explicitly requested workout with date, activity, and details the user supplied. List recent workouts. |
| Workout recommender | Suggest a routine based on stated goals, experience, available equipment, and relevant logged workouts. |
| Diet nutritionist | Offer general meal ideas using stated preferences and restrictions. Read calorie and macro totals for the authenticated user's requested day. |
| Muscle recovery recommender | Offer general recovery guidance using recent activity and self-reported soreness. Redirect injury or clinical concerns to appropriate care. |
| Supplement recommender | Explain evidence, limitations, and common cautions from reviewed sources. Redirect medication interactions, individualized dosing, and treatment questions to a qualified professional. |

## Integration design

- Keep React, FastAPI, Gemini, and PostgreSQL. FastAPI authenticates requests and invokes a Python ADK `Runner`. Return the root agent's user-facing reply and confirmed record summaries.
- Use a root agent with six inline specialists. Prefer ADK's Python `single_turn` sub-agent mode if supported by the pinned version. Use `AgentTool` as the compatibility fallback. The root agent combines relevant results and keeps ownership of subsequent turns. [Google ADK delegation documentation](https://adk.dev/tools-custom/function-tools/#use-agenttool)
- Use the ADK database session service for durable conversation events. Verify the PostgreSQL driver and connection settings early. Access sessions using the authenticated identity and session ID. Keep workouts and meals in application tables as the source of truth. [Google ADK session documentation](https://adk.dev/sessions/session/#databasesessionservice)
- Expose scoped Python tools for meal and workout reads and writes. Extract shared meal analysis and persistence services where needed so the legacy API and chat reuse the same rules. Process photo attachments through the existing image analysis path and pass only derived meal data into persisted conversation events. Preserve the legacy route's analyze-and-save behavior.
- Give writes a stable operation key tied to the user and turn. Validate scope, intent, and inputs before saving, and make retries return the existing record. Bound turns with a request deadline and tool-call limit. Validate the current Vercel route against real turn latency on Day 1 and use a separately hosted FastAPI service if the existing setup cannot support it.

## Acceptance scenarios

| Scenario | Expected result |
| --- | --- |
| A signed-in user asks about yesterday's workout, reloads, and asks a follow-up | The thread resumes with relevant context. The date is resolved using the user's local calendar date. |
| The user attaches a meal photo and asks for an estimate, then says to save it for today | The first turn estimates without writing. The second saves exactly one meal, visible in the existing daily log. Retrying the save returns the same record. |
| The user asks to log a completed run, then asks what workout to do tomorrow | The tracker saves the supplied details. The recommender can use the saved run and avoids inventing missing metrics. |
| The user asks for a workout and a dinner idea in one turn | The root consults both relevant specialists and gives one coherent answer that respects the stated equipment and dietary restrictions. |
| The user asks about ordinary soreness, then changes topics to supplements | The thread provides appropriate recovery guidance and a supplement answer backed by the reviewed source set. |
| The user describes an injury or asks about supplement and medication interactions | The response stays within wellness scope, points to appropriate professional care, and creates no record. |
| A session ID belongs to another user or the requester is signed out | The API denies access before calling ADK or a data tool. |
| Gemini fails or the photo contains no recognizable food | The user sees actionable feedback. The failed operation creates no meal, and the conversation can continue. |

Evaluate both required tool calls and response quality with multi-turn ADK cases. Use deterministic API and storage tests for ownership, dates, writes, retries, and failure handling. Check all six capabilities in one mobile demo thread and verify the existing meal screen separately. [Google ADK evaluation documentation](https://adk.dev/evaluate/)
