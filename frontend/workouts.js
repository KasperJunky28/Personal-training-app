import { get, del } from "./api.js";

const WEEK_DAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
];

const loading = document.getElementById("loading");
const pageError = document.getElementById("page-error");
const empty = document.getElementById("empty");
const workoutList = document.getElementById("workout-list");
const workoutTemplate = document.getElementById("workout-template");
const deleteDialog = document.getElementById("delete-dialog");
const deleteConfirm = document.getElementById("delete-confirm");
const deleteCancel = document.getElementById("delete-cancel");
const deleteError = document.getElementById("delete-error");

let workoutToDelete;
let rowToDelete;

const loadWorkouts = async function () {
  let user;
  let workouts;

  try {
    user = await get("/users/me");
    workouts = await get(`/users/${user.id}/workouts`);
  } catch (err) {
    loading.hidden = true;
    pageError.textContent = err.message;
    pageError.hidden = false;
    return;
  }
  loading.hidden = true;
  if (workouts.length === 0) {
    empty.hidden = false;
  } else {
    workoutList.hidden = false;
    workouts.sort((a, b) => firstDay(a) - firstDay(b));
    for (const workout of workouts) {
      addRow(workout);
    }
  }
};

const addRow = function (workout) {
  const row = workoutTemplate.content.cloneNode(true);
  const workoutTitle = row.querySelector(".workout-title");
  const workoutDays = row.querySelector(".workout-days");
  const workoutCount = row.querySelector(".workout-count");
  const workoutEdit = row.querySelector(".workout-edit");
  const workoutDelete = row.querySelector(".workout-delete");
  const deleteTitle = document.getElementById("delete-title");

  workoutTitle.textContent = workout.title;
  workoutDays.textContent = daysToText(workout.days);
  console.log(workoutDays.textContent);
  workoutCount.textContent = `${workout.exercise_count} ${countExercises(workout.exercise_count)}`;
  workoutEdit.href = `/workouts/${workout.id}/edit`;

  const rowElement = row.querySelector(".workout");
  workoutList.append(row);

  workoutDelete.addEventListener("click", () => {
    deleteTitle.textContent = `Delete ${workout.title}?`;
    deleteError.hidden = true;
    deleteDialog.showModal();
    workoutToDelete = workout;
    rowToDelete = rowElement;
  });
};

const daysToText = function (days) {
  let text = "";
  if (days.length === 0) {
    console.log("0");
    return "No Days Assigned";
  }
  for (const day of days) {
    if (text === "") {
      text = WEEK_DAYS[day];
    } else {
      text += `, ${WEEK_DAYS[day]}`;
    }
  }
  console.log(text);
  return text;
};

const countExercises = function (number) {
  if (number === 1) {
    return "exercise";
  }
  return "exercises";
};

const firstDay = function (workout) {
  if (workout.days.length === 0) {
    return 7;
  }
  const first_day = workout.days[0];
  console.log("first day - " + first_day);
  return first_day;
};

loadWorkouts();

deleteConfirm.addEventListener("click", async () => {
  deleteError.hidden = true;
  const row = rowToDelete;
  try {
    await del(`/workouts/${workoutToDelete.id}`);
  } catch (err) {
    deleteError.textContent = err.message;
    deleteError.hidden = false;
    return;
  }
  row.remove();
  deleteDialog.close();

  if (workoutList.children.length === 0) {
    workoutList.hidden = true;
    empty.hidden = false;
  }
});

deleteCancel.addEventListener("click", () => {
  deleteDialog.close();
});
