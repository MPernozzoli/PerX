/* eslint-disable react-refresh/only-export-components -- App Router requires route metadata exports. */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import App from "@/App";
import { isLocale } from "@/i18n/marketing";

export const metadata: Metadata = { robots: { index: false } };

export default async function UnsubscribePage({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (!isLocale(locale)) notFound();

  return <App locale={locale} page="unsubscribe" />;
}
