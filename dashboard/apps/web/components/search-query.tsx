"use client";

import { createContext, useContext, useMemo, useState, type ReactNode } from "react";

interface SearchQueryValue {
  searchQuery: string;
  setSearchQuery: (value: string) => void;
}

const SearchQueryContext = createContext<SearchQueryValue>({
  searchQuery: "",
  setSearchQuery: () => undefined,
});

/** The shell's filter box. Pages read it to filter what they list; nothing else depends on it. */
export function SearchQueryProvider({ children }: { children: ReactNode }) {
  const [searchQuery, setSearchQuery] = useState("");
  const value = useMemo(() => ({ searchQuery, setSearchQuery }), [searchQuery]);
  return <SearchQueryContext.Provider value={value}>{children}</SearchQueryContext.Provider>;
}

export function useSearchQuery(): SearchQueryValue {
  return useContext(SearchQueryContext);
}
