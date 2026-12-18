import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Share2 } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Button, Checkbox, Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle, ErrorBox, Select } from "@/components/ui";
import { authApi, reportsApi } from "@/services";
import type { SavedReport, ShareEntry, Visibility } from "@/types";

const PERMS: { key: keyof ShareEntry; label: string }[] = [
  { key: "can_execute", label: "Run" }, { key: "can_export", label: "Export" },
  { key: "can_schedule", label: "Schedule" }, { key: "can_edit", label: "Edit" },
];

export function ShareDialog({ report, open, onOpenChange }: { report: SavedReport; open: boolean; onOpenChange: (v: boolean) => void }) {
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["share-users"], queryFn: authApi.users, enabled: open });
  const detail = useQuery({ queryKey: ["report", report.id], queryFn: () => reportsApi.get(report.id), enabled: open });
  const [shares, setShares] = useState<ShareEntry[]>([]);
  const [visibility, setVisibility] = useState<Visibility>(report.visibility);

  useEffect(() => {
    if (detail.data) {
      setShares(detail.data.shares ?? []);
      setVisibility(detail.data.visibility);
    }
  }, [detail.data]);

  const save = useMutation({
    mutationFn: () => reportsApi.share(report.id, shares, visibility === "SHARED" && !shares.length ? "PRIVATE" : visibility),
    onSuccess: () => {
      toast.success("Sharing updated");
      qc.invalidateQueries({ queryKey: ["reports"] });
      qc.invalidateQueries({ queryKey: ["report", report.id] });
      onOpenChange(false);
    },
  });

  const toggleUser = (uid: number, on: boolean) =>
    setShares((s) => (on ? [...s, { user_id: uid, can_view: true, can_execute: true, can_export: false, can_schedule: false, can_edit: false }]
      : s.filter((x) => x.user_id !== uid)));
  const setPerm = (uid: number, k: keyof ShareEntry, v: boolean) =>
    setShares((s) => s.map((x) => (x.user_id === uid ? { ...x, [k]: v } : x)));

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle className="flex items-center gap-2"><Share2 className="h-4 w-4" /> Share “{report.name}”</DialogTitle></DialogHeader>
        <div className="flex items-center gap-2 text-sm">
          Visibility
          <Select className="w-48" value={visibility} onChange={(e) => setVisibility(e.target.value as Visibility)} aria-label="Visibility">
            <option value="PRIVATE">Private (only me)</option>
            <option value="SHARED">Shared with selected users</option>
            <option value="PUBLIC">Public (all users)</option>
          </Select>
        </div>
        <p className="text-xs text-muted-foreground">Shared users always see data only within their own authorised unit/contractor scope.</p>
        <div className="max-h-72 overflow-auto rounded border scroll-thin">
          <table className="w-full text-sm">
            <thead className="bg-slate-50 text-xs text-muted-foreground"><tr><th className="p-2 text-left">User</th>{PERMS.map((p) => <th key={p.key} className="p-2">{p.label}</th>)}</tr></thead>
            <tbody>
              {(users.data ?? []).map((u) => {
                const s = shares.find((x) => x.user_id === u.id);
                return (
                  <tr key={u.id} className="border-t">
                    <td className="p-2">
                      <label className="flex items-center gap-2">
                        <Checkbox checked={!!s} onChange={(e) => toggleUser(u.id, e.target.checked)} aria-label={`Share with ${u.full_name}`} />
                        <span>{u.full_name} <span className="text-xs text-muted-foreground">({u.role.toLowerCase().replace("_", " ")})</span></span>
                      </label>
                    </td>
                    {PERMS.map((p) => (
                      <td key={p.key} className="p-2 text-center">
                        <Checkbox disabled={!s} checked={!!s?.[p.key]} onChange={(e) => setPerm(u.id, p.key, e.target.checked)} aria-label={`${p.label} for ${u.full_name}`} />
                      </td>
                    ))}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <ErrorBox error={save.error} />
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button onClick={() => save.mutate()} loading={save.isPending}>Save sharing</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
