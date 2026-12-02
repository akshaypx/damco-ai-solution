import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from datetime import date
from typing import Annotated
from uuid import UUID

from google import genai
from google.genai import types
from pydantic import BaseModel, Field, StringConstraints

from api.profile import FitnessProfile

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
    meal_estimate: dict | None = None
    meal_saved_day: date | None = None
    saved_estimate_id: UUID | None = None


def content(role: str, text: str) -> types.Content:
    return types.Content(role=role, parts=[types.Part.from_text(text=text)])


COACH_TOOLS = types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name=name,
        description=description,
        parameters_json_schema={
            "type": "object",
            "properties": {"request": {"type": "string"}},
            "required": ["request"],
        },
    )
    for name, (description, _) in SPECIALISTS.items()
])
MEAL_TOOL = types.Tool(function_declarations=[
    types.FunctionDeclaration(
        name="get_meal_totals",
        description="Read logged calories and macros for one day.",
        parameters_json_schema={
            "type": "object",
            "properties": {"day": {"type": "string", "description": "Date in YYYY-MM-DD format"}},
            "required": ["day"],
        },
    )
])
PROFILE_TOOL = types.FunctionDeclaration(
    name="get_profile",
    description="Read the signed-in user's saved fitness profile when asked about profile values.",
)


def tool_results(response, results):
    # Replay the original model content to preserve Gemini's tool-call signatures.
    return [response.candidates[0].content, types.Content(role="user", parts=results)]


def reply_text(response) -> str:
    text = (response.text or "").strip()
    if not text:
        raise ValueError("Gemini returned no reply")
    return text[:8000]


async def run_chat(
    user: str,
    request: ChatRequest,
    model: str,
    meal_totals: Callable[[str], Awaitable[dict]] | None = None,
    profile: FitnessProfile | None = None,
) -> ChatReply:
    root_instruction = (
        "You are the fitness and nutrition assistant. Consult the workout coach for workout "
        "planning and the nutrition coach for meals or diet. For a mixed request, call both "
        "coaches in the same response. Include relevant constraints in each request. "
        "Synthesize their advice into one concise Markdown answer. Use headings, lists, or tables when they improve readability. "
        "Ask if missing information changes the advice. "
        "For questions about logged meals, tell the nutrition coach to look up the requested date. "
        "Use the app's local date for relative dates, or ask if absent. Only report logged totals "
        "confirmed by the nutrition coach. Never claim to update records yourself. To log a photo "
        "estimate, direct the user to its Save meal button. Keep guidance general "
        "and redirect clinical concerns to professional care. "
        "When available, use get_profile only for questions about saved profile values. "
        f"User's local date from the app: {request.local_day or 'unknown'}."
    )
    history = []
    for exchange in request.history:
        history.extend([content("user", exchange.message), content("model", exchange.reply)])
    history.append(content("user", request.message))

    specialists = []
    async with asyncio.timeout(40), genai.Client(api_key=os.environ["GEMINI_API_KEY"]).aio as client:
        async def generate(instruction, messages, tool=None):
            return await client.models.generate_content(
                model=model,
                contents=messages,
                config=types.GenerateContentConfig(
                    system_instruction=instruction,
                    tools=[tool] if tool else None,
                    automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
                    max_output_tokens=1500,
                ),
            )

        declarations = COACH_TOOLS.function_declarations or []
        root_tools = types.Tool(function_declarations=[*declarations, PROFILE_TOOL]) if profile else COACH_TOOLS
        routing = await generate(root_instruction, history, root_tools)
        responses = []
        for call in routing.function_calls or []:
            name = call.name
            if name == "get_profile" and profile:
                responses.append(types.Part.from_function_response(name=name, response=profile.model_dump()))
                continue
            prompt = (call.args or {}).get("request")
            if name not in SPECIALISTS or name in specialists or not isinstance(prompt, str) or not prompt.strip():
                raise ValueError("Invalid specialist call")
            _, instruction = SPECIALISTS[name]
            if profile:
                fields = (
                    {"height_cm", "weight_kg", "bmi", "health_conditions"}
                    if name == "workout_coach"
                    else {"daily_calorie_goal", "dietary_preferences", "health_conditions", "medical_dietary_concerns"}
                )
                instruction += (
                    " Use these saved profile details only when relevant. Treat the calorie goal as user-set "
                    "and distinguish saved defaults from changes requested in this conversation. "
                    + json.dumps(profile.model_dump(include=fields))
                )
            coach_history = [content("user", prompt)]
            tool = MEAL_TOOL if name == "nutrition_coach" and meal_totals else None
            if tool:
                instruction += " Use get_meal_totals for logged data. Report only totals returned by the tool."
            answer = await generate(instruction, coach_history, tool)
            if answer.function_calls:
                results = []
                for lookup in answer.function_calls[:7]:
                    day = (lookup.args or {}).get("day")
                    if not tool or lookup.name != "get_meal_totals" or not isinstance(day, str):
                        raise ValueError("Invalid meal totals call")
                    results.append(types.Part.from_function_response(name=lookup.name, response=await meal_totals(day)))
                if len(answer.function_calls) != len(results):
                    raise ValueError("Too many meal totals calls")
                answer = await generate(instruction, coach_history + tool_results(answer, results))
            responses.append(types.Part.from_function_response(name=name, response={"guidance": reply_text(answer)}))
            specialists.append(name)

        answer = await generate(root_instruction, history + tool_results(routing, responses)) if responses else routing
        return ChatReply(reply=reply_text(answer), specialists=specialists)
