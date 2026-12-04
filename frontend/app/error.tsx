"use client";

import { useEffect } from "react";
import Link from "next/link";
import { Button } from "@/components/ds";

/** Shown instead of a blank page if anything on a page fails to render. */
export default function Error({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);

  return (
    <main id="main" className="mx-auto max-w-prose px-6 pt-20">
      <h1 className="text-3xl font-semibold">Something went wrong on this page</h1>
      <p className="mt-3 text-lg text-ink-2">
        Your file is still safe. Try again, and if it keeps happening, start over with the same file.
      </p>
      <div className="mt-8 flex gap-2">
        <Button variant="primary" onClick={reset}>
          Try again
        </Button>
        <Link href="/" className="inline-flex h-10 items-center rounded-control px-4 text-sm font-medium text-ink-2 hover:bg-subtle">
          Start over
        </Link>
      </div>
    </main>
  );
}
