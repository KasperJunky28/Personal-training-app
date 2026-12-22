"""Progress rules for a session: what you did "last time", and whether you reached your goal.

Kept apart from the routes so the rules are easy to read and test, and so the AI coach
(Phase 9 of the plan) can later replace the placeholder message in one place.
"""
from datetime import datetime
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from models import logged_sets_table, sessions_table

# Shown when the goal was reached last time. A placeholder until the AI coach replaces it.
GOAL_REACHED_MESSAGE = "well done! try a bit harder now"


async def last_time_by_slot(db : AsyncSession, workout_id : int, slot_ids : list[int], before : datetime) -> dict[int, list[logged_sets_table]]:
    """For each exercise slot, the sets logged the last time it was done in this workout.

    `before` is when the session being looked at started: only sessions that started earlier
    count, so an old session never shows a later one as its "last time".
    Only finished sessions of the same workout count. If a slot was skipped in the most
    recent session, it looks further back. Slots never done before are left out.
    """
    if not slot_ids:
        return {}

    result = await db.execute(
        select(logged_sets_table)
        .join(logged_sets_table.session)
        .where(
            sessions_table.workout_id == workout_id,
            sessions_table.finished_at.is_not(None),
            sessions_table.started_at < before,
            logged_sets_table.exercise_in_workout_id.in_(slot_ids),
        )
        # newest session first; inside a session, later logs win if a set was logged twice
        .order_by(sessions_table.started_at.desc(), sessions_table.id.desc(), logged_sets_table.id)
    )

    last_time : dict[int, dict[int, logged_sets_table]] = {}
    session_used : dict[int, int] = {}       # slot id -> the session its "last time" comes from
    for logged_set in result.scalars().all():
        slot_id = logged_set.exercise_in_workout_id
        if slot_id not in session_used:
            session_used[slot_id] = logged_set.session_id      # the newest session that has this slot
        if logged_set.session_id == session_used[slot_id]:
            last_time.setdefault(slot_id, {})[logged_set.set_number] = logged_set

    return {slot_id: [sets[n] for n in sorted(sets)] for slot_id, sets in last_time.items()}


def goal_reached(planned_sets : list, last_time : list) -> bool:
    """True when, last time, every planned set had a logged set with at least its rep goal."""
    if not planned_sets or not last_time:
        return False
    reps_by_set = {logged.set_number: logged.reps for logged in last_time}
    return all(reps_by_set.get(planned.set_number, 0) >= planned.rep_goal for planned in planned_sets)


def progress_message(reached : bool) -> str | None:
    return GOAL_REACHED_MESSAGE if reached else None
