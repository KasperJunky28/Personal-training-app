"""Checks for every endpoint of the API.

Run from the project folder:
    uv run pytest          # short summary
    uv run pytest -v       # one line per test

alice and bob are two signed-up, logged-in users (see conftest.py).
Most tests check that alice can use her own data and that bob is refused.
"""
import asyncio
import re
from datetime import UTC, datetime, timedelta, timezone

import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from auth import create_access_token
from config import settings
from main import app
from models import logged_sets_table, planned_sets_table, sessions_table, workout_days_table
from progress import GOAL_REACHED_MESSAGE
from schemas.logged_sets_schemas import loggedSetCreate
from schemas.sessions_schemas import sessionResponse
from starter_exercises import STARTER_EXERCISES, add_starter_exercises


# ---------------------------------------------------------------- helpers

def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def make_exercise(client, user, title="Curl", body_part="biceps"):
    response = client.post(f"/exercises?user_id={user['id']}", json={"title": title, "body_part": body_part}, headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def make_workout(client, user, title="Legs", days=None):
    body = {"title": title} if days is None else {"title": title, "days": days}
    response = client.post(f"/users/{user['id']}/workouts", json=body, headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def add_to_workout(client, user, workout, exercise, placement=1):
    response = client.post(f"/workouts/{workout['id']}/workout-exercises",
                           json={"exercise_id": exercise["id"], "placement_in_workout": placement}, headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


SET_BODY = {"set_number": 1, "rep_goal": 8, "weight": 80, "resting_time": 90}


def make_set(client, user, workout_exercise, **change):
    response = client.post(f"/workout-exercises/{workout_exercise['id']}/planned-sets", json={**SET_BODY, **change}, headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------- sign-up

def test_sign_up_creates_user(client, user_row):
    response = client.post("/users", json={"first_name": "Noam", "last_name": "Levi", "email": "Noam@Example.com", "password": "secret123"})

    assert response.status_code == 201
    assert "password" not in response.json()
    row = user_row(response.json()["id"])
    assert row.password.startswith("$argon2"), "password should be stored hashed"
    assert row.email == "noam@example.com", "email should be stored in lower case"


def test_sign_up_same_email_in_other_case_is_rejected(client, alice):
    response = client.post("/users", json={"first_name": "A", "last_name": "B", "email": "ALICE@example.com", "password": "secret123"})
    assert response.status_code == 400


@pytest.mark.parametrize("change", [
    {"password": "short"},
    {"email": "not-an-email"},
    {"first_name": ""},
    {"last_name": "x" * 51},
], ids=["password under 8 chars", "bad email", "empty first name", "last name too long"])
def test_sign_up_with_bad_data_is_rejected(client, change):
    body = {"first_name": "Noam", "last_name": "Levi", "email": "noam@example.com", "password": "secret123", **change}
    assert client.post("/users", json=body).status_code == 422


# ---------------------------------------------------------------- login

def test_login_returns_token_with_user_id_and_expiry(client, alice):
    response = client.post("/users/token", data={"username": "alice@example.com", "password": "secret123"})

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    payload = jwt.decode(response.json()["access_token"], settings.secret_key.get_secret_value(), algorithms=[settings.algorithm])
    assert payload["sub"] == str(alice["id"])
    days_left = (payload["exp"] - datetime.now(UTC).timestamp()) / (24 * 60 * 60)
    assert days_left == pytest.approx(7, abs=0.01)


def test_login_email_is_case_insensitive(client, alice):
    response = client.post("/users/token", data={"username": "ALICE@EXAMPLE.COM", "password": "secret123"})
    assert response.status_code == 200


@pytest.mark.parametrize("username, password", [
    ("alice@example.com", "wrongpass1"),
    ("nobody@example.com", "secret123"),
], ids=["wrong password", "unknown email"])
def test_login_with_wrong_details_is_rejected(client, alice, username, password):
    assert client.post("/users/token", data={"username": username, "password": password}).status_code == 401


def test_login_without_password_is_rejected(client, alice):
    assert client.post("/users/token", data={"username": "alice@example.com"}).status_code == 422


def test_login_needs_form_data_not_json(client, alice):
    assert client.post("/users/token", json={"username": "alice@example.com", "password": "secret123"}).status_code == 422


# ---------------------------------------------------------------- tokens and /users/me

def test_me_returns_the_logged_in_user(client, alice):
    response = client.get("/users/me", headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["id"] == alice["id"]


BAD_TOKENS = {
    "no token": lambda user_id: None,
    "garbage": lambda user_id: "abc",
    "expired": lambda user_id: create_access_token({"sub": str(user_id)}, timedelta(minutes=-1)),
    "signed with another key": lambda user_id: jwt.encode({"sub": str(user_id), "exp": 9999999999}, "another-key-that-is-long-enough-for-hs256!", algorithm="HS256"),
    "no expiry": lambda user_id: jwt.encode({"sub": str(user_id)}, settings.secret_key.get_secret_value(), algorithm=settings.algorithm),
    "user that doesn't exist": lambda user_id: create_access_token({"sub": "999"}),
    "sub is not a number": lambda user_id: create_access_token({"sub": "alice"}),
}


@pytest.mark.parametrize("make_token", BAD_TOKENS.values(), ids=BAD_TOKENS.keys())
def test_me_with_bad_token_is_rejected(client, alice, make_token):
    token = make_token(alice["id"])
    headers = bearer(token) if token else {}
    assert client.get("/users/me", headers=headers).status_code == 401


# ---------------------------------------------------------------- users

def test_users_list_shows_only_yourself(client, alice, bob):
    response = client.get("/users", headers=alice["headers"])
    assert response.status_code == 200
    assert [user["id"] for user in response.json()] == [alice["id"]]


def test_get_own_user(client, alice):
    response = client.get(f"/users/{alice['id']}", headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["email"] == "alice@example.com"


def test_get_another_user_is_forbidden(client, alice, bob):
    assert client.get(f"/users/{bob['id']}", headers=alice["headers"]).status_code == 403


def test_get_missing_user_is_forbidden_not_404(client, alice):
    # 403 and not 404, so nobody can find out which user ids exist
    assert client.get("/users/999", headers=alice["headers"]).status_code == 403


def test_put_own_profile(client, alice):
    response = client.put(f"/users/{alice['id']}", json={"first_name": "Alicia", "last_name": "Cohen"}, headers=alice["headers"])
    assert response.status_code == 200
    saved = client.get("/users/me", headers=alice["headers"]).json()
    assert (saved["first_name"], saved["last_name"]) == ("Alicia", "Cohen")


def test_put_another_users_profile_is_forbidden(client, alice, bob):
    response = client.put(f"/users/{alice['id']}", json={"first_name": "X", "last_name": "Y"}, headers=bob["headers"])
    assert response.status_code == 403
    assert client.get("/users/me", headers=alice["headers"]).json()["first_name"] == "Alice"


def test_put_needs_both_names(client, alice):
    assert client.put(f"/users/{alice['id']}", json={"first_name": "Alicia"}, headers=alice["headers"]).status_code == 422
    assert client.put(f"/users/{alice['id']}", json={"first_name": "", "last_name": "Cohen"}, headers=alice["headers"]).status_code == 422


def test_patch_changes_only_the_fields_sent(client, alice):
    response = client.patch(f"/users/{alice['id']}", json={"last_name": "Cohen"}, headers=alice["headers"])
    assert response.status_code == 200
    saved = client.get("/users/me", headers=alice["headers"]).json()
    assert (saved["first_name"], saved["last_name"]) == ("Alice", "Cohen")


def test_patch_cannot_change_email(client, alice):
    client.patch(f"/users/{alice['id']}", json={"email": "hack@example.com"}, headers=alice["headers"])
    assert client.get("/users/me", headers=alice["headers"]).json()["email"] == "alice@example.com"


def test_patch_another_users_profile_is_forbidden(client, alice, bob):
    assert client.patch(f"/users/{alice['id']}", json={"first_name": "X"}, headers=bob["headers"]).status_code == 403


def test_delete_another_user_is_forbidden(client, alice, bob, user_row):
    assert client.delete(f"/users/{alice['id']}", headers=bob["headers"]).status_code == 403
    assert user_row(alice["id"]) is not None


def test_delete_own_account(client, alice, user_row):
    assert client.delete(f"/users/{alice['id']}", headers=alice["headers"]).status_code == 204
    assert user_row(alice["id"]) is None
    # the token is still valid on its own, but its user is gone
    assert client.get("/users/me", headers=alice["headers"]).status_code == 401


def test_delete_account_that_has_data(client, alice, public_exercise):
    workout = make_workout(client, alice)
    make_set(client, alice, add_to_workout(client, alice, workout, make_exercise(client, alice)))

    assert client.delete(f"/users/{alice['id']}", headers=alice["headers"]).status_code == 204


# ---------------------------------------------------------------- exercises

def test_exercises_list_without_user_id_shows_public_only(client, alice, public_exercise):
    make_exercise(client, alice)
    response = client.get("/exercises", headers=alice["headers"])
    assert response.status_code == 200
    assert [exercise["id"] for exercise in response.json()] == [public_exercise["id"]]


def test_exercises_list_with_own_user_id_shows_public_and_own(client, alice, bob, public_exercise):
    mine = make_exercise(client, alice)
    make_exercise(client, bob, title="Secret")
    response = client.get(f"/exercises?user_id={alice['id']}", headers=alice["headers"])
    assert sorted(exercise["id"] for exercise in response.json()) == sorted([public_exercise["id"], mine["id"]])


def test_exercises_list_of_another_user_is_forbidden(client, alice, bob):
    assert client.get(f"/exercises?user_id={bob['id']}", headers=alice["headers"]).status_code == 403


def test_create_own_exercise(client, alice):
    exercise = make_exercise(client, alice)
    assert exercise["user_id"] == alice["id"]


def test_create_public_exercise_is_forbidden(client, alice):
    assert client.post("/exercises", json={"title": "Bench", "body_part": "chest"}, headers=alice["headers"]).status_code == 403


def test_create_exercise_for_another_user_is_forbidden(client, alice, bob):
    response = client.post(f"/exercises?user_id={bob['id']}", json={"title": "X", "body_part": "y"}, headers=alice["headers"])
    assert response.status_code == 403


def test_create_exercise_with_taken_title_is_rejected(client, alice, public_exercise):
    make_exercise(client, alice, title="Curl")
    assert client.post(f"/exercises?user_id={alice['id']}", json={"title": "Curl", "body_part": "arms"}, headers=alice["headers"]).status_code == 400
    assert client.post(f"/exercises?user_id={alice['id']}", json={"title": "Squat", "body_part": "legs"}, headers=alice["headers"]).status_code == 400


def test_two_users_can_have_the_same_private_title(client, alice, bob):
    make_exercise(client, alice, title="Curl")
    make_exercise(client, bob, title="Curl")


def test_get_exercise_by_id(client, alice, bob, public_exercise):
    mine = make_exercise(client, alice)
    theirs = make_exercise(client, bob, title="Secret")

    assert client.get(f"/exercises/{public_exercise['id']}", headers=alice["headers"]).status_code == 200
    assert client.get(f"/exercises/{mine['id']}", headers=alice["headers"]).status_code == 200
    # another user's private exercise is hidden, as if it didn't exist
    assert client.get(f"/exercises/{theirs['id']}", headers=alice["headers"]).status_code == 404
    assert client.get("/exercises/999", headers=alice["headers"]).status_code == 404


def test_patch_own_exercise(client, alice):
    mine = make_exercise(client, alice)
    response = client.patch(f"/exercises/{mine['id']}", json={"body_part": "arms"}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["body_part"] == "arms"
    assert response.json()["title"] == "Curl"


def test_patch_exercise_to_taken_title_is_rejected(client, alice, public_exercise):
    mine = make_exercise(client, alice)
    assert client.patch(f"/exercises/{mine['id']}", json={"title": "Squat"}, headers=alice["headers"]).status_code == 400


def test_patch_exercise_of_another_user_or_public_is_refused(client, alice, bob, public_exercise):
    theirs = make_exercise(client, bob, title="Secret")
    assert client.patch(f"/exercises/{theirs['id']}", json={"body_part": "x"}, headers=alice["headers"]).status_code == 404
    assert client.patch(f"/exercises/{public_exercise['id']}", json={"body_part": "x"}, headers=alice["headers"]).status_code == 403


def test_delete_own_unused_exercise(client, alice):
    mine = make_exercise(client, alice)
    assert client.delete(f"/exercises/{mine['id']}", headers=alice["headers"]).status_code == 204
    assert client.get(f"/exercises/{mine['id']}", headers=alice["headers"]).status_code == 404


def test_delete_exercise_used_in_a_workout_is_rejected(client, alice):
    mine = make_exercise(client, alice)
    add_to_workout(client, alice, make_workout(client, alice), mine)
    assert client.delete(f"/exercises/{mine['id']}", headers=alice["headers"]).status_code == 409


def test_delete_exercise_of_another_user_or_public_is_refused(client, alice, bob, public_exercise):
    theirs = make_exercise(client, bob, title="Secret")
    assert client.delete(f"/exercises/{theirs['id']}", headers=alice["headers"]).status_code == 404
    assert client.delete(f"/exercises/{public_exercise['id']}", headers=alice["headers"]).status_code == 403
    assert client.get(f"/exercises/{theirs['id']}", headers=bob["headers"]).status_code == 200


# ---------------------------------------------------------------- starter exercises (step 5.1a)

@pytest.fixture
def add_starters(db):
    """Do what the server does when it starts."""
    def add():
        async def run():
            async with db() as session:
                await add_starter_exercises(session)
        asyncio.run(run())
    return add


def test_there_are_50_starter_exercises_with_different_titles():
    titles = [title for titles in STARTER_EXERCISES.values() for title in titles]
    assert len(titles) == 50
    assert len({title.lower() for title in titles}) == 50


def test_starter_exercises_are_public_and_have_their_body_part(client, alice, add_starters):
    add_starters()
    exercises = client.get("/exercises", headers=alice["headers"]).json()

    assert len(exercises) == 50
    assert all(exercise["user_id"] is None for exercise in exercises)
    body_parts = {exercise["title"]: exercise["body_part"] for exercise in exercises}
    assert body_parts == {title: body_part for body_part, titles in STARTER_EXERCISES.items() for title in titles}


def test_starting_the_server_again_adds_no_copies(client, alice, public_exercise, add_starters):
    # public_exercise is a "Squat" that was there first: it stays as it is and isn't added again
    add_starters()
    add_starters()
    exercises = client.get("/exercises", headers=alice["headers"]).json()

    assert len(exercises) == 50
    assert [exercise for exercise in exercises if exercise["title"] == "Squat"] == [{**public_exercise, "user_id": None}]


def test_body_part_of_a_starter_exercise_cant_be_changed(client, alice, add_starters):
    add_starters()
    exercise = client.get("/exercises", headers=alice["headers"]).json()[0]
    url = f"/exercises/{exercise['id']}"

    assert client.patch(url, json={"body_part": "Core"}, headers=alice["headers"]).status_code == 403
    assert client.get(url, headers=alice["headers"]).json() == exercise


# ---------------------------------------------------------------- workouts

def test_create_and_list_own_workouts(client, alice):
    workout = make_workout(client, alice)
    assert workout["user_id"] == alice["id"]
    response = client.get(f"/users/{alice['id']}/workouts", headers=alice["headers"])
    assert [w["id"] for w in response.json()] == [workout["id"]]


def test_workouts_of_another_user_are_forbidden(client, alice, bob):
    make_workout(client, alice)
    assert client.get(f"/users/{alice['id']}/workouts", headers=bob["headers"]).status_code == 403
    response = client.post(f"/users/{alice['id']}/workouts", json={"title": "X"}, headers=bob["headers"])
    assert response.status_code == 403


def test_workout_has_no_date(client, alice):
    workout = make_workout(client, alice)
    assert set(workout) == {"id", "user_id", "title", "days", "weight_unit", "exercises", "weight_unit_locked"}


@pytest.mark.parametrize("body", [{}, {"title": ""}])
def test_create_workout_needs_a_title(client, alice, body):
    response = client.post(f"/users/{alice['id']}/workouts", json=body, headers=alice["headers"])
    assert response.status_code == 422


def test_patch_own_workout(client, alice):
    workout = make_workout(client, alice)
    response = client.patch(f"/workouts/{workout['id']}", json={"title": "Leg day"}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["title"] == "Leg day"


def test_patch_workout_of_another_user_or_missing_is_404(client, alice, bob):
    workout = make_workout(client, alice)
    assert client.patch(f"/workouts/{workout['id']}", json={"title": "X"}, headers=bob["headers"]).status_code == 404
    assert client.patch("/workouts/999", json={"title": "X"}, headers=alice["headers"]).status_code == 404


def test_delete_workout(client, alice, bob):
    workout = make_workout(client, alice)
    assert client.delete(f"/workouts/{workout['id']}", headers=bob["headers"]).status_code == 404
    assert client.delete(f"/workouts/{workout['id']}", headers=alice["headers"]).status_code == 204
    assert client.get(f"/users/{alice['id']}/workouts", headers=alice["headers"]).json() == []


def test_delete_workout_that_has_exercises_and_sets(client, alice, public_exercise):
    workout = make_workout(client, alice)
    make_set(client, alice, add_to_workout(client, alice, workout, public_exercise))

    assert client.delete(f"/workouts/{workout['id']}", headers=alice["headers"]).status_code == 204



# ---------------------------------------------------------------- workout days

def test_create_workout_with_days(client, alice):
    workout = make_workout(client, alice, days=[4, 0])
    assert workout["days"] == [0, 4]    # always sorted, Sunday first


def test_create_workout_without_days(client, alice):
    assert make_workout(client, alice)["days"] == []


@pytest.mark.parametrize("days", [[7], [-1], [0, 0], ["sunday"], 3])
def test_create_workout_with_bad_days_is_rejected(client, alice, days):
    response = client.post(f"/users/{alice['id']}/workouts", json={"title": "X", "days": days}, headers=alice["headers"])
    assert response.status_code == 422


def test_workout_list_includes_days(client, alice):
    make_workout(client, alice, "Push", days=[0, 4])
    make_workout(client, alice, "Pull", days=[3])
    response = client.get(f"/users/{alice['id']}/workouts", headers=alice["headers"])
    assert [(w["title"], w["days"]) for w in response.json()] == [("Push", [0, 4]), ("Pull", [3])]


def test_patch_days_replaces_them(client, db, alice):
    workout = make_workout(client, alice, days=[0, 4])
    response = client.patch(f"/workouts/{workout['id']}", json={"days": [5, 4]}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["days"] == [4, 5]
    assert read_days(db, workout["id"]) == [4, 5]


def test_patch_empty_days_clears_them(client, db, alice):
    workout = make_workout(client, alice, days=[0, 4])
    response = client.patch(f"/workouts/{workout['id']}", json={"days": []}, headers=alice["headers"])
    assert response.json()["days"] == []
    assert read_days(db, workout["id"]) == []


def test_patch_title_keeps_days(client, alice):
    workout = make_workout(client, alice, days=[0, 4])
    response = client.patch(f"/workouts/{workout['id']}", json={"title": "Push 1"}, headers=alice["headers"])
    assert response.json()["days"] == [0, 4]


@pytest.mark.parametrize("days", [[7], [1, 1]])
def test_patch_bad_days_is_rejected(client, db, alice, days):
    workout = make_workout(client, alice, days=[0])
    response = client.patch(f"/workouts/{workout['id']}", json={"days": days}, headers=alice["headers"])
    assert response.status_code == 422
    assert read_days(db, workout["id"]) == [0]


# The tests below write to the database directly, to check the rules the database itself enforces.

def add_days(db, workout_id, *weekdays):
    async def add():
        async with db() as session:
            session.add_all(workout_days_table(workout_id=workout_id, weekday=day) for day in weekdays)
            await session.commit()
    asyncio.run(add())


def read_days(db, workout_id):
    async def query():
        async with db() as session:
            result = await session.execute(
                select(workout_days_table.weekday).where(workout_days_table.workout_id == workout_id))
            return sorted(result.scalars().all())
    return asyncio.run(query())


def test_workout_can_have_several_days(client, db, alice):
    workout = make_workout(client, alice)
    add_days(db, workout["id"], 4, 0)
    assert read_days(db, workout["id"]) == [0, 4]


def test_workout_can_have_no_days(client, db, alice):
    workout = make_workout(client, alice)
    assert read_days(db, workout["id"]) == []


def test_same_day_twice_is_rejected(client, db, alice):
    workout = make_workout(client, alice)
    add_days(db, workout["id"], 0)
    with pytest.raises(IntegrityError):
        add_days(db, workout["id"], 0)


def test_same_day_on_two_workouts_is_allowed(client, db, alice):
    push, pull = make_workout(client, alice, "Push"), make_workout(client, alice, "Pull")
    add_days(db, push["id"], 0)
    add_days(db, pull["id"], 0)
    assert read_days(db, pull["id"]) == [0]


@pytest.mark.parametrize("weekday", [-1, 7])
def test_weekday_outside_0_to_6_is_rejected(client, db, alice, weekday):
    workout = make_workout(client, alice)
    with pytest.raises(IntegrityError):
        add_days(db, workout["id"], weekday)


def test_deleting_a_workout_deletes_its_days(client, db, alice):
    workout = make_workout(client, alice)
    add_days(db, workout["id"], 0, 4)
    assert client.delete(f"/workouts/{workout['id']}", headers=alice["headers"]).status_code == 204
    assert read_days(db, workout["id"]) == []



# ---------------------------------------------------------------- the whole workout (GET /workouts/{id})

def test_get_whole_workout(client, alice, public_exercise):
    workout = make_workout(client, alice, "Push 1", days=[4, 0])
    bench = make_exercise(client, alice, "Bench press", "chest")
    # added out of order on purpose: the response must follow placement and set number
    second = add_to_workout(client, alice, workout, public_exercise, placement=2)
    first = add_to_workout(client, alice, workout, bench, placement=1)
    make_set(client, alice, first, set_number=2, rep_goal=6)
    make_set(client, alice, first, set_number=1, rep_goal=8)

    response = client.get(f"/workouts/{workout['id']}", headers=alice["headers"])
    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["title"], body["days"]) == (workout["id"], "Push 1", [0, 4])

    exercises = body["exercises"]
    assert [e["id"] for e in exercises] == [first["id"], second["id"]]
    assert [e["placement_in_workout"] for e in exercises] == [1, 2]
    assert exercises[0]["exercise"] == {"id": bench["id"], "title": "Bench press", "body_part": "chest", "user_id": alice["id"]}
    assert exercises[1]["exercise"]["title"] == "Squat"
    assert [(s["set_number"], s["rep_goal"]) for s in exercises[0]["planned_sets"]] == [(1, 8), (2, 6)]
    assert exercises[1]["planned_sets"] == []


def test_get_empty_workout(client, alice):
    workout = make_workout(client, alice)
    body = client.get(f"/workouts/{workout['id']}", headers=alice["headers"]).json()
    assert (body["days"], body["exercises"]) == ([], [])


def test_get_workout_of_another_user_or_missing_is_404(client, alice, bob):
    workout = make_workout(client, alice)
    assert client.get(f"/workouts/{workout['id']}", headers=bob["headers"]).status_code == 404
    assert client.get("/workouts/999", headers=alice["headers"]).status_code == 404


# ---------------------------------------------------------------- exercises in a workout

def test_add_exercises_to_own_workout(client, alice, public_exercise):
    workout = make_workout(client, alice)
    add_to_workout(client, alice, workout, public_exercise, placement=1)
    add_to_workout(client, alice, workout, make_exercise(client, alice), placement=2)

    response = client.get(f"/workouts/{workout['id']}/workout-exercises", headers=alice["headers"])
    assert response.status_code == 200
    assert len(response.json()) == 2


def test_add_exercise_to_a_taken_placement_is_rejected(client, alice, public_exercise):
    workout = make_workout(client, alice)
    add_to_workout(client, alice, workout, public_exercise, placement=1)
    response = client.post(f"/workouts/{workout['id']}/workout-exercises",
                           json={"exercise_id": make_exercise(client, alice)["id"], "placement_in_workout": 1}, headers=alice["headers"])
    assert response.status_code == 400


def test_add_another_users_private_exercise_is_rejected(client, alice, bob):
    workout = make_workout(client, alice)
    theirs = make_exercise(client, bob, title="Secret")
    response = client.post(f"/workouts/{workout['id']}/workout-exercises",
                           json={"exercise_id": theirs["id"], "placement_in_workout": 1}, headers=alice["headers"])
    assert response.status_code == 404


def test_add_missing_exercise_is_rejected(client, alice):
    workout = make_workout(client, alice)
    response = client.post(f"/workouts/{workout['id']}/workout-exercises",
                           json={"exercise_id": 999, "placement_in_workout": 1}, headers=alice["headers"])
    assert response.status_code == 404


def test_another_users_workout_exercises_are_hidden(client, alice, bob, public_exercise):
    workout = make_workout(client, alice)
    add_to_workout(client, alice, workout, public_exercise)
    url = f"/workouts/{workout['id']}/workout-exercises"

    assert client.get(url, headers=bob["headers"]).status_code == 404
    assert client.post(url, json={"exercise_id": public_exercise["id"], "placement_in_workout": 2}, headers=bob["headers"]).status_code == 404


def test_patch_workout_exercise_placement(client, alice, bob, public_exercise):
    workout = make_workout(client, alice)
    first = add_to_workout(client, alice, workout, public_exercise, placement=1)
    add_to_workout(client, alice, workout, make_exercise(client, alice), placement=2)
    url = f"/workout-exercises/{first['id']}"

    assert client.patch(url, json={"placement_in_workout": 3}, headers=alice["headers"]).json()["placement_in_workout"] == 3
    assert client.patch(url, json={"placement_in_workout": 2}, headers=alice["headers"]).status_code == 400
    assert client.patch(url, json={"placement_in_workout": 5}, headers=bob["headers"]).status_code == 404


def test_delete_workout_exercise(client, alice, bob, public_exercise):
    workout_exercise = add_to_workout(client, alice, make_workout(client, alice), public_exercise)
    url = f"/workout-exercises/{workout_exercise['id']}"

    assert client.delete(url, headers=bob["headers"]).status_code == 404
    assert client.delete(url, headers=alice["headers"]).status_code == 204
    assert client.delete(url, headers=alice["headers"]).status_code == 404


# ---------------------------------------------------------------- planned sets

@pytest.fixture
def workout_exercise(client, alice, public_exercise):
    return add_to_workout(client, alice, make_workout(client, alice), public_exercise)


def test_planned_set_has_no_reps(client, alice, workout_exercise):
    new_set = make_set(client, alice, workout_exercise)
    assert set(new_set) == {"id", "exercise_in_workout_id", "set_number", "rep_goal", "weight", "resting_time"}


def test_planned_set_needs_only_number_and_rep_goal(client, alice, workout_exercise):
    response = client.post(f"/workout-exercises/{workout_exercise['id']}/planned-sets",
                           json={"set_number": 1, "rep_goal": 12}, headers=alice["headers"])
    assert response.status_code == 201
    assert (response.json()["weight"], response.json()["resting_time"]) == (None, None)


def test_add_and_list_sets(client, alice, workout_exercise):
    new_set = make_set(client, alice, workout_exercise)
    response = client.get(f"/workout-exercises/{workout_exercise['id']}/planned-sets", headers=alice["headers"])
    assert response.status_code == 200
    assert [s["id"] for s in response.json()] == [new_set["id"]]


@pytest.mark.parametrize("change", [{"rep_goal": 0}, {"set_number": 0}, {"weight": -5}, {"resting_time": -1}],
                         ids=["rep goal 0", "set number 0", "negative weight", "negative rest"])
def test_add_set_with_bad_values_is_rejected(client, alice, workout_exercise, change):
    response = client.post(f"/workout-exercises/{workout_exercise['id']}/planned-sets", json={**SET_BODY, **change}, headers=alice["headers"])
    assert response.status_code == 422


def test_another_users_sets_are_hidden(client, alice, bob, workout_exercise):
    make_set(client, alice, workout_exercise)
    url = f"/workout-exercises/{workout_exercise['id']}/planned-sets"
    assert client.get(url, headers=bob["headers"]).status_code == 404
    assert client.post(url, json=SET_BODY, headers=bob["headers"]).status_code == 404


def test_patch_set(client, alice, bob, workout_exercise):
    url = f"/planned-sets/{make_set(client, alice, workout_exercise)['id']}"

    response = client.patch(url, json={"weight": 82.5}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["weight"] == 82.5
    assert response.json()["rep_goal"] == 8

    # null for a required field is ignored instead of crashing
    response = client.patch(url, json={"rep_goal": None}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["rep_goal"] == 8

    # null for an optional field clears it (no weight = bodyweight)
    response = client.patch(url, json={"weight": None}, headers=alice["headers"])
    assert response.json()["weight"] is None

    assert client.patch(url, json={"weight": 1}, headers=bob["headers"]).status_code == 404


@pytest.mark.parametrize("method, url", [("GET", "/workout-exercises/1/sets"), ("POST", "/workout-exercises/1/sets"),
                                         ("PATCH", "/sets/1"), ("DELETE", "/sets/1")])
def test_old_set_urls_are_gone(client, alice, method, url):
    assert client.request(method, url, headers=alice["headers"]).status_code == 404


def test_delete_set(client, alice, bob, workout_exercise):
    url = f"/planned-sets/{make_set(client, alice, workout_exercise)['id']}"

    assert client.delete(url, headers=bob["headers"]).status_code == 404
    assert client.delete(url, headers=alice["headers"]).status_code == 204
    assert client.delete(url, headers=alice["headers"]).status_code == 404


# ---------------------------------------------------------------- sessions and logged sets (database)
# The session routes come in steps 3.3-3.7, so these tests write to the database directly.

START = datetime(2026, 12, 20, 18, 5)
END = datetime(2026, 12, 20, 19, 10)


def add_session(db, user_id, workout_id, title="Push 1", started_at=START, finished_at=None, weight_unit="kg"):
    async def add():
        async with db() as s:
            row = sessions_table(user_id=user_id, workout_id=workout_id, workout_title=title,
                                 started_at=started_at, finished_at=finished_at, weight_unit=weight_unit)
            s.add(row)
            await s.commit()
            return row.id
    return asyncio.run(add())


def add_logged_set(db, session_id, slot_id, exercise_id, set_number=1, reps=8, weight=80):
    async def add():
        async with db() as s:
            row = logged_sets_table(session_id=session_id, exercise_in_workout_id=slot_id, exercise_id=exercise_id,
                                    set_number=set_number, reps=reps, weight=weight)
            s.add(row)
            await s.commit()
            return row.id
    return asyncio.run(add())


def read_rows(db, table, **where):
    async def query():
        async with db() as s:
            result = await s.execute(select(table).filter_by(**where))
            return result.scalars().all()
    return asyncio.run(query())


@pytest.fixture
def slot(client, alice, public_exercise):
    """A workout with one exercise in it; returns the workout and the exercise-in-workout."""
    workout = make_workout(client, alice, "Push 1")
    return workout, add_to_workout(client, alice, workout, public_exercise)


def test_session_is_saved(client, db, alice, slot):
    workout, _ = slot
    in_progress = add_session(db, alice["id"], workout["id"])
    finished = add_session(db, alice["id"], workout["id"], finished_at=END)

    rows = {row.id: row for row in read_rows(db, sessions_table, user_id=alice["id"])}
    assert (rows[in_progress].workout_title, rows[in_progress].started_at, rows[in_progress].finished_at) == ("Push 1", START, None)
    assert rows[finished].finished_at == END


def test_session_without_workout_is_allowed(client, db, alice):
    # what a session looks like after its workout is deleted (step 3.8)
    session_id = add_session(db, alice["id"], None)
    assert read_rows(db, sessions_table, id=session_id)[0].workout_id is None


@pytest.mark.parametrize("missing", ["title", "started_at", "weight_unit"])
def test_session_needs_title_start_and_unit(client, db, alice, slot, missing):
    with pytest.raises(IntegrityError):
        add_session(db, alice["id"], slot[0]["id"], **{missing: None})


def test_session_response_marks_times_as_utc():
    body = sessionResponse(id=1, user_id=1, workout_title="X", weight_unit="kg", started_at=START).model_dump(mode="json")
    assert body["started_at"] in ("2026-12-20T18:05:00Z", "2026-12-20T18:05:00+00:00")
    assert body["finished_at"] is None


def test_logged_sets_are_saved(client, db, alice, slot, public_exercise):
    workout, workout_exercise = slot
    session_id = add_session(db, alice["id"], workout["id"])
    add_logged_set(db, session_id, workout_exercise["id"], public_exercise["id"], set_number=1, reps=8, weight=80)
    add_logged_set(db, session_id, workout_exercise["id"], public_exercise["id"], set_number=2, reps=10, weight=None)

    rows = read_rows(db, logged_sets_table, session_id=session_id)
    assert [(r.set_number, r.reps, r.weight, r.exercise_id) for r in rows] == [
        (1, 8, 80, public_exercise["id"]), (2, 10, None, public_exercise["id"])]


def test_logged_set_without_slot_is_allowed(client, db, alice, slot, public_exercise):
    # what a logged set looks like after its exercise is removed from the workout (step 3.8)
    session_id = add_session(db, alice["id"], slot[0]["id"])
    add_logged_set(db, session_id, None, public_exercise["id"])
    assert read_rows(db, logged_sets_table, session_id=session_id)[0].exercise_in_workout_id is None


@pytest.mark.parametrize("missing", ["reps", "set_number"])
def test_logged_set_needs_reps_and_set_number(client, db, alice, slot, public_exercise, missing):
    workout, workout_exercise = slot
    session_id = add_session(db, alice["id"], workout["id"])
    with pytest.raises(IntegrityError):
        add_logged_set(db, session_id, workout_exercise["id"], public_exercise["id"], **{missing: None})


def test_deleting_a_session_deletes_its_logged_sets(client, db, alice, slot, public_exercise):
    workout, workout_exercise = slot
    session_id = add_session(db, alice["id"], workout["id"])
    add_logged_set(db, session_id, workout_exercise["id"], public_exercise["id"])

    async def delete():
        async with db() as s:
            await s.delete(await s.get(sessions_table, session_id))
            await s.commit()
    asyncio.run(delete())
    assert read_rows(db, logged_sets_table, session_id=session_id) == []


def test_deleting_a_user_deletes_their_sessions(client, db, alice, slot, public_exercise):
    workout, workout_exercise = slot
    session_id = add_session(db, alice["id"], workout["id"])
    add_logged_set(db, session_id, workout_exercise["id"], public_exercise["id"])

    assert client.delete(f"/users/{alice['id']}", headers=alice["headers"]).status_code == 204
    assert read_rows(db, sessions_table, user_id=alice["id"]) == []
    assert read_rows(db, logged_sets_table, session_id=session_id) == []


@pytest.mark.parametrize("change", [{"set_number": 0}, {"reps": 0}, {"weight": -1}, {"exercise_in_workout_id": None}],
                         ids=["set number 0", "reps 0", "negative weight", "no slot"])
def test_logged_set_create_rejects_bad_values(change):
    with pytest.raises(ValidationError):
        loggedSetCreate(**{"exercise_in_workout_id": 1, "set_number": 1, "reps": 8, "weight": 80, **change})


# ---------------------------------------------------------------- starting a session (POST /workouts/{id}/sessions)

def start(client, user, workout):
    return client.post(f"/workouts/{workout['id']}/sessions", headers=user["headers"])


def test_start_session(client, alice):
    workout = make_workout(client, alice, "Push 1")
    response = start(client, alice, workout)
    assert response.status_code == 201
    body = response.json()
    assert (body["user_id"], body["workout_id"], body["workout_title"], body["finished_at"]) == (alice["id"], workout["id"], "Push 1", None)

    started_at = datetime.fromisoformat(body["started_at"].replace("Z", "+00:00"))
    assert started_at.tzinfo is not None                                   # sent as UTC
    assert abs(datetime.now(UTC) - started_at) < timedelta(minutes=1)      # set by the server, now


def test_start_same_workout_again_resumes_it(client, alice):
    workout = make_workout(client, alice)
    first = start(client, alice, workout).json()
    response = start(client, alice, workout)
    assert response.status_code == 200
    assert response.json() == first


def test_start_other_workout_while_one_is_open_is_refused(client, db, alice):
    push, pull = make_workout(client, alice, "Push 1"), make_workout(client, alice, "Pull 2")
    open_session = start(client, alice, push).json()

    response = start(client, alice, pull)
    assert response.status_code == 409
    # says which session is open (the short form, without the exercises)
    assert response.json()["detail"]["session"] == {k: v for k, v in open_session.items() if k != "exercises"}
    assert len(read_rows(db, sessions_table, user_id=alice["id"])) == 1


def test_open_session_of_another_user_does_not_block(client, alice, bob):
    start(client, bob, make_workout(client, bob))
    assert start(client, alice, make_workout(client, alice)).status_code == 201


def test_start_session_of_another_users_workout_or_missing_is_404(client, alice, bob):
    workout = make_workout(client, alice)
    assert start(client, bob, workout).status_code == 404
    assert start(client, alice, {"id": 999}).status_code == 404


def test_session_keeps_title_when_workout_is_renamed(client, db, alice):
    workout = make_workout(client, alice, "Push 1")
    session_id = start(client, alice, workout).json()["id"]
    client.patch(f"/workouts/{workout['id']}", json={"title": "Push A"}, headers=alice["headers"])
    assert read_rows(db, sessions_table, id=session_id)[0].workout_title == "Push 1"


# ---------------------------------------------------------------- a session by id: get, finish, delete

def utc(text):
    """Read a time the API sent ("...Z") as a datetime."""
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def iso(dt):
    """A UTC time as the browser would send it."""
    return dt.isoformat().replace("+00:00", "Z")


@pytest.fixture
def three_hours_ago(client, db, alice):
    """A session for alice that started 3 hours ago and is still open; returns (session id, start time)."""
    started = datetime.now(UTC) - timedelta(hours=3)
    session_id = add_session(db, alice["id"], make_workout(client, alice)["id"], started_at=started.replace(tzinfo=None))
    return session_id, started


def test_get_own_session(client, alice):
    session = start(client, alice, make_workout(client, alice)).json()
    response = client.get(f"/sessions/{session['id']}", headers=alice["headers"])
    assert response.status_code == 200
    assert response.json() == session


def test_get_session_of_another_user_or_missing_is_404(client, alice, bob):
    session = start(client, alice, make_workout(client, alice)).json()
    assert client.get(f"/sessions/{session['id']}", headers=bob["headers"]).status_code == 404
    assert client.get("/sessions/999", headers=alice["headers"]).status_code == 404


def test_finish_session_now(client, alice):
    session = start(client, alice, make_workout(client, alice)).json()
    response = client.patch(f"/sessions/{session['id']}", headers=alice["headers"])    # no body at all
    assert response.status_code == 200
    finished_at = utc(response.json()["finished_at"])
    assert utc(session["started_at"]) <= finished_at
    assert abs(datetime.now(UTC) - finished_at) < timedelta(minutes=1)


def test_finish_session_with_empty_body_means_now(client, alice):
    session = start(client, alice, make_workout(client, alice)).json()
    response = client.patch(f"/sessions/{session['id']}", json={}, headers=alice["headers"])
    assert abs(datetime.now(UTC) - utc(response.json()["finished_at"])) < timedelta(minutes=1)


def test_finish_session_at_a_given_time(client, alice, three_hours_ago):
    session_id, started = three_hours_ago
    ended = started + timedelta(minutes=65)
    response = client.patch(f"/sessions/{session_id}", json={"finished_at": iso(ended)}, headers=alice["headers"])
    assert response.status_code == 200
    assert utc(response.json()["finished_at"]) == ended


def test_finish_time_in_another_timezone_is_saved_as_utc(client, alice, three_hours_ago):
    session_id, started = three_hours_ago
    ended = started + timedelta(hours=1)
    israel_time = ended.astimezone(timezone(timedelta(hours=2))).isoformat()   # "...+02:00"
    response = client.patch(f"/sessions/{session_id}", json={"finished_at": israel_time}, headers=alice["headers"])
    assert utc(response.json()["finished_at"]) == ended


@pytest.mark.parametrize("when, status_code", [
    (lambda started: started - timedelta(minutes=1), 400),                     # before the start
    (lambda started: datetime.now(UTC) + timedelta(minutes=10), 400),          # in the future
    (lambda started: (started + timedelta(hours=1)).replace(tzinfo=None), 422),  # no timezone
], ids=["before start", "in the future", "no timezone"])
def test_finish_session_with_bad_time_is_rejected(client, db, alice, three_hours_ago, when, status_code):
    session_id, started = three_hours_ago
    response = client.patch(f"/sessions/{session_id}", json={"finished_at": when(started).isoformat()}, headers=alice["headers"])
    assert response.status_code == status_code
    assert read_rows(db, sessions_table, id=session_id)[0].finished_at is None    # still open


def test_finish_session_twice_is_refused(client, alice):
    session = start(client, alice, make_workout(client, alice)).json()
    first = client.patch(f"/sessions/{session['id']}", headers=alice["headers"]).json()
    response = client.patch(f"/sessions/{session['id']}", headers=alice["headers"])
    assert response.status_code == 400
    assert client.get(f"/sessions/{session['id']}", headers=alice["headers"]).json()["finished_at"] == first["finished_at"]


def test_finish_session_of_another_user_is_404(client, alice, bob):
    session = start(client, alice, make_workout(client, alice)).json()
    assert client.patch(f"/sessions/{session['id']}", headers=bob["headers"]).status_code == 404


def test_after_finishing_start_creates_a_new_session(client, alice):
    workout = make_workout(client, alice)
    first = start(client, alice, workout).json()
    client.patch(f"/sessions/{first['id']}", headers=alice["headers"])
    response = start(client, alice, workout)
    assert response.status_code == 201
    assert response.json()["id"] != first["id"]


def test_delete_session_deletes_its_logged_sets(client, db, alice, slot, public_exercise):
    workout, workout_exercise = slot
    session = start(client, alice, workout).json()
    add_logged_set(db, session["id"], workout_exercise["id"], public_exercise["id"])

    assert client.delete(f"/sessions/{session['id']}", headers=alice["headers"]).status_code == 204
    assert client.get(f"/sessions/{session['id']}", headers=alice["headers"]).status_code == 404
    assert read_rows(db, logged_sets_table, session_id=session["id"]) == []


def test_discarding_the_open_session_lets_you_start_another_workout(client, alice):
    push, pull = make_workout(client, alice, "Push 1"), make_workout(client, alice, "Pull 2")
    open_session = start(client, alice, push).json()
    assert start(client, alice, pull).status_code == 409
    client.delete(f"/sessions/{open_session['id']}", headers=alice["headers"])
    assert start(client, alice, pull).status_code == 201


def test_delete_session_of_another_user_is_404(client, alice, bob):
    session = start(client, alice, make_workout(client, alice)).json()
    assert client.delete(f"/sessions/{session['id']}", headers=bob["headers"]).status_code == 404
    assert client.get(f"/sessions/{session['id']}", headers=alice["headers"]).status_code == 200


# ---------------------------------------------------------------- last time and goal reached (step 3.4)
# Logged sets go straight into the database until their routes exist (step 3.5).

def do_session(client, db, user, workout, sets, finish=True):
    """Start a session, log sets ([(slot, [(set number, reps, weight), ...]), ...]), finish it, return its id."""
    session_id = start(client, user, workout).json()["id"]
    for workout_exercise, logged in sets:
        for set_number, reps, weight in logged:
            add_logged_set(db, session_id, workout_exercise["id"], workout_exercise["exercise_id"], set_number, reps, weight)
    if finish:
        assert client.patch(f"/sessions/{session_id}", headers=user["headers"]).status_code == 200
    return session_id


def slot_in(body, workout_exercise):
    """The exercise slot of a full session response."""
    return next(e for e in body["exercises"] if e["id"] == workout_exercise["id"])


@pytest.fixture
def bench(client, alice):
    """Push 1 with bench press planned as 2 sets of 8 at 60 kg; returns (workout, slot)."""
    workout = make_workout(client, alice, "Push 1")
    workout_exercise = add_to_workout(client, alice, workout, make_exercise(client, alice, "Bench press", "chest"))
    make_set(client, alice, workout_exercise, set_number=1, rep_goal=8, weight=60)
    make_set(client, alice, workout_exercise, set_number=2, rep_goal=8, weight=60)
    return workout, workout_exercise


def test_first_session_has_no_last_time(client, alice, bench):
    workout, bp = bench
    slot = slot_in(start(client, alice, workout).json(), bp)
    assert slot["exercise"]["title"] == "Bench press"
    assert [p["rep_goal"] for p in slot["planned_sets"]] == [8, 8]
    assert (slot["last_time"], slot["goal_reached"], slot["progress_message"], slot["logged_sets"]) == ([], False, None, [])


def test_last_time_comes_from_the_previous_session(client, db, alice, bench):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(2, 6, 60), (1, 8, 60)])])
    slot = slot_in(start(client, alice, workout).json(), bp)
    assert slot["last_time"] == [{"set_number": 1, "reps": 8, "weight": 60}, {"set_number": 2, "reps": 6, "weight": 60}]


def test_last_time_uses_the_most_recent_session(client, db, alice, bench):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 5, 60)])])
    do_session(client, db, alice, workout, [(bp, [(1, 7, 60)])])
    assert slot_in(start(client, alice, workout).json(), bp)["last_time"][0]["reps"] == 7


def test_last_time_uses_only_the_same_workout(client, db, alice, bench):
    workout, bp = bench
    # the same exercise, done heavy in another workout
    heavy = make_workout(client, alice, "Push 2")
    heavy_bp = add_to_workout(client, alice, heavy, {"id": bp["exercise_id"]})
    do_session(client, db, alice, heavy, [(heavy_bp, [(1, 3, 100)])])

    assert slot_in(start(client, alice, workout).json(), bp)["last_time"] == []


def test_last_time_ignores_the_current_unfinished_session(client, db, alice, bench):
    workout, bp = bench
    session_id = do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])], finish=False)
    body = client.get(f"/sessions/{session_id}", headers=alice["headers"]).json()
    slot = slot_in(body, bp)
    assert slot["last_time"] == []
    assert [(s["set_number"], s["reps"]) for s in slot["logged_sets"]] == [(1, 8)]    # logged so far in this session


def test_skipped_exercise_looks_further_back(client, db, alice, bench, public_exercise):
    workout, bp = bench
    squat = add_to_workout(client, alice, workout, public_exercise, placement=2)
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)]), (squat, [(1, 5, 100)])])
    do_session(client, db, alice, workout, [(bp, [(1, 9, 60)])])          # squat skipped
    body = start(client, alice, workout).json()
    assert slot_in(body, bp)["last_time"][0]["reps"] == 9
    assert slot_in(body, squat)["last_time"] == [{"set_number": 1, "reps": 5, "weight": 100}]


def test_new_exercise_slot_has_no_last_time(client, db, alice, bench, public_exercise):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    squat = add_to_workout(client, alice, workout, public_exercise, placement=2)
    assert slot_in(start(client, alice, workout).json(), squat)["last_time"] == []


def test_two_copies_of_one_exercise_stay_apart(client, db, alice, bench):
    workout, heavy = bench
    light = add_to_workout(client, alice, workout, {"id": heavy["exercise_id"]}, placement=2)
    do_session(client, db, alice, workout, [(heavy, [(1, 5, 80)]), (light, [(1, 15, 40)])])
    body = start(client, alice, workout).json()
    assert slot_in(body, heavy)["last_time"] == [{"set_number": 1, "reps": 5, "weight": 80}]
    assert slot_in(body, light)["last_time"] == [{"set_number": 1, "reps": 15, "weight": 40}]


@pytest.mark.parametrize("last_sets, reached", [
    ([(1, 8, 60), (2, 8, 60)], True),       # both sets hit 8
    ([(1, 10, 60), (2, 9, 60)], True),      # more than the goal counts too
    ([(1, 8, 60), (2, 7, 60)], False),      # one set short
    ([(1, 8, 60)], False),                  # set 2 not done
], ids=["exactly the goal", "above the goal", "one set short", "a set missing"])
def test_goal_reached(client, db, alice, bench, last_sets, reached):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, last_sets)])
    slot = slot_in(start(client, alice, workout).json(), bp)
    assert slot["goal_reached"] is reached
    assert slot["progress_message"] == (GOAL_REACHED_MESSAGE if reached else None)


def test_goal_reached_on_a_bodyweight_exercise(client, db, alice):
    workout = make_workout(client, alice, "Pull 2")
    pull_ups = add_to_workout(client, alice, workout, make_exercise(client, alice, "Pull-up", "back"))
    response = client.post(f"/workout-exercises/{pull_ups['id']}/planned-sets", json={"set_number": 1, "rep_goal": 10}, headers=alice["headers"])
    assert response.status_code == 201
    do_session(client, db, alice, workout, [(pull_ups, [(1, 10, None)])])
    slot = slot_in(start(client, alice, workout).json(), pull_ups)
    assert (slot["goal_reached"], slot["progress_message"]) == (True, "well done! try a bit harder now")


def test_get_session_returns_the_same_as_start(client, db, alice, bench):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60), (2, 8, 60)])])
    started = start(client, alice, workout).json()
    assert client.get(f"/sessions/{started['id']}", headers=alice["headers"]).json() == started


# ---------------------------------------------------------------- reorder a workout (step 3.10)

@pytest.fixture
def three_slots(client, alice):
    """Push 1 with bench, squat and row at positions 1, 2, 3; returns (workout, [bench, squat, row])."""
    workout = make_workout(client, alice, "Push 1")
    slots = [add_to_workout(client, alice, workout, make_exercise(client, alice, title, part), placement=n)
             for n, (title, part) in enumerate([("Bench press", "chest"), ("Squat", "legs"), ("Row", "back")], start=1)]
    return workout, slots


def reorder(client, user, workout, slot_ids):
    return client.put(f"/workouts/{workout['id']}/order", json={"slot_ids": slot_ids}, headers=user["headers"])


def order_now(client, user, workout):
    """[(slot id, position), ...] as stored, read back through the API."""
    slots = client.get(f"/workouts/{workout['id']}/workout-exercises", headers=user["headers"]).json()
    return sorted((s["id"], s["placement_in_workout"]) for s in slots)


def test_reorder_swaps_two_exercises(client, alice, three_slots):
    workout, (bench, squat, row) = three_slots
    response = reorder(client, alice, workout, [squat["id"], bench["id"], row["id"]])
    assert response.status_code == 200
    assert [(s["id"], s["placement_in_workout"]) for s in response.json()] == [(squat["id"], 1), (bench["id"], 2), (row["id"], 3)]
    assert order_now(client, alice, workout) == sorted([(squat["id"], 1), (bench["id"], 2), (row["id"], 3)])


def test_reorder_moves_any_exercise_anywhere(client, alice, three_slots):
    workout, (bench, squat, row) = three_slots
    assert reorder(client, alice, workout, [row["id"], squat["id"], bench["id"]]).status_code == 200
    assert order_now(client, alice, workout) == sorted([(row["id"], 1), (squat["id"], 2), (bench["id"], 3)])


def test_reorder_closes_gaps(client, alice):
    workout = make_workout(client, alice, "Push 1")
    first = add_to_workout(client, alice, workout, make_exercise(client, alice, "Bench press", "chest"), placement=3)
    second = add_to_workout(client, alice, workout, make_exercise(client, alice, "Row", "back"), placement=7)
    assert reorder(client, alice, workout, [first["id"], second["id"]]).status_code == 200
    assert order_now(client, alice, workout) == sorted([(first["id"], 1), (second["id"], 2)])


def test_reorder_an_empty_workout(client, alice):
    workout = make_workout(client, alice, "Rest day")
    response = reorder(client, alice, workout, [])
    assert (response.status_code, response.json()) == (200, [])


def test_reorder_keeps_the_slots_and_their_history(client, db, alice, bench, public_exercise):
    workout, bp = bench
    squat = add_to_workout(client, alice, workout, public_exercise, placement=2)
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60), (2, 8, 60)]), (squat, [(1, 5, 100)])])
    assert reorder(client, alice, workout, [squat["id"], bp["id"]]).status_code == 200

    body = start(client, alice, workout).json()
    assert [e["id"] for e in body["exercises"]] == [squat["id"], bp["id"]]      # new order
    assert slot_in(body, bp)["placement_in_workout"] == 2
    assert slot_in(body, bp)["last_time"] == [{"set_number": 1, "reps": 8, "weight": 60}, {"set_number": 2, "reps": 8, "weight": 60}]
    assert slot_in(body, bp)["goal_reached"] is True
    assert [p["rep_goal"] for p in slot_in(body, bp)["planned_sets"]] == [8, 8]  # planned sets moved with it
    assert slot_in(body, squat)["last_time"] == [{"set_number": 1, "reps": 5, "weight": 100}]


def test_reorder_same_exercise_twice_is_refused(client, alice, three_slots):
    workout, (bench, squat, row) = three_slots
    response = reorder(client, alice, workout, [bench["id"], bench["id"], squat["id"], row["id"]])
    assert response.status_code == 422
    assert order_now(client, alice, workout) == sorted([(bench["id"], 1), (squat["id"], 2), (row["id"], 3)])  # nothing changed


@pytest.mark.parametrize("change", ["missing", "extra", "made up"])
def test_reorder_must_list_every_exercise_exactly_once(client, alice, three_slots, change):
    workout, (bench, squat, row) = three_slots
    other = make_workout(client, alice, "Pull 1")
    other_slot = add_to_workout(client, alice, other, make_exercise(client, alice, "Pull-up", "back"))
    slot_ids = {
        "missing": [bench["id"], squat["id"]],                               # row left out
        "extra": [bench["id"], squat["id"], row["id"], other_slot["id"]],    # a slot of another workout
        "made up": [bench["id"], squat["id"], 9999],                         # not a slot at all
    }[change]
    response = reorder(client, alice, workout, slot_ids)
    assert response.status_code == 400
    assert response.json()["detail"] == "the order must list every exercise in the workout exactly once"
    assert order_now(client, alice, workout) == sorted([(bench["id"], 1), (squat["id"], 2), (row["id"], 3)])  # nothing changed


def test_reorder_another_users_workout_is_not_found(client, alice, bob, three_slots):
    workout, (bench, squat, row) = three_slots
    response = reorder(client, bob, workout, [row["id"], squat["id"], bench["id"]])
    assert (response.status_code, response.json()["detail"]) == (404, "workout not found")
    assert order_now(client, alice, workout) == sorted([(bench["id"], 1), (squat["id"], 2), (row["id"], 3)])


def test_reorder_unknown_workout_is_not_found(client, alice):
    assert reorder(client, alice, {"id": 9999}, []).status_code == 404


def test_single_slot_patch_still_works(client, alice, three_slots):
    workout, (bench, squat, row) = three_slots
    response = client.patch(f"/workout-exercises/{row['id']}", json={"placement_in_workout": 4}, headers=alice["headers"])
    assert (response.status_code, response.json()["placement_in_workout"]) == (200, 4)


# ---------------------------------------------------------------- logged sets (step 3.5)

def tick(client, user, session_id, workout_exercise, set_number=1, reps=8, **weight):
    """Log a set through the API. Pass weight=... for a weighted set; leave it out for bodyweight."""
    body = {"exercise_in_workout_id": workout_exercise["id"], "set_number": set_number, "reps": reps, **weight}
    return client.post(f"/sessions/{session_id}/sets", json=body, headers=user["headers"])


def finish(client, user, session_id):
    assert client.patch(f"/sessions/{session_id}", headers=user["headers"]).status_code == 200


@pytest.fixture
def open_session(client, alice, bench):
    """An open session of Push 1; returns (session id, bench slot)."""
    workout, bp = bench
    return start(client, alice, workout).json()["id"], bp


def test_tick_a_set(client, alice, open_session):
    session_id, bp = open_session
    response = tick(client, alice, session_id, bp, set_number=1, reps=8, weight=60)
    assert response.status_code == 201
    logged = response.json()
    assert {k: v for k, v in logged.items() if k != "id"} == {
        "session_id": session_id, "exercise_in_workout_id": bp["id"], "exercise_id": bp["exercise_id"],
        "set_number": 1, "reps": 8, "weight": 60,
    }
    # it shows up under its slot when the session is reloaded
    body = client.get(f"/sessions/{session_id}", headers=alice["headers"]).json()
    assert slot_in(body, bp)["logged_sets"] == [logged]


def test_tick_a_bodyweight_set(client, alice, open_session):
    session_id, bp = open_session
    response = tick(client, alice, session_id, bp, reps=12)
    assert (response.status_code, response.json()["weight"]) == (201, None)


def test_tick_an_extra_set_beyond_the_plan(client, alice, open_session):
    session_id, bp = open_session      # 2 sets planned
    assert tick(client, alice, session_id, bp, set_number=3, reps=6, weight=60).status_code == 201


def test_ticking_the_same_set_again_replaces_it(client, db, alice, open_session):
    session_id, bp = open_session
    first = tick(client, alice, session_id, bp, set_number=1, reps=8, weight=60).json()
    again = tick(client, alice, session_id, bp, set_number=1, reps=7, weight=62.5)
    assert again.status_code == 200                                      # 200 = it was already there
    assert again.json() == {**first, "reps": 7, "weight": 62.5}          # same id, new numbers
    assert len(read_rows(db, logged_sets_table, session_id=session_id)) == 1


def test_ticking_again_without_weight_makes_it_bodyweight(client, alice, open_session):
    session_id, bp = open_session
    tick(client, alice, session_id, bp, weight=60)
    assert tick(client, alice, session_id, bp).json()["weight"] is None


def test_two_copies_of_one_exercise_log_apart(client, db, alice, bench):
    workout, heavy = bench
    light = add_to_workout(client, alice, workout, {"id": heavy["exercise_id"]}, placement=2)
    session_id = start(client, alice, workout).json()["id"]
    assert tick(client, alice, session_id, heavy, set_number=1, reps=5, weight=80).status_code == 201
    assert tick(client, alice, session_id, light, set_number=1, reps=15, weight=40).status_code == 201   # not a replace
    assert len(read_rows(db, logged_sets_table, session_id=session_id)) == 2


def test_tick_an_exercise_from_another_workout_is_refused(client, alice, open_session):
    session_id, bp = open_session
    other = make_workout(client, alice, "Pull 1")
    other_slot = add_to_workout(client, alice, other, make_exercise(client, alice, "Pull-up", "back"))
    for slot in (other_slot, {"id": 9999}):
        response = tick(client, alice, session_id, slot)
        assert (response.status_code, response.json()["detail"]) == (400, "this exercise is not in the session's workout")


def test_tick_into_a_finished_session_is_refused(client, alice, open_session):
    session_id, bp = open_session
    finish(client, alice, session_id)
    response = tick(client, alice, session_id, bp)
    assert (response.status_code, response.json()["detail"]) == (400, "session already finished")


@pytest.mark.parametrize("change", [{"reps": 0}, {"set_number": 0}, {"weight": -5}], ids=["reps 0", "set 0", "negative weight"])
def test_tick_with_bad_numbers_is_refused(client, alice, open_session, change):
    session_id, bp = open_session
    body = {"exercise_in_workout_id": bp["id"], "set_number": 1, "reps": 8, **change}
    assert client.post(f"/sessions/{session_id}/sets", json=body, headers=alice["headers"]).status_code == 422


def test_tick_into_an_unknown_session_is_not_found(client, alice, bench):
    workout, bp = bench
    response = tick(client, alice, 9999, bp)
    assert (response.status_code, response.json()["detail"]) == (404, "session not found")


def test_fix_a_logged_set(client, alice, open_session):
    session_id, bp = open_session
    logged = tick(client, alice, session_id, bp, reps=8, weight=60).json()
    url, h = f"/logged-sets/{logged['id']}", alice["headers"]

    assert client.patch(url, json={"reps": 7}, headers=h).json() == {**logged, "reps": 7}
    assert client.patch(url, json={"weight": 62.5}, headers=h).json() == {**logged, "reps": 7, "weight": 62.5}
    assert client.patch(url, json={"reps": None}, headers=h).json()["reps"] == 7          # null reps is ignored
    assert client.patch(url, json={"weight": None}, headers=h).json()["weight"] is None   # null weight = bodyweight


def test_fix_cannot_change_which_set_it_was(client, alice, open_session):
    session_id, bp = open_session
    logged = tick(client, alice, session_id, bp).json()
    response = client.patch(f"/logged-sets/{logged['id']}", json={"set_number": 5, "exercise_in_workout_id": 1}, headers=alice["headers"])
    assert response.json() == logged       # unknown fields are dropped by the schema


def test_undo_a_logged_set(client, db, alice, open_session):
    session_id, bp = open_session
    logged = tick(client, alice, session_id, bp).json()
    assert client.delete(f"/logged-sets/{logged['id']}", headers=alice["headers"]).status_code == 204
    assert read_rows(db, logged_sets_table, session_id=session_id) == []
    assert client.delete(f"/logged-sets/{logged['id']}", headers=alice["headers"]).status_code == 404


def test_fix_and_undo_still_work_after_finishing(client, alice, open_session):
    session_id, bp = open_session
    first = tick(client, alice, session_id, bp, set_number=1).json()
    second = tick(client, alice, session_id, bp, set_number=2).json()
    finish(client, alice, session_id)
    assert client.patch(f"/logged-sets/{first['id']}", json={"reps": 6}, headers=alice["headers"]).status_code == 200
    assert client.delete(f"/logged-sets/{second['id']}", headers=alice["headers"]).status_code == 204


def test_unknown_logged_set_is_not_found(client, alice):
    for response in (client.patch("/logged-sets/9999", json={"reps": 5}, headers=alice["headers"]),
                     client.delete("/logged-sets/9999", headers=alice["headers"])):
        assert (response.status_code, response.json()["detail"]) == (404, "logged set not found")


def test_other_users_cannot_touch_your_sets(client, db, alice, bob, open_session):
    session_id, bp = open_session
    logged = tick(client, alice, session_id, bp, reps=8, weight=60).json()

    response = tick(client, bob, session_id, bp)
    assert (response.status_code, response.json()["detail"]) == (404, "session not found")
    for response in (client.patch(f"/logged-sets/{logged['id']}", json={"reps": 1}, headers=bob["headers"]),
                     client.delete(f"/logged-sets/{logged['id']}", headers=bob["headers"])):
        assert (response.status_code, response.json()["detail"]) == (404, "logged set not found")

    rows = read_rows(db, logged_sets_table, session_id=session_id)
    assert [(r.reps, r.weight) for r in rows] == [(8, 60)]       # nothing changed


def test_logged_sets_become_last_time(client, alice, bench):
    """The whole loop through the API: start, tick, finish, start again."""
    workout, bp = bench
    session_id = start(client, alice, workout).json()["id"]
    tick(client, alice, session_id, bp, set_number=1, reps=8, weight=60)
    tick(client, alice, session_id, bp, set_number=2, reps=8, weight=60)
    finish(client, alice, session_id)

    slot = slot_in(start(client, alice, workout).json(), bp)
    assert slot["last_time"] == [{"set_number": 1, "reps": 8, "weight": 60}, {"set_number": 2, "reps": 8, "weight": 60}]
    assert (slot["goal_reached"], slot["progress_message"]) == (True, GOAL_REACHED_MESSAGE)
    assert slot["logged_sets"] == []        # the new session starts empty


# ---------------------------------------------------------------- the list of sessions (step 3.7)

def list_sessions(client, user, query=""):
    return client.get(f"/users/{user['id']}/sessions{query}", headers=user["headers"])


@pytest.fixture
def three_sessions(client, db, alice):
    """Three finished sessions, saved out of order; returns their ids from newest to oldest."""
    workout = make_workout(client, alice, "Push 1")
    ids = {days_ago: add_session(db, alice["id"], workout["id"], started_at=START - timedelta(days=days_ago),
                                 finished_at=END - timedelta(days=days_ago)) for days_ago in (2, 0, 5)}
    return [ids[0], ids[2], ids[5]]


def test_no_sessions_yet(client, alice):
    response = list_sessions(client, alice)
    assert (response.status_code, response.json()) == (200, [])


def test_sessions_are_listed_newest_first(client, alice, three_sessions):
    response = list_sessions(client, alice)
    assert response.status_code == 200
    assert [s["id"] for s in response.json()] == three_sessions
    # the short form: no exercises
    assert set(response.json()[0]) == {"id", "user_id", "workout_id", "workout_title", "weight_unit", "started_at", "finished_at"}


def test_sessions_list_includes_the_open_one(client, alice, bench):
    workout, _ = bench
    session_id = start(client, alice, workout).json()["id"]
    sessions = list_sessions(client, alice).json()
    assert [(s["id"], s["finished_at"]) for s in sessions] == [(session_id, None)]


def test_sessions_list_limit(client, alice, three_sessions):
    assert [s["id"] for s in list_sessions(client, alice, "?limit=2").json()] == three_sessions[:2]
    assert len(list_sessions(client, alice, "?limit=100").json()) == 3


@pytest.mark.parametrize("limit", ["0", "101", "abc"])
def test_sessions_list_bad_limit_is_refused(client, alice, limit):
    assert list_sessions(client, alice, f"?limit={limit}").status_code == 422


def test_sessions_list_shows_only_your_own(client, alice, bob, three_sessions):
    assert list_sessions(client, bob).json() == []
    response = client.get(f"/users/{alice['id']}/sessions", headers=bob["headers"])
    assert (response.status_code, response.json()["detail"]) == (403, "Not Authorized")


def test_old_session_never_shows_a_later_one_as_last_time(client, db, alice, bench):
    workout, bp = bench
    first = do_session(client, db, alice, workout, [(bp, [(1, 5, 50)])])
    second = do_session(client, db, alice, workout, [(bp, [(1, 8, 60), (2, 8, 60)])])
    third = do_session(client, db, alice, workout, [(bp, [(1, 9, 70)])])

    def slot(session_id):
        return slot_in(client.get(f"/sessions/{session_id}", headers=alice["headers"]).json(), bp)

    assert (slot(first)["last_time"], slot(first)["goal_reached"]) == ([], False)     # nothing came before it
    assert (slot(second)["last_time"][0]["reps"], slot(second)["goal_reached"]) == (5, False)
    assert (slot(third)["last_time"][0]["reps"], slot(third)["goal_reached"]) == (8, True)


# ---------------------------------------------------------------- history is safe (step 3.8)

def remove(client, user, url):
    return client.delete(url, headers=user["headers"])


def test_deleting_a_workout_keeps_its_history(client, db, alice, bench):
    workout, bp = bench
    session_id = do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    assert remove(client, alice, f"/workouts/{workout['id']}").status_code == 204

    session, = read_rows(db, sessions_table)
    assert (session.id, session.workout_id, session.workout_title) == (session_id, None, "Push 1")
    logged, = read_rows(db, logged_sets_table)
    assert (logged.exercise_in_workout_id, logged.exercise_id, logged.reps, logged.weight) == (None, bp["exercise_id"], 8, 60)

    # still listed, and still opens
    assert [(s["id"], s["workout_id"]) for s in list_sessions(client, alice).json()] == [(session_id, None)]
    response = client.get(f"/sessions/{session_id}", headers=alice["headers"])
    assert (response.status_code, response.json()["exercises"]) == (200, [])


def test_removing_an_exercise_keeps_its_logged_sets(client, db, alice, bench, public_exercise):
    workout, bp = bench
    squat = add_to_workout(client, alice, workout, public_exercise, placement=2)
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)]), (squat, [(1, 5, 100)])])
    assert remove(client, alice, f"/workout-exercises/{bp['id']}").status_code == 204

    rows = {r.exercise_id: r for r in read_rows(db, logged_sets_table)}
    assert (rows[bp["exercise_id"]].exercise_in_workout_id, rows[bp["exercise_id"]].reps) == (None, 8)
    assert rows[squat["exercise_id"]].exercise_in_workout_id == squat["id"]      # the other exercise is untouched
    assert read_rows(db, sessions_table)[0].workout_id == workout["id"]          # so is the session


def test_new_exercise_never_picks_up_old_history(client, db, alice, bench):
    """SQLite can give a deleted row's id to the next new row."""
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    remove(client, alice, f"/workout-exercises/{bp['id']}")
    raise_ = add_to_workout(client, alice, workout, make_exercise(client, alice, "Lateral raise", "shoulders"))
    assert raise_["id"] == bp["id"]          # the id really was reused, so this test checks something
    assert slot_in(start(client, alice, workout).json(), raise_)["last_time"] == []


def test_new_workout_never_picks_up_old_sessions(client, db, alice, bench):
    workout, bp = bench
    session_id = do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    remove(client, alice, f"/workouts/{workout['id']}")
    legs = make_workout(client, alice, "Legs")
    assert legs["id"] == workout["id"]       # the id really was reused
    assert client.get(f"/sessions/{session_id}", headers=alice["headers"]).json()["workout_id"] is None


def test_exercise_with_logged_history_cannot_be_deleted(client, db, alice, bench):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    remove(client, alice, f"/workout-exercises/{bp['id']}")      # no longer in any workout
    response = remove(client, alice, f"/exercises/{bp['exercise_id']}")
    assert (response.status_code, response.json()["detail"]) == (409, "exercise has logged history")


def test_exercise_without_history_can_be_deleted(client, alice, bench):
    _, bp = bench
    remove(client, alice, f"/workout-exercises/{bp['id']}")
    assert remove(client, alice, f"/exercises/{bp['exercise_id']}").status_code == 204


@pytest.mark.parametrize("ending", ["finish", "discard"])
def test_workout_in_progress_cannot_be_deleted(client, alice, bench, ending):
    workout, _ = bench
    session_id = start(client, alice, workout).json()["id"]
    response = remove(client, alice, f"/workouts/{workout['id']}")
    assert (response.status_code, response.json()["detail"]) == (409, "finish or discard the session first")

    if ending == "finish":
        finish(client, alice, session_id)
    else:
        assert remove(client, alice, f"/sessions/{session_id}").status_code == 204
    assert remove(client, alice, f"/workouts/{workout['id']}").status_code == 204


def test_another_workout_can_be_deleted_during_a_session(client, alice, bench):
    workout, _ = bench
    other = make_workout(client, alice, "Pull 1")
    start(client, alice, workout)
    assert remove(client, alice, f"/workouts/{other['id']}").status_code == 204


def test_deleting_a_user_removes_their_history_only(client, db, alice, bob, bench):
    workout, bp = bench
    do_session(client, db, alice, workout, [(bp, [(1, 8, 60)])])
    start(client, alice, workout)            # an open session doesn't stop you from deleting your account
    bobs = make_workout(client, bob, "Pull 1")
    bobs_session = start(client, bob, bobs).json()["id"]

    assert remove(client, alice, f"/users/{alice['id']}").status_code == 204
    assert [s.id for s in read_rows(db, sessions_table)] == [bobs_session]
    assert read_rows(db, logged_sets_table) == []


# ---------------------------------------------------------------- every endpoint needs a token

OPEN_ENDPOINTS = {("POST", "/users"), ("POST", "/users/token")}  # sign-up and login
ENDPOINTS = [(method.upper(), path) for path, operations in app.openapi()["paths"].items() for method in operations]


@pytest.mark.parametrize("method, path", ENDPOINTS, ids=[f"{m} {p}" for m, p in ENDPOINTS])
def test_endpoint_without_token(client, method, path):
    url = re.sub(r"\{[^}]+\}", "1", path)  # fill every {id} with 1
    response = client.request(method, url)
    if (method, path) in OPEN_ENDPOINTS:
        assert response.status_code == 422  # open, just missing its body
    else:
        assert response.status_code == 401


# ---------------------------------------------------------------- pages

def test_home_goes_to_workouts(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/workouts"


def test_login_page_is_served(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert client.get("/frontend/login.js").status_code == 200


def test_signup_page_is_served(client):
    response = client.get("/signup")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert client.get("/frontend/signup.js").status_code == 200


# no token is sent: the page has no personal data, its JavaScript gets that from the API
def test_workouts_page_is_served(client):
    response = client.get("/workouts")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


@pytest.mark.parametrize("name, content_type", [
    ("app.css", "text/css"),
    ("auth.css", "text/css"),
    ("api.js", "text/javascript"),  # the browser refuses to import a file of another type
    ("topbar.js", "text/javascript"),
    ("workouts.css", "text/css"),
    ("workouts.js", "text/javascript"),
])
def test_shared_frontend_file_is_served(client, name, content_type):
    response = client.get(f"/frontend/{name}")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(content_type)


# ---------------------------------------------------------------- errors: a page for people, JSON for our JavaScript (step 4.4)

# What a browser sends when a person opens an address
OPEN_PAGE = {"accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}


@pytest.mark.parametrize("path", ["/nope", "/nope/again", "/frontend/nope.html"])
def test_unknown_address_shows_a_page_in_the_browser(client, path):
    response = client.get(path, headers=OPEN_PAGE)

    assert response.status_code == 404, "not 200, the page wasn't found"
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-cache"
    assert "Page not found" in response.text


# "text/css..." is what the browser sends when a page loads a CSS file
@pytest.mark.parametrize("accept", ["*/*", "application/json", "text/css,*/*;q=0.1"])
def test_unknown_address_is_json_for_everyone_else(client, accept):
    response = client.get("/nope", headers={"accept": accept})

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_unknown_address_without_an_accept_header_is_json(client):
    del client.headers["accept"]  # the test client sends one by default
    response = client.get("/nope")

    assert "accept" not in response.request.headers
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


def test_api_404_keeps_its_own_message(client, alice):
    response = client.get("/workouts/999", headers=alice["headers"])

    assert response.status_code == 404
    assert response.json() == {"detail": "workout not found"}


# The browser doesn't send the token when a person opens an address, so an API address
# answers 401 even when they're logged in. It isn't a page, so they see "Page not found".
def test_api_address_shows_the_page_in_the_browser(client):
    response = client.get("/exercises", headers=OPEN_PAGE)

    assert response.status_code == 404
    assert "Page not found" in response.text


def test_not_logged_in_is_still_401_for_our_javascript(client):
    response = client.get("/exercises", headers={"accept": "*/*"})  # what fetch sends

    assert response.status_code == 401, "api.js needs the 401 to send people to the login page"
    assert response.json() == {"detail": "Not authenticated"}
    assert response.headers["www-authenticate"] == "Bearer", "the handler should keep the error's headers"


def test_other_errors_stay_json_in_the_browser(client, alice, bob):
    response = client.get(f"/users/{bob['id']}", headers={**alice["headers"], **OPEN_PAGE})

    assert response.status_code == 403
    assert response.headers["content-type"] == "application/json"


# ---------------------------------------------------------------- weight unit and exercise count (step 5.1b)

def make_lbs_workout(client, user, title="Push 1"):
    response = client.post(f"/users/{user['id']}/workouts", json={"title": title, "weight_unit": "lbs"}, headers=user["headers"])
    assert response.status_code == 201, response.text
    return response.json()


def list_workouts(client, user):
    response = client.get(f"/users/{user['id']}/workouts", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def test_weight_unit_is_saved_and_starts_as_kg(client, alice):
    assert make_workout(client, alice)["weight_unit"] == "kg"
    workout = make_lbs_workout(client, alice)
    assert workout["weight_unit"] == "lbs"
    assert client.get(f"/workouts/{workout['id']}", headers=alice["headers"]).json()["weight_unit"] == "lbs"
    assert [w["weight_unit"] for w in list_workouts(client, alice)] == ["kg", "lbs"]


@pytest.mark.parametrize("unit", ["lb", "KG", "", 5])
def test_other_weight_units_are_refused(client, alice, unit):
    response = client.post(f"/users/{alice['id']}/workouts", json={"title": "X", "weight_unit": unit}, headers=alice["headers"])
    assert response.status_code == 422
    workout = make_workout(client, alice)
    assert client.patch(f"/workouts/{workout['id']}", json={"weight_unit": unit}, headers=alice["headers"]).status_code == 422


def test_weight_unit_can_change_before_the_first_session(client, alice):
    url = f"/workouts/{make_workout(client, alice)['id']}"
    assert client.get(url, headers=alice["headers"]).json()["weight_unit_locked"] is False

    response = client.patch(url, json={"weight_unit": "lbs"}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["weight_unit"] == "lbs"


@pytest.mark.parametrize("finished", [False, True])
def test_weight_unit_is_locked_after_a_session(client, alice, finished):
    workout = make_workout(client, alice)
    url = f"/workouts/{workout['id']}"
    session_id = start(client, alice, workout).json()["id"]
    if finished:
        finish(client, alice, session_id)

    assert client.get(url, headers=alice["headers"]).json()["weight_unit_locked"] is True
    # nothing is saved, not even the title sent with it
    response = client.patch(url, json={"title": "New", "weight_unit": "lbs"}, headers=alice["headers"])
    assert response.status_code == 409
    assert response.json() == {"detail": "the weight unit can't be changed after the first session"}
    now = client.get(url, headers=alice["headers"]).json()
    assert (now["title"], now["weight_unit"]) == (workout["title"], "kg")

    # the rest of the workout can still change, also when the page sends the same unit along
    response = client.patch(url, json={"title": "New", "weight_unit": "kg"}, headers=alice["headers"])
    assert response.status_code == 200
    assert response.json()["title"] == "New"


def test_weight_unit_is_free_again_when_the_only_session_is_discarded(client, alice):
    workout = make_workout(client, alice)
    session_id = start(client, alice, workout).json()["id"]
    assert client.delete(f"/sessions/{session_id}", headers=alice["headers"]).status_code == 204
    assert client.patch(f"/workouts/{workout['id']}", json={"weight_unit": "lbs"}, headers=alice["headers"]).status_code == 200


def test_session_of_another_workout_doesnt_lock_the_unit(client, alice):
    start(client, alice, make_workout(client, alice, "Pull 2"))
    workout = make_workout(client, alice)
    assert client.patch(f"/workouts/{workout['id']}", json={"weight_unit": "lbs"}, headers=alice["headers"]).status_code == 200


def test_session_keeps_the_unit_after_the_workout_is_deleted(client, alice):
    workout = make_lbs_workout(client, alice)
    session = start(client, alice, workout).json()
    assert session["weight_unit"] == "lbs"
    finish(client, alice, session["id"])

    assert client.delete(f"/workouts/{workout['id']}", headers=alice["headers"]).status_code == 204
    kept = client.get(f"/sessions/{session['id']}", headers=alice["headers"]).json()
    assert (kept["workout_id"], kept["weight_unit"]) == (None, "lbs")


def test_list_of_workouts_counts_the_exercises(client, alice, bob, public_exercise):
    empty = make_workout(client, alice, "Empty", days=[1, 4])
    full = make_workout(client, alice, "Full")
    # the same exercise twice counts twice, and its sets don't change the count
    first = add_to_workout(client, alice, full, public_exercise, placement=1)
    add_to_workout(client, alice, full, public_exercise, placement=2)
    make_set(client, alice, first, set_number=1)
    make_set(client, alice, first, set_number=2)
    add_to_workout(client, bob, make_workout(client, bob), public_exercise)

    assert [(w["id"], w["days"], w["exercise_count"]) for w in list_workouts(client, alice)] == [
        (empty["id"], [1, 4], 0),
        (full["id"], [], 2),
    ]


# ---------------------------------------------------------------- save a whole workout in one call (step 5.1c)

def planned(rep_goal=8, weight=None, resting_time=None):
    return {"rep_goal": rep_goal, "weight": weight, "resting_time": resting_time}


def as_sent(slot, **change):
    """An exercise from a response, the way the page sends it back."""
    sets = [planned(s["rep_goal"], s["weight"], s["resting_time"]) for s in slot["planned_sets"]]
    return {"id": slot["id"], "exercise_id": slot["exercise"]["id"], "planned_sets": sets, **change}


def summary(workout):
    """[(exercise title, position, [(set number, rep goal, weight, rest), ...]), ...]"""
    return [
        (e["exercise"]["title"], e["placement_in_workout"],
         [(s["set_number"], s["rep_goal"], s["weight"], s["resting_time"]) for s in e["planned_sets"]])
        for e in workout["exercises"]
    ]


def read_workout(client, user, workout):
    response = client.get(f"/workouts/{workout['id']}", headers=user["headers"])
    assert response.status_code == 200, response.text
    return response.json()


def save(client, user, workout, **body):
    return client.patch(f"/workouts/{workout['id']}", json=body, headers=user["headers"])


@pytest.fixture
def push(client, alice, public_exercise):
    """Push 1, saved in one call: squat (2 sets), then dips (1 bodyweight set)."""
    dips = make_exercise(client, alice, "Dips", "triceps")
    response = client.post(f"/users/{alice['id']}/workouts", headers=alice["headers"], json={
        "title": "Push 1", "days": [4, 0], "weight_unit": "lbs", "exercises": [
            {"exercise_id": public_exercise["id"], "planned_sets": [planned(8, 60, 90), planned(6, 62.5)]},
            {"exercise_id": dips["id"], "planned_sets": [{"rep_goal": 12}]},
        ]})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_whole_workout(client, alice, push):
    assert (push["title"], push["days"], push["weight_unit"], push["weight_unit_locked"]) == ("Push 1", [0, 4], "lbs", False)
    assert summary(push) == [
        ("Squat", 1, [(1, 8, 60, 90), (2, 6, 62.5, None)]),
        ("Dips", 2, [(1, 12, None, None)]),
    ]
    assert read_workout(client, alice, push) == push     # the answer is what was really saved


def test_saving_without_exercises_keeps_them(client, alice, push):
    for body in ({"title": "Push 2"}, {"title": "Push 2", "exercises": None}):
        response = save(client, alice, push, **body)
        assert response.status_code == 200
        assert response.json() == {**push, "title": "Push 2"}


def test_saving_only_exercises_keeps_the_rest(client, alice, push):
    response = save(client, alice, push, exercises=[])
    assert response.status_code == 200
    assert response.json() == {**push, "exercises": []}
    assert read_workout(client, alice, push)["exercises"] == []


def test_save_everything_at_once(client, alice, push, public_exercise):
    """Reorder, change sets, remove an exercise and add two, all in one call."""
    squat, dips = push["exercises"]
    curl = make_exercise(client, alice)
    response = save(client, alice, push, title="Push 2", days=[2], weight_unit="kg", exercises=[
        {"exercise_id": curl["id"], "planned_sets": []},
        as_sent(dips, planned_sets=[planned(10, 5), planned(9, 5), planned(8)]),
        {"exercise_id": curl["id"], "planned_sets": [planned(15, 10)]},      # the same exercise twice is allowed
    ])

    assert response.status_code == 200, response.text
    saved = response.json()
    assert (saved["title"], saved["days"], saved["weight_unit"]) == ("Push 2", [2], "kg")
    assert summary(saved) == [
        ("Curl", 1, []),
        ("Dips", 2, [(1, 10, 5, None), (2, 9, 5, None), (3, 8, None, None)]),
        ("Curl", 3, [(1, 15, 10, None)]),
    ]
    assert saved["exercises"][1]["id"] == dips["id"]     # it stayed, so it keeps its slot id
    assert read_workout(client, alice, push) == saved


def test_replaced_and_removed_sets_are_deleted(client, db, alice, push):
    squat, dips = push["exercises"]
    save(client, alice, push, exercises=[as_sent(dips)])
    assert [(s.exercise_in_workout_id, s.rep_goal) for s in read_rows(db, planned_sets_table)] == [(dips["id"], 12)]


def test_last_time_survives_a_save(client, db, alice, push):
    squat, dips = push["exercises"]
    done = [({"id": e["id"], "exercise_id": e["exercise"]["id"]}, [(1, reps, None)]) for e, reps in ((squat, 8), (dips, 11))]
    do_session(client, db, alice, push, done)

    # swap the order and change the sets
    assert save(client, alice, push, exercises=[as_sent(dips, planned_sets=[planned(20)]), as_sent(squat)]).status_code == 200

    session = start(client, alice, push).json()
    assert [e["last_time"] for e in session["exercises"]] == [
        [{"set_number": 1, "reps": 11, "weight": None}],
        [{"set_number": 1, "reps": 8, "weight": None}],
    ]


def test_history_survives_removing_an_exercise_in_a_save(client, db, alice, push):
    squat, dips = push["exercises"]
    done = [({"id": e["id"], "exercise_id": e["exercise"]["id"]}, [(1, 8, None)]) for e in (squat, dips)]
    do_session(client, db, alice, push, done)
    curl = make_exercise(client, alice)

    # dips has the highest id, so a new slot could get the same one
    response = save(client, alice, push, exercises=[as_sent(squat), {"exercise_id": curl["id"], "planned_sets": []}])
    assert response.status_code == 200, response.text

    logged = {r.exercise_id: r.exercise_in_workout_id for r in read_rows(db, logged_sets_table)}
    assert logged == {squat["exercise"]["id"]: squat["id"], dips["exercise"]["id"]: None}
    session = start(client, alice, push).json()
    assert session["exercises"][1]["last_time"] == []    # the new exercise has no history


def check_refused(client, user, workout, status, detail=None, **body):
    """The save is refused, and nothing in the workout changed (not even the title)."""
    before = read_workout(client, user, workout)
    response = save(client, user, workout, title="Changed", days=[6], **body)
    assert response.status_code == status, response.text
    if detail:
        assert response.json() == {"detail": detail}
    assert read_workout(client, user, workout) == before


def test_unknown_or_private_exercise_is_refused(client, alice, bob, push):
    squat, dips = push["exercises"]
    for exercise_id in (9999, make_exercise(client, bob, "Bob's own")["id"]):
        bad = {"exercise_id": exercise_id, "planned_sets": []}
        check_refused(client, alice, push, 404, "exercise not found", exercises=[as_sent(dips), bad])

        response = client.post(f"/users/{alice['id']}/workouts", json={"title": "New", "exercises": [bad]}, headers=alice["headers"])
        assert response.status_code == 404
    assert [w["title"] for w in list_workouts(client, alice)] == ["Push 1"]      # no half-saved workout


def test_slot_of_another_workout_is_refused(client, alice, push, public_exercise):
    other = add_to_workout(client, alice, make_workout(client, alice, "Legs"), public_exercise)
    detail = "an exercise in the list isn't part of this workout"
    for slot_id in (other["id"], 9999):
        body = {"id": slot_id, "exercise_id": public_exercise["id"], "planned_sets": []}
        check_refused(client, alice, push, 400, detail, exercises=[body])

    # a new workout has no slots yet, so it can't have a slot id either
    response = client.post(f"/users/{alice['id']}/workouts", json={"title": "New", "exercises": [body]}, headers=alice["headers"])
    assert (response.status_code, response.json()) == (400, {"detail": detail})


def test_slot_cant_change_its_exercise(client, alice, push):
    squat, dips = push["exercises"]
    check_refused(client, alice, push, 400, "an exercise can't be swapped for another one, remove it and add a new one",
                  exercises=[as_sent(squat, exercise_id=dips["exercise"]["id"])])


def test_locked_unit_refuses_the_whole_save(client, alice, push):
    start(client, alice, push)
    check_refused(client, alice, push, 409, weight_unit="kg", exercises=[])
    # with the same unit the exercises can still change
    response = save(client, alice, push, weight_unit="lbs", exercises=[])
    assert (response.status_code, response.json()["exercises"], response.json()["weight_unit_locked"]) == (200, [], True)


@pytest.mark.parametrize("change", [
    {"planned_sets": None},
    {"exercise_id": None},
    {"exercise_id": 0},
    {"planned_sets": [{"weight": 60}]},
    {"planned_sets": [planned(0)]},
    {"planned_sets": [planned(8, -1)]},
    {"planned_sets": [planned(8, 60, -1)]},
], ids=["no sets list", "no exercise", "exercise 0", "no rep goal", "rep goal 0", "negative weight", "negative rest"])
def test_exercise_with_bad_data_is_refused(client, alice, push, change):
    # None here means "leave the field out"
    body = {k: v for k, v in as_sent(push["exercises"][0], **change).items() if v is not None}
    check_refused(client, alice, push, 422, exercises=[body])


def test_same_slot_twice_is_refused(client, alice, push):
    squat = as_sent(push["exercises"][0])
    check_refused(client, alice, push, 422, exercises=[squat, squat])


def test_saving_exercises_of_another_users_workout_is_404(client, alice, bob, push):
    assert save(client, bob, push, exercises=[]).status_code == 404
    assert read_workout(client, alice, push) == push
