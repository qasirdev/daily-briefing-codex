"use client";

import { createContext, useContext } from "react";

/** Lets any part of the page say that the server no longer knows this browser. */
export const SessionContext = createContext<{ signedOut: () => void }>({ signedOut: () => {} });

export function useSession() {
  return useContext(SessionContext);
}
