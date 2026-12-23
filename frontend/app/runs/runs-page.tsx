"use client";

import { useSearchParams } from "next/navigation";
import { RunDetail } from "@/components/run-detail";
import { RunHistory } from "@/components/run-history";

/** A static site has no page per run, so the run's id is in the query. */
export function RunsPage() {
  const id = useSearchParams().get("id");
  return id ? <RunDetail id={id} /> : <RunHistory />;
}
