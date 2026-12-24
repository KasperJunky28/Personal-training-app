"""The public exercises every user can add to a workout.

They are added to the exercises table when the server starts (see lifespan in main.py).
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models import exercises_table

# body part -> the exercises that train it
STARTER_EXERCISES = {
    "Chest": [
        "Bench press", "Incline bench press", "Dumbbell bench press", "Incline dumbbell press",
        "Chest fly", "Cable crossover", "Push-up", "Chest dip",
    ],
    "Back": [
        "Deadlift", "Pull-up", "Chin-up", "Lat pulldown", "Barbell row",
        "Dumbbell row", "Seated cable row", "T-bar row", "Back extension",
    ],
    "Shoulders": [
        "Overhead press", "Dumbbell shoulder press", "Arnold press", "Lateral raise",
        "Front raise", "Reverse fly", "Face pull", "Shrug",
    ],
    "Biceps": [
        "Barbell curl", "Dumbbell curl", "Hammer curl", "Preacher curl", "Cable curl",
    ],
    "Triceps": [
        "Triceps pushdown", "Overhead triceps extension", "Skull crusher", "Close-grip bench press",
    ],
    "Legs": [
        "Squat", "Front squat", "Leg press", "Lunge", "Bulgarian split squat",
        "Romanian deadlift", "Leg extension", "Leg curl", "Calf raise",
    ],
    "Glutes": [
        "Hip thrust", "Glute bridge", "Cable kickback",
    ],
    "Core": [
        "Crunch", "Hanging leg raise", "Russian twist", "Cable crunch",
    ],
}


async def add_starter_exercises(db : AsyncSession):
    """Add the starter exercises that aren't in the table yet. Running it again changes nothing."""
    result = await db.execute(select(exercises_table.title).where(exercises_table.user_id.is_(None)))
    existing = set(result.scalars().all())

    for body_part, titles in STARTER_EXERCISES.items():
        for title in titles:
            if title not in existing:
                # no user_id = public
                db.add(exercises_table(title=title, body_part=body_part))
    await db.commit()
