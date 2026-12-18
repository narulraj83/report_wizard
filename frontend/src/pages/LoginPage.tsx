import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";
import { Button, Card, CardContent, CardDescription, CardHeader, CardTitle, ErrorBox, Input, Label } from "@/components/ui";
import { useAuth } from "@/hooks/useAuth";

const schema = z.object({ username: z.string().min(1, "Username is required"), password: z.string().min(1, "Password is required") });
type Values = z.infer<typeof schema>;

const DEMO = [
  ["admin", "Admin@123", "Administrator – all data"],
  ["designer", "Designer@123", "Report designer – all data"],
  ["madurai.manager", "Manager@123", "Manager – Madurai unit only"],
  ["viewer", "Viewer@123", "Viewer – run reports only"],
];

export default function LoginPage() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [error, setError] = useState<unknown>(null);
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { username: "", password: "" } });
  if (user) return <Navigate to="/" replace />;

  const submit = form.handleSubmit(async (v) => {
    setError(null);
    try {
      await login(v.username, v.password);
      nav((loc.state as { from?: string } | null)?.from ?? "/", { replace: true });
    } catch (e) { setError(e); }
  });

  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-slate-900 via-blue-950 to-slate-900 p-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle className="text-lg">CLMS Dynamic Report Wizard</CardTitle>
          <CardDescription>Sign in to build, run and schedule contract labour reports.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="grid gap-3" noValidate>
            <div className="grid gap-1">
              <Label htmlFor="username">Username</Label>
              <Input id="username" autoComplete="username" {...form.register("username")} />
              {form.formState.errors.username && <p className="text-xs text-red-600">{form.formState.errors.username.message}</p>}
            </div>
            <div className="grid gap-1">
              <Label htmlFor="password">Password</Label>
              <Input id="password" type="password" autoComplete="current-password" {...form.register("password")} />
              {form.formState.errors.password && <p className="text-xs text-red-600">{form.formState.errors.password.message}</p>}
            </div>
            <ErrorBox error={error} />
            <Button type="submit" loading={form.formState.isSubmitting}>Sign in</Button>
          </form>
          <div className="mt-4 rounded-md border bg-slate-50 p-3 text-xs">
            <p className="mb-1 font-medium">Demo accounts</p>
            {DEMO.map(([u, p, d]) => (
              <button key={u} type="button" className="flex w-full justify-between rounded px-1 py-0.5 text-left hover:bg-white"
                onClick={() => { form.setValue("username", u); form.setValue("password", p); }}>
                <span className="font-mono">{u}</span><span className="text-muted-foreground">{d}</span>
              </button>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
