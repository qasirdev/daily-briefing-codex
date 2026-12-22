/** Calls to our own server. The session is an HttpOnly cookie, so no code here ever sees it. */
import type { ZodType } from "zod";

const TIMEOUT_MS = 10_000;

export type Failure =
  "signed_out" | "not_found" | "conflict" | "bad_input" | "unavailable" | "unexpected";

export class ApiError extends Error {
  constructor(
    readonly failure: Failure,
    readonly fields: string[] = [],
  ) {
    super(failure);
  }
}

const FAILURES: Record<number, Failure> = {
  401: "signed_out",
  404: "not_found",
  409: "conflict",
  422: "bad_input",
  502: "unavailable",
  503: "unavailable",
  504: "unavailable",
};

async function fieldsOf(response: Response): Promise<string[]> {
  const body: unknown = await response.json().catch(() => null);
  const fields = body && typeof body === "object" && "fields" in body ? body.fields : [];
  return Array.isArray(fields) ? fields.filter((field) => typeof field === "string") : [];
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      credentials: "same-origin",
      signal: AbortSignal.timeout(TIMEOUT_MS),
      ...(body === undefined
        ? {}
        : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch {
    throw new ApiError("unavailable");
  }
  if (response.ok) return response;
  const failure = FAILURES[response.status] ?? "unexpected";
  throw new ApiError(failure, failure === "bad_input" ? await fieldsOf(response) : []);
}

export async function read<T>(path: string, schema: ZodType<T>): Promise<T> {
  const response = await request("GET", path).catch((error: unknown) => {
    // Nothing was entered here: the address itself is wrong.
    const wrong = error instanceof ApiError && error.failure === "bad_input";
    throw wrong ? new ApiError("not_found") : error;
  });
  const parsed = schema.safeParse(await response.json().catch(() => undefined));
  if (!parsed.success) throw new ApiError("unexpected");
  return parsed.data;
}

export async function send(
  method: "POST" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
): Promise<void> {
  await request(method, path, body);
}

export async function signedIn(): Promise<boolean> {
  try {
    await request("GET", "/api/session");
    return true;
  } catch (error) {
    if (error instanceof ApiError && error.failure === "signed_out") return false;
    throw error;
  }
}
