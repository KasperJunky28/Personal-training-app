// The bar at the top of every page: draws it, shows the user's name, opens the menu, and logs out.
// A page needs <header class="topbar" id="topbar"></header> and this file as a module.

import { clearToken, get } from "./api.js";

const TOPBAR_HTML = `
  <a class="brand" href="/workouts" aria-label="Training Log">
    <span class="brand-mark">
      <svg class="icon" viewBox="0 0 24 24" aria-hidden="true">
        <path d="M3 10v4M6.5 7v10M17.5 7v10M21 10v4M6.5 12h11" />
      </svg>
    </span>
    <span class="brand-name">Training Log</span>
  </a>
  <nav class="topbar-links" aria-label="Main">
    <a>Dashboard</a>
    <a href="/workouts">My workouts</a>
  </nav>
  <div class="topbar-actions">
    <button class="button button-small" type="button">Start workout</button>
    <div class="menu">
      <button class="menu-button" id="menu-button" type="button" aria-expanded="false" aria-controls="menu-list">
        <span class="menu-name" id="menu-name"></span>
        <svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      <div class="menu-list" id="menu-list" hidden>
        <button id="log-out" type="button">Log out</button>
      </div>
    </div>
  </div>
`;

// ---------- Draw the bar ----------

document.getElementById("topbar").innerHTML = TOPBAR_HTML;

// Mark the link to the page we're on. Some pages have no link in the bar, so there may be nothing to mark.
const link = document.querySelector(
  `.topbar-links a[href="${window.location.pathname}"]`,
);
if (link) {
  link.setAttribute("aria-current", "page"); // the CSS makes it blue
}

// ---------- Menu ----------

const menu = document.querySelector(".menu");
const menuButton = document.getElementById("menu-button");
const menuList = document.getElementById("menu-list");

function setMenuOpen(isOpen) {
  menuList.hidden = !isOpen;
  menuButton.setAttribute("aria-expanded", String(isOpen)); // tells screen readers
}

menuButton.addEventListener("click", () => {
  setMenuOpen(menuList.hidden); // hidden now, so open it; open now, so close it
});

// A click anywhere outside the menu closes it
document.addEventListener("click", (event) => {
  if (!menu.contains(event.target)) setMenuOpen(false);
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && !menuList.hidden) {
    setMenuOpen(false);
    menuButton.focus();
  }
});

// ---------- Log out ----------

document.getElementById("log-out").addEventListener("click", () => {
  clearToken();
  window.location.assign("/login");
});

// ---------- Name ----------

const menuName = document.getElementById("menu-name");

try {
  const user = await get("/users/me");
  // textContent and not innerHTML: the user typed this name, so it must only ever be shown as text
  menuName.textContent = user.first_name;
} catch {
  // Not logged in: get() is already moving to the login page.
  // Any other problem: the menu still needs a label, so the user can log out.
  menuName.textContent = "Account";
}
