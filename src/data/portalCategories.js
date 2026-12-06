
export const PORTAL_CATEGORIES = [
  {
    id: "orders",
    title: "ניהול הזמנות",
    subtitle: "קליטת הזמנות, ליקוט, בדיקה והעמסה",
    icon: "📦",
    color: "blue",
    keys: [
      "newOrder",
      "orders",
      "importOrdersExcel",
      "ForecastOrders",
      "startPicking",
      "endPicking",
      "check",
      "loading",
      "ScanLoading",
      "OrderStickers",
      "UpdateInvoice",
      "Pilot",
      "StartPickingForPicker"
    ]
  },
  {
    id: "warehouse",
    title: "תפעול מחסן",
    subtitle: "פתיחת יום, מדבקות ופריקת מכולות",
    icon: "🏭",
    color: "green",
    keys: [
      "DailyAreaScan",
      "ContainerUnloading",
    ]
  },
  {
    id: "tasks",
    title: "ניהול משימות ובקרה",
    subtitle: "משימות עובדים ומסכי ניהול",
    icon: "📋",
    color: "yellow",
    keys: [
      "TasksPortal",
      "dashboard",
      "DailyAreaScan",
    ]
  },
  {
    id: "customers",
    title: "לקוחות",
    subtitle: "פתיחת לקוחות וניהול לקוחות",
    icon: "👤",
    color: "green",
    keys: ["newCustomer"]
  },
  {
    id: "invoices",
    title: "חשבוניות וכספים",
    subtitle: "עדכון, סריקה וייבוא חשבוניות",
    icon: "🧾",
    color: "pink",
    keys: [
      
      "InvoiceScan",
      "activeInvoiceScaenario"
    ]
  },
  {
    id: "products",
    title: "מוצרים ומדבקות",
    subtitle: "הפקת סטיקרים ועיבוד תמונות",
    icon: "🏷️",
    color: "blue",
    keys: [
      "stickers",
      "OZstickers",
      "ComaxImageConverter",
      "ImagesToExcel"
    ]
  },
  {
    id: "employees",
    title: "עובדים ותקשורת",
    subtitle: "צ׳אט ודיווח נוכחות",
    icon: "💬",
    color: "yellow",
    keys: [
      "generalChat",
      "timeClock"
    ]
  },
  {
    id: "suppliers",
    title: "עוז והדר",
    subtitle: "דוחות ייצור וקבצי עוז והדר",
    icon: "📙",
    color: "pink",
    keys: [
      "activeScaenario",
      "ExportMissingFactoryReport",
      "OZstickers",
    ]
  }
];

export function buildPortalCategories(menu) {
  const assignedKeys = new Set();

  const groups = PORTAL_CATEGORIES.map((category) => {
    const items = category.keys.flatMap((key) => {
      const item = menu.find((entry) => entry.key === key);

      if (!item) return [];

      assignedKeys.add(key);
      return [item];
    });

    return { ...category, items };
  }).filter((category) => category.items.length > 0);

  const ungrouped = menu.filter(
    (item) => !assignedKeys.has(item.key)
  );

  if (ungrouped.length) {
    groups.push({
      id: "other",
      title: "פעולות נוספות",
      subtitle: "פעולות שטרם שויכו לקטגוריה",
      icon: "🧩",
      color: "blue",
      items: ungrouped
    });
  }

  return groups;
}
