/* eslint-disable react-refresh/only-export-components -- App Router requires route metadata exports. */
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import App from "@/App";
import { isLocale, localePath } from "@/i18n/marketing";

export const metadata: Metadata = {
  alternates: {
    canonical: localePath("en", "journey"),
    languages: { it: localePath("it", "journey"), en: localePath("en", "journey") },
  },
};

export default async function EnglishJourney({
  params,
}: {
  params: Promise<{ locale: string }>;
}) {
  const { locale } = await params;
  if (locale !== "en" || !isLocale(locale)) notFound();

  return <App locale={locale} page="journey" />;
}
