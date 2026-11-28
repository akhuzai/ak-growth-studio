import { useState } from "react";
import { post } from "../api";
import { Button, ErrorBox, Field } from "../components/ui";

export default function Login({ hasOwner, onDone }: { hasOwner: boolean; onDone: () => void }) {
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [device, setDevice] = useState(/iPhone|iPad|Android/i.test(navigator.userAgent) ? "Phone" : "This computer");
  const [err, setErr] = useState<string | null>(null);
  const submit = async () => {
    setErr(null);
    try {
      if (!hasOwner) {
        if (pw.length < 10) return setErr("The password must be at least 10 characters (كلمة السر لازم تكون 10 أحرف أو أكثر)");
        if (pw !== pw2) return setErr("Passwords don't match (كلمتا السر غير متطابقتين)");
        await post("/api/auth/setup", { password: pw, device_name: device });
      } else {
        await post("/api/auth/login", { password: pw, device_name: device });
      }
      onDone();
    } catch (e: any) { setErr(typeof e?.message === "string" ? e.message : String(e)); }
  };
  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <form className="card glow w-full max-w-sm space-y-4 p-6" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <div className="flex items-center gap-3">
          <img src="/icon.svg" className="h-10 w-10" alt="" />
          <div><div className="font-semibold">AK Growth Studio</div><div className="text-xs text-muted">{hasOwner ? "Sign in on this device" : "Create the app password (first run)"}</div></div>
        </div>
        <Field label="Password" hint={!hasOwner ? "At least 10 characters. This is NOT your Instagram password - the app never asks for that." : undefined}>
          <input type="password" autoFocus autoComplete={hasOwner ? "current-password" : "new-password"} value={pw} onChange={(e) => setPw(e.target.value)} />
        </Field>
        {!hasOwner && <Field label="Repeat password"><input type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></Field>}
        <Field label="Device name" hint="Shown in Security > Devices so you can revoke it later."><input value={device} onChange={(e) => setDevice(e.target.value)} /></Field>
        <ErrorBox error={err} />
        <Button kind="primary" type="submit">{hasOwner ? "Sign in" : "Create password"}</Button>
      </form>
    </div>
  );
}
