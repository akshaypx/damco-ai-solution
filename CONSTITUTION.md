# Fitness and Nutrition Assistant Constitution

Version 2.0 governs the single chat experience, its Google ADK agents, and the existing meal tracker.

## 1. Specify observable behavior before implementation

Define user outcomes, specialist boundaries, data changes, acceptance scenarios, and verification before editing code. Update the spec when intended behavior changes. A small fix can use a short issue or pull request section.

## 2. Keep one conversation

The root agent owns the user-facing response and delegates to the specialists needed for each turn. Each specialist has a distinct description, instructions, and minimal tool permissions. Ask a focused question when missing information would change the answer or the record being saved. Use logged activity and stated preferences as evidence, and distinguish them from assumptions.

## 3. Enforce data rules in application code

Derive identity from authenticated server context. Scope sessions, meals, and workouts to that identity through ownership checks in the API and service layer. Validate tool arguments and use narrow typed tools. Require explicit intent before creating a record and explicit confirmation before destructive chat actions. Treat repeated requests as retries and prevent duplicate writes. Report success only after storage confirms it. Keep existing meal records and routes usable.

## 4. Keep wellness guidance within scope

Present photo nutrition values as estimates and surface low confidence. Failed analysis and photos with no identifiable food leave the meal log unchanged. Adapt suggestions to stated goals, equipment, dietary restrictions, and limitations. Keep recovery and supplement responses educational. Route injury, severe symptoms, medication interactions, and other clinical questions to appropriate professional care. Avoid invented sources and supplement claims.

## 5. Protect conversation and tracking data

Keep credentials server-side and authenticated responses out of service-worker caches. Keep raw photos out of persistent chat history and service logs. Limit stored data to what the feature requires. Use operational metadata such as request IDs, tool names, latency, and outcome in logs. Keep raw chat, health details, credentials, and provider errors out of routine traces.

## 6. Verify decisions and outcomes

Test authorization, validation, persistence, and retries deterministically. Evaluate which tools the agent used and whether its final answer meets the scenario. Include cross-topic follow-ups, ambiguous write requests, unsafe requests, provider failures, and the existing mobile meal flow.

## Governance

Apply these rules in specs and reviews. Record any exception with its reason, impact, and follow-up. Amend this document and affected specs together when a project-wide rule changes.
