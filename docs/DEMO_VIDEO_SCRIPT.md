# Interview demo video script

**Target length:** 4–5 minutes. The quoted text is the narration. The **On screen** lines are recording cues.

## Before recording

- Use a demo account and a database with sample entries. Sign in before recording, and keep credentials, private conversations, and the real profile off screen.
- Seed the current week with a short run or walk that has a duration and two or three meals. Leave one sample workout to log on camera so interviewers can see the dashboard update.
- Keep a clearly lit meal photo and a readable restaurant menu image ready. Open [Architecture](ARCHITECTURE.md#system-overview) in a separate tab.
- Rehearse once. If a live AI call takes too long, cut the wait or use a previously recorded example and label it as such.

## 0:00–0:30 · What I built

**On screen:** Open **Fitness** and briefly show the three rings and daily breakdown.

> Hi, I’m Akshay. This is Fitness Assistant, a mobile-first app for keeping track of meals, workouts, and recovery. I built it around a simple problem: it’s easy to collect health and fitness data, but harder to turn it into a useful next step. Here I can log what I did in chat, review what the app understood, and use those records to see my week or ask for guidance.

## 0:30–1:35 · Log a workout and a recovery check-in

**On screen:** In **Chat**, send **“Log my workout today: 25 minutes running.”** Review the date and duration, then tap **Save workout**. Send **“Log a recovery check-in today: 6 hours of sleep, energy 3 out of 5, soreness 2 out of 5.”** Tap **Save check-in**. Open **Activity** to show the two saved entries.

> I’ll enter a workout in plain language. The assistant extracts the activity, date, and duration into a draft. I can check those details before I save. The recovery flow works the same way for self-reported sleep, energy, and soreness. The records are now in Activity. If I retry a save, the backend uses the same draft ID, so I don’t get a duplicate.

## 1:35–2:30 · Estimate a meal and read a menu

**On screen:** Attach the meal photo, select **Meal estimate**, and send. Show the calories and protein estimate, then tap **Save meal**. Attach the menu image, select **Menu shortlist**, and send with **“Vegetarian only, please.”**

> There are two ways I use a photo. For food I’ve already eaten, I can get an estimate of calories and macros, then choose whether to save it. The numbers are estimates, especially when portion sizes are hard to tell. For food I haven’t ordered yet, I use Menu shortlist. It reads the dishes from the menu and uses my preferences and logged intake to suggest up to two options. The suggestions stay in chat.

## 2:30–3:20 · Use the records in chat and check the week

**On screen:** Ask **“Based on my recent workout and recovery check-in, what could I do tomorrow, and suggest a vegetarian dinner?”** Point to **Agent activity** when the response arrives. Return to **Fitness**, show the run and daily protein, and browse one previous week.

> Now I can ask a question that crosses workout planning, recovery, and nutrition. The app shows which coaches helped answer it. I can also see the week directly from the log. The rings show how many days have entries, and the table shows what I actually logged each day, including cardio minutes and protein.

## 3:20–4:20 · Explain the architecture

**On screen:** Show the [system diagram](ARCHITECTURE.md#system-overview), then point to the notes on confirmations and retries.

> The frontend is a React progressive web app. It calls a FastAPI backend, which stores records in PostgreSQL and calls Gemini through the Python SDK. For a mixed question, Gemini requests a specialist, Python checks the request and runs the allowed tool, and the coordinator combines the results. The AI interprets photos and prepares drafts. The backend owns authorization, validation, and the save operation. The dashboard reads directly from SQL, so the weekly totals don’t depend on an AI response.
>
> I originally used Google ADK. When the dependency bundle became too large for Vercel, I switched to direct Gemini calls and kept the specialist handoffs. The clean Python runtime dependencies measured about 50 megabytes locally after that change.

## 4:20–4:40 · Close

**On screen:** Return to **Fitness**.

> The current version is a single-account demo. It shows the full loop from logging to reviewing progress to asking for advice based on your own records. The next feature I’d build is a day plan that uses meals, workouts, and recovery together and adapts when your schedule changes. Thanks for watching.

## If an interviewer asks

| Question | Short answer |
| --- | --- |
| How do you prevent duplicate logs? | The server locks and marks a confirmed meal estimate in the same transaction. Activity confirmation uses a unique account and draft ID. |
| What makes this more than a chatbot? | It can read scoped meal totals and recent activity, produce a validated draft, and use confirmed records for a dashboard and follow-up advice. |
| How do you handle inaccurate estimates? | The user sees the estimate before saving. Low-confidence meal estimates carry a warning. The menu shortlist avoids guessing calories or allergens from the image. |
| What would you change for a public launch? | Replace single-account sign-in with multi-user auth, make profile settings editable, and add production monitoring and end-to-end deployment checks. |
