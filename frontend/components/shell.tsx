"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ApiError, send, signedIn, type Failure } from "@/lib/api";
import { SessionContext } from "@/lib/session";
import { Failed, Loading } from "./notice";
import { SignIn } from "./sign-in";

const PAGES = [
  { href: "/", name: "Briefing" },
  { href: "/tasks/", name: "Tasks" },
  { href: "/preferences/", name: "Preferences" },
  { href: "/runs/", name: "Runs" },
];

type State = "checking" | "in" | "out" | Failure;

/** Shows the page only to someone the server knows, and the sign-in form to anyone else. */
export function Shell({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>("checking");
  const path = usePathname();

  const check = useCallback(() => {
    signedIn().then(
      (known) => setState(known ? "in" : "out"),
      (error: unknown) => setState(error instanceof ApiError ? error.failure : "unexpected"),
    );
  }, []);
  useEffect(check, [check]);

  const session = useMemo(() => ({ signedOut: () => setState("out") }), []);

  async function signOut() {
    try {
      await send("DELETE", "/api/session");
      setState("out");
    } catch (error) {
      const failure = error instanceof ApiError ? error.failure : "unexpected";
      setState(failure === "signed_out" ? "out" : failure);
    }
  }

  if (state === "out") return <SignIn onSignedIn={() => setState("in")} />;
  return (
    <SessionContext value={session}>
      <a href="#main" className="bg-sheet sr-only p-3 focus:not-sr-only focus:absolute">
        Skip to the page
      </a>
      <header className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 gap-y-2 px-4 py-4 sm:px-8">
        <nav aria-label="Pages">
          <ul className="flex flex-wrap gap-1">
            {PAGES.map(({ href, name }) => (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={path === href ? "page" : undefined}
                  className="text-ink aria-[current=page]:border-ink inline-flex min-h-11 items-center border-b-3 border-transparent px-2 no-underline sm:px-3 aria-[current=page]:font-bold"
                >
                  {name}
                </Link>
              </li>
            ))}
          </ul>
        </nav>
        {state === "in" && (
          <button type="button" className="button-quiet ml-auto" onClick={signOut}>
            Sign out
          </button>
        )}
      </header>
      <main id="main" tabIndex={-1} className="mx-auto max-w-6xl px-4 pt-4 pb-20 sm:px-8">
        {state === "checking" && <Loading />}
        {state === "in" && children}
        {state !== "checking" && state !== "in" && <Failed failure={state} onRetry={check} />}
      </main>
    </SessionContext>
  );
}
