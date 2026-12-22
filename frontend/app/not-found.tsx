import Link from "next/link";

export default function NotFound() {
  return (
    <>
      <h1>This page does not exist</h1>
      <p className="mt-4">
        <Link href="/">Go to today’s briefing</Link>
      </p>
    </>
  );
}
