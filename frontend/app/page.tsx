"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Day } from "@/components/day";
import { Loading } from "@/components/notice";

function Page() {
  return <Day day={useSearchParams().get("day")} />;
}

export default function TodayPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}
