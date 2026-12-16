"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo } from "react";

import { rememberQuery } from "./viewState";

// A view's state, read from the URL's query, and how to change it: each
// change is a new history entry, so the back button undoes it. reset drops
// the query, back to the view's defaults. See viewState.ts.
export function useViewQuery<S>(
  read: (query: URLSearchParams) => S,
  write: (state: S) => URLSearchParams,
): { state: S; setState: (state: S) => void; reset: () => void; customized: boolean } {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const raw = search.toString();
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const state = useMemo(() => read(new URLSearchParams(raw)), [raw]);

  useEffect(() => {
    rememberQuery(pathname, raw);
  }, [pathname, raw]);

  const go = useCallback(
    (query: string) => router.push(query ? `${pathname}?${query}` : pathname, { scroll: false }),
    [router, pathname],
  );
  const setState = useCallback((next: S) => go(write(next).toString()), [go, write]);
  const reset = useCallback(() => go(""), [go]);
  return { state, setState, reset, customized: raw !== "" };
}
