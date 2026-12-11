import asyncio
import os
import time
from datetime import date, datetime
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

os.environ.setdefault("GEMINI_API_KEY", "test")  # real key not needed, Gemini is mocked
os.environ.setdefault("AUTH_SECRET", "test-secret")
os.environ.setdefault("APP_USER", "demo")
os.environ.setdefault("APP_PASSWORD", "pw")

from fastapi.testclient import TestClient
from google.genai import types

from api.fitness_chat import LEGACY_CONVERSATION, ChatReply, ChatRequest, content, run_chat
from api.profile import ACCOUNT_PROFILE
from api.index import Meal, app, make_token, read_token

c = TestClient(app)
AUTH = {"Authorization": "Bearer " + make_token("demo")}
IMG = {"image": ("a.jpg", b"x", "image/jpeg")}
APPLE = Meal(name="Apple", items=["apple"], calories=95, protein_g=0.5, carbs_g=25,
             fat_g=0.3, fiber_g=4, sugar_g=19, confidence=0.9)


def saved(m):
    return {**m.model_dump(), "id": str(uuid4()), "day": date(2026, 1, 1), "created_at": datetime.now()}


def gemini(meal):
    p = patch("api.index.genai.Client")
    client = p.start()
    client.return_value.aio.models.generate_content = AsyncMock(return_value=MagicMock(parsed=meal))
    return p


def test_login():
    assert c.post("/api/login", json={"username": "demo", "password": "pw"}).status_code == 200
    assert c.post("/api/login", json={"username": "demo", "password": "nope"}).status_code == 401


def test_token_checks():
    assert c.get("/api/meals?day=2026-01-01").status_code == 401
    assert c.get("/api/meals?day=2026-01-01", headers={"Authorization": "Bearer x.y"}).status_code == 401
    tok = make_token("demo")
    assert read_token(tok) == "demo"
    assert read_token(tok[:-1] + ("0" if tok[-1] != "0" else "1")) is None  # tampered
    with patch("api.index.time.time", return_value=time.time() + 31 * 86400):
        assert read_token(tok) is None  # expired


def test_chat_requires_the_configured_account():
    with patch("api.index.run_chat", new_callable=AsyncMock) as run:
        assert c.post("/api/chat", json={"message": "Plan a workout"}).status_code == 401
        other = {"Authorization": "Bearer " + make_token("other")}
        assert c.post("/api/chat", json={"message": "Plan a workout"}, headers=other).status_code == 401
        run.assert_not_awaited()


def test_chat_forwards_history_and_can_retry_after_failure():
    payload = {"id": str(uuid4()), "message": "Can you adapt both suggestions?"}
    history = [{"message": "Suggest a workout and dinner", "reply": "Try squats and lentils."}]
    answer = ChatReply(reply="Try chair squats and chickpeas.", specialists=["workout_coach", "nutrition_coach"])
    stored = {**payload, **answer.model_dump(exclude_none=True)}
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    empty = MagicMock(fetchone=AsyncMock(return_value=None))
    duplicate = MagicMock(fetchone=AsyncMock(return_value={**stored, "conversation_id": LEGACY_CONVERSATION}))
    connection.execute = AsyncMock(side_effect=[lock, empty, lock, empty, None, lock, duplicate])
    with (
        patch("api.index.run_chat", new_callable=AsyncMock) as run,
        patch("api.index.db", AsyncMock(return_value=connection)),
        patch("api.index.recent_turns", AsyncMock(side_effect=[history, history, [stored]])),
    ):
        run.side_effect = [RuntimeError("private provider details"), answer]
        failed = c.post("/api/chat", json=payload, headers=AUTH)
        response = c.post("/api/chat", json=payload, headers=AUTH)
        replay = c.post("/api/chat", json=payload, headers=AUTH)
        restored = c.get("/api/chat", headers=AUTH)
    assert failed.status_code == 502 and "private provider details" not in failed.text
    assert response.status_code == replay.status_code == restored.status_code == 200
    assert response.json() == replay.json() == stored
    assert restored.json() == [stored]
    assert run.await_count == 2
    user, request, _ = run.await_args.args
    assert user == "demo" and request.model_dump(exclude_none=True) == {"message": payload["message"], "history": history}


def test_profile_requires_sign_in_and_calculates_bmi():
    assert c.get("/api/profile").status_code == 401
    response = c.get("/api/profile", headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {
        "height_cm": 180, "weight_kg": 98, "bmi": 30.2, "daily_calorie_goal": 2600,
        "dietary_preferences": "Indian cuisine, vegetarian and non-vegetarian",
        "health_conditions": "None", "medical_dietary_concerns": "None",
    }


def test_chat_routes_both_coaches_and_reads_meal_totals():
    seen = []

    async def fake_model(*, model, contents, config):
        parts = [part for item in contents for part in item.parts or []]
        instructions = config.system_instruction
        responses = [part.function_response for part in parts if part.function_response]
        if "You are the fitness and nutrition assistant" in instructions:
            assert "2600" not in instructions
            seen.extend(part.text for part in parts if part.text)
            if responses:
                assert {response.name for response in responses} == {"workout_coach", "nutrition_coach"}
                result = content("model", "Try chair squats and a lentil bowl.")
            else:
                result = types.Content(role="model", parts=[
                    types.Part.from_function_call(name=name, args={"request": "Adapt both ideas."})
                    for name in ("workout_coach", "nutrition_coach")
                ])
        elif config.tools and not responses:
            assert "2600" in instructions and "Indian cuisine" in instructions
            assert "weight_kg" not in instructions
            result = types.Content(role="model", parts=[
                types.Part.from_function_call(name="get_meal_totals", args={"day": "2026-01-01"})
            ])
        else:
            result = content("model", "A coach suggestion.")
        return types.GenerateContentResponse(candidates=[types.Candidate(content=result)])

    meal_totals = AsyncMock(return_value={"calories": 500})
    with patch("api.fitness_chat.genai.Client") as client:
        models = client.return_value.aio.__aenter__.return_value.models
        models.generate_content = fake_model
        request = ChatRequest.model_validate({
            "message": "Can you make both suggestions simpler?",
            "history": [{"message": "No equipment and vegetarian, please.", "reply": "How much time do you have?"}],
        })
        answer = asyncio.run(run_chat(
            "demo", request, "gemini-3.5-flash-lite", meal_totals=meal_totals, profile=ACCOUNT_PROFILE,
        ))
    meal_totals.assert_awaited_once_with("2026-01-01")
    assert answer.model_dump(exclude_none=True) == {
        "reply": "Try chair squats and a lentil bowl.",
        "specialists": ["workout_coach", "nutrition_coach"],
    }
    assert "No equipment and vegetarian, please." in seen
    assert "How much time do you have?" in seen


def test_chat_send_recovers_from_tool_calls_during_text_generation():
    def model_call(name, args):
        return types.Content(role="model", parts=[types.Part.from_function_call(name=name, args=args)])

    outputs = [
        model_call("nutrition_coach", {"request": "Report today's totals."}),
        model_call("get_meal_totals", {"day": "2026-12-11"}),
        model_call("get_meal_totals", {"day": "2026-12-11"}),
        content("model", "The log has 525 calories."),
        model_call("nutrition_coach", {"request": "Report today's totals."}),
        content("model", "You logged **525 calories** today."),
    ]
    generate = AsyncMock(side_effect=[
        types.GenerateContentResponse(candidates=[types.Candidate(content=output)]) for output in outputs
    ])
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    empty = MagicMock(fetchone=AsyncMock(return_value=None))
    totals = MagicMock(fetchone=AsyncMock(return_value={"calories": 525}))
    connection.execute = AsyncMock(side_effect=[lock, empty, totals, None])
    with (
        patch("api.fitness_chat.genai.Client") as gemini_client,
        patch("api.index.db", AsyncMock(return_value=connection)),
        patch("api.index.recent_turns", AsyncMock(return_value=[])),
    ):
        gemini_client.return_value.aio.__aenter__.return_value.models.generate_content = generate
        response = c.post("/api/chat", headers=AUTH, json={
            "id": str(uuid4()), "message": "How many calories did I log today?", "local_day": "2026-12-11",
        })

    assert response.status_code == 200
    assert response.json()["reply"] == "You logged **525 calories** today."
    assert response.json()["specialists"] == ["nutrition_coach"]
    assert totals.fetchone.await_count == 1
    assert generate.await_count == 6
    for retry in (generate.await_args_list[3], generate.await_args_list[5]):
        assert retry.kwargs["config"].tools is None
        assert "525" in retry.kwargs["config"].system_instruction
        assert all(part.text for message in retry.kwargs["contents"] for part in message.parts)


def test_rejects_non_image():
    r = c.post("/api/analyze", data={"day": "2026-01-01"}, files={"image": ("a.txt", b"hi", "text/plain")}, headers=AUTH)
    assert r.status_code == 415


def test_analyze_saves_meal():
    p = gemini(APPLE)
    try:
        with patch("api.index.save_meal", AsyncMock(return_value=saved(APPLE))) as s:
            r = c.post("/api/analyze", data={"day": "2026-01-01"}, files=IMG, headers=AUTH)
    finally:
        p.stop()
    assert r.status_code == 200 and r.json()["calories"] == 95
    assert s.call_args.args[0] == "demo" and s.call_args.args[1] == date(2026, 1, 1)


def test_no_food_is_not_saved():
    p = gemini(APPLE.model_copy(update={"calories": 0, "confidence": 0}))
    try:
        with patch("api.index.save_meal", AsyncMock()) as s:
            r = c.post("/api/analyze", data={"day": "2026-01-01"}, files=IMG, headers=AUTH)
    finally:
        p.stop()
    assert r.status_code == 422 and not s.called


def test_chat_photo_estimates_without_saving_a_meal():
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    empty = MagicMock(fetchone=AsyncMock(return_value=None))
    connection.execute = AsyncMock(side_effect=[lock, empty, None])
    with (
        patch("api.index.db", AsyncMock(return_value=connection)),
        patch("api.index.insert_meal", new_callable=AsyncMock) as insert,
        patch("api.index.estimate_photo", AsyncMock(return_value=APPLE)),
    ):
        response = c.post("/api/chat/meal-photo", headers=AUTH, files=IMG, data={
            "id": str(uuid4()), "conversation_id": str(uuid4()),
        })
    assert response.status_code == 200
    assert response.json()["meal_estimate"]["calories"] == 95
    assert response.json()["specialists"] == ["calorie_tracker"]
    insert.assert_not_awaited()


def test_clear_conversations_only_deletes_signed_in_users_chat_turns():
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    connection.execute = AsyncMock(side_effect=[lock, None])
    with patch("api.index.db", AsyncMock(return_value=connection)) as db:
        assert c.delete("/api/conversations").status_code == 401
        db.assert_not_awaited()
        response = c.delete("/api/conversations", headers=AUTH)
    assert response.status_code == 204 and response.content == b""
    connection.execute.assert_awaited_with("delete from fitness_chat_turns where user_id = %s", ("demo",))


def test_menu_photo_returns_shortlist_without_a_meal_estimate():
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    empty = MagicMock(fetchone=AsyncMock(return_value=None))
    totals = MagicMock(fetchone=AsyncMock(return_value={"calories": 700}))
    connection.execute = AsyncMock(side_effect=[lock, empty, totals, None])
    with (
        patch("api.index.db", AsyncMock(return_value=connection)),
        patch("api.index.shortlist_menu", AsyncMock(return_value="Try the dal.")) as shortlist,
        patch("api.index.estimate_photo", new_callable=AsyncMock) as estimate,
    ):
        response = c.post("/api/chat/meal-photo", headers=AUTH, files=IMG, data={
            "id": str(uuid4()), "conversation_id": str(uuid4()), "intent": "menu",
            "local_day": "2026-12-04", "preference": "Vegetarian",
        })
    assert response.status_code == 200
    assert response.json()["specialists"] == ["menu_reader"]
    assert "meal_estimate" not in response.json()
    assert shortlist.await_args.args[1:] == (700, "Vegetarian")
    estimate.assert_not_awaited()


def test_activity_draft_does_not_require_a_second_model_call():
    draft = {"kind": "recovery", "day": "2026-12-04", "sleep_hours": 6, "soreness": 4}
    result = types.GenerateContentResponse(candidates=[types.Candidate(
        content=types.Content(role="model", parts=[types.Part.from_function_call(
            name="draft_activity", args=draft,
        )]),
    )])
    with patch("api.fitness_chat.genai.Client") as client:
        model = client.return_value.aio.__aenter__.return_value.models
        model.generate_content = AsyncMock(return_value=result)
        recent_activity = AsyncMock()
        response = asyncio.run(run_chat(
            "demo", ChatRequest(message="Log a recovery check-in"), "gemini-3.5-flash-lite",
            recent_activity=recent_activity,
        ))
    assert response.activity_draft.sleep_hours == 6
    assert response.activity_draft.soreness == 4
    model.generate_content.assert_awaited_once()
    recent_activity.assert_not_awaited()


def test_add_reps_exposes_activity_draft_tool():
    async def fake_model(*, model, contents, config):
        assert "draft_activity" in {item.name for item in config.tools[0].function_declarations}
        return types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(role="model", parts=[types.Part.from_function_call(
                name="draft_activity", args={
                    "kind": "workout", "day": "2026-12-06", "activity": "Pushups", "notes": "5 reps",
                },
            )]),
        )])

    with patch("api.fitness_chat.genai.Client") as client:
        model = client.return_value.aio.__aenter__.return_value.models
        model.generate_content = fake_model
        response = asyncio.run(run_chat(
            "demo", ChatRequest(message="add 5 pushups", local_day="2026-12-06"), "gemini-3.5-flash-lite",
            recent_activity=AsyncMock(),
        ))
    assert response.activity_draft.activity == "Pushups"
    assert response.activity_draft.notes == "5 reps"


def test_bare_rep_count_creates_a_draft_without_calling_gemini():
    with patch("api.fitness_chat.genai.Client") as model:
        response = asyncio.run(run_chat(
            "demo", ChatRequest(message="30 pushups", local_day="2026-12-11"),
            "gemini-3.5-flash-lite", recent_activity=AsyncMock(),
        ))
    model.assert_not_called()
    assert response.activity_draft.model_dump(exclude_none=True) == {
        "kind": "workout", "day": date(2026, 12, 11), "activity": "Pushups", "notes": "30 reps",
    }
    assert "Save workout" in response.reply


def test_weighted_bench_press_shorthand_returns_the_save_card_data():
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    lock = MagicMock(fetchone=AsyncMock(return_value={"acquired": True}))
    empty = MagicMock(fetchone=AsyncMock(return_value=None))
    connection.execute = AsyncMock(side_effect=[lock, empty, None])
    with (
        patch("api.index.db", AsyncMock(return_value=connection)),
        patch("api.index.recent_turns", AsyncMock(return_value=[])),
        patch("api.fitness_chat.genai.Client") as model,
    ):
        response = c.post("/api/chat", headers=AUTH, json={
            "id": str(uuid4()), "message": "20 benchpress 50kg", "local_day": "2026-12-11",
        })
    assert response.status_code == 200
    assert response.json()["activity_draft"] == {
        "kind": "workout", "day": "2026-12-11", "activity": "Bench press", "notes": "20 reps at 50 kg",
    }
    model.assert_not_called()


def test_weekly_fitness_scopes_logs_and_distinguishes_missing_values():
    monday, sunday = date(2026, 12, 7), date(2026, 12, 13)
    connection = MagicMock()
    connection.__aenter__.return_value = connection
    workouts = MagicMock(fetchall=AsyncMock(return_value=[
        {"day": monday, "details": {"activity": "Morning run", "duration_minutes": 30}},
        {"day": monday, "details": {"activity": "Walking"}},
        {"day": monday, "details": {"activity": "Dumbbell press", "duration_minutes": 20}},
        {"day": sunday, "details": {"activity": "Cycling"}},
    ]))
    meals = MagicMock(fetchall=AsyncMock(return_value=[{"day": monday, "protein_g": 0}]))
    connection.execute = AsyncMock(side_effect=[workouts, meals])
    with patch("api.index.db", AsyncMock(return_value=connection)) as db:
        assert c.get("/api/fitness/weekly?week=2026-12-11").status_code == 401
        db.assert_not_awaited()
        response = c.get("/api/fitness/weekly?week=2026-12-11", headers=AUTH)
    assert response.status_code == 200
    days = response.json()
    assert len(days) == 7
    assert days[0] == {
        "day": "2026-12-07", "workouts": 3, "cardio_sessions": 2,
        "cardio_minutes": 30, "cardio_without_duration": 1, "protein_g": 0,
    }
    assert days[1]["protein_g"] is None and days[1]["workouts"] == 0
    assert days[-1]["day"] == "2026-12-13" and days[-1]["cardio_minutes"] is None
    assert days[-1]["cardio_without_duration"] == 1
    assert all(call.args[1] == ("demo", monday, sunday) for call in connection.execute.await_args_list)
