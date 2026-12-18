import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";
import {
  Badge, Button, Card, CardContent, CardHeader, CardTitle, Checkbox, Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
  ErrorBox, Input, Label, Select, Skeleton, Tabs, TabsContent, TabsList, TabsTrigger,
} from "@/components/ui";
import { adminApi } from "@/services";
import type { User } from "@/types";

const ROLES = ["ADMIN", "REPORT_DESIGNER", "MANAGER", "VIEWER"] as const;
const SCOPES = ["ALL", "GROUP", "LEGAL_ENTITY", "UNIT", "CONTRACTOR"] as const;

const userSchema = z.object({
  username: z.string().min(3).regex(/^[a-zA-Z0-9_.-]+$/, "Letters, digits, . _ - only"),
  full_name: z.string().min(1, "Required"),
  email: z.string().email().or(z.literal("")),
  password: z.string().min(8, "At least 8 characters").or(z.literal("")),
  role: z.enum(ROLES),
  scope_level: z.enum(SCOPES),
  scope_ids: z.array(z.number()),
});
type UserForm = z.infer<typeof userSchema>;

function UserDialog({ user, onClose }: { user: User | null; onClose: () => void }) {
  const qc = useQueryClient();
  const hier = useQuery({ queryKey: ["hierarchy"], queryFn: adminApi.hierarchy });
  const form = useForm<UserForm>({
    resolver: zodResolver(userSchema.refine((v) => !!user || v.password.length >= 8, { path: ["password"], message: "Password is required" })),
    defaultValues: {
      username: user?.username ?? "", full_name: user?.full_name ?? "", email: user?.email ?? "", password: "",
      role: (user?.role as UserForm["role"]) ?? "VIEWER", scope_level: (user?.scope_level as UserForm["scope_level"]) ?? "ALL", scope_ids: user?.scope_ids ?? [],
    },
  });
  const save = useMutation({
    mutationFn: (v: UserForm) => {
      const body: Record<string, unknown> = { ...v, email: v.email || null };
      if (!v.password) delete body.password;
      if (user) { delete body.username; return adminApi.updateUser(user.id, body); }
      return adminApi.createUser(body);
    },
    onSuccess: () => { toast.success("User saved"); qc.invalidateQueries({ queryKey: ["admin-users"] }); onClose(); },
  });
  const level = form.watch("scope_level");
  const ids = form.watch("scope_ids");
  const options = level === "GROUP" ? hier.data?.groups : level === "LEGAL_ENTITY" ? hier.data?.legal_entities
    : level === "UNIT" ? hier.data?.units : level === "CONTRACTOR" ? hier.data?.contractors : [];
  const err = form.formState.errors;

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{user ? `Edit ${user.username}` : "New user"}</DialogTitle></DialogHeader>
        <form id="user-form" className="grid gap-3" onSubmit={form.handleSubmit((v) => save.mutate(v))}>
          <div className="grid grid-cols-2 gap-3">
            <div className="grid gap-1"><Label htmlFor="u-username">Username</Label><Input id="u-username" disabled={!!user} {...form.register("username")} />
              {err.username && <p className="text-xs text-red-600">{err.username.message}</p>}</div>
            <div className="grid gap-1"><Label htmlFor="u-name">Full name</Label><Input id="u-name" {...form.register("full_name")} />
              {err.full_name && <p className="text-xs text-red-600">{err.full_name.message}</p>}</div>
            <div className="grid gap-1"><Label htmlFor="u-email">Email</Label><Input id="u-email" {...form.register("email")} />
              {err.email && <p className="text-xs text-red-600">Invalid email</p>}</div>
            <div className="grid gap-1"><Label htmlFor="u-pw">{user ? "New password (optional)" : "Password"}</Label><Input id="u-pw" type="password" {...form.register("password")} />
              {err.password && <p className="text-xs text-red-600">{err.password.message}</p>}</div>
            <div className="grid gap-1"><Label htmlFor="u-role">Role</Label>
              <Select id="u-role" {...form.register("role")}>{ROLES.map((r) => <option key={r} value={r}>{r.replace("_", " ")}</option>)}</Select></div>
            <div className="grid gap-1"><Label htmlFor="u-scope">Data scope</Label>
              <Select id="u-scope" {...form.register("scope_level", { onChange: () => form.setValue("scope_ids", []) })}>
                {SCOPES.map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}</Select></div>
          </div>
          {level !== "ALL" && (
            <div className="grid gap-1">
              <Label>Allowed {level.replace("_", " ").toLowerCase()}s</Label>
              <div className="max-h-40 overflow-y-auto rounded-md border p-2">
                {options?.map((o) => (
                  <label key={o.id} className="flex items-center gap-2 py-0.5 text-sm">
                    <Checkbox checked={ids.includes(o.id)} onChange={(e) => form.setValue("scope_ids", e.target.checked ? [...ids, o.id] : ids.filter((x) => x !== o.id))} />
                    {o.name}
                  </label>
                ))}
              </div>
            </div>
          )}
          <ErrorBox error={save.error} />
        </form>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Cancel</Button>
          <Button type="submit" form="user-form" loading={save.isPending}>Save</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function UsersTab() {
  const qc = useQueryClient();
  const users = useQuery({ queryKey: ["admin-users"], queryFn: adminApi.users });
  const [edit, setEdit] = useState<User | null | "new">(null);
  const toggle = useMutation({
    mutationFn: (u: User) => adminApi.updateUser(u.id, { is_active: !u.is_active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-users"] }),
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <CardTitle>Users &amp; data scope</CardTitle>
        <Button size="sm" onClick={() => setEdit("new")}><Plus /> New user</Button>
      </CardHeader>
      <CardContent>
        <ErrorBox error={users.error} />
        {users.isLoading ? <Skeleton className="h-40" /> : (
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-muted-foreground"><tr><th className="py-2">User</th><th>Role</th><th>Scope</th><th>Status</th><th /></tr></thead>
            <tbody>
              {users.data?.map((u) => (
                <tr key={u.id} className="border-t">
                  <td className="py-2"><p className="font-medium">{u.full_name}</p><p className="text-xs text-muted-foreground">{u.username}{u.email && ` · ${u.email}`}</p></td>
                  <td><Badge variant="outline">{u.role}</Badge></td>
                  <td className="text-xs">{u.scope_level}{u.scope_ids.length ? ` (${u.scope_ids.length})` : ""}</td>
                  <td><Badge variant={u.is_active ? "success" : "secondary"}>{u.is_active ? "Active" : "Disabled"}</Badge></td>
                  <td className="text-right">
                    <Button size="sm" variant="ghost" onClick={() => setEdit(u)}>Edit</Button>
                    <Button size="sm" variant="ghost" onClick={() => toggle.mutate(u)}>{u.is_active ? "Disable" : "Enable"}</Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </CardContent>
      {edit && <UserDialog user={edit === "new" ? null : edit} onClose={() => setEdit(null)} />}
    </Card>
  );
}

function MetadataTab() {
  const qc = useQueryClient();
  const mods = useQuery({ queryKey: ["admin-modules"], queryFn: adminApi.modules });
  const [moduleKey, setModuleKey] = useState("");
  const upd = useMutation({
    mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) => adminApi.updateField(id, body),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["admin-modules"] }); qc.invalidateQueries({ queryKey: ["fields"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const mod = mods.data?.find((m) => m.key === (moduleKey || mods.data?.[0]?.key));
  const flags = [["is_active", "Active"], ["is_sensitive", "Sensitive"], ["is_filterable", "Filter"], ["is_groupable", "Group"], ["is_aggregatable", "Aggregate"]] as const;

  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2"><ShieldCheck className="h-4 w-4" /> Report metadata registry</CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">Only fields registered here can be used in reports and by the AI. Sensitive fields are hidden from users without the sensitive-data permission.</p>
        </div>
        <Select className="w-56" aria-label="Module" value={mod?.key ?? ""} onChange={(e) => setModuleKey(e.target.value)}>
          {mods.data?.map((m) => <option key={m.key} value={m.key}>{m.name}</option>)}
        </Select>
      </CardHeader>
      <CardContent>
        {mods.isLoading ? <Skeleton className="h-60" /> : (
          <div className="max-h-[560px] overflow-y-auto scroll-thin">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-card text-left text-xs uppercase text-muted-foreground">
                <tr><th className="py-2">Display name</th><th>Key</th><th>Type</th><th>Category</th>{flags.map(([, l]) => <th key={l} className="text-center">{l}</th>)}</tr>
              </thead>
              <tbody>
                {mod?.fields.map((f) => (
                  <tr key={f.id} className="border-t">
                    <td className="py-1.5 pr-2">
                      <Input className="h-8" defaultValue={f.display_name} aria-label={`Display name for ${f.key}`}
                        onBlur={(e) => e.target.value.trim() && e.target.value !== f.display_name && upd.mutate({ id: f.id, body: { display_name: e.target.value.trim() } })} />
                    </td>
                    <td className="font-mono text-xs">{f.key}{f.computed && <Badge variant="secondary" className="ml-1">computed</Badge>}</td>
                    <td className="text-xs">{f.data_type}</td>
                    <td className="text-xs">{f.category}</td>
                    {flags.map(([k]) => (
                      <td key={k} className="text-center">
                        <Checkbox aria-label={`${k} ${f.key}`} checked={!!f[k]} onChange={(e) => upd.mutate({ id: f.id, body: { [k]: e.target.checked } })} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export default function AdminPage() {
  return (
    <div className="grid gap-4">
      <div><h1 className="page-title">Administration</h1><p className="text-sm text-muted-foreground">Manage users, roles, data scope and the report metadata registry.</p></div>
      <Tabs defaultValue="users">
        <TabsList><TabsTrigger value="users">Users</TabsTrigger><TabsTrigger value="metadata">Metadata</TabsTrigger></TabsList>
        <TabsContent value="users"><UsersTab /></TabsContent>
        <TabsContent value="metadata"><MetadataTab /></TabsContent>
      </Tabs>
    </div>
  );
}
