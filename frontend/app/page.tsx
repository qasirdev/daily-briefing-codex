"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Day } from "@/components/day";
import { Loading } from "@/components/notice";

function Page() {
  const day = useSearchParams().get("day");
  return <Day key={day} day={day} />;
}

export default function TodayPage() {
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
}
