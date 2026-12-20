from sqlalchemy import CheckConstraint, ForeignKey, Integer, String, Float, UniqueConstraint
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

class Workouts_table(Base):
    __tablename__ = "workouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(100), nullable=False)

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
