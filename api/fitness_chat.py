import asyncio
import os
from collections.abc import Callable
from datetime import date
from typing import Annotated
from uuid import UUID

from google.adk.agents import Agent
from google.adk.agents.run_config import RunConfig
from google.adk.events import Event
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.tools.agent_tool import AgentTool
from google.genai import types
from pydantic import BaseModel, Field, StringConstraints

Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
SPECIALISTS = {
    "workout_coach": (
        "Plans workouts around goals, experience, schedule and available equipment.",
        "Suggest practical routines with a manageable starting intensity. Ask about constraints "
        "that materially change the routine. Redirect injury and severe symptoms to professional care.",
    ),
    "nutrition_coach": (
        "Suggests meal ideas and general nutrition guidance based on preferences and restrictions.",
        "Offer practical meal ideas that respect stated restrictions. Avoid clinical nutrition advice, "
        "supplement dosing, and unsupported claims. Redirect clinical concerns to professional care.",
    ),
}
ROOT = "fitness_assistant"
APP = "fitness_chat"
LEGACY_CONVERSATION = UUID(int=0)


class Exchange(BaseModel):
    message: Message
    reply: str = Field(min_length=1, max_length=8000)


class ChatRequest(BaseModel):
    message: Message
    history: list[Exchange] = Field(default_factory=list, max_length=6)
    local_day: date | None = None


class ChatReply(BaseModel):
    reply: str
    specialists: list[str]


class ChatTurnRequest(BaseModel):
    id: UUID
    message: Message
    local_day: date | None = None
    conversation_id: UUID = LEGACY_CONVERSATION


class ChatTurn(ChatReply):
    id: UUID
    message: Message


def content(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part.from_text(text=text)])


async def run_chat(user: str, request: ChatRequest, model: str, meal_totals: Callable | None = None) -> ChatReply:
    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("Gemini API key missing")

    tools = [
        AgentTool(agent=Agent(
            name=name, model=model, description=description, instruction=instruction,
            tools=[meal_totals] if name == "nutrition_coach" and meal_totals else [],
        ))
        for name, (description, instruction) in SPECIALISTS.items()
    ]
    root = Agent(
        name=ROOT,
        model=model,
        instruction=(
            "You are the fitness and nutrition assistant. Consult the workout coach for workout "
            "planning and the nutrition coach for meals or diet. For a mixed request, consult both. "
            "Give each relevant coach the user's applicable constraints from the conversation. "
            "Synthesize their advice into one concise plain-text answer. Ask a focused question "
            "when information would materially change the advice. For requests about logged meals, "
            "ask the nutrition coach to look up the requested date and include it in their request. "
            "Use the date supplied by the app to resolve relative dates, or ask if absent. "
            "Only report logged totals returned by the nutrition coach. Never claim to update tracking records. "
            "Keep guidance general and redirect clinical concerns to professional care. "
            f"User's local date from the app: {request.local_day or 'unknown'}."
        ),
        tools=tools,
        generate_content_config=types.GenerateContentConfig(max_output_tokens=1500),
    )
    sessions = InMemorySessionService()
    session = await sessions.create_session(app_name=APP, user_id=user)
    for exchange in request.history:
        await sessions.append_event(session, Event(author="user", content=content("user", exchange.message)))
        await sessions.append_event(session, Event(author=ROOT, content=content("model", exchange.reply)))

    specialists = []
    reply_parts = []
    async with Runner(app_name=APP, agent=root, session_service=sessions) as runner:
        async with asyncio.timeout(40):
            async for event in runner.run_async(
                user_id=user,
                session_id=session.id,
                new_message=content("user", request.message),
                run_config=RunConfig(max_llm_calls=8),
            ):
                for result in event.get_function_responses():
                    if result.name in SPECIALISTS and result.name not in specialists:
                        specialists.append(result.name)
                if event.author == ROOT and event.is_final_response() and event.content:
                    reply_parts.extend(part.text for part in event.content.parts or [] if part.text and not part.thought)

    reply = "\n".join(reply_parts).strip()[:8000]
    if not reply:
        raise ValueError("No chat reply")
    return ChatReply(reply=reply, specialists=specialists)
