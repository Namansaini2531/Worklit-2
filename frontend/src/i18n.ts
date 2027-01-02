import type { Language } from "./types";

export function tr(language: Language, en: string, hi: string, mr: string): string {
  if (language === "mr") return mr;
  if (language === "hi") return hi;
  return en;
}

export function pickPlanText(
  res: { plan_en: string; plan_hi: string; plan_mr?: string },
  language: Language
): string {
  if (language === "mr") return res.plan_mr || res.plan_hi || res.plan_en;
  if (language === "hi") return res.plan_hi || res.plan_en;
  return res.plan_en;
}

export function pickLogMessage(
  entry: { message_en: string; message_hi: string; message_mr?: string },
  language: Language
): string {
  if (language === "mr") return entry.message_mr || entry.message_hi || entry.message_en;
  if (language === "hi") return entry.message_hi || entry.message_en;
  return entry.message_en;
}

export function pickLocalizedMessage(
  res: { message_en: string; message_hi: string; message_mr?: string },
  language: Language
): string {
  if (language === "mr") return res.message_mr || res.message_hi || res.message_en;
  if (language === "hi") return res.message_hi || res.message_en;
  return res.message_en;
}
