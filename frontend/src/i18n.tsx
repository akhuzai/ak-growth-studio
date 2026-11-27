import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Lang = "en" | "ar";
const AR: Record<string, string> = {
  "Overview": "نظرة عامة", "Content": "المحتوى", "Community": "المجتمع", "Strategy": "الاستراتيجية", "System": "النظام",
  "Today": "اليوم", "Daily Command Center": "مركز القيادة اليومي", "Account Analytics": "تحليلات الحساب", "Viral Radar": "رادار الانتشار",
  "Reels Intelligence": "ذكاء الريلز", "Media Library": "مكتبة الوسائط", "Publish Next": "انشر التالي", "Video Editor": "محرر الفيديو",
  "Caption Studio": "استوديو الكابشن", "Content DNA": "حمض المحتوى", "Content Calendar": "تقويم المحتوى", "Trial Reels": "الريلز التجريبية",
  "Public Comment Center": "مركز التعليقات العامة", "Audience Intelligence": "ذكاء الجمهور", "Audience Requests": "طلبات الجمهور",
  "Brand Voice": "أسلوب الردود", "AI Chat": "المحادثة", "Trends": "الترندات", "Competitor Intelligence": "المنافسون",
  "Experiments": "التجارب", "Shooting Planner": "مخطط التصوير", "Sponsorships": "الرعايات", "Reports": "التقارير",
  "Autonomous Activity": "النشاط الذاتي", "Agent Management": "الوكلاء", "Account Health": "صحة الحساب",
  "Automation Settings": "إعدادات الأتمتة", "AI Costs": "تكاليف الذكاء", "Security": "الأمان", "Backup": "النسخ الاحتياطي",
  "Network Access": "الوصول الشبكي", "More": "المزيد", "Comments": "التعليقات", "Analytics": "التحليلات", "Library": "المكتبة",
  "AUTOPILOT": "الطيار الآلي", "ON": "تشغيل", "OFF": "إيقاف", "Sign out": "تسجيل خروج", "What should I do today?": "شنو أسوي اليوم؟",
  "Setup": "الإعداد", "Search": "بحث", "Refresh": "تحديث", "Save": "حفظ", "Needs you": "يحتاجك",
};
const Ctx = createContext<{ lang: Lang; t: (s: string) => string; setLang: (l: Lang) => void; theme: string; setTheme: (t: string) => void }>(null!);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(() => (localStorage.getItem("akgs.lang") as Lang) || "en");
  const [theme, setTheme] = useState<string>(() => localStorage.getItem("akgs.theme") || "dark");
  useEffect(() => {
    localStorage.setItem("akgs.lang", lang);
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);
  useEffect(() => {
    localStorage.setItem("akgs.theme", theme);
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const t = (s: string) => (lang === "ar" ? AR[s] || s : s);
  return <Ctx.Provider value={{ lang, t, setLang, theme, setTheme }}>{children}</Ctx.Provider>;
}
export const useI18n = () => useContext(Ctx);
