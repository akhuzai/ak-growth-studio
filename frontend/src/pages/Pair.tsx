import { useEffect, useState } from "react";
import { post } from "../api";
import { Button, ErrorBox } from "../components/ui";

// Opened on the phone from the QR code on the computer (Network Access). Signs this phone in once.
export default function Pair({ token, onDone }: { token: string; onDone: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(true);
  const go = async () => {
    setErr(null); setBusy(true);
    const ua = navigator.userAgent;
    const device = /iPhone/i.test(ua) ? "iPhone" : /iPad/i.test(ua) ? "iPad" : /Android/i.test(ua) ? "Android phone" : "Phone";
    try {
      await post("/api/auth/pair/redeem", { token, device_name: device });
      history.replaceState(null, "", location.pathname + "#/");
      onDone();
    } catch (e: any) { setErr(e.message); setBusy(false); }
  };
  useEffect(() => { go(); }, []);
  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <div className="card glow w-full max-w-sm space-y-4 p-6 text-center">
        <img src="/icon.svg" className="mx-auto h-12 w-12" alt="" />
        <div className="font-semibold">AK Growth Studio</div>
        {busy ? <div className="text-sm text-muted">Signing this phone in… · جاري تسجيل الدخول…</div> : <>
          <ErrorBox error={err} />
          <div className="text-xs text-muted">Show a new QR code on the computer (Network Access) and scan it again. · اعرض باركود جديد في الكمبيوتر وامسحه مرة ثانية.</div>
          <Button onClick={() => { history.replaceState(null, "", location.pathname + "#/"); onDone(); }}>Sign in with the password instead</Button>
        </>}
      </div>
    </div>
  );
}
