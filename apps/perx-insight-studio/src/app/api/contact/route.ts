import { NextResponse } from "next/server";
import { contactSchema, handleContact } from "@/lib/contact";

// Limite per istanza: frena i bot che martellano il form.
const WINDOW_MS = 10 * 60 * 1000;
const MAX_HITS = 5;
const hits = new Map<string, number[]>();

function rateLimited(key: string) {
  const now = Date.now();
  const recent = (hits.get(key) ?? []).filter((time) => now - time < WINDOW_MS);
  recent.push(now);
  if (hits.size > 5000) hits.clear();
  hits.set(key, recent);
  return recent.length > MAX_HITS;
}

export async function POST(request: Request) {
  const parsed = contactSchema.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return NextResponse.json({ ok: false }, { status: 400 });
  if (parsed.data.website) return NextResponse.json({ ok: true });

  const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ?? "unknown";
  if (rateLimited(`${ip}:${parsed.data.email}`)) return NextResponse.json({ ok: false }, { status: 429 });

  const accepted = await handleContact(parsed.data, {
    resendKey: process.env.RESEND_API_KEY,
    crmUrl: process.env.PYNK_CRM_CONTACT_URL,
  });
  return NextResponse.json({ ok: accepted }, { status: accepted ? 200 : 502 });
}
