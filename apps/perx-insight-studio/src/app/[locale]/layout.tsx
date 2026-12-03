/* eslint-disable react-refresh/only-export-components -- App Router requires route metadata exports. */
import type { Metadata } from "next";
import type { ReactNode } from "react";
import "../../index.css";
import { getMarketingCopy, isLocale, locales } from "@/i18n/marketing";

export async function generateStaticParams() {
  return locales.map((locale) => ({ locale }));
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ locale: string }>;
}): Promise<Metadata> {
  const { locale: localeParam } = await params;
  const locale = isLocale(localeParam) ? localeParam : "it";
  const copy = getMarketingCopy(locale);

  return {
    metadataBase: new URL("https://perx.it"),
    title: copy.metadata.title,
    description: copy.metadata.description,
  };
}

export default async function LocaleLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ locale: string }>;
}) {
  const { locale: localeParam } = await params;
  const locale = isLocale(localeParam) ? localeParam : "it";

  return (
    <html lang={locale} data-scroll-behavior="smooth">
      <body>{children}</body>
    </html>
  );
}
