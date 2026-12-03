import { useEffect, useState } from "react";
import Link from "next/link";
import { supabase } from "@/integrations/supabase/client";
import { getMarketingCopy, localePath, type Locale } from "@/i18n/marketing";

type Status = "loading" | "valid" | "already" | "invalid" | "success" | "error";

const Unsubscribe = ({ locale }: { locale: Locale }) => {
  const copy = getMarketingCopy(locale);
  const [token, setToken] = useState<string | null>(null);
  const [status, setStatus] = useState<Status>("loading");

  useEffect(() => {
    const currentToken = new URLSearchParams(window.location.search).get("token");
    setToken(currentToken);
    if (!currentToken) { setStatus("invalid"); return; }
    const validate = async () => {
      try {
        const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
        const key = process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY;
        if (!url || !key) { setStatus("error"); return; }
        const response = await fetch(`${url}/functions/v1/handle-email-unsubscribe?token=${encodeURIComponent(currentToken)}`, { headers: { apikey: key } });
        const data = await response.json();
        if (!response.ok) setStatus("invalid");
        else if (data.valid === false && data.reason === "already_unsubscribed") setStatus("already");
        else setStatus(data.valid ? "valid" : "invalid");
      } catch { setStatus("error"); }
    };
    void validate();
  }, []);

  const unsubscribe = async () => {
    try {
      if (!supabase || !token) { setStatus("error"); return; }
      const { error } = await supabase.functions.invoke("handle-email-unsubscribe", { body: { token } });
      if (error) throw error;
      setStatus("success");
    } catch { setStatus("error"); }
  };

  const message = status === "loading" ? copy.unsubscribe.checking : status === "already" ? copy.unsubscribe.already : status === "invalid" ? copy.unsubscribe.invalid : status === "success" ? copy.unsubscribe.success : status === "error" ? copy.unsubscribe.error : null;

  return <main className="flex min-h-screen items-center justify-center bg-[#0a1a29] p-6 text-white"><div className="w-full max-w-md rounded-2xl border border-white/10 bg-white/[.04] p-8 text-center shadow-2xl"><p className="font-display text-3xl font-semibold tracking-tight">PerX</p>{status === "valid" ? <div className="mt-7 space-y-5"><p className="text-base leading-relaxed text-white/70">{copy.unsubscribe.question}</p><button type="button" onClick={unsubscribe} className="rounded-full bg-[#f5a64a] px-5 py-3 text-sm font-semibold text-[#102537] transition hover:bg-[#ffd083]">{copy.unsubscribe.action}</button></div> : <p className={`mt-7 text-base leading-relaxed ${status === "error" || status === "invalid" ? "text-[#f5c379]" : "text-white/70"}`}>{message}</p>}<Link href={localePath(locale, "home")} className="mt-8 inline-block text-sm text-[#a8f1dc] underline-offset-4 hover:underline">{copy.unsubscribe.home}</Link></div></main>;
};

export default Unsubscribe;
