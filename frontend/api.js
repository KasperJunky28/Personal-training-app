export const HOME_PAGE = "/workouts";
const TOKEN_NAME = "access_token";

export const getToken = function () {
  const token = localStorage.getItem(TOKEN_NAME);
  return token;
};

export const saveToken = function (token) {
  localStorage.setItem(TOKEN_NAME, token);
};

export const clearToken = function () {
  localStorage.removeItem(TOKEN_NAME);
};

const request = async function (path, method, body) {
  let response;
  try {
    response = await fetch(path, {
      headers: {
        Authorization: `Bearer ${getToken()}`,
        "Content-Type": "application/json",
      },
      method: method,
      body: JSON.stringify(body),
    });
  } catch (e) {
    throw new Error(
      "Can't reach the server. Check your connection and try again.",
    );
  }
  if (response.status === 401) {
    clearToken();
    // "next" tells the login page where to come back to
    const page = encodeURIComponent(
      window.location.pathname + window.location.search,
    );
    window.location.assign(`/login?next=${page}`);
    throw new Error("not logged in");
  }
  if (response.status === 204) {
    return null;
  }
  let data;
  try {
    data = await response.json();
  } catch (e) {
    throw new Error("Something went wrong. Please try again.");
  }
  if (!response.ok) {
    const message =
      typeof data.detail === "string"
        ? data.detail
        : "Something went wrong. Please try again.";
    const err = new Error(message);
    err.status = response.status;
    throw err;
  }
  return data;
};

export const get = (path) => request(path, "GET");
export const post = (path, body) => request(path, "POST", body);
export const patch = (path, body) => request(path, "PATCH", body);
export const del = (path) => request(path, "DELETE");
