"use client";

import { useState, type FormEvent } from "react";
import { ApiError, send } from "@/lib/api";
import { failureText } from "@/lib/words";

export function SignIn({ onSignedIn }: { onSignedIn: () => void }) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = new FormData(event.currentTarget).get("token");
    setBusy(true);
    setProblem("");
    try {
      await send("POST", "/api/session", { token });
      onSignedIn();
    } catch (error) {
      const failure = error instanceof ApiError ? error.failure : "unexpected";
      setProblem(
        failure === "signed_out" || failure === "bad_input"
          ? "That is not the access token."
          : failureText(failure),
      );
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center px-4 py-12">
      <h1>Daily briefing</h1>
      <p className="text-slate mt-3">
        Enter the access token you chose when you set this up. You stay signed in for 7 days.
      </p>
      <form onSubmit={submit} className="mt-6 grid gap-3">
        <label htmlFor="token" className="font-bold">
          Access token
        </label>
        <input
          id="token"
          name="token"
          type="password"
          autoComplete="current-password"
          required
          maxLength={500}
          aria-invalid={problem !== ""}
          aria-describedby="sign-in-problem"
          className="field"
        />
        <p id="sign-in-problem" role="alert" className="text-brick empty:hidden">
          {problem}
        </p>
        <button type="submit" className="button mt-1" disabled={busy}>
          Sign in
        </button>
      </form>
    </main>
  );
}
