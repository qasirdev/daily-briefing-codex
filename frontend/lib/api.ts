/** Calls to our own server. The session is an HttpOnly cookie, so no code here ever sees it. */
import { z, type ZodType } from "zod";

const TIMEOUT_MS = 10_000;

export type Failure =
  "signed_out" | "not_found" | "conflict" | "bad_input" | "unavailable" | "unexpected";

export class ApiError extends Error {
  constructor(
    readonly failure: Failure,
    readonly fields: string[] = [],
    readonly code = "", // the server's own word for it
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

const errorBody = z.object({ error: z.string(), fields: z.array(z.string()).default([]) });

async function failed(response: Response): Promise<ApiError> {
  const body = errorBody.safeParse(await response.json().catch(() => null));
  const { error, fields } = body.success ? body.data : { error: "", fields: [] };
  return new ApiError(FAILURES[response.status] ?? "unexpected", fields, error);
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
  throw await failed(response);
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
  method: "POST" | "PUT" | "PATCH" | "DELETE",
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
