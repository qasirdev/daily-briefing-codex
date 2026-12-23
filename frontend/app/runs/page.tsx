import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading } from "@/components/notice";
import { RunsPage } from "./runs-page";

export const metadata: Metadata = { title: "Runs" };

export default function Page() {
  return (
    <Suspense fallback={<Loading />}>
      <RunsPage />
    </Suspense>
  );
}
