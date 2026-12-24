from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Float, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base

class Users_table(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    first_name: Mapped[str] = mapped_column(String(50), nullable=False)
    last_name: Mapped[str] = mapped_column(String(50), nullable=False)
    email: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    password: Mapped[str] = mapped_column(String(100), nullable=False)

    workouts: Mapped[list["Workouts_table"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    exercises: Mapped[list["exercises_table"]] = relationship(back_populates="user", cascade="all, delete-orphan")
    sessions: Mapped[list["sessions_table"]] = relationship(back_populates="user", cascade="all, delete-orphan")

class Workouts_table(Base):
    __tablename__ = "workouts"
    __table_args__ = (CheckConstraint("weight_unit IN ('kg', 'lbs')", name="workout_weight_unit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    # what the weights in this workout are written in: "kg" or "lbs"
    weight_unit: Mapped[str] = mapped_column(String(3), nullable=False)

    user: Mapped["Users_table"] = relationship(back_populates="workouts")
    # The days of the week this workout is assigned to (can be empty)
    days: Mapped[list["workout_days_table"]] = relationship(
        back_populates="workout",
        cascade="all, delete-orphan",
        order_by="workout_days_table.weekday",
        # load the days together with the workout (every workout response includes them)
        lazy="selectin",
    )
    exercises_in_workout: Mapped[list["exercises_in_workout_table"]] = relationship(
        back_populates="workout",
        cascade="all, delete-orphan",
        order_by="exercises_in_workout_table.placement_in_workout",
    )
    # no delete cascade: deleting the workout keeps its sessions and empties their workout_id
    sessions: Mapped[list["sessions_table"]] = relationship(back_populates="workout")

class workout_days_table(Base):
    """One row per day a workout is assigned to: Push 1 on Sunday and Thursday = two rows."""
    __tablename__ = "workout_days"
    __table_args__ = (
        # 0 = Sunday ... 6 = Saturday (the same numbers as JavaScript's Date.getDay())
        CheckConstraint("weekday BETWEEN 0 AND 6", name="weekday_0_to_6"),
    )

    # Both columns together are the primary key, so the same day can't be added twice to one workout
    workout_id: Mapped[int] = mapped_column(ForeignKey("workouts.id"), primary_key=True)
    weekday: Mapped[int] = mapped_column(Integer, primary_key=True)

    workout: Mapped["Workouts_table"] = relationship(back_populates="days")

class exercises_table(Base):
    __tablename__ = "exercises"
    # A user can't have two exercises with the same title
    __table_args__ = (UniqueConstraint("user_id", "title"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False)
    body_part: Mapped[str] = mapped_column(String(50), nullable=False)
    # NULL = public exercise, available to all users
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)

    user: Mapped["Users_table | None"] = relationship(back_populates="exercises")
    exercises_in_workout: Mapped[list["exercises_in_workout_table"]] = relationship(back_populates="exercise")

class exercises_in_workout_table(Base):
    __tablename__ = "exercises_in_workout"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    workout_id: Mapped[int] = mapped_column(ForeignKey("workouts.id"), nullable=False, index=True)
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"), nullable=False, index=True)
    placement_in_workout: Mapped[int] = mapped_column(Integer, nullable=False)

    workout: Mapped["Workouts_table"] = relationship(back_populates="exercises_in_workout")
    exercise: Mapped["exercises_table"] = relationship(back_populates="exercises_in_workout")
    planned_sets: Mapped[list["planned_sets_table"]] = relationship(
        back_populates="exercise_in_workout",
        cascade="all, delete-orphan",
        order_by="planned_sets_table.set_number",
    )
    # no delete cascade: removing the exercise keeps its logged sets and empties their exercise_in_workout_id
    logged_sets: Mapped[list["logged_sets_table"]] = relationship(back_populates="exercise_in_workout")

class planned_sets_table(Base):
    """The target for one set in a workout's plan. What was actually done goes in logged sets (Phase 3)."""
    __tablename__ = "planned_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    exercise_in_workout_id: Mapped[int] = mapped_column(
        ForeignKey("exercises_in_workout.id"), nullable=False, index=True)
    set_number: Mapped[int] = mapped_column(Integer, nullable=False)
    rep_goal: Mapped[int] = mapped_column(Integer, nullable=False)
    # optional targets: no weight = bodyweight, no resting_time = no rest timer
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    resting_time: Mapped[float | None] = mapped_column(Float, nullable=True)

    exercise_in_workout: Mapped["exercises_in_workout_table"] = relationship(back_populates="planned_sets")

class sessions_table(Base):
    """One time a user did a workout: Push 1, on 20 Dec, from 18:05 to 19:10."""
    __tablename__ = "sessions"
    __table_args__ = (CheckConstraint("weight_unit IN ('kg', 'lbs')", name="session_weight_unit"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    # empty if the workout is deleted later; the session (history) stays
    workout_id: Mapped[int | None] = mapped_column(ForeignKey("workouts.id"), nullable=True, index=True)
    # a copy of the workout's title when the session started, so the history keeps a name
    workout_title: Mapped[str] = mapped_column(String(100), nullable=False)
    # a copy of the workout's weight unit, so the history can still be read if the workout is deleted
    weight_unit: Mapped[str] = mapped_column(String(3), nullable=False)
    # times are saved in UTC
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # empty = the session is still in progress
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    user: Mapped["Users_table"] = relationship(back_populates="sessions")
    workout: Mapped["Workouts_table | None"] = relationship(back_populates="sessions")
    logged_sets: Mapped[list["logged_sets_table"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="logged_sets_table.id",
    )


class logged_sets_table(Base):
    """One set the user actually did during a session: 8 reps at 80kg."""
    __tablename__ = "logged_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("sessions.id"), nullable=False, index=True)
    # which exercise slot of the workout this set was for ("last time" matches on it);
    # empty if that exercise is removed from the workout later
    exercise_in_workout_id: Mapped[int | None] = mapped_column(
        ForeignKey("exercises_in_workout.id"), nullable=True, index=True)
    # the exercise itself, so the history still knows what was lifted after the slot is gone
    exercise_id: Mapped[int] = mapped_column(ForeignKey("exercises.id"), nullable=False, index=True)
    set_number: Mapped[int] = mapped_column(Integer, nullable=False)
    reps: Mapped[int] = mapped_column(Integer, nullable=False)
    # empty = bodyweight
    weight: Mapped[float | None] = mapped_column(Float, nullable=True)

    session: Mapped["sessions_table"] = relationship(back_populates="logged_sets")
    exercise_in_workout: Mapped["exercises_in_workout_table | None"] = relationship(back_populates="logged_sets")
    exercise: Mapped["exercises_table"] = relationship()
