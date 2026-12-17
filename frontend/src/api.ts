export interface Account {
  authenticated: true;
  email: string;
  connected: boolean;
  granted_scopes: string[];
}

async function request(path: string, init: RequestInit = {}) {
  return fetch(path, {
    ...init,
    mode: "same-origin",
    credentials: "same-origin",
    cache: "no-store",
    redirect: "error",
    signal: init.signal ?? AbortSignal.timeout(10_000),
  });
}

export async function checkService(
  path: string,
  expected: string
) {
  try {
    const response = await request(path);

    return response.ok &&
      (await response.json()).status === expected;
  } catch {
    return false;
  }
}

export async function getAccount(): Promise<Account | null> {
  const response = await request("/api/me");

  if (response.status === 401) return null;

  if (!response.ok) {
    throw new Error("Account check failed");
  }

  const data = await response.json();

  if (
    data?.authenticated !== true ||
    typeof data.email !== "string" ||
    !data.email ||
    typeof data.connected !== "boolean" ||
    !Array.isArray(data.granted_scopes) ||
    !data.granted_scopes.every(
      (scope: unknown) => typeof scope === "string"
    )
  ) {
    throw new Error("Invalid account response");
  }

  return data;
}

export async function disconnect(): Promise<
  "done" | "expired" | "forbidden"
> {
  // Read the current session's CSRF token when submitting.
  const token = document.cookie
    .split(";")
    .map((item) => item.trim())
    .find((item) => item.startsWith("workspaceagent_csrf="))
    ?.split("=")[1];

  if (!token || !/^[A-Za-z0-9_-]{43}$/.test(token)) {
    return "forbidden";
  }

  const response = await request("/api/disconnect", {
    method: "POST",
    headers: {
      "X-CSRF-Token": token,
    },
  });

  if (response.status === 401) return "expired";
  if (response.status === 403) return "forbidden";

  if (
    !response.ok ||
    (await response.json())?.disconnected !== true
  ) {
    throw new Error("Disconnect not confirmed");
  }

  return "done";
}