import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { metadataApi } from "@/services";
import type { FieldInfo } from "@/types";

export function useModules() {
  return useQuery({ queryKey: ["modules"], queryFn: metadataApi.modules, staleTime: 5 * 60_000 });
}

export function useCategories() {
  return useQuery({ queryKey: ["categories"], queryFn: metadataApi.categories, staleTime: 5 * 60_000 });
}

export function useFields(module?: string | null) {
  const q = useQuery({
    queryKey: ["fields", module],
    queryFn: () => metadataApi.fields(module!),
    enabled: !!module,
    staleTime: 5 * 60_000,
  });
  const fields = q.data?.fields ?? [];
  const byKey = useMemo(() => Object.fromEntries(fields.map((f) => [f.key, f])) as Record<string, FieldInfo>, [fields]);
  return { ...q, fields, byKey };
}

export function useLookupValues(module: string, field: string, enabled: boolean, search?: string) {
  return useQuery({
    queryKey: ["lookup", module, field, search ?? ""],
    queryFn: () => metadataApi.values(module, field, search),
    enabled: enabled && !!module && !!field,
    staleTime: 60_000,
  });
}
