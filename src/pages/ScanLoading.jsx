/*import { useEffect, useRef, useState } from "react";
import { BrowserMultiFormatReader } from "@zxing/browser";

import {
  BarcodeFormat,
  DecodeHintType
} from "@zxing/library";

const API_URL = import.meta.env.VITE_API_URL;

export default function ScanLoading({ user, onClose, }) {
  const videoRef = useRef(null);
  const controlsRef = useRef(null);
  const scanInProgressRef = useRef(false);

  const [cameraOpen, setCameraOpen] = useState(false);
  const [invoiceNumber, setinvoiceNumber] = useState("");
  const [cameraInvoiceOpen, setCameraInvoiceOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  const [manualOrder, setManualOrder] = useState("");
  const [lastScan, setLastScan] = useState(null);
  const [message, setMessage] = useState("");
  const [
  finishPreviewOpen,
  setFinishPreviewOpen
 ] = useState(false);

const [
  finishPreviewOrders,
  setFinishPreviewOrders
 ] = useState([]);

const [
  finishPreviewLoading,
  setFinishPreviewLoading
] = useState(false);

  const [summary, setSummary] = useState({
    expected: 0,
    loaded: 0,
    remaining: 0,
  });
  const [torchAvailable, setTorchAvailable] =
  useState(false);

  const [torchOn, setTorchOn] =
  useState(false);
  const [orders, setOrders] = useState([]);
  const [finishing, setFinishing] = useState(false);
  const [loadingFinished, setLoadingFinished] = useState(false);
  // ==========================================
// נתוני סיכום סיום העמסה
// ==========================================

// הזמנות שהושלמו לגמרי
const completedOrdersCount = orders.filter((order) => {
  const expected = Number(order.expected || 0);
  const loaded = Number(order.loaded || 0);

  return expected > 0 && loaded >= expected;
}).length;

const [
  startLoadingOpen,
  setStartLoadingOpen
] = useState(false);

const [
  truckNumber,
  setTruckNumber
] = useState("");

const [
  startingLoading,
  setStartingLoading
] = useState(false);

const [
  checkingLoading,
  setCheckingLoading
] = useState(true);
// הזמנות שעדיין חסר להעמיס
const remainingOrdersCount = orders.reduce(
  (total, order) => {
    const expected = Number(
      order.expected || 0
    );

    const loaded = Number(
      order.loaded || 0
    );

    const remaining = Math.max(
      expected - loaded,
      0
    );

    return total + remaining;
  },
  0
);


// האם קיימת לפחות חריגה אחת בהעמסה
const hasLoadingExceptions =
  finishPreviewOrders.some(
    (order) => order.has_exception
  );


// סטטוס כללי של ההעמסה
let loadingStatusText = "העמסה תקינה";
let loadingStatusClass = "ok";

if (hasLoadingExceptions) {
  loadingStatusText = "יש חריגות בהעמסה";
  loadingStatusClass = "error";
} else if (remainingOrdersCount > 0) {
  loadingStatusText = "נותרו הזמנות להעמסה";
  loadingStatusClass = "warning";
}

  useEffect(() => {
    loadSummary();
    checkCurrentLoading();

    return () => {
      stopCamera();
    };
  }, []);

  // =====================================================
  // סיכום ההעמסה
  // =====================================================
//בדיקה אם קיימת העמסה פתוחה 
async function checkCurrentLoading() {
  setCheckingLoading(true);

  try {
    const response = await fetch(
      `${API_URL}/api/loading/current`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "לא ניתן לבדוק את מצב ההעמסה"
      );
    }

    if (data.open) {
      setStartLoadingOpen(false);
    } else {
      setStartLoadingOpen(true);
    }

  } catch (error) {
    console.error(
      "Check loading error:",
      error
    );

    setMessage(
      "לא ניתן לבדוק אם קיימת העמסה פתוחה"
    );

  } finally {
    setCheckingLoading(false);
  }
}
//פתיחת העמסה
async function confirmStartLoading() {
  const value = truckNumber.trim();

  if (!value) {
    setMessage(
      "יש להזין מספר משאית"
    );
    return;
  }

  if (startingLoading) {
    return;
  }

  setStartingLoading(true);
  setMessage("");

  try {
    const response = await fetch(
      `${API_URL}/api/loading/start`,
      {
        method: "POST",

        headers: {
          "Content-Type":
            "application/json",
        },

        body: JSON.stringify({
          worker_id: user.id,
          truck_number: value,
        }),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "לא ניתן לפתוח העמסה"
      );
    }

    setStartLoadingOpen(false);
    setTruckNumber("");

    await loadSummary();

  } catch (error) {
    console.error(
      "Start loading error:",
      error
    );

    setMessage(
      error.message ||
      "לא ניתן לפתוח את ההעמסה"
    );

  } finally {
    setStartingLoading(false);
  }
}
  async function loadSummary() {
    try {
      const response = await fetch(
        `${API_URL}/api/loading/summary`
      );

      const data = await response.json();

      if (data.success) {
        setSummary(data.summary);
        setOrders(data.orders || []);
      }
      return data; 
    } catch (error) {
      console.error("Summary error:", error);
    }
  }

  // =====================================================
  // עצירת מצלמה
  // =====================================================

  function stopCamera() {
    try {
      controlsRef.current?.stop();

      if (videoRef.current?.srcObject) {
        const tracks =
          videoRef.current.srcObject.getTracks();

        tracks.forEach((track) =>
          track.stop()
        );

        videoRef.current.srcObject = null;
      }
    } catch (error) {
      console.error(error);
    }

    controlsRef.current = null;
    setCameraOpen(false);
    
  }

  //סיום העמסה
  async function finishLoading() {
  if (finishing) {
    return;
  }

  setFinishing(true);
  setMessage("");

  try {
    // מביאים מצב עדכני ממש עכשיו
    const current = await loadSummary();

    if (!current?.success) {
      setMessage(
        "לא ניתן לקבל את מצב ההעמסה"
      );
      return;
    }

    const currentOrders =
      current.orders || [];

    // כל הזמנה שבה הצפי לא תואם למה שהועמס
    const gaps = currentOrders.filter(
      (order) =>
        Number(order.loaded || 0) !==
        Number(order.expected || 0)
    );

    let notes = null;

    // =========================
    // יש פערים
    // =========================

    if (gaps.length > 0) {
      const gapText = gaps
        .map((order) => {
          const expected =
            Number(order.expected || 0);

          const loaded =
            Number(order.loaded || 0);

          const difference =
            loaded - expected;

          let status = "";

          if (difference < 0) {
            status =
              `חסרים ${Math.abs(difference)} משטחים`;
          } else {
            status =
              `עודף ${difference} משטחים`;
          }

          return (
            `הזמנה ${order.order_number}\n` +
            `צפי: ${expected} | ` +
            `הועמסו: ${loaded}\n` +
            `${status}`
          );
        })
        .join("\n\n");

      const confirmed =
        window.confirm(
          `קיימים פערים בהעמסה:\n\n` +
          `${gapText}\n\n` +
          `האם לסיים את ההעמסה בכל זאת?`
        );

      if (!confirmed) {
        return;
      }

      notes = window.prompt(
        "ניתן להוסיף הערה לסיום ההעמסה:"
      );
    }

    // =========================
    // אין פערים
    // =========================

    if (gaps.length === 0) {
      const confirmed =
        window.confirm(
          "כל המשטחים הועמסו בהתאם לצפי.\n\n" +
          "האם לסיים את ההעמסה?"
        );

      if (!confirmed) {
        return;
      }
    }

    // =========================
    // סגירת ההעמסה בשרת
    // =========================

    const response = await fetch(
      `${API_URL}/api/loading/finish`,
      {
        method: "POST",

        headers: {
          "Content-Type":
            "application/json",
        },

        body: JSON.stringify({
          worker_id: user.id,
          notes: notes || null,
        }),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "שגיאה בסיום ההעמסה"
      );
    }

    if (data.success) {
      setLoadingFinished(true);

      setMessage(
        data.message ||
        "העמסה נסגרה בהצלחה"
      );

      setLastScan(null);
    }

  } catch (error) {
    console.error(
      "Finish loading error:",
      error
    );

    setMessage(
      error.message ||
      "לא ניתן לסיים את ההעמסה"
    );

  } finally {
    setFinishing(false);
  }
}
 async function openFinishPreview() {
  if (finishPreviewLoading) {
    return;
  }

  setFinishPreviewLoading(true);

  try {
    const response = await fetch(
      `${API_URL}/api/loading/finish-preview`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "שגיאה בטעינת סיכום ההעמסה"
      );
    }

    setFinishPreviewOrders(
      data.orders || []
    );

    setFinishPreviewOpen(true);

  } catch (error) {
    console.error(error);

    setMessage(
      error.message ||
      "לא ניתן לקבל את סיכום ההעמסה"
    );

  } finally {
    setFinishPreviewLoading(false);
  }
}
  // =====================================================
  // פתיחת מצלמה לסריקה אחת בלבד
  // =====================================================
async function improveInvoiceCamera(videoElement) {
  try {
    const stream =
      videoElement?.srcObject;

    if (!stream) {
      return;
    }

    const track =
      stream.getVideoTracks()[0];

    if (!track) {
      return;
    }

    const capabilities =
      track.getCapabilities?.() || {};

    console.log(
      "Invoice camera capabilities:",
      capabilities
    );

    const advanced = [];

    if (
      capabilities.focusMode &&
      capabilities.focusMode.includes(
        "continuous"
      )
    ) {
      advanced.push({
        focusMode: "continuous",
      });
    }

    if (advanced.length > 0) {
      await track.applyConstraints({
        advanced,
      });
    }

  } catch (error) {
    console.error(
      "Invoice camera enhancement error:",
      error
    );
  }
}
  async function improveCamera(videoElement) {
  try {
    const stream = videoElement?.srcObject;

    if (!stream) {
      console.log("No camera stream");
      return;
    }

    const track = stream
      .getVideoTracks()[0];

    if (!track) {
      console.log("No video track");
      return;
    }

    const capabilities =
      track.getCapabilities?.() || {};

    console.log(
      "Camera capabilities:",
      capabilities
    );

    const advanced = [];

    // =========================
    // פוקוס רציף
    // =========================

    if (
      capabilities.focusMode &&
      capabilities.focusMode.includes(
        "continuous"
      )
    ) {
      advanced.push({
        focusMode: "continuous",
      });
    }

    // =========================
    // זום
    // =========================

    if (
      capabilities.zoom &&
      typeof capabilities.zoom.min ===
        "number"
    ) {
      const min =
        capabilities.zoom.min;

      const max =
        capabilities.zoom.max;

      // זום מתון כדי לא לפגוע בחדות
      const targetZoom = Math.min(
        Math.max(1.5, min),
        max
      );

      advanced.push({
        zoom: targetZoom,
      });
    }

    if (advanced.length > 0) {
      await track.applyConstraints({
        advanced,
      });
    }

    console.log(
      "Camera enhancements applied"
    );

  } catch (error) {
    console.error(
      "Camera enhancement error:",
      error
    );
  }
}
async function startInvoiceCamera() {
  if (loading || cameraOpen) {
    return;
  }

  setMessage("");
  setLastScan(null);
  scanInProgressRef.current = false;

  try {
    // קודם מציגים את אזור המצלמה
    setCameraOpen(true);

    // מחכים ש-React באמת יצור את <video>
    await new Promise((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(resolve);
      });
    });

    const videoElement = videoRef.current;

    if (!videoElement) {
      throw new Error(
        "Video element not available"
      );
    }

    const hints = new Map();

      hints.set(
  DecodeHintType.POSSIBLE_FORMATS,
  [
    BarcodeFormat.EAN_13
  ]
);

  hints.set(
    DecodeHintType.TRY_HARDER,
    true
);

    const reader =
        new BrowserMultiFormatReader(hints);

    const controls =
      await reader.decodeFromConstraints(
          {
          audio: false,

          video: {
      facingMode: {
        ideal: "environment",
      },

      width: {
        ideal: 1920,
      },

      height: {
        ideal: 1080,
      },

      advanced: [
        {
          focusMode: "continuous",
        },
      ],
},
        },

        videoElement,

        async (
          result,
          error,
          controlsFromCallback
        ) => {
          if (!result) {
            return;
          }

          if (
            scanInProgressRef.current
          ) {
            return;
          }

          const tempInvoiceNumber =
            result.getText()?.trim().slice(0, 7);;

          if (!tempInvoiceNumber) {
            return;
          }
          setinvoiceNumber(tempInvoiceNumber);

          scanInProgressRef.current = true;

          try {
            controlsFromCallback?.stop();
          } catch {}

          stopCamera();

         
        }
      );

    controlsRef.current = controls;
    await improveInvoiceCamera(
    videoElement
    );

  } catch (error) {
    console.error(
      "Camera error:",
      error
    );

    stopCamera();

    setMessage(
      "לא ניתן לפתוח את המצלמה"
    );
  }
}

async function startCamera() {
  if (loading || cameraOpen) {
    return;
  }

  setMessage("");
  setLastScan(null);
  scanInProgressRef.current = false;

  try {
    // קודם מציגים את אזור המצלמה
    setCameraOpen(true);

    // מחכים ש-React באמת יצור את <video>
    await new Promise((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(resolve);
      });
    });

    const videoElement = videoRef.current;

    if (!videoElement) {
      throw new Error(
        "Video element not available"
      );
    }

    const hints = new Map();

    hints.set(
    DecodeHintType.POSSIBLE_FORMATS,
    [
        BarcodeFormat.CODE_128
    ]
    );

    hints.set(
    DecodeHintType.TRY_HARDER,
    true
);

    const reader =
        new BrowserMultiFormatReader(hints);

    const controls =
      await reader.decodeFromConstraints(
        {
          audio: false,

          video: {
            facingMode: {
                ideal: "environment",
            },
            width: {
                ideal: 1920,
            },
            height: {
                ideal: 1080,
            },
            advanced: [
            {
            focusMode: "continuous",
            },
  ],
        },
        },

        videoElement,

        async (
          result,
          error,
          controlsFromCallback
        ) => {
          if (!result) {
            return;
          }

          if (
            scanInProgressRef.current
          ) {
            return;
          }

          const orderNumber =
            result.getText()?.trim();

          if (!orderNumber) {
            return;
          }

          scanInProgressRef.current = true;

          try {
            controlsFromCallback?.stop();
          } catch {}

          stopCamera();

          await processScan(
            orderNumber
          );
        }
      );

    controlsRef.current = controls;
    await improveCamera(
    videoElement
    );

  } catch (error) {
    console.error(
      "Camera error:",
      error
    );

    stopCamera();

    setMessage(
      "לא ניתן לפתוח את המצלמה"
    );
  }
}

  // =====================================================
  // קריאה ל-API
  // הפונקציה הזאת גם מטפלת באישורי חריגה
  // =====================================================

  async function requestScan(
    orderNumber,
    options = {}
  ) {
    const response = await fetch(
      `${API_URL}/api/loading/scan`,
      {
        method: "POST",

        headers: {
          "Content-Type":
            "application/json",
        },

        body: JSON.stringify({
          order_number: orderNumber,
          invoice_number: invoiceNumber,

          // חייב להיות Record ID של העובד ב-Airtable
          worker_id: user.id,

          notes: null,

          confirm_overage:
            options.confirm_overage ||
            false,

          confirm_not_in_forecast:
            options.confirm_not_in_forecast ||
            false,
          confirm_not_in_line:
            options.confirm_not_in_line ||
            false,
        }),
      }
    );

    const data = await response.json();

    // ==========================================
    // הזמנה לא בצפי
    // ==========================================

    if (
      data.code ===
      "NOT_IN_FORECAST"
    ) {
      const confirmed =
        window.confirm(
          "משטח זה לא מופיע בצפי האספקה להיום.\n\nהאם לאשר את הסריקה?"
        );

      if (!confirmed) {
        return null;
      }

      return requestScan(
        orderNumber,
        {
          ...options,
          confirm_not_in_forecast:
            true,
        }
      );
    }
    if (
      data.code ===
      "NOT_IN_LINE"
    ) {
      const confirmed =
        window.confirm(
          "משטח זה לא מופיע בקו הפצה סוסנא.\n\nהאם לאשר את הסריקה?"
        );

      if (!confirmed) {
        return null;
      }

      return requestScan(
        orderNumber,
        {
          ...options,
          confirm_not_in_line:
            true,
        }
      );
    }


    // ==========================================
    // מעבר לכמות שהוגדרה
    // ==========================================

    if (
      data.code ===
      "OVER_EXPECTED"
    ) {
      const confirmed =
        window.confirm(
          `הגעת לכמות המשטחים שהוגדרה להזמנה.\n\n` +
          `צפי: ${data.expected}\n` +
          `הועמסו: ${data.loaded}\n\n` +
          `האם אתה בטוח שברצונך להוסיף משטח נוסף?`
        );

      if (!confirmed) {
        return null;
      }

      return requestScan(
        orderNumber,
        {
          ...options,
          confirm_overage: true,
        }
      );
    }

    return data;
  }

  // =====================================================
  // טיפול בסריקה
  // =====================================================

  async function processScan(
    orderNumber
  ) {
    setLoading(true);
    setMessage("");

    try {
      const data =
        await requestScan(
          orderNumber
        );

      // המשתמש ביטל חריגה
      if (!data) {
        setMessage(
          "הסריקה בוטלה"
        );

        return;
      }

      if (data.success) {
        setLastScan(data);

        setMessage(
          `הזמנה ${data.order_number} נקלטה בהצלחה`
        );

        await loadSummary();
      } else {
        setMessage(
          data.detail ||
          data.message ||
          "הסריקה נכשלה"
        );
      }

    } catch (error) {
      console.error(
        "Scan error:",
        error
      );

      setMessage(
        "שגיאה בתקשורת עם השרת"
      );

    } finally {
      setLoading(false);

      scanInProgressRef.current =
        false;
    }
  }

  // =====================================================
  // הזנה ידנית
  // =====================================================

  async function submitManual(e) {
    e.preventDefault();

    const value =
      manualOrder.trim();

    if (!value || loading) {
      return;
    }

    setManualOrder("");

    await processScan(value);
  }

  // =====================================================
  // המסך
  // =====================================================

  return (
    <div className="modal-backdrop">
    <div className="form-window scan-loading-window">

      <div className="form-header">
        <div>
          <div className="frame-kicker">
            ADAR Portal
          </div>

          <strong>
            העמסה בסריקה
          </strong>
        </div>

        <button
          type="button"
          onClick={onClose}
        >
          חזרה
        </button>
      </div>
        <div className="scan-loading">
            <button
                type="button"
                className="scan-loading__close"
                onClick={onClose}
                >
                ✕
            </button>
        <h1>
            העמסה בסריקה
        </h1>
        {startLoadingOpen && (
  <div className="start-loading-backdrop">

    <div className="start-loading-window">

      <div className="start-loading-header">

        <div>
          <div className="frame-kicker">
            ADAR Portal
          </div>

          <h2>
            פתיחת העמסה
          </h2>
        </div>

        <button
          type="button"
          onClick={() =>
            setStartLoadingOpen(false)
          }
        >
          ✕
        </button>

      </div>

      <div className="start-loading-body">

        <label>
          מספר משאית
        </label>

        <input
          type="text"
          value={truckNumber}
          onChange={(e) =>
            setTruckNumber(
              e.target.value
            )
          }
          placeholder="הקלד מספר משאית"
          autoFocus
        />

        <button
          type="button"
          className="start-loading-confirm"
          onClick={
            confirmStartLoading
          }
          disabled={
            startingLoading
          }
        >
          {startingLoading
            ? "פותח העמסה..."
            : "🚚 פתח העמסה"}
        </button>

      </div>

    </div>

  </div>
)}

      

        <div className="scan-loading__summary">

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        בצפי
        </span>

        <span className="scan-loading__summary-value">
        {summary.expected}
        </span>
    </div>

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        הועמסו
        </span>

        <span className="scan-loading__summary-value">
        {summary.loaded}
        </span>
    </div>

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        נותרו
        </span>

        <span className="scan-loading__summary-value">
        {summary.remaining}
        </span>
    </div>

    </div>
        
     //כפתור סריקה

        {!cameraInvoiceOpen && (
            <button
            className="scan-loading__scan-button"
            onClick={startInvoiceCamera}
            disabled={loading}
            >
            {loading
                ? "מעבד סריקה..."
                : "📷 (אופציונלי) סרוק חשבונית"}
            </button>
        )}

       //מצלמה

        {cameraInvoiceOpen && (
            <div
            style={{
                marginTop: 20,
            }}
            >
            <div
                className="scan-loading__camera"
            >
                <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="scan-loading__video"
                />

                //מסגרת לכיוון הברקוד
                <div className="scan-loading__target" />

                
            </div>

            <button
                onClick={stopCamera}
                style={{
                width: "100%",
                marginTop: 10,
                fontSize: 22,
                padding: 15,
                }}
            >
                ביטול
            </button>
            </div>
        )}
        <br></br>

//הודעה
       
        <br></br>

        //משטח כפתור סריקה

        {!cameraOpen && (
            <button
            className="scan-loading__scan-button"
            onClick={startCamera}
            disabled={loading}
            >
            {loading
                ? "מעבד סריקה..."
                : "📷 סרוק משטח"}
            </button>
        )}

       //מצלמה

        {cameraOpen && (
            <div
            style={{
                marginTop: 20,
            }}
            >
            <div
                className="scan-loading__camera"
            >
                <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="scan-loading__video"
                />

               
                <div className="scan-loading__target" />

                
            </div>

            <button
                onClick={stopCamera}
                style={{
                width: "100%",
                marginTop: 10,
                fontSize: 22,
                padding: 15,
                }}
            >
                ביטול
            </button>
            </div>
        )}

      

        {message && (
            <div
            style={{
                marginTop: 25,
                padding: 18,
                fontSize: 23,
                fontWeight: "bold",
                borderRadius: 12,
                background: "#eee",
            }}
            >
            {message}
            </div>
        )}

        

        {lastScan && (
            <div
            style={{
                marginTop: 20,
                padding: 22,
                border:
                "2px solid #ccc",
                borderRadius: 16,
                fontSize: 22,
            }}
            >
            <h2>
                הזמנה{" "}
                {lastScan.order_number}
            </h2>

            <div>
                צפי:{" "}
                {lastScan.expected}
            </div>

            <div>
                הועמסו:{" "}
                {lastScan.loaded}
            </div>

            <div>
                נותרו:{" "}
                {lastScan.remaining}
            </div>
            </div>
        )}

        //הזנה ידנית

        <form
            onSubmit={submitManual}
            style={{
            marginTop: 30,
            display: "flex",
            gap: 10,
            }}
        >
            <input
            value={manualOrder}
            onChange={(e) =>
                setManualOrder(
                e.target.value
                )
            }
            placeholder="הקלד מספר הזמנה"
            style={{
                flex: 1,
                fontSize: 22,
                padding: 15,
            }}
            />

            <button
            type="submit"
            disabled={loading}
            style={{
                fontSize: 20,
                padding:
                "10px 25px",
            }}
            >
            אישור
            </button>
        </form>
        <button
        type="button"
        className="scan-loading__finish-button"
        onClick={openFinishPreview}
        disabled={
            finishing ||
            loadingFinished
        }
        >
        {finishing
            ? "מסיים העמסה..."
            : loadingFinished
            ? "✓ ההעמסה הסתיימה"
            : "🏁 סיום העמסה"}
        </button>
        {finishPreviewOpen && (
  <div className="finish-preview-backdrop">

    <div className="finish-preview-window">

      <div className="finish-preview-header">

        <div>
          <h2>סיכום העמסה</h2>

          <p>
            כל ההזמנות שנסרקו בהעמסה
          </p>
        </div>

        <button
          type="button"
          onClick={() =>
            setFinishPreviewOpen(false)
          }
        >
          ✕
        </button>

      </div>
      <div className="loading-finish-overview">

  <div className="loading-finish-card">
    <span className="loading-finish-card-label">
      משטחים שהועמסו
    </span>

    <strong className="loading-finish-card-value">
      {summary.loaded}
    </strong>
  </div>


  <div className="loading-finish-card">
    <span className="loading-finish-card-label">
      נשאר להעמיס
    </span>

    <strong className="loading-finish-card-value">
      {remainingOrdersCount}
    </strong>
  </div>


  <div
    className={`loading-finish-status ${loadingStatusClass}`}
  >
    {loadingStatusText}
  </div>

</div>


      <div className="finish-preview-table">

        <div className="finish-preview-row finish-preview-title-row">
          <div>הזמנה</div>
          <div>בצפי</div>
          <div>הועמסו</div>
          <div>חריגות</div>
        </div>


        {finishPreviewOrders.map(
          (order) => (

            <div
              key={order.order_id}
              className={
                `finish-preview-row ${
                  order.has_exception
                    ? "finish-preview-row--error"
                    : "finish-preview-row--ok"
                }`
              }
            >

              <div>
                <strong>
                  {order.order_number}
                </strong>

                {order.customer && (
                  <small>
                    {Array.isArray(
                      order.customer
                    )
                      ? order.customer.join(", ")
                      : order.customer}
                  </small>
                )}
              </div>

              <div>
                {order.expected}
              </div>

              <div>
                {order.loaded}
              </div>

              <div>
                {order.has_exception
                  ? order.exceptions.join(
                      " | "
                    )
                  : "תקין"}
              </div>

            </div>
          )
        )}

      </div>


      <div className="finish-preview-actions">

        <button
          type="button"
          className="finish-preview-cancel"
          onClick={() =>
            setFinishPreviewOpen(false)
          }
        >
          חזרה לסריקות
        </button>

        <button
          type="button"
          className="finish-preview-confirm"
          onClick={async () => {
            setFinishPreviewOpen(false);
            await finishLoading();
          }}
        >
          ✓ אשר סיום העמסה
        </button>

      </div>

    </div>

  </div>
)}
        </div>
    </div>
    </div>
  );
}
*/
import { useEffect, useRef, useState } from "react";
import { BrowserMultiFormatReader } from "@zxing/browser";

import {
  BarcodeFormat,
  DecodeHintType
} from "@zxing/library";

const API_URL = ""; // Same-origin Vercel proxy; do not use direct Render URL


/**
 * Internal location-scanning view (kept in this same JSX file).
 * Props:
 * - orderNumber: selected order number (string)
 * - onScanLocation({ location_code, loading_scan_id }): async callback that calls /api/loading/scan
 * - refreshKey: increment when a scan was confirmed, for instance after retries/confirmation
 */
function LoadingLocations({ orderNumber, onScanLocation, refreshKey = 0 }) {
  const [summary, setSummary] = useState(null);
  const [busy, setBusy] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [error, setError] = useState("");
  const videoRef = useRef(null);
  const controlsRef = useRef(null);
  const lockRef = useRef(false);
  const activeScanId = useRef(null);
  const [pendingScan, setPendingScan] = useState(null);

  function stopCamera() {
    try { controlsRef.current?.stop(); } catch (_) {}
    videoRef.current?.srcObject?.getTracks?.().forEach(track => track.stop());
    if (videoRef.current) videoRef.current.srcObject = null;
    controlsRef.current = null;
    setCameraOpen(false);
  }

  async function refresh() {
    if (!orderNumber) { setSummary(null); return; }
    const response = await fetch(
      `/api/loading/order-locations/${encodeURIComponent(orderNumber)}`,
      { credentials: "include", cache: "no-store" }
    );
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "שגיאה בטעינת מיקומי משטחים");
    setSummary(data);
  }

  useEffect(() => {
    let cancelled = false;
    setSummary(null);
    setError("");
    if (!orderNumber) return;
    fetch(`/api/loading/order-locations/${encodeURIComponent(orderNumber)}`,
      { credentials: "include", cache: "no-store" })
      .then(async r => {
        const data = await r.json();
        if (!r.ok) throw new Error(data.detail || "שגיאה בטעינת מיקומים");
        if (!cancelled) setSummary(data);
      })
      .catch(err => { if (!cancelled) setError(err.message); });
    return () => { cancelled = true; };
  }, [orderNumber, refreshKey]);

  useEffect(() => () => {
    try { controlsRef.current?.stop(); } catch (_) {}
    videoRef.current?.srcObject?.getTracks?.().forEach(t => t.stop());
  }, []);

  async function startCamera() {
    if (!orderNumber || busy || cameraOpen || !summary?.remaining) return;
    lockRef.current = false;
    if (pendingScan) return;
    activeScanId.current = null;
    setError("");
    setCameraOpen(true);
    try {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const hints = new Map([
        [DecodeHintType.POSSIBLE_FORMATS, [BarcodeFormat.QR_CODE]],
        [DecodeHintType.TRY_HARDER, true],
      ]);
      const reader = new BrowserMultiFormatReader(hints);
      controlsRef.current = await reader.decodeFromConstraints(
        { audio: false, video: { facingMode: { ideal: "environment" } } },
        videoRef.current,
        async (result, _error, controls) => {
          if (!result || lockRef.current) return;
          const location_code = result.getText()?.trim();
          if (!location_code) return;
          lockRef.current = true;
          activeScanId.current = crypto.randomUUID();
          const payload = { location_code, loading_scan_id: activeScanId.current };
          setPendingScan(payload);
          try { controls?.stop(); } catch (_) {}
          stopCamera();
          setBusy(true);
          try {
            const success = await onScanLocation(payload);
            if (success === false) {
              setPendingScan(null);
              activeScanId.current = null;
            } else {
              await refresh();
              setPendingScan(null);
              activeScanId.current = null;
            }
          } catch (err) {
            // Retain the exact same UUID after uncertain network outcome.
            setError(err.message || "העמסת המשטח נכשלה");
          } finally {
            setBusy(false);
          }
        }
      );
    } catch (err) {
      stopCamera();
      setError(err.message || "המצלמה אינה זמינה");
    }
  }

  async function retryPending() {
    if (!pendingScan || busy) return;
    setBusy(true);
    setError("");
    try {
      const success = await onScanLocation(pendingScan);
      if (success !== false) await refresh();
      setPendingScan(null);
      activeScanId.current = null;
    } catch (err) {
      setError(err.message || "ניסיון חוזר נכשל");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section dir="rtl" style={{padding: 16, border: "1px solid #cbdcf3", borderRadius: 14, marginTop: 12}}>
      <h3 style={{marginTop:0}}>📦 מיקומי משטחים להעמסה</h3>
      {!orderNumber && <p>יש לבחור הזמנה תחילה.</p>}
      {orderNumber && !summary && <p>טוען משטחים...</p>}
      {summary && (
        <>
          <p><strong>צפויים: {summary.expected} | הועמסו: {summary.loaded} | נותרו: {summary.remaining}</strong></p>
          {summary.locations.map(({location, remaining}) => (
            <div key={location} style={{display:"flex",justifyContent:"space-between",padding:"8px 0",borderBottom:"1px solid #e2e8f0"}}>
              <span>{location}</span><strong>{remaining} משטחים</strong>
            </div>
          ))}
          {summary.remaining === 0 && <p style={{color:"green",fontWeight:700}}>כל המשטחים הועמסו ✓</p>}
        </>
      )}
      {!!error && <p role="alert" style={{color:"#b91c1c"}}>{error}</p>}
      {pendingScan && (
        <div style={{padding:12,border:"1px solid #f59e0b",borderRadius:10,marginTop:12}}>
          <p>יש סריקה שלא התקבל עליה אישור סופי: {pendingScan.location_code}</p>
          <button type="button" disabled={busy} onClick={retryPending}>
            {busy ? "בודק..." : "נסה שוב עם אותו מזהה סריקה"}
          </button>
          <button type="button" disabled={busy} onClick={() => {
            setPendingScan(null);
            activeScanId.current = null;
            refresh().catch(err => setError(err.message));
          }}>בטל וחזור לרשימת המשטחים</button>
        </div>
      )}
      {summary?.remaining > 0 && !cameraOpen && !pendingScan && (
        <button type="button" disabled={busy} onClick={startCamera}
          style={{width:"100%",padding:14,marginTop:12,fontWeight:700}}>
          {busy ? "רושם העמסה..." : "📷 סרוק QR מיקום להעמסת משטח"}
        </button>
      )}
      {cameraOpen && (
        <div>
          <video ref={videoRef} autoPlay playsInline muted style={{width:"100%",maxHeight:320,background:"black"}}/>
          <button type="button" onClick={stopCamera}>ביטול סריקה</button>
        </div>
      )}
    </section>
  );
}


export default function ScanLoading({ user, onClose, }) {
  const videoRef = useRef(null);
  const controlsRef = useRef(null);
  const scanInProgressRef = useRef(false);

  const [cameraOpen, setCameraOpen] = useState(false);
  const [invoiceNumber, setinvoiceNumber] = useState("");
  const [cameraInvoiceOpen, setCameraInvoiceOpen] = useState(false);
  const [loading, setLoading] = useState(false);

  const [manualOrder, setManualOrder] = useState("");
  const [selectedOrderNumber, setSelectedOrderNumber] = useState("");
  const [loadingRefreshKey, setLoadingRefreshKey] = useState(0);
  const [lastScan, setLastScan] = useState(null);
  const [message, setMessage] = useState("");
  const [
  finishPreviewOpen,
  setFinishPreviewOpen
 ] = useState(false);

const [
  finishPreviewOrders,
  setFinishPreviewOrders
 ] = useState([]);

const [
  finishPreviewLoading,
  setFinishPreviewLoading
] = useState(false);

  const [summary, setSummary] = useState({
    expected: 0,
    loaded: 0,
    remaining: 0,
  });
  const [torchAvailable, setTorchAvailable] =
  useState(false);

  const [torchOn, setTorchOn] =
  useState(false);
  const [orders, setOrders] = useState([]);
  const [finishing, setFinishing] = useState(false);
  const [loadingFinished, setLoadingFinished] = useState(false);
  // ==========================================
// נתוני סיכום סיום העמסה
// ==========================================

// הזמנות שהושלמו לגמרי
const completedOrdersCount = orders.filter((order) => {
  const expected = Number(order.expected || 0);
  const loaded = Number(order.loaded || 0);

  return expected > 0 && loaded >= expected;
}).length;

const [
  startLoadingOpen,
  setStartLoadingOpen
] = useState(false);

const [
  truckNumber,
  setTruckNumber
] = useState("");

const [
  startingLoading,
  setStartingLoading
] = useState(false);

const [
  checkingLoading,
  setCheckingLoading
] = useState(true);
// הזמנות שעדיין חסר להעמיס
const remainingOrdersCount = orders.reduce(
  (total, order) => {
    const expected = Number(
      order.expected || 0
    );

    const loaded = Number(
      order.loaded || 0
    );

    const remaining = Math.max(
      expected - loaded,
      0
    );

    return total + remaining;
  },
  0
);


  const previewTotalLoaded = finishPreviewOrders.reduce(
    (total, order) => total + Number(order.loaded || 0), 0
  );
  const previewTotalRemaining = finishPreviewOrders.reduce(
    (total, order) => total + Number(order.remaining || 0), 0
  );

// האם קיימת לפחות חריגה אחת בהעמסה
const hasLoadingExceptions =
  finishPreviewOrders.some(
    (order) => order.has_exception || Number(order.loaded || 0) !== Number(order.expected || 0)
  );


// סטטוס כללי של ההעמסה
let loadingStatusText = "העמסה תקינה";
let loadingStatusClass = "ok";

if (hasLoadingExceptions) {
  loadingStatusText = "יש חריגות בהעמסה";
  loadingStatusClass = "error";
} else if (remainingOrdersCount > 0) {
  loadingStatusText = "נותרו הזמנות להעמסה";
  loadingStatusClass = "warning";
}

  useEffect(() => {
    loadSummary();
    checkCurrentLoading();

    return () => {
      stopCamera();
    };
  }, []);

  // =====================================================
  // סיכום ההעמסה
  // =====================================================
//בדיקה אם קיימת העמסה פתוחה 
async function checkCurrentLoading() {
  setCheckingLoading(true);

  try {
    const response = await fetch(
      `${API_URL}/api/loading/current`
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "לא ניתן לבדוק את מצב ההעמסה"
      );
    }

    if (data.open) {
      setStartLoadingOpen(false);
    } else {
      setStartLoadingOpen(true);
    }

  } catch (error) {
    console.error(
      "Check loading error:",
      error
    );

    setMessage(
      "לא ניתן לבדוק אם קיימת העמסה פתוחה"
    );

  } finally {
    setCheckingLoading(false);
  }
}
//פתיחת העמסה
async function confirmStartLoading() {
  const value = truckNumber.trim();

  if (!value) {
    setMessage(
      "יש להזין מספר משאית"
    );
    return;
  }

  if (startingLoading) {
    return;
  }

  setStartingLoading(true);
  setMessage("");

  try {
    const response = await fetch(
      `${API_URL}/api/loading/start`,
      {
        method: "POST",
        credentials: "include",

        headers: {
          "Content-Type":
            "application/json",
        },

        body: JSON.stringify({
          worker_id: user.id,
          truck_number: value,
        }),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "לא ניתן לפתוח העמסה"
      );
    }

    setStartLoadingOpen(false);
    setTruckNumber("");

    await loadSummary();

  } catch (error) {
    console.error(
      "Start loading error:",
      error
    );

    setMessage(
      error.message ||
      "לא ניתן לפתוח את ההעמסה"
    );

  } finally {
    setStartingLoading(false);
  }
}
  async function loadSummary() {
    try {
      const response = await fetch(
        `${API_URL}/api/loading/summary`
      );

      const data = await response.json();

      if (data.success) {
        setSummary(data.summary);
        setOrders(data.orders || []);
      }
      return data; 
    } catch (error) {
      console.error("Summary error:", error);
    }
  }

  // =====================================================
  // עצירת מצלמה
  // =====================================================

  function stopCamera() {
    try {
      controlsRef.current?.stop();

      if (videoRef.current?.srcObject) {
        const tracks =
          videoRef.current.srcObject.getTracks();

        tracks.forEach((track) =>
          track.stop()
        );

        videoRef.current.srcObject = null;
      }
    } catch (error) {
      console.error(error);
    }

    controlsRef.current = null;
    setCameraOpen(false);
    setCameraInvoiceOpen(false);
    
  }

  //סיום העמסה
  async function finishLoading() {
  if (finishing) {
    return;
  }

  setFinishing(true);
  setMessage("");

  try {
    // מביאים מצב עדכני ממש עכשיו
    const current = await getForecastPreview();

    if (!current?.success) {
      setMessage(
        "לא ניתן לקבל את מצב ההעמסה"
      );
      return;
    }

    const currentOrders =
      current.orders || [];

    // כל הזמנה שבה הצפי לא תואם למה שהועמס
    const gaps = currentOrders.filter(
      (order) =>
        Number(order.loaded || 0) !==
        Number(order.expected || 0)
    );

    let notes = null;

    // =========================
    // יש פערים
    // =========================

    if (gaps.length > 0) {
      const gapText = gaps
        .map((order) => {
          const expected =
            Number(order.expected || 0);

          const loaded =
            Number(order.loaded || 0);

          const difference =
            loaded - expected;

          let status = "";

          if (difference < 0) {
            status =
              `חסרים ${Math.abs(difference)} משטחים`;
          } else {
            status =
              `עודף ${difference} משטחים`;
          }

          return (
            `הזמנה ${order.order_number}\n` +
            `צפי: ${expected} | ` +
            `הועמסו: ${loaded}\n` +
            `${status}`
          );
        })
        .join("\n\n");

      const confirmed =
        window.confirm(
          `קיימים פערים בהעמסה:\n\n` +
          `${gapText}\n\n` +
          `האם לסיים את ההעמסה בכל זאת?`
        );

      if (!confirmed) {
        return;
      }

      notes = window.prompt(
        "ניתן להוסיף הערה לסיום ההעמסה:"
      );
    }

    // =========================
    // אין פערים
    // =========================

    if (gaps.length === 0) {
      const confirmed =
        window.confirm(
          "כל המשטחים הועמסו בהתאם לצפי.\n\n" +
          "האם לסיים את ההעמסה?"
        );

      if (!confirmed) {
        return;
      }
    }

    // =========================
    // סגירת ההעמסה בשרת
    // =========================

    const response = await fetch(
      `${API_URL}/api/loading/finish`,
      {
        method: "POST",
        credentials: "include",

        headers: {
          "Content-Type":
            "application/json",
        },

        body: JSON.stringify({
          worker_id: user.id,
          notes: notes || null,
        }),
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(
        data.detail ||
        "שגיאה בסיום ההעמסה"
      );
    }

    if (data.success) {
      setLoadingFinished(true);

      setMessage(
        data.message ||
        "העמסה נסגרה בהצלחה"
      );

      setLastScan(null);
    }

  } catch (error) {
    console.error(
      "Finish loading error:",
      error
    );

    setMessage(
      error.message ||
      "לא ניתן לסיים את ההעמסה"
    );

  } finally {
    setFinishing(false);
  }
}
  // Full forecast including pallet locations, using the new Airtable pallet table.
  async function getForecastPreview() {
    const response = await fetch(`${API_URL}/api/loading/forecast-locations`, {
      credentials: "include",
      cache: "no-store",
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.success) {
      throw new Error(typeof data.detail === "string"
        ? data.detail
        : "לא ניתן לטעון הזמנות בצפי ומיקומי משטחים");
    }
    return data;
  }

  async function openFinishPreview() {
    if (finishPreviewLoading) return;
    setFinishPreviewLoading(true);
    setMessage("");
    try {
      const data = await getForecastPreview();
      setFinishPreviewOrders(data.orders || []);
      setFinishPreviewOpen(true);
    } catch (error) {
      console.error("Forecast preview error:", error);
      setMessage(error.message || "שגיאה בטעינת סיכום העמסה");
    } finally {
      setFinishPreviewLoading(false);
    }
  }
  // =====================================================
  // פתיחת מצלמה לסריקה אחת בלבד
  // =====================================================
async function improveInvoiceCamera(videoElement) {
  try {
    const stream =
      videoElement?.srcObject;

    if (!stream) {
      return;
    }

    const track =
      stream.getVideoTracks()[0];

    if (!track) {
      return;
    }

    const capabilities =
      track.getCapabilities?.() || {};

    console.log(
      "Invoice camera capabilities:",
      capabilities
    );

    const advanced = [];

    if (
      capabilities.focusMode &&
      capabilities.focusMode.includes(
        "continuous"
      )
    ) {
      advanced.push({
        focusMode: "continuous",
      });
    }

    if (advanced.length > 0) {
      await track.applyConstraints({
        advanced,
      });
    }

  } catch (error) {
    console.error(
      "Invoice camera enhancement error:",
      error
    );
  }
}
  async function improveCamera(videoElement) {
  try {
    const stream = videoElement?.srcObject;

    if (!stream) {
      console.log("No camera stream");
      return;
    }

    const track = stream
      .getVideoTracks()[0];

    if (!track) {
      console.log("No video track");
      return;
    }

    const capabilities =
      track.getCapabilities?.() || {};

    console.log(
      "Camera capabilities:",
      capabilities
    );

    const advanced = [];

    // =========================
    // פוקוס רציף
    // =========================

    if (
      capabilities.focusMode &&
      capabilities.focusMode.includes(
        "continuous"
      )
    ) {
      advanced.push({
        focusMode: "continuous",
      });
    }

    // =========================
    // זום
    // =========================

    if (
      capabilities.zoom &&
      typeof capabilities.zoom.min ===
        "number"
    ) {
      const min =
        capabilities.zoom.min;

      const max =
        capabilities.zoom.max;

      // זום מתון כדי לא לפגוע בחדות
      const targetZoom = Math.min(
        Math.max(1.5, min),
        max
      );

      advanced.push({
        zoom: targetZoom,
      });
    }

    if (advanced.length > 0) {
      await track.applyConstraints({
        advanced,
      });
    }

    console.log(
      "Camera enhancements applied"
    );

  } catch (error) {
    console.error(
      "Camera enhancement error:",
      error
    );
  }
}
async function startInvoiceCamera() {
  if (loading || cameraOpen || cameraInvoiceOpen) {
    return;
  }

  setMessage("");
  setLastScan(null);
  scanInProgressRef.current = false;

  try {
    // קודם מציגים את אזור המצלמה
    setCameraInvoiceOpen(true);

    // מחכים ש-React באמת יצור את <video>
    await new Promise((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(resolve);
      });
    });

    const videoElement = videoRef.current;

    if (!videoElement) {
      throw new Error(
        "Video element not available"
      );
    }

    const hints = new Map();

      hints.set(
  DecodeHintType.POSSIBLE_FORMATS,
  [
    BarcodeFormat.EAN_13
  ]
);

  hints.set(
    DecodeHintType.TRY_HARDER,
    true
);

    const reader =
        new BrowserMultiFormatReader(hints);

    const controls =
      await reader.decodeFromConstraints(
          {
          audio: false,

          video: {
      facingMode: {
        ideal: "environment",
      },

      width: {
        ideal: 1920,
      },

      height: {
        ideal: 1080,
      },

      advanced: [
        {
          focusMode: "continuous",
        },
      ],
},
        },

        videoElement,

        async (
          result,
          error,
          controlsFromCallback
        ) => {
          if (!result) {
            return;
          }

          if (
            scanInProgressRef.current
          ) {
            return;
          }

          const tempInvoiceNumber =
            result.getText()?.trim().slice(0, 7);;

          if (!tempInvoiceNumber) {
            return;
          }
          setinvoiceNumber(tempInvoiceNumber);

          scanInProgressRef.current = true;

          try {
            controlsFromCallback?.stop();
          } catch {}

          stopCamera();

         
        }
      );

    controlsRef.current = controls;
    await improveInvoiceCamera(
    videoElement
    );

  } catch (error) {
    console.error(
      "Camera error:",
      error
    );

    stopCamera();

    setMessage(
      "לא ניתן לפתוח את המצלמה"
    );
  }
}

async function startCamera() {
  if (loading || cameraOpen || cameraInvoiceOpen) {
    return;
  }

  setMessage("");
  setLastScan(null);
  scanInProgressRef.current = false;

  try {
    // קודם מציגים את אזור המצלמה
    setCameraOpen(true);

    // מחכים ש-React באמת יצור את <video>
    await new Promise((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(resolve);
      });
    });

    const videoElement = videoRef.current;

    if (!videoElement) {
      throw new Error(
        "Video element not available"
      );
    }

    const hints = new Map();

    hints.set(
    DecodeHintType.POSSIBLE_FORMATS,
    [
        BarcodeFormat.CODE_128
    ]
    );

    hints.set(
    DecodeHintType.TRY_HARDER,
    true
);

    const reader =
        new BrowserMultiFormatReader(hints);

    const controls =
      await reader.decodeFromConstraints(
        {
          audio: false,

          video: {
            facingMode: {
                ideal: "environment",
            },
            width: {
                ideal: 1920,
            },
            height: {
                ideal: 1080,
            },
            advanced: [
            {
            focusMode: "continuous",
            },
  ],
        },
        },

        videoElement,

        async (
          result,
          error,
          controlsFromCallback
        ) => {
          if (!result) {
            return;
          }

          if (
            scanInProgressRef.current
          ) {
            return;
          }

          const orderNumber =
            result.getText()?.trim();

          if (!orderNumber) {
            return;
          }

          scanInProgressRef.current = true;

          try {
            controlsFromCallback?.stop();
          } catch {}

          stopCamera();

          await processScan(
            orderNumber
          );
        }
      );

    controlsRef.current = controls;
    await improveCamera(
    videoElement
    );

  } catch (error) {
    console.error(
      "Camera error:",
      error
    );

    stopCamera();

    setMessage(
      "לא ניתן לפתוח את המצלמה"
    );
  }
}

  // =====================================================
  // קריאה ל-API
  // הפונקציה הזאת גם מטפלת באישורי חריגה
  // =====================================================

  // ===== Phase 2: selecting an order does NOT load a pallet =====
  function processScan(orderNumber) {
    const value = String(orderNumber || "").trim();
    if (!value) return;
    setMessage("");
    setLastScan(null);
    setSelectedOrderNumber(value);
    setLoadingRefreshKey((prev) => prev + 1);
  }

  // The same scan ID is preserved across all confirmation retries.
  async function requestScan(orderNumber, locationCode, scanId, options = {}) {
    const response = await fetch(`${API_URL}/api/loading/scan`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        order_number: orderNumber,
        location_code: locationCode,
        loading_scan_id: scanId,
        invoice_number: invoiceNumber || null,
        worker_id: user.id,
        notes: null,
        confirm_overage: Boolean(options.confirm_overage),
        confirm_not_in_forecast: Boolean(options.confirm_not_in_forecast),
        confirm_not_in_line: Boolean(options.confirm_not_in_line),
      }),
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "שגיאה בשמירת העמסת המשטח");
    }

    const confirmCodes = {
      NOT_IN_FORECAST: "ההזמנה אינה מופיעה בצפי האספקה להיום. האם לאשר העמסה?",
      NOT_IN_LINE: "ההזמנה אינה בקו הפצה סוסנא. האם לאשר העמסה?",
    };
    if (data.code === "NOT_IN_FORECAST" && !options.confirm_not_in_forecast) {
      if (!window.confirm(confirmCodes.NOT_IN_FORECAST)) return null;
      return requestScan(orderNumber, locationCode, scanId, { ...options, confirm_not_in_forecast: true });
    }
    if (data.code === "NOT_IN_LINE" && !options.confirm_not_in_line) {
      if (!window.confirm(confirmCodes.NOT_IN_LINE)) return null;
      return requestScan(orderNumber, locationCode, scanId, { ...options, confirm_not_in_line: true });
    }
    if (!data.success) throw new Error(data.message || "לא ניתן להעמיס את המשטח");
    return data;
  }

  async function handleLocationScanned({ location_code, loading_scan_id }) {
    if (loading || !selectedOrderNumber) return;
    setLoading(true);
    setMessage("");
    try {
      const data = await requestScan(selectedOrderNumber, location_code, loading_scan_id);
      if (data === null) {
        setMessage("העמסת המשטח בוטלה על ידי המשתמש");
        return false;
      }
      setLastScan(data);
      setMessage(data.already_processed
        ? `משטח זה כבר נקלט בהעמסה — לא נוספה העמסה כפולה`
        : `משטח אחד של הזמנה ${selectedOrderNumber} הועמס מ${location_code}`);
      setLoadingRefreshKey((prev) => prev + 1);
      await loadSummary();
      return true;
    } catch (error) {
      setMessage(error.message || "העמסת המשטח נכשלה");
      // Propagate error to LoadingLocations to allow retry with the same scan UUID.
      throw error;
    } finally {
      setLoading(false);
    }
  }

  async function submitManual(e) {
    e.preventDefault();
    if (loading || !manualOrder.trim()) return;
    processScan(manualOrder.trim());
    setManualOrder("");
  }

  // =====================================================
  // המסך
  // =====================================================

  return (
    <div className="modal-backdrop">
    <div className="form-window scan-loading-window">

      <div className="form-header">
        <div>
          <div className="frame-kicker">
            ADAR Portal
          </div>

          <strong>
            העמסה בסריקה
          </strong>
        </div>

        <button
          type="button"
          onClick={onClose}
        >
          חזרה
        </button>
      </div>
        <div className="scan-loading">
            <button
                type="button"
                className="scan-loading__close"
                onClick={onClose}
                >
                ✕
            </button>
        <h1>
            העמסה בסריקה
        </h1>
        {startLoadingOpen && (
  <div className="start-loading-backdrop">

    <div className="start-loading-window">

      <div className="start-loading-header">

        <div>
          <div className="frame-kicker">
            ADAR Portal
          </div>

          <h2>
            פתיחת העמסה
          </h2>
        </div>

        <button
          type="button"
          onClick={() =>
            setStartLoadingOpen(false)
          }
        >
          ✕
        </button>

      </div>

      <div className="start-loading-body">

        <label>
          מספר משאית
        </label>

        <input
          type="text"
          value={truckNumber}
          onChange={(e) =>
            setTruckNumber(
              e.target.value
            )
          }
          placeholder="הקלד מספר משאית"
          autoFocus
        />

        <button
          type="button"
          className="start-loading-confirm"
          onClick={
            confirmStartLoading
          }
          disabled={
            startingLoading
          }
        >
          {startingLoading
            ? "פותח העמסה..."
            : "🚚 פתח העמסה"}
        </button>

      </div>

    </div>

  </div>
)}

        {/* סיכום */}

        <div className="scan-loading__summary">

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        בצפי
        </span>

        <span className="scan-loading__summary-value">
        {summary.expected}
        </span>
    </div>

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        הועמסו
        </span>

        <span className="scan-loading__summary-value">
        {summary.loaded}
        </span>
    </div>

    <div className="scan-loading__summary-card">
        <span className="scan-loading__summary-label">
        נותרו
        </span>

        <span className="scan-loading__summary-value">
        {summary.remaining}
        </span>
    </div>

    </div>
        
        {/* כפתור סריקה */}

        {!cameraInvoiceOpen && (
            <button
            className="scan-loading__scan-button"
            onClick={startInvoiceCamera}
            disabled={loading}
            >
            {loading
                ? "מעבד סריקה..."
                : "📷 (אופציונלי) סרוק חשבונית"}
            </button>
        )}

        {/* מצלמה */}

        {cameraInvoiceOpen && (
            <div
            style={{
                marginTop: 20,
            }}
            >
            <div
                className="scan-loading__camera"
            >
                <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="scan-loading__video"
                />

                {/* מסגרת לכיוון הברקוד */}
                <div className="scan-loading__target" />

                
            </div>

            <button
                onClick={stopCamera}
                style={{
                width: "100%",
                marginTop: 10,
                fontSize: 22,
                padding: 15,
                }}
            >
                ביטול
            </button>
            </div>
        )}
        <br></br>

        {/* הודעה */}

       
        <br></br>

        {/* משטח כפתור סריקה */}

        {!cameraOpen && (
            <button
            className="scan-loading__scan-button"
            onClick={startCamera}
            disabled={loading}
            >
            {loading
                ? "מעבד סריקה..."
                : "📷 סרוק ברקוד הזמנה"}
            </button>
        )}

        {/* מצלמה */}

        {cameraOpen && (
            <div
            style={{
                marginTop: 20,
            }}
            >
            <div
                className="scan-loading__camera"
            >
                <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="scan-loading__video"
                />

                {/* מסגרת לכיוון הברקוד */}
                <div className="scan-loading__target" />

                
            </div>

            <button
                onClick={stopCamera}
                style={{
                width: "100%",
                marginTop: 10,
                fontSize: 22,
                padding: 15,
                }}
            >
                ביטול
            </button>
            </div>
        )}

        {/* הודעה */}

        {message && (
            <div
            style={{
                marginTop: 25,
                padding: 18,
                fontSize: 23,
                fontWeight: "bold",
                borderRadius: 12,
                background: "#eee",
            }}
            >
            {message}
            </div>
        )}

        {/* Choose order first; location QR commits one existing pallet. */}
        {selectedOrderNumber && (
          <div style={{ marginTop: 18 }}>
            <div style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between" }}>
              <strong>הזמנה שנבחרה: {selectedOrderNumber}</strong>
              <button type="button" onClick={() => {
                setSelectedOrderNumber("");
                setLastScan(null);
                setMessage("");
              }} disabled={loading}>שינוי הזמנה</button>
            </div>
            <LoadingLocations
              key={selectedOrderNumber}
              orderNumber={selectedOrderNumber}
              refreshKey={loadingRefreshKey}
              onScanLocation={handleLocationScanned}
            />
          </div>
        )}

        {/* תוצאת הסריקה */}

        {lastScan && (
            <div
            style={{
                marginTop: 20,
                padding: 22,
                border:
                "2px solid #ccc",
                borderRadius: 16,
                fontSize: 22,
            }}
            >
            <h2>
                הזמנה{" "}
                {lastScan.order_number}
            </h2>

            <div>
                צפי:{" "}
                {lastScan.expected}
            </div>

            <div>
                הועמסו:{" "}
                {lastScan.loaded}
            </div>

            <div>
                נותרו:{" "}
                {lastScan.remaining}
            </div>
            </div>
        )}

        {/* הזנה ידנית */}

        <form
            onSubmit={submitManual}
            style={{
            marginTop: 30,
            display: "flex",
            gap: 10,
            }}
        >
            <input
            value={manualOrder}
            onChange={(e) =>
                setManualOrder(
                e.target.value
                )
            }
            placeholder="מספר הזמנה (לבחירת הזמנה)"
            style={{
                flex: 1,
                fontSize: 22,
                padding: 15,
            }}
            />

            <button
            type="submit"
            disabled={loading}
            style={{
                fontSize: 20,
                padding:
                "10px 25px",
            }}
            >
            אישור
            </button>
        </form>
        <button
        type="button"
        className="scan-loading__finish-button"
        onClick={openFinishPreview}
        disabled={
            finishing || finishPreviewLoading || loadingFinished
        }
        >
        {finishing
            ? "מסיים העמסה..."
            : loadingFinished
            ? "✓ ההעמסה הסתיימה"
            : "🏁 סיום העמסה"}
        </button>
        {finishPreviewOpen && (
  <div className="finish-preview-backdrop">

    <div className="finish-preview-window">

      <div className="finish-preview-header">

        <div>
          <h2>סיכום העמסה</h2>

          <p>
            כל ההזמנות שבצפי ופירוט המיקומים של המשטחים שנותרו
          </p>
        </div>

        <button
          type="button"
          onClick={() =>
            setFinishPreviewOpen(false)
          }
        >
          ✕
        </button>

      </div>
      <div className="loading-finish-overview">
        <div className="loading-finish-card">
          <span className="loading-finish-card-label">הזמנות בצפי</span>
          <strong className="loading-finish-card-value">{finishPreviewOrders.length}</strong>
        </div>
        <div className="loading-finish-card">
          <span className="loading-finish-card-label">משטחים שהועמסו</span>
          <strong className="loading-finish-card-value">{previewTotalLoaded}</strong>
        </div>
        <div className="loading-finish-card">
          <span className="loading-finish-card-label">נותר להעמיס</span>
          <strong className="loading-finish-card-value">{previewTotalRemaining}</strong>
        </div>
      </div>

      <div style={{maxHeight:"55vh",overflowY:"auto",padding:"10px 16px",direction:"rtl"}}>
        {finishPreviewOrders.length === 0 ? (
          <div style={{padding:20,textAlign:"center"}}>אין הזמנות בצפי</div>
        ) : finishPreviewOrders.map((order) => {
          const expected = Number(order.expected || 0);
          const loaded = Number(order.loaded || 0);
          const remaining = Number(order.remaining || 0);
          const gap = expected - loaded;
          const isComplete = expected > 0 && gap === 0 && remaining === 0;
          return (
            <div key={order.order_id} style={{
              border:"1px solid #d5dce7", borderRadius:12, padding:14,
              background:isComplete ? "#f0fdf4" : "#ffffff", marginBottom:12
            }}>
              <div style={{display:"flex",justifyContent:"space-between",alignItems:"center",gap:12,flexWrap:"wrap"}}>
                <div>
                  <strong style={{fontSize:20}}>הזמנה {order.order_number}</strong>
                  <div style={{color:"#64748b",fontSize:14}}>{Array.isArray(order.customer) ? order.customer.join(", ") : (order.customer || "")}</div>
                </div>
                <strong style={{color:isComplete ? "#15803d" : "#b45309"}}>
                  {isComplete ? "✓ הושלמה" : gap > 0 ? `נותרו ${gap} משטחים` : gap < 0 ? `עודף ${Math.abs(gap)} משטחים` : "דורש בדיקה"}
                </strong>
              </div>
              <div style={{display:"flex",gap:18,flexWrap:"wrap",marginTop:10,fontSize:15}}>
                <span>בצפי: <strong>{expected}</strong></span>
                <span>הועמסו: <strong>{loaded}</strong></span>
                <span>במיקומים: <strong>{remaining}</strong></span>
              </div>
              {remaining > 0 && (
                <div style={{marginTop:12,paddingTop:10,borderTop:"1px solid #e2e8f0"}}>
                  <strong style={{display:"block",marginBottom:7}}>מיקומי משטחים שנותרו:</strong>
                  {(order.locations || []).map((loc, index) => (
                    <div key={`${loc.location}-${index}`} style={{
                      display:"flex",justifyContent:"space-between",gap:12,
                      padding:"7px 10px",background:index%2===0 ? "#f1f5f9" : "#fff",borderRadius:6
                    }}>
                      <span>📍 {loc.location}</span>
                      <strong>{loc.remaining} משטחים</strong>
                    </div>
                  ))}
                </div>
              )}
              {(order.exceptions || []).length > 0 && (
                <div style={{marginTop:8,color:"#b91c1c"}}>
                  {order.exceptions.join(" | ")}
                </div>
              )}
            </div>
          );
        })}
      </div>

      <div className="finish-preview-actions">

        <button
          type="button"
          className="finish-preview-cancel"
          onClick={() =>
            setFinishPreviewOpen(false)
          }
        >
          חזרה לסריקות
        </button>

        <button
          type="button"
          className="finish-preview-confirm"
          onClick={async () => {
            setFinishPreviewOpen(false);
            await finishLoading();
          }}
        >
          ✓ אשר סיום העמסה
        </button>

      </div>

    </div>

  </div>
)}
        </div>
    </div>
    </div>
  );
}

