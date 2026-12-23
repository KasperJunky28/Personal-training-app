import { HOME_PAGE, getToken, saveToken } from "./api.js";
if (getToken()) {
  window.location.replace(pageAfterLogin());
}

const form = document.getElementById("login-form");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");
const emailError = document.getElementById("email-error");
const passwordError = document.getElementById("password-error");
const formError = document.getElementById("form-error");
const togglePasswordButton = document.getElementById("toggle-password");
const submitButton = form.querySelector(".submit");

// ---------- Show / hide the password ----------

togglePasswordButton.addEventListener("click", () => {
  const isHidden = passwordInput.type === "password";

  passwordInput.type = isHidden ? "text" : "password";
  // The CSS draws a slash across the eye when aria-pressed is "true"
  togglePasswordButton.setAttribute("aria-pressed", String(isHidden));
  togglePasswordButton.setAttribute(
    "aria-label",
    isHidden ? "Hide password" : "Show password",
  );
});

// ---------- Errors ----------

function showFieldError(input, errorElement, message) {
  errorElement.textContent = message;
  errorElement.hidden = false;
  input.setAttribute("aria-invalid", "true"); // the CSS turns the box border red
}

function clearFieldError(input, errorElement) {
  errorElement.textContent = "";
  errorElement.hidden = true;
  input.removeAttribute("aria-invalid");
}

function showFormError(message) {
  formError.textContent = message;
  formError.hidden = false;
}

// A field's error goes away as soon as the user edits that field
emailInput.addEventListener("input", () =>
  clearFieldError(emailInput, emailError),
);
passwordInput.addEventListener("input", () =>
  clearFieldError(passwordInput, passwordError),
);

// Checks both fields, shows an error under each bad one, and returns true if both are fine.
function validate() {
  let valid = true;

  if (emailInput.value.trim() === "") {
    showFieldError(emailInput, emailError, "Enter your email address.");
    valid = false;
  } else if (emailInput.validity.typeMismatch) {
    showFieldError(
      emailInput,
      emailError,
      "Enter a valid email address, like name@example.com.",
    );
    valid = false;
  } else {
    clearFieldError(emailInput, emailError);
  }

  if (passwordInput.value === "") {
    showFieldError(passwordInput, passwordError, "Enter your password.");
    valid = false;
  } else {
    clearFieldError(passwordInput, passwordError);
  }

  return valid;
}

// ---------- Logging in ----------

function setLoading(isLoading) {
  submitButton.disabled = isLoading;
  submitButton.textContent = isLoading ? "Logging in…" : "Log in";
}

// Where to go after logging in: the page in "?next=", or the home page.
// Only pages of our own site are accepted, so a link can't send the user to a fake one.
function pageAfterLogin() {
  const next = new URLSearchParams(window.location.search).get("next");
  if (!next) return HOME_PAGE;

  let url;
  try {
    url = new URL(next, window.location.origin);
  } catch {
    return HOME_PAGE; // not a real address
  }

  if (url.origin === window.location.origin) return url.href;
  return HOME_PAGE;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault(); // stop the browser from sending the form and reloading the page
  formError.hidden = true;

  if (!validate()) {
    form.querySelector('[aria-invalid="true"]').focus(); // jump to the first field with an error
    return;
  }

  setLoading(true);
  let response;
  try {
    // The API expects form data (not JSON), with the email in a field called "username"
    response = await fetch("/users/token", {
      method: "POST",
      body: new URLSearchParams({
        username: emailInput.value.trim(),
        password: passwordInput.value,
      }),
    });
  } catch {
    // fetch only throws when there's no answer at all, e.g. the server is down
    showFormError(
      "Can't reach the server. Check your connection and try again.",
    );
    setLoading(false);
    return;
  }

  if (response.ok) {
    const data = await response.json();
    saveToken(data.access_token);
    window.location.assign(pageAfterLogin());
    return; // the button stays disabled while the next page loads
  }

  if (response.status === 401) {
    showFormError("The email or password is incorrect.");
    passwordInput.value = "";
    passwordInput.focus();
  } else {
    showFormError("Something went wrong. Please try again.");
  }
  setLoading(false);
});
