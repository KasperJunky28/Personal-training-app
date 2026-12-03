```mermaid
erDiagram
    USERS ||--o{ WORKOUTS : has
    USERS |o--o{ EXERCISES : has
    WORKOUTS ||--o{ EXERCISES_IN_WORKOUT : has
    EXERCISES_IN_WORKOUT ||--o{ SETS_IN_EXERCISE : has
    EXERCISES ||--o{ EXERCISES_IN_WORKOUT : from


    USERS {
        int id PK
        string first_name
        string last_name
        string email UK
        string password_hash

    }
    EXERCISES {
        int id PK
        string title "unique for each user"
        string body_part
        int user_id FK "not required, null = public exercise"
    }

    SETS_IN_EXERCISE {
        int id PK
        int exercise_in_workout_id FK
        int set_number
        int resting_time
        float weight
        int reps
        int rep_goal
    }

    EXERCISES_IN_WORKOUT{
        int id PK
        int workout_id FK
        int exercise_id FK
        int placement
    }

    WORKOUTS {
        int id PK
        int user_id FK
        string title
        datetime date
    }
```
