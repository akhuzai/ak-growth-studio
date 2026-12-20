import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

type Lang = "en" | "ar";
// Arabic for the shell and the v3 pages. Strings with {n}/{a}/{p}/{d}/{s} keep the placeholder; numbers stay Western.
const AR: Record<string, string> = {
  // navigation
  "Overview": "نظرة عامة", "Comments": "الكومنتات", "Content": "المحتوى", "Plan & grow": "خطط وكبّر", "System": "النظام", "More tools": "أدوات أكثر",
  "Live": "مباشر", "Today": "اليوم", "Analytics": "التحليلات", "Inbox": "الكومنتات", "Brain": "الدماغ", "Brand voice": "أسلوب الردود",
  "Requests": "طلبات الجمهور", "Audience": "الجمهور", "Studio": "الاستوديو", "Reels": "الريلز", "Library": "المكتبة", "Captions": "الكابشن",
  "Trial reels": "ريلز تجريبية", "Viral radar": "رادار الانتشار", "Video doctor": "دكتور الفيديو", "Publish next": "انشر التالي",
  "Calendar": "التقويم", "Editor": "المحرر", "Content DNA": "بصمة المحتوى", "AI chat": "اسأل الذكاء", "Trends": "الترندات",
  "Competitors": "المنافسين", "Experiments": "التجارب", "Planner": "مخطط التصوير", "Sponsors": "الرعايات", "Reports": "التقارير",
  "Automation": "الأتمتة", "Account health": "صحة الحساب", "Activity": "النشاط", "AI costs": "تكلفة الذكاء", "Setup": "الإعداد",
  "Developer": "المطوّر", "Agents": "الوكلاء", "Security": "الأمان", "Backup": "النسخ الاحتياطي", "Network": "الشبكة", "More": "المزيد",
  "rings, speed, live log": "الدواير والسرعة والسجل", "what to do today": "شنو تسوي اليوم", "followers, reach, views": "المتابعين والوصول والمشاهدات",
  "public comments, replies, likes": "الكومنتات والردود واللايكات", "what it understands and learned, teach it": "شنو فهم وتعلّم، وعلّمه",
  "your examples and rules": "أمثلتك وقواعدك", "what the audience asks for": "شنو يطلب الجمهور", "hook, skip rate, watch time": "البداية ونسبة التخطي ومدة المشاهدة",
  "limits and switches": "الحدود والأزرار", "updates waiting for approval": "تحديثات تنتظر موافقتك",
  // shell
  "Search pages": "ابحث في الصفحات", "Go to a page or run an action": "روح لصفحة أو سوّ شي", "Nothing matches": "ما في شي مطابق",
  "Refresh everything now": "حدّث كل شي الحين", "ask Instagram for new posts, comments and numbers": "يطلب من انستقرام البوستات والكومنتات والأرقام الجديدة",
  "Autopilot": "الطيار الآلي", "On": "شغّال", "Off": "طافي", "Press again to turn on": "اضغط مرة ثانية للتشغيل",
  "Master switch for all actions on Instagram (emergency stop)": "الزر الرئيسي لكل شي يصير على انستقرام (إيقاف طوارئ)",
  "Notifications": "التنبيهات", "Sign out": "تسجيل خروج", "Open on your phone": "افتح من التلفون", "Theme": "الشكل", "Connected as": "متصل كـ",
  "not connected": "غير متصل", "Finish the one-time setup to start autonomous operation": "كمّل الإعداد مرة وحدة عشان يبدأ يشتغل بروحه",
  "Last update from Instagram": "آخر تحديث من انستقرام", "Asking Instagram…": "قاعد يطلب من انستقرام…", "Checking posts, comments and numbers…": "قاعد يفحص البوستات والكومنتات والأرقام…",
  "Still working in the background - pages update by themselves": "لا زال يشتغل، الصفحات بتتحدث بروحها", "Updated": "تم التحديث", "Updating…": "قاعد يحدّث…",
  "Comments checked": "فحص الكومنتات", "Likes and replies sent": "إرسال اللايكات والردود", "New posts checked": "فحص البوستات", "Post numbers": "أرقام البوستات",
  "Account numbers": "أرقام الحساب", "Last like": "آخر لايك", "Last reply": "آخر رد", "Last new comment": "آخر كومنت", "Waiting to send": "ينتظر الإرسال",
  "Done": "تم", "Failed": "ما صار", "Loading…": "يحمّل…", "OK": "سليم", "Refresh": "تحديث",
  // live
  "Everything the app is doing right now, updated twice a second from its own records.": "كل شي يسويه البرنامج الحين، يتحدث مرتين بالثانية.",
  "Refresh now": "رفرش الحين", "Checking now: {n} jobs": "قاعد يفحص: {n} مهام", "Likes": "اللايكات", "Replies": "الردود", "Like speed": "سرعة اللايكات",
  "done": "انعطى", "sent": "انرسل", "{n} left": "باقي {n}", "{p}% left": "باقي {p}%", "Waiting": "ينتظر", "Last hour": "آخر ساعة", "Time left": "الوقت المتبقي",
  "{n} min": "{n} دقيقة", "{n} h": "{n} ساعة", "{n} days": "{n} يوم", "{n} failed this hour": "{n} فشلت هالساعة", "per hour": "بالساعة", "limit {n}/h": "الحد {n} بالساعة",
  "of limit": "من الحد", "One like every": "لايك كل", "Daily cap": "حد اليوم", "Failed this hour": "فشلت هالساعة", "slowed after a block": "مبطّأ بعد بلوك",
  "smart pacing": "سرعة ذكية", "New comments 24h": "كومنتات جديدة 24 ساعة", "Likes sent 24h": "لايكات 24 ساعة", "Replies sent 24h": "ردود 24 ساعة",
  "Posts checked": "فحص البوستات", "Needs you": "تحتاجك", "App health": "صحة البرنامج", "checked {a}": "انفحص {a}", "last like {a}": "آخر لايك {a}",
  "last reply {a}": "آخر رد {a}", "checking now": "قاعد يفحص الحين", "since the last check": "من آخر فحص", "left for you to decide": "ينتظر قرارك",
  "{n} problems": "{n} مشاكل", "Account health check": "فحص صحة الحساب", "Newest comments": "أحدث الكومنتات", "Newest replies": "أحدث الردود",
  "Newest likes": "أحدث اللايكات", "No new comments yet": "ما في كومنتات جديدة", "No replies yet": "ما في ردود", "No likes yet": "ما في لايكات",
  "Live log": "السجل المباشر", "newest first": "الأحدث فوق", "Account pulse": "نبض الحساب", "Open the brain": "افتح الدماغ", "Comments in 24 h": "كومنتات 24 ساعة",
  "{n} new people today": "{n} ناس جدد اليوم", "Mood": "المزاج", "positive": "إيجابي", "negative": "سلبي", "neutral": "عادي", "mixed": "مختلط",
  "Many negative comments on one post": "كومنتات سلبية وايد على بوست واحد", "Automatic replies there are paused for now": "الردود التلقائية هناك واقفة مؤقتاً",
  "Busiest posts": "أكثر البوستات تفاعل", "taking off": "قاعد ينتشر", "{n}s ago": "قبل {n} ث", "{n}m ago": "قبل {n} د", "{n}h ago": "قبل {n} س",
  // inbox
  "Public comments only. Direct Messages are never read, sent or stored.": "الكومنتات العامة بس. الرسائل الخاصة ما تنقرا ولا تنرسل ولا تنحفظ.",
  "Hide controls": "اخفِ الأزرار", "Show controls": "اظهر الأزرار", "Received 24h": "وصل 24 ساعة", "Liked 24h": "لايك 24 ساعة", "Replied 24h": "رد 24 ساعة",
  "Queued": "بالطابور", "All": "الكل", "New": "جديد", "Needs me": "تحتاجني", "Questions": "أسئلة", "Business": "شغل", "Auto-replied": "رد تلقائي",
  "Auto-liked": "لايك تلقائي", "Drafts": "مسودات", "Positive": "إيجابي", "Negative": "سلبي", "Spam": "سبام", "Old (learning only)": "قديم (للتعلم بس)",
  "Search these comments": "ابحث في الكومنتات", "No comments in this view.": "ما في كومنتات هني.", "old, learning only": "قديم، للتعلم بس",
  "reply": "رد", "like": "لايك", "needs you": "يحتاجك", "Pick a comment to see how the brain read it.": "اختار كومنت عشان تشوف شلون فهمه الدماغ.",
  "Public comment": "كومنت عام", "unknown": "غير معروف", "risk": "خطر", "On the post": "على البوست", "Open on Instagram": "افتح بانستقرام",
  "How the brain read it": "شلون فهمه الدماغ", "Self-check": "المراجعة", "post": "ينشر", "rewrite": "يعيد الكتابة", "like only": "لايك بس", "rewritten": "انكتب من جديد",
  "This comment was handled before the brain existed. New comments show every step here.": "هالكومنت انعالج قبل الدماغ. الكومنتات الجديدة تبين كل خطوة هني.",
  "Who is this": "منو هذا", "Profile": "ملفه", "Earlier comments": "كومنتات سابقة", "On posts": "على بوستات", "First seen": "أول مرة", "Last seen": "آخر مرة",
  "Replies they already got": "ردود وصلته قبل", "This post right now": "البوست الحين", "People keep asking about": "الناس يسألون عن", "open": "مفتوح",
  "replies paused on this post": "الردود واقفة على هالبوست", "Reply in public": "رد عام", "Write a public reply…": "اكتب رد عام…", "Post reply": "انشر الرد",
  "Like": "لايك", "Unlike": "شيل اللايك", "Cancel pending": "ألغِ المنتظر", "Mark handled": "خلاص انحل",
  "Editing the draft and posting it teaches your style. Private messages are not possible in this app.": "تعديل المسودة ونشرها يعلّمه أسلوبك. الرسائل الخاصة مو موجودة بالبرنامج.",
  "Teach a better reply": "علّمه رد أحسن", "How you would say it": "شلون بتقوله أنت", "Optional note, e.g. never say bro to brands": "ملاحظة اختيارية، مثلاً لا تقول bro للشركات",
  "Save correction": "احفظ التصحيح", "What happened": "شنو صار", "No actions yet": "ما صار شي للحين", "Reply on Instagram": "الرد على انستقرام", "Raw evidence": "البيانات الخام",
  "Autonomous comments": "الكومنتات التلقائية", "Automatic likes": "لايكات تلقائية", "Automatic replies": "ردود تلقائية", "Reply to every comment": "رد على كل كومنت",
  "Follow-up replies": "ردود المتابعة", "Hide obvious spam": "اخفِ السبام الواضح", "Reply to emoji comments": "رد على الإيموجي", "Reply to GIF comments": "رد على الجيف",
  "Reply to spam (never scams)": "رد على السبام (مو النصب)", "Autopilot is off: nothing is sent": "الطيار الآلي طافي: ما ينرسل شي",
  "Catch up on old comments": "رجّع للكومنتات القديمة", "Last 48 hours": "آخر يومين", "Last 7 days": "آخر أسبوع", "Last 30 days": "آخر شهر", "All old posts": "كل البوستات القديمة",
  "Check how many": "شوف كم", "{n} comments queued": "{n} كومنت انضاف للطابور", "Start: like and reply to {n}": "ابدأ: لايك ورد على {n}",
  "Nothing left: every comment was already liked, replied to or decided on": "ما باقي شي: كل كومنت عليه لايك أو رد أو انقرر عليه",
  "Hourly and daily limits still apply.": "حدود الساعة واليوم تبقى.", "Likes and replies to comments that got none. Comments you already answered are skipped.": "لايكات وردود للكومنتات اللي ما وصلها شي. اللي رديت عليه ينترك.",
  "Like scan": "فحص اللايكات", "Last 2 days": "آخر يومين", "Last month": "آخر شهر", "All posts": "كل البوستات", "Scan posts": "افحص البوستات",
  "Like {n} comments": "سوّ لايك لـ {n} كومنت", "Every comment in this period already has a like": "كل الكومنتات بهالفترة عليها لايك",
  "Smart pacing spreads the likes over the hour.": "السرعة الذكية توزع اللايكات على الساعة.", "Likes every comment of the period that has no like yet. Spam and negative comments are skipped.": "يسوي لايك لكل كومنت بالفترة ما عليه لايك. السبام والسلبي ينترك.",
  "new": "جديد", "old": "قديم", "replies": "ردود", "likes": "لايكات", "limit": "الحد", "day": "يوم", "Cancel old replies": "ألغِ الردود القديمة",
  "Press again: cancel {n} old replies (likes stay)": "اضغط مرة ثانية: يلغي {n} رد قديم (اللايكات تبقى)",
  // brain
  "What the app understands about your account and your comments, what it has learned, and where it needs you.": "شنو يفهم البرنامج عن حسابك وكومنتاتك، وشنو تعلّم، ووين يحتاجك.",
  "Learn now": "تعلّم الحين", "Learning pass started": "بدأ التعلّم", "Waiting to be taught": "ينتظر تعلّمه", "{n} topics": "{n} مواضيع", "Lessons to approve": "دروس تنتظر موافقتك",
  "Rules in use": "القواعد المستخدمة", "Replies liked back": "ردود انحط عليها لايك", "last {d} days": "آخر {d} يوم", "Like speed now": "سرعة اللايكات الحين", "one every {s}s": "واحد كل {s} ث",
  "Think before replying": "يفكر قبل لا يرد", "Reads who is talking, the post right now, the whole account and your approved rules before each reply.": "يقرأ منو يكتب، والبوست الحين، والحساب كله، وقواعدك قبل كل رد.",
  "Self-check every written reply": "يراجع كل رد مكتوب", "A second careful read before posting: does it answer, is it generic, does it invent anything.": "قراءة ثانية قبل النشر: يجاوب؟ عام؟ يألف شي؟",
  "Smart like pacing": "سرعة لايكات ذكية", "Spreads likes over the hour instead of bursts, slows down after an Instagram block and speeds up again on clean days.": "يوزع اللايكات على الساعة بدل دفعة وحدة، يبطّئ بعد البلوك ويرجع يسرع بالأيام النظيفة.",
  "Pause replies during a pile-on": "وقّف الردود وقت الهجوم", "Many negative comments on one post: no automatic replies there for 6 hours, and you get a notification.": "كومنتات سلبية وايد على بوست: ما في ردود تلقائية هناك 6 ساعات ويوصلك تنبيه.",
  "Teach me": "علّمني", "Lessons": "الدروس", "What works": "شنو ينفع", "People": "الناس", "Posts": "البوستات",
  "Nothing to teach right now. When people ask something the brain does not know (the car, the camera, the place), it shows up here.": "ما في شي تعلّمه الحين. لما الناس يسألون عن شي ما يعرفه الدماغ (السيارة، الكاميرا، المكان) يطلع هني.",
  "{n} asked": "سأل {n}", "for this post only": "لهالبوست بس", "Post": "بوست", "The answer, e.g. Insta360 X5": "الجواب، مثلاً Insta360 X5", "The answer, e.g. Porsche 911 GT3 RS": "الجواب، مثلاً Porsche 911 GT3 RS",
  "The answer, e.g. Bahrain International Circuit": "الجواب، مثلاً حلبة البحرين الدولية", "The answer, e.g. suction mount on the door": "الجواب، مثلاً ماونت شفط على الباب",
  "The answer, e.g. CapCut": "الجواب، مثلاً CapCut", "The answer, e.g. 9.8 s quarter mile": "الجواب، مثلاً 9.8 ثانية ربع ميل", "Your answer": "جوابك", "Teach": "علّمه",
  "Saved. {n} comments will be answered again.": "انحفظ. بيرد على {n} كومنت من جديد.", "Add your own rule": "ضيف قاعدتك", "e.g. Never promise a part 2 date": "مثلاً لا تعطي موعد للجزء الثاني",
  "Add rule": "ضيف القاعدة", "Your rules are used in every reply from now on.": "قواعدك تنستخدم بكل رد من الحين.", "Waiting for your approval": "تنتظر موافقتك",
  "Lessons the brain drew from your corrections and from replies you deleted. Nothing is used until you approve it.": "دروس طلعها الدماغ من تصحيحاتك ومن الردود اللي مسحتها. ما ينستخدم شي إلا بموافقتك.",
  "No new lessons. They appear after you correct or delete a few replies.": "ما في دروس جديدة. تطلع بعد ما تصحح أو تمسح كم رد.", "Why": "ليش", "Approve": "وافق", "Reject": "ارفض",
  "Every reply follows these.": "كل رد يمشي عليها.", "No rules yet.": "ما في قواعد للحين.", "yours": "مالك", "learned": "متعلّمة", "Stop using": "وقّفها", "Rejected": "مرفوضة", "Use it": "استخدمها",
  "Automatic replies ({d} days)": "ردود تلقائية ({d} يوم)", "Liked back": "انحط عليها لايك", "of {n} with like data": "من {n} فيها بيانات لايك", "They wrote back": "ردوا عليك",
  "You deleted": "مسحتها أنت", "Which reply style people answer best": "أي أسلوب رد يتفاعل معه الناس أكثر", "measured, not guessed": "محسوب، مو تخمين",
  "No automatic replies in this period yet.": "ما في ردود تلقائية بهالفترة.", "best": "الأفضل", "liked back": "انحط لايك", "deleted": "انمسحت",
  "Needs {n} more replies with like data before it is compared": "يحتاج {n} رد زيادة فيها بيانات لايك قبل المقارنة",
  "Liked back means your reply got a like. Counted from the likes Instagram reports on your replies; replies posted before this version have no like data yet.": "انحط لايك يعني ردك جاه لايك. محسوب من لايكات انستقرام على ردودك؛ الردود قبل هالنسخة ما فيها بيانات لايك.",
  "of automatic replies, last {d} days": "من الردود التلقائية، آخر {d} يوم", "wrote back": "ردوا", "Which reply style people answer most": "أي أسلوب رد يرد عليه الناس أكثر",
  "Needs {n} more replies before it is compared": "يحتاج {n} رد زيادة قبل المقارنة",
  "Wrote back means the person answered your reply in the same thread. Liked back means your reply got a like.": "ردوا يعني الشخص رد على ردك بنفس الثريد. انحط لايك يعني ردك جاه لايك.",
  "Instagram reports 0 likes on all {n} replies read so far: either people do not like replies, or Instagram does not report likes on them. Until that changes, the brain only learns from who wrote back.": "انستقرام يعطي صفر لايك على كل الـ {n} رد اللي انقرت للحين: يا الناس ما يحطون لايك على الردود، يا انستقرام ما يبلّغ عنها. لين يتغير هالشي، الدماغ يتعلم بس من اللي ردوا.",
  "Likes stopped by the like guard": "حارس اللايكات وقّف اللايكات", "ago": "قبل", "Queued likes are kept.": "اللايكات اللي بالطابور باقية.",
  "Press again to resume likes": "اضغط مرة ثانية لتشغيل اللايكات", "Resume likes": "شغّل اللايكات", "Like guard is off": "حارس اللايكات طافي",
  "likes are landing": "اللايكات توصل", "stopped - press Resume likes": "واقف - اضغط شغّل اللايكات", "likes are NOT landing": "اللايكات ما توصل", "checked, see note": "انفحص، شوف الملاحظة", "waiting for the first check": "ينتظر أول فحص",
  "Like guard: every {n} likes": "حارس اللايكات: كل {n} لايك", "Check now": "افحص الحين", "{n} since": "{n} من بعده", "stopped": "واقف",
  "Emoji only": "إيموجي بس", "Short text": "كلام قصير", "Asks back": "يسأل بالمقابل", "Longer text": "كلام أطول",
  "first time": "أول مرة", "returning": "راجع", "regular": "دايم", "superfan": "معجب كبير", "{n} public comments": "{n} كومنت عام", "Their comments": "كومنتاته",
  "Only public comments on your posts. Direct Messages are never read.": "الكومنتات العامة على بوستاتك بس. الرسائل الخاصة ما تنقرا.",
  "camera": "الكاميرا", "car": "السيارة", "location": "المكان", "mount": "الماونت", "editing": "المونتاج", "race": "السباق",
  "price": "السعر", "booking": "الحجز", "safety": "السلامة", "other": "غيره",
  "All time": "كل الوقت", "comments": "كومنت", "in 24 h": "بـ 24 ساعة", "views": "مشاهدة", "skip rate": "نسبة التخطي",
};
const Ctx = createContext<{ lang: Lang; t: (s: string) => string; setLang: (l: Lang) => void; theme: string; setTheme: (t: string) => void }>(null!);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLang] = useState<Lang>(() => { try { return (localStorage.getItem("akgs.lang") as Lang) || "en"; } catch { return "en"; } });
  const [theme, setTheme] = useState<string>(() => { try { return localStorage.getItem("akgs.theme") || "dark"; } catch { return "dark"; } });
  useEffect(() => {
    try { localStorage.setItem("akgs.lang", lang); } catch { /* storage may be off */ }
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  }, [lang]);
  useEffect(() => {
    try { localStorage.setItem("akgs.theme", theme); } catch { /* storage may be off */ }
    document.documentElement.dataset.theme = theme;
  }, [theme]);
  const t = useCallback((s: string) => (lang === "ar" ? AR[s] || s : s), [lang]);
  return <Ctx.Provider value={{ lang, t, setLang, theme, setTheme }}>{children}</Ctx.Provider>;
}
export const useI18n = () => useContext(Ctx);
