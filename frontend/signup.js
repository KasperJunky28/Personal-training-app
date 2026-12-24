// Sign-up page: check the fields, create the user through the API, then log them in.

import { HOME_PAGE, getToken, saveToken } from "./api.js";

if (getToken()) {
  window.location.replace(HOME_PAGE); // already logged in
}

const form = document.getElementById("signup-form");
const passwordInput = document.getElementById("password");
const passwordHint = document.getElementById("password-hint");
const formError = document.getElementById("form-error");
const togglePasswordButton = document.getElementById("toggle-password");
const submitButton = form.querySelector(".submit");

const MIN_PASSWORD_LENGTH = 8; // same as UserCreate in schemas/users_schemas.py

// Every field, keyed by the name the API uses for it
const fields = {
  first_name: { input: document.getElementById("first-name"), error: document.getElementById("first-name-error") },
  last_name: { input: document.getElementById("last-name"), error: document.getElementById("last-name-error") },
  email: { input: document.getElementById("email"), error: document.getElementById("email-error") },
  password: { input: passwordInput, error: document.getElementById("password-error") },
};

// ---------- Show / hide the password ----------

togglePasswordButton.addEventListener("click", () => {
  const isHidden = passwordInput.type === "password";

  passwordInput.type = isHidden ? "text" : "password";
  // The CSS draws a slash across the eye when aria-pressed is "true"
  togglePasswordButton.setAttribute("aria-pressed", String(isHidden));
  togglePasswordButton.setAttribute("aria-label", isHidden ? "Hide password" : "Show password");
});

// ---------- Errors ----------

function showFieldError(name, message) {
  const { input, error } = fields[name];
  error.textContent = message;
  error.hidden = false;
  input.setAttribute("aria-invalid", "true"); // the CSS turns the box border red
  if (name === "password") passwordHint.hidden = true; // the error replaces the hint
}

function clearFieldError(name) {
  const { input, error } = fields[name];
  error.textContent = "";
  error.hidden = true;
  input.removeAttribute("aria-invalid");
  if (name === "password") passwordHint.hidden = false;
}

function showFormError(message) {
  formError.textContent = message;
  formError.hidden = false;
}

// A field's error goes away as soon as the user edits that field
for (const name in fields) {
  fields[name].input.addEventListener("input", () => clearFieldError(name));
}

// Returns the message for a field's current value, or "" if it's fine.
function problemWith(name) {
  const input = fields[name].input;
  const value = name === "password" ? input.value : input.value.trim();

  if (name === "first_name" && value === "") return "Enter your first name.";
  if (name === "last_name" && value === "") return "Enter your last name.";
  if (name === "email" && value === "") return "Enter your email address.";
  if (name === "email" && input.validity.typeMismatch) return "Enter a valid email address, like name@example.com.";
  if (name === "password" && value === "") return "Enter a password.";
  if (name === "password" && value.length < MIN_PASSWORD_LENGTH) return `Use at least ${MIN_PASSWORD_LENGTH} characters.`;
  return "";
}

// Checks every field, shows an error under each bad one, and returns true if all are fine.
function validate() {
  let valid = true;
  for (const name in fields) {
    const message = problemWith(name);
    if (message) {
      showFieldError(name, message);
      valid = false;
    } else {
      clearFieldError(name);
    }
  }
  return valid;
}

// The server checks the data too. On 422 it lists the bad fields; show each under its field.
// Returns true if at least one error could be placed under a field.
function showServerFieldErrors(detail) {
  const messages = {
    first_name: "Enter a first name of up to 50 characters.",
    last_name: "Enter a last name of up to 50 characters.",
    email: "Enter a valid email address, like name@example.com.",
    password: `Use at least ${MIN_PASSWORD_LENGTH} characters.`,
  };
  let placed = false;
  for (const problem of Array.isArray(detail) ? detail : []) {
    const name = problem.loc?.[1]; // loc looks like ["body", "email"]
    if (name in fields) {
      showFieldError(name, messages[name]);
      placed = true;
    }
  }
  return placed;
}

// ---------- Signing up ----------

function setLoading(isLoading) {
  submitButton.disabled = isLoading;
  submitButton.textContent = isLoading ? "Creating account…" : "Create account";
}

// Returns true if it worked. If not, the user can still log in themself on the login page.
async function logIn(email, password) {
  let response;
  try {
    response = await fetch("/users/token", {
      method: "POST",
      body: new URLSearchParams({ username: email, password }),
    });
  } catch {
    return false;
  }
  if (!response.ok) return false;

  const data = await response.json();
  saveToken(data.access_token);
  return true;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // stop the browser from sending the form and reloading the page
  formError.hidden = true;

  if (!validate()) {
    form.querySelector('[aria-invalid="true"]').focus(); // jump to the first field with an error
    return;
  }

  const user = {
    first_name: fields.first_name.input.value.trim(),
    last_name: fields.last_name.input.value.trim(),
    email: fields.email.input.value.trim(),
    password: passwordInput.value,
  };

  setLoading(true);

  let response;
  try {
    // Unlike login, this endpoint takes JSON
    response = await fetch("/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(user),
    });
  } catch {
    // fetch only throws when there's no answer at all, e.g. the server is down
    showFormError(
      "Can't reach the server. Check your connection and try again.",
    );
    setLoading(false);
    return;
  }

  if (response.status === 201) {
    // The account exists now: log in with the same details so the user doesn't have to
    const loggedIn = await logIn(user.email, user.password);
    window.location.assign(loggedIn ? HOME_PAGE : "/login");
    return; // the button stays disabled while the next page loads
  }

  if (response.status === 400) {
    // create_user answers 400 when the email is already taken
    showFieldError(
      "email",
      "An account with this email already exists. Log in instead.",
    );
    fields.email.input.focus();
  } else if (
    response.status === 422 &&
    showServerFieldErrors((await response.json()).detail)
  ) {
    form.querySelector('[aria-invalid="true"]').focus();
  } else {
    showFormError("Something went wrong. Please try again.");
  }

  setLoading(false);
});
