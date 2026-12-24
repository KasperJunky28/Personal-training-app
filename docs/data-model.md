```mermaid
erDiagram
    USERS ||--o{ WORKOUTS : has
    USERS |o--o{ EXERCISES : has
    USERS ||--o{ SESSIONS : did
    WORKOUTS ||--o{ WORKOUT_DAYS : "assigned to"
    WORKOUTS ||--o{ EXERCISES_IN_WORKOUT : has
    WORKOUTS |o--o{ SESSIONS : "done in"
    EXERCISES ||--o{ EXERCISES_IN_WORKOUT : from
    EXERCISES_IN_WORKOUT ||--o{ PLANNED_SETS : has
    EXERCISES_IN_WORKOUT |o--o{ LOGGED_SETS : "logged for"
    EXERCISES ||--o{ LOGGED_SETS : of
    SESSIONS ||--o{ LOGGED_SETS : has

    USERS {
        int id PK
        string first_name
        string last_name
        string email UK
        string password "hashed"
    }

    EXERCISES {
        int id PK
        string title "unique for each user"
        string body_part
        int user_id FK "optional, null = public exercise"
    }

    WORKOUTS {
        int id PK
        int user_id FK
        string title
        string weight_unit "kg or lbs, locked after the first session"
    }

    WORKOUT_DAYS {
        int workout_id PK, FK
        int weekday PK "0 = Sunday to 6 = Saturday"
    }

    EXERCISES_IN_WORKOUT {
        int id PK
        int workout_id FK
        int exercise_id FK
        int placement_in_workout
    }

    PLANNED_SETS {
        int id PK
        int exercise_in_workout_id FK
        int set_number
        int rep_goal
        float weight "optional, null = bodyweight"
        float resting_time "optional, null = no rest timer"
    }

    SESSIONS {
        int id PK
        int user_id FK
        int workout_id FK "optional, null = workout was deleted"
        string workout_title "copied when the session starts"
        string weight_unit "kg or lbs, copied when the session starts"
        datetime started_at "UTC"
        datetime finished_at "optional, null = in progress"
    }

    LOGGED_SETS {
        int id PK
        int session_id FK
        int exercise_in_workout_id FK "optional, null = removed from the workout"
        int exercise_id FK
        int set_number
        int reps
        float weight "optional, null = bodyweight"
    }
```

**The plan:** a workout, its days, its exercises and their planned sets. It has no date.

**The history:** a session is one time you did a workout, and its logged sets are what you actually did.

**What deleting does**

| You delete | Deleted with it | Kept |
|---|---|---|
| A user | everything of theirs | |
| A workout (not while a session of it is open) | its days, exercises in the workout and planned sets | its sessions and logged sets |
| An exercise in a workout | its planned sets | its logged sets |
| An exercise (only if it's in no workout and has no logged sets) | | |
| A session | its logged sets | |
