import { LINKS } from "./links";
const warehouse = [
  { key:"startPicking", title:"תחילת ליקוט", subtitle:"פתיחת תהליך ליקוט להזמנה", icon:"🟢", color:"green", url:LINKS.startPicking },
  { key:"endPicking", title:"סיום ליקוט", subtitle:"עדכון סיום ליקוט", icon:"✅", color:"blue", url:LINKS.endPicking },
  {key:"check", title:"בדיקת הזמנה", subtitle:"עדכון בדיקת הזמנה", icon:"✅", color:"yellow", url:LINKS.check},
  { key:"loading", title:"העמסה", subtitle:"עדכון העמסת הזמנה", icon:"🚚", color:"pink", url:LINKS.loading },
  { key:"orders", title:"כל ההזמנות", subtitle:"תצוגת הזמנות מהמערכת", icon:"📦", color:"green", url:LINKS.allOrders },
  
  {key:"OrderStickers",title: "הדפסת מדבקות",subtitle:"",icon: "📰",color:"blue"},
  {
  key: "generalChat",
  title: "צ׳אט עובדים",
  subtitle: "התכתבות כללית בין עובדי החברה",
  icon: "💬",
  color:"yellow"
},
{key: "UpdateInvoice",
  title: "עדכון חשבונית",
  subtitle: "",
  icon: "📄",
  color:"pink"},
  {key: "timeClock",
  title: "עדכון כניסה ויציאה",
  subtitle: "",
  icon: "✅",
  color:"green"},
  {key: "ScanLoading",
  title: "העמסה בסריקה",
  subtitle: "",
  icon: "🏁",
  color:"blue"},
  
 {key: "ForecastOrders",
  title: "תצוגת הזמנות בצפי",
  subtitle: "",
  icon: "📦",
  color:"yellow"},
  {key: "DailyAreaScan",
  title: "פתיחת יום",
  subtitle: "",
  icon: "🖼️",
  color:"pink"},
   {key: "ContainerUnloading",
  title: "פריקת מכולות",
  subtitle: "",
  icon: "🚢",
  color:"green"},
   {key: "TasksPortal",
  title: "מנהל המשימות",
  subtitle: "",
  icon: "📋",
  color:"blue"}
  
 
  
];
const picker = [
  { key:"StartPickingForPicker", title:"תחילת ליקוט", subtitle:"פתיחת תהליך ליקוט להזמנה", icon:"🟢", color:"green", url:LINKS.startPicking },
  { key:"endPicking", title:"סיום ליקוט", subtitle:"עדכון סיום ליקוט", icon:"✅", color:"blue", url:LINKS.endPicking },
  {key:"check", title:"בדיקת הזמנה", subtitle:"עדכון בדיקת הזמנה", icon:"✅", color:"yellow", url:LINKS.check},
  { key:"loading", title:"העמסה", subtitle:"עדכון העמסת הזמנה", icon:"🚚", color:"pink", url:LINKS.loading },
 
  
  {key:"OrderStickers",title: "הדפסת מדבקות",subtitle:"",icon: "📰",color:"blue"},
  {
  key: "generalChat",
  title: "צ׳אט עובדים",
  subtitle: "התכתבות כללית בין עובדי החברה",
  icon: "💬",
  color:"yellow"
},
{key: "UpdateInvoice",
  title: "עדכון חשבונית",
  subtitle: "",
  icon: "📄",
  color:"pink"},
  {key: "timeClock",
  title: "עדכון כניסה ויציאה",
  subtitle: "",
  icon: "✅",
  color:"green"},
  {key: "ScanLoading",
  title: "העמסה בסריקה",
  subtitle: "",
  icon: "🏁",
  color:"blue"},
  

  {key: "DailyAreaScan",
  title: "פתיחת יום",
  subtitle: "",
  icon: "🖼️",
  color:"pink"},
   {key: "ContainerUnloading",
  title: "פריקת מכולות",
  subtitle: "",
  icon: "🚢",
  color:"green"},
   {key: "TasksPortal",
  title: "מנהל המשימות",
  subtitle: "",
  icon: "📋",
  color:"blue"}
  
 
  
];
const office = [
  { key:"newCustomer", title:"לקוח חדש", subtitle:"פתיחת לקוח חדש", icon:"👤", color:"green", url:LINKS.newCustomer },
  { key:"newOrder", title:"קליטת הזמנה", subtitle:"יצירת הזמנה חדשה", icon:"🧾", color:"blue", url:LINKS.newOrder },
  { key:"orders", title:"הזמנות", subtitle:"כל ההזמנות במערכת", icon:"📋", color:"yellow", url:LINKS.allOrders },
  { key:"dashboard", title:"דשבורד משרד", subtitle:"תצוגת ניהול משרד", icon:"📊", color:"purple", url:LINKS.officeDashboard },
  {
    key: "importOrdersExcel",
    title: "קליטת הזמנות מאקסל",
    subtitle: "העלאת קובץ הזמנות",
    icon: "📊",
   color: "pink",
  },
  {
  key: "generalChat",
  title: "צ׳אט עובדים",
  subtitle: "התכתבות כללית בין עובדי החברה",
  icon: "💬",
  color:"yellow"
},
{key: "UpdateInvoice",
  title: "עדכון חשבונית",
  subtitle: "",
  icon: "📄",
  color:"pink"},
  {key:"activeInvoiceScaenario",title:"הורדת חשבוניות מהמייל",subtitle:"", icon: "📩",color:"yellow", url:LINKS.active_invoices_scenario},
  {key: "TasksPortal",
  title: "מנהל המשימות",
  subtitle: "",
  icon: "📋",
  color:"blue"}
  
];
const admin=[
    { key:"newCustomer", title:"לקוח חדש", subtitle:"פתיחת לקוח חדש", icon:"👤", color:"green", url:LINKS.newCustomer },
  { key:"newOrder", title:"קליטת הזמנה", subtitle:"יצירת הזמנה חדשה", icon:"🧾", color:"blue", url:LINKS.newOrder },
  { key:"orders", title:"הזמנות", subtitle:"כל ההזמנות במערכת", icon:"📋", color:"yellow", url:LINKS.allOrders },
  {
    key: "importOrdersExcel",
    title: "קליטת הזמנות מאקסל",
    subtitle: "העלאת קובץ הזמנות",
    icon: "📊",
    color: "pink",
  },
   { key:"startPicking", title:"תחילת ליקוט", subtitle:"פתיחת תהליך ליקוט להזמנה", icon:"🟢", color:"green", url:LINKS.startPicking },
  { key:"endPicking", title:"סיום ליקוט", subtitle:"עדכון סיום ליקוט", icon:"✅", color:"blue", url:LINKS.endPicking },
  {key:"check", title:"בדיקת הזמנה", subtitle:"עדכון בדיקת הזמנה", icon:"✅", color:"yellow", url:LINKS.check},
  { key:"loading", title:"העמסה", subtitle:"עדכון העמסת הזמנה", icon:"🚚", color:"pink", url:LINKS.loading },
  {key:"stickers",title:"יצירת סטיקרים צעצועים",subtitle:"", icon: "🧸",color:"green"},
  {key:"OZstickers",title:"יצירת סטיקרים לעוז והדר",subtitle:"", icon: "📖",color:"blue"},
  {
  key: "generalChat",
  title: "צ׳אט עובדים",
  subtitle: "התכתבות כללית בין עובדי החברה",
  icon: "💬",
  color:"yellow"
},
{key: "UpdateInvoice",
  title: "עדכון חשבונית",
  subtitle: "",
  icon: "📄",
  color:"pink"},
    {key: "ScanLoading",
  title: "העמסה בסריקה",
  subtitle: "",
  icon: "🏁",
  color:"green"},
   {key:"activeInvoiceScaenario",title:"הורדת חשבוניות מהמייל",subtitle:"", icon: "📩",color:"blue", url:LINKS.active_invoices_scenario},
   {key:"InvoiceScan",title:"יצירת חשבונית בסריקה",subtitle:"", icon: "📄",color:"yellow"},
    {key: "TasksPortal",
  title: "מנהל המשימות",
  subtitle: "",
  icon: "📋",
  color:"pink"},
   {key: "Pilot",
  title: "ניסיון",
  subtitle: "",
  icon: "📋",
  color:"pink"}
 
];
const other=[
  

  {key:"stickers",title:"יצירת סטיקרים צעצועים",subtitle:"", icon: "🧸",color:"pink"},
  {key:"OZstickers",title:"יצירת סטיקרים לעוז והדר",subtitle:"", icon: "📖",color:"blue"},
  {key:"activeScaenario",title:"הורדת מיילים עוז והדר",subtitle:"", icon: "📩",color:"yellow", url:LINKS.active_scenario},
  {key:"ExportMissingFactoryReport",title:"ייצוא דוח ניתוח חוסרים עוז והדר",subtitle:"", icon: "📙",color:"pink"},

  {key:"ComaxImageConverter",title:"כיווץ תמונות לקומקס",subtitle:"", icon: "🖼️",color:"blue"},
  {key:"ImagesToExcel",title:"יצירת קובץ תמונות",subtitle:"", icon: "🖼️",color:"green"},
  {key: "TasksPortal",
  title: "מנהל המשימות",
  subtitle: "",
  icon: "📋",
  color:"blue"}
  

 
];
export function getMenu(role) {
  if (role === "warehouse") return warehouse;
  if (role === "office") return office;
  if (role === "admin") return admin;
  if (role === "other") return other;
  if (role === "picker") return picker;
  return [...office, ...warehouse.filter(w => !office.find(o => o.key === w.key))];
}
