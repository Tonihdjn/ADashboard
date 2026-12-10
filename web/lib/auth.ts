export type User = { username: string; name: string };

const TOKEN = "adashboard:token";
const USER = "adashboard:user";

export function getToken(): string {
  try {
    return window.localStorage.getItem(TOKEN) ?? "";
  } catch {
    return "";
  }
}

export function getUser(): User | null {
  try {
    const raw = window.localStorage.getItem(USER);
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

export function setAuth(token: string, user: User) {
  try {
    window.localStorage.setItem(TOKEN, token);
    window.localStorage.setItem(USER, JSON.stringify(user));
  } catch {
    // storage unavailable: the login lasts until the page reloads
  }
}

export function clearAuth() {
  try {
    window.localStorage.removeItem(TOKEN);
    window.localStorage.removeItem(USER);
    window.localStorage.removeItem("adashboard:chat-current");
  } catch {
    // ignore
  }
}

/** Pages that work without a login: the login form and published links. */
export const isPublicPath = (path: string) => path === "/login" || path.startsWith("/a/");

export function goToLogin() {
  if (typeof window === "undefined" || isPublicPath(window.location.pathname)) return;
  clearAuth();
  window.location.assign(`/login?next=${encodeURIComponent(window.location.pathname)}`);
}
