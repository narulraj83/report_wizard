import { useCallback, useRef, useState } from "react";
import { toast } from "sonner";
import { exportsApi } from "@/services";
import type { ExportJob } from "@/types";

/** Start an export, poll until it completes (background exports for large data) and download it. */
export function useExport(pollMs = 1000) {
  const [busy, setBusy] = useState<string | null>(null);
  const cancelled = useRef(false);

  const run = useCallback(async (format: string, start: () => Promise<ExportJob>) => {
    setBusy(format);
    cancelled.current = false;
    try {
      let job = await start();
      if (job.status !== "COMPLETED" && job.status !== "FAILED") {
        toast.info("Large export is being prepared in the background…");
      }
      const started = Date.now();
      while ((job.status === "PENDING" || job.status === "RUNNING") && !cancelled.current) {
        if (Date.now() - started > 10 * 60_000) throw new Error("Export is taking too long - check Execution History later");
        await new Promise((r) => setTimeout(r, pollMs));
        job = await exportsApi.status(job.id);
      }
      if (job.status === "FAILED") throw new Error(job.error_message ?? "Export failed");
      if (job.status === "COMPLETED") {
        await exportsApi.download(job);
        toast.success(`${format.toUpperCase()} export ready (${job.row_count ?? 0} rows)`);
      }
      return job;
    } catch (e) {
      toast.error((e as Error).message);
      return null;
    } finally {
      setBusy(null);
    }
  }, [pollMs]);

  return { run, busy, cancel: () => { cancelled.current = true; } };
}
