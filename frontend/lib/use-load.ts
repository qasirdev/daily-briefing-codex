"use client";

import { useCallback, useEffect, useState } from "react";
import type { ZodType } from "zod";
import { ApiError, read, type Failure } from "./api";
import { useSession } from "./session";

type Loaded<T> = { path: string; data?: T; failure?: Failure };

/**
 * Reads `path`, again whenever it changes or `reload` is called. Data stays until newer data
 * arrives, also when a reload fails: a form that is open on it must not lose what was typed.
 */
export function useLoad<T>(path: string, schema: ZodType<T>) {
  const { signedOut } = useSession();
  const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let current = true;
    read(path, schema).then(
      (data) => {
        if (current) setLoaded({ path, data });
      },
      (error: unknown) => {
        if (!current) return;
        const failure = error instanceof ApiError ? error.failure : "unexpected";
        if (failure === "signed_out") signedOut();
        else setLoaded((old) => ({ ...(old?.path === path ? old : { path }), failure }));
      },
    );
    return () => {
      current = false;
    };
  }, [path, schema, signedOut, version]);

  const reload = useCallback(() => setVersion((count) => count + 1), []);
  const now = loaded?.path === path ? loaded : null;
  return { data: now?.data, failure: now?.failure, reload };
}
