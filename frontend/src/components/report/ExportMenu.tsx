import { FileSpreadsheet, FileText, FileType2 } from "lucide-react";
import { Button } from "@/components/ui";
import { useExport } from "@/hooks/useExport";
import type { ExportJob } from "@/types";

const FORMATS = [
  { key: "xlsx", label: "Excel", icon: FileSpreadsheet },
  { key: "pdf", label: "PDF", icon: FileText },
  { key: "csv", label: "CSV", icon: FileType2 },
] as const;

export function ExportMenu({ start, disabled }: { start: (format: string) => Promise<ExportJob>; disabled?: boolean }) {
  const { run, busy } = useExport();
  return (
    <div className="flex items-center gap-1" role="group" aria-label="Export">
      {FORMATS.map((f) => (
        <Button
          key={f.key}
          variant="outline"
          size="sm"
          disabled={disabled || (!!busy && busy !== f.key)}
          loading={busy === f.key}
          onClick={() => run(f.key, () => start(f.key))}
        >
          {busy !== f.key && <f.icon />} {f.label}
        </Button>
      ))}
    </div>
  );
}
