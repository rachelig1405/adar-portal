import {
  useEffect,
  useMemo,
  useRef,
  useState
} from "react";

import {
  BrowserMultiFormatReader
} from "@zxing/browser";

import {
  BarcodeFormat,
  DecodeHintType
} from "@zxing/library";
import OrderBarcode from "./OrderBarcode";
import { API_URL } from "../config";

export default function Pilot({ onClose ,user}) {
  const [orders, setOrders] = useState([]);
  const [amount, setAmount] = useState("");
   const [notes, setNotes] = useState("");
  const [invoice, setInvoince] = useState("");

  const [orderSearch, setOrderSearch] = useState("");
  const invoiceVideoRef = useRef(null);
  const invoiceControlsRef = useRef(null);

  const [
    invoiceCameraOpen,
    setInvoiceCameraOpen
  ] = useState(false);

  const invoiceScanInProgressRef =
  useRef(false);
 

  const [selectedOrder, setSelectedOrder] = useState(null);

  // Pallet location scans for the currently selected order.
  const [locationScans, setLocationScans] = useState([]);
  const [expectedPallets, setExpectedPallets] = useState(null);
  const [expectedLoading, setExpectedLoading] = useState(false);
  const [locationCameraOpen, setLocationCameraOpen] = useState(false);
  const locationVideoRef = useRef(null);
  const locationControlsRef = useRef(null);
  const locationScanLock = useRef(false);
  const checkIdRef = useRef(crypto.randomUUID());
  const submittedCheckRef = useRef(false);




  const [orderActiveIndex, setOrderActiveIndex] = useState(-1);


  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    async function loadData() {
      setLoading(true);
      setError("");

      try {
        const [ordersResponse] = await Promise.all([
          fetch(`${API_URL}/api/orders/filter_by_status?status=מלוקט&action=0`),
         
        ]);

        const ordersData = await ordersResponse.json();
     

        if (!ordersResponse.ok) {
          throw new Error(
            typeof ordersData.detail === "string"
              ? ordersData.detail
              : "שגיאה בטעינת ההזמנות"
          );
        }

      
        setOrders(Array.isArray(ordersData) ? ordersData : []);
     
      } catch (loadError) {
        console.error(loadError);
        setError(loadError.message || "שגיאה בטעינת הנתונים");
      } finally {
        setLoading(false);
      }
    }

    loadData();
  }, []);

  const filteredOrders = useMemo(() => {
    const query = orderSearch.trim().toLowerCase();

    const result = orders.filter((order) => {
      const searchableText = [
        order.order_number,
        order.customer_name,
        order.display,
        order.amount,
        order.notes,
        order.order_date,
        order.same_customer_date,
        order.employee
      ]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();

      return !query || searchableText.includes(query);
    });

    return result.slice(0, 30);
  }, [orders, orderSearch]);



  async function chooseOrder(order) {
    stopLocationCamera();
    setLocationScans([]);
    setExpectedPallets(null);
    setExpectedLoading(true);
    submittedCheckRef.current = false;
    checkIdRef.current = crypto.randomUUID();
    setSelectedOrder(order);
    setOrderSearch(order.display || order.order_number || "");
    setOrderActiveIndex(-1);
    try {
      const response = await fetch(
        `${API_URL}/api/pallet-check/order/${encodeURIComponent(order.id)}/expected`,
        { credentials: "include" }
      );
      console.log(
  "PALLET EXPECTED AUTH:",
  response.status,
  response.url
);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "לא ניתן לקרוא את כמות המשטחים");
      setExpectedPallets(data.expected);
    } catch (err) {
      setError(err.message);
    } finally {
      setExpectedLoading(false);
    }
  }

  function stopLocationCamera() {
    try { locationControlsRef.current?.stop(); } catch {}
    const stream = locationVideoRef.current?.srcObject;
    stream?.getTracks?.().forEach(track => track.stop());
    if (locationVideoRef.current) locationVideoRef.current.srcObject = null;
    locationControlsRef.current = null;
    setLocationCameraOpen(false);
    locationScanLock.current = false;
  }

  async function startLocationCamera() {
    if (!selectedOrder || locationCameraOpen || saving || submittedCheckRef.current) return;
    setError("");
    locationScanLock.current = false;
    setLocationCameraOpen(true);
    try {
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const video = locationVideoRef.current;
      if (!video) throw new Error("לא נמצא רכיב מצלמה");
      const hints = new Map([
        [DecodeHintType.POSSIBLE_FORMATS, [BarcodeFormat.QR_CODE]],
        [DecodeHintType.TRY_HARDER, true]
      ]);
      const reader = new BrowserMultiFormatReader(hints);
      locationControlsRef.current = await reader.decodeFromConstraints(
        { audio: false, video: { facingMode: { ideal: "environment" } } },
        video,
        (result, error, controls) => {
          if (!result || locationScanLock.current) return;
          const location_code = result.getText()?.trim();
          if (!location_code) return;
          locationScanLock.current = true;
          setLocationScans(prev => [...prev, {
            scan_id: crypto.randomUUID(),
            location_code,
            scanned_at: new Date().toISOString()
          }]);
          try { controls?.stop(); } catch {}
          stopLocationCamera();
        }
      );
    } catch (err) {
      stopLocationCamera();
      setError(err.message || "לא ניתן לסרוק מיקום");
    }
  }

  useEffect(() => () => {
    try { locationControlsRef.current?.stop(); } catch {}
    locationVideoRef.current?.srcObject?.getTracks?.().forEach(track => track.stop());
  }, []);
  useEffect(() => {
  async function checkAuth() {
    try {
      const response = await fetch(
        `${API_URL}/api/auth/me`,
        {
          credentials: "include"
        }
      );

      const data = await response.json();

      console.log("AUTH STATUS:", response.status);
      console.log("AUTH DATA:", data);

    } catch (error) {
      console.error("AUTH ERROR:", error);
    }
  }

  checkAuth();
}, []);




  function handleOrderKeyDown(event) {
    if (selectedOrder) {
      if (event.key === "Escape") {
        setSelectedOrder(null);
        setOrderSearch("");
        setLocationScans([]);
        setExpectedPallets(null);
        stopLocationCamera();
      }

      return;
    }

    if (!filteredOrders.length) {
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();

      setOrderActiveIndex((current) =>
        current < filteredOrders.length - 1 ? current + 1 : 0
      );
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();

      setOrderActiveIndex((current) =>
        current > 0 ? current - 1 : filteredOrders.length - 1
      );
    }

    if (event.key === "Enter" && orderActiveIndex >= 0) {
      event.preventDefault();
      chooseOrder(filteredOrders[orderActiveIndex]);
    }

    if (event.key === "Escape") {
      setOrderSearch("");
      setOrderActiveIndex(-1);
    }
  }

  function handleEmployeeKeyDown(event) {
    if (selectedEmployee) {
      if (event.key === "Escape") {
        setSelectedEmployee(null);
        setEmployeeSearch("");
      }

      return;
    }

    if (!filteredEmployees.length) {
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();

      setEmployeeActiveIndex((current) =>
        current < filteredEmployees.length - 1 ? current + 1 : 0
      );
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();

      setEmployeeActiveIndex((current) =>
        current > 0 ? current - 1 : filteredEmployees.length - 1
      );
    }

    if (event.key === "Enter" && employeeActiveIndex >= 0) {
      event.preventDefault();
      chooseEmployee(filteredEmployees[employeeActiveIndex]);
    }

    if (event.key === "Escape") {
      setEmployeeSearch("");
      setEmployeeActiveIndex(-1);
    }
  }
function stopInvoiceCamera() {
  try {
    invoiceControlsRef.current?.stop();

    if (invoiceVideoRef.current?.srcObject) {
      const tracks =
        invoiceVideoRef.current.srcObject.getTracks();

      tracks.forEach((track) => track.stop());

      invoiceVideoRef.current.srcObject = null;
    }

  } catch (error) {
    console.error(
      "Invoice camera stop error:",
      error
    );
  }

  invoiceControlsRef.current = null;
  setInvoiceCameraOpen(false);
}

async function improveCamera(videoElement) {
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
async function startInvoiceCamera() {
  if (invoiceCameraOpen) {
    return;
  }

  setError("");

  invoiceScanInProgressRef.current = false;

  try {
    setInvoiceCameraOpen(true);

    await new Promise((resolve) => {
      requestAnimationFrame(() => {
        requestAnimationFrame(resolve);
      });
    });

    const videoElement =
      invoiceVideoRef.current;

    if (!videoElement) {
      throw new Error(
        "Invoice video element not available"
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

        (
  result,
  error,
  controlsFromCallback
) => {

  if (!result) {
    if (error) {
      console.log(
        "EAN13 decode error:",
        error.name,
        error.message
      );
    }

    return;
  }

  console.log(
    "EAN13 FOUND:",
    result.getText(),
    result.getBarcodeFormat()
  );

          if (
            invoiceScanInProgressRef.current
          ) {
            return;
          }

         const barcodeValue =
  result.getText()?.trim();

if (!barcodeValue || barcodeValue.length < 7) {
  return;
}

invoiceScanInProgressRef.current = true;

// 7 הספרות הראשונות
const invoiceNumber =
  barcodeValue.slice(0, 7);

setInvoince(invoiceNumber);


// 1. עוצרים את ZXing
try {
  controlsFromCallback?.stop();
} catch (error) {
  console.error(
    "Error stopping ZXing:",
    error
  );
}


// 2. עוצרים פיזית את המצלמה
try {
  const stream =
    invoiceVideoRef.current?.srcObject;

  if (stream) {
    stream
      .getTracks()
      .forEach((track) => {
        track.stop();
      });

        invoiceVideoRef.current.srcObject = null;
        }
      } catch (error) {
        console.error(
          "Error stopping camera stream:",
          error
        );
      }


      // 3. מנקים את ה-controls
      invoiceControlsRef.current = null;


  // 4. סוגרים את חלון המצלמה
        setInvoiceCameraOpen(false);
        }
      );

    invoiceControlsRef.current = controls;
    await improveCamera(videoElement);

  } catch (error) {
    console.error(
      "Invoice scan error:",
      error
    );

    stopInvoiceCamera();

    setError(
      "לא ניתן לפתוח את המצלמה לסריקת החשבונית"
    );
  }
}

  async function submit(event) {
    event.preventDefault();
    if (!selectedOrder?.id) return setError("חובה לבחור הזמנה");
    if (expectedPallets === null) return setError("כמות המשטחים של ההזמנה טרם נטענה");
    if (locationScans.length === 0) return setError("חובה לסרוק לפחות מיקום אחד");

    let confirm_pallet_change = false;
    if (locationScans.length !== expectedPallets) {
      confirm_pallet_change = window.confirm(
        `מספר המשטחים שסרקת (${locationScans.length}) שונה ממספר המשטחים ` +
        `הצפוי להזמנה (${expectedPallets}).\nהאם לעדכן את כמות המשטחים בהזמנה?`
      );
      if (!confirm_pallet_change) return;
    }
    if (saving) return;
    setSaving(true);
    setError("");
    submittedCheckRef.current = true;
    try {
      const response = await fetch(`${API_URL}/api/pallet-check/complete`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_id: selectedOrder.id,
          check_id: checkIdRef.current,
          location_scans: locationScans,
          confirm_pallet_change,
          amount: amount === "" ? null : Number(amount),
          notes: notes === "" ? null : notes,
          invoice: invoice === "" ? null : invoice
        })
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(typeof data.detail === "string" ? data.detail : "שמירת הבדיקה נכשלה");
      }
      alert(`בדיקת ההזמנה נשמרה. נרשמו ${data.pallets_recorded} משטחים.`);
      stopLocationCamera();
      onClose();
    } catch (err) {
      // Keep scan IDs and check ID unchanged for a safe retry.
      setError(`${err.message}. ניתן לנסות שוב לשמור את אותה בדיקה.`);
    } finally {
      setSaving(false);
    }
  }
  useEffect(() => {
  async function checkAuth() {
    try {
      const response = await fetch(
        `${API_URL}/api/auth/me`,
        {
          credentials: "include"
        }
      );

      const data = await response.json();

      alert(
        "AUTH STATUS: " + response.status +
        "\nUSER: " + (data.user?.name || "לא מזוהה")
      );

    } catch (error) {
      alert("AUTH ERROR: " + error.message);
    }
  }

  checkAuth();
}, []);

  return (
    <div className="modal-backdrop">
      <div className="form-window picking-window">
        <div className="form-header">
          <div>
            <div className="frame-kicker">ADAR Portal</div>
            <strong> בדיקת הזמנה</strong>
          </div>

          <button type="button" onClick={onClose}>
            חזרה
          </button>
        </div>

        <form className="order-form" onSubmit={submit}>
          {loading && (
            <div className="form-message">
              טוען הזמנות ...
            </div>
          )}

          {error && (
            <div className="form-error">
              {error}
            </div>
          )}

          <div className="picker-section">
            <label>הזמנה</label>

            <input
              type="text"
              placeholder="הקלד מספר הזמנה או שם לקוח..."
              value={orderSearch}
              disabled={loading}
              autoComplete="off"
              onKeyDown={handleOrderKeyDown}
              onChange={(event) => {
                setOrderSearch(event.target.value);
                setSelectedOrder(null);
                setOrderActiveIndex(-1);
                setLocationScans([]);
                setExpectedPallets(null);
                stopLocationCamera();
                submittedCheckRef.current = false;
              }}
            />

            {!selectedOrder && !loading && (
              <div className="picker-results">
                {filteredOrders.length > 0 ? (
                  filteredOrders.map((order, index) => (
                    <button
                      type="button"
                      key={order.id}
                      className={`picker-row ${
                        orderActiveIndex === index ? "active" : ""
                      }`}
                      onMouseEnter={() => setOrderActiveIndex(index)}
                      onClick={() => chooseOrder(order)}
                    >
                      <div className="picker-main">
                        {order.order_number}
                      </div>

                      <div className="picker-secondary">
                        {order.customer_name || "ללא שם לקוח"}
                      </div>
                       <div className="picker-secondary">
 
                        תאריך אספקה :  {order.order_date || "ללא תאריך אספקה"}  
                      </div>
                    </button>
                  ))
                ) : (
                  <div className="empty-search">
                     לא נמצאו הזמנות מלוקטות
                  </div>
                )}
              </div>
            )}

            {selectedOrder && (
              <div className="selected-record">
                <div>
                  <span>הזמנה שנבחרה</span>
                  <strong  style={{ whiteSpace: "pre-line" }}>{selectedOrder.display}</strong>
               
                  <strong  style={{ whiteSpace: "pre-line" }}>מלקט: {selectedOrder.employee}</strong>
                       {selectedOrder.notes && (
                    <div
                        style={{
                          color: "red",
                          fontWeight: "bold",
                          marginTop: "6px",
                        }}
                      >
                        הערות: {selectedOrder.notes}
                      </div>
                  )}

                    {selectedOrder.same_customer_date && (
                    <div
                        style={{
                          color: "red",
                          fontWeight: "bold",
                          marginTop: "6px",
                        }}
                      >
                         {selectedOrder.same_customer_date}
                      </div>
                       
                  )}
                   <div style={{ marginTop: "16px", textAlign: "center" }}>
                                        <OrderBarcode value={selectedOrder.order_number} />
                   </div>
                </div>

                <button
                  type="button"
                  onClick={() => {
                    setSelectedOrder(null);
                    setOrderSearch("");
                    setLocationScans([]);
                    setExpectedPallets(null);
                    stopLocationCamera();
                    submittedCheckRef.current = false;
                  }}
                >
                  שינוי
                </button>
              </div>
            )}
          </div>
          {selectedOrder && (
            <div className="picker-section" style={{
              padding: 16, border: "1px solid #cbdcf3", borderRadius: 14,
              background: "#f6f9ff", marginTop: 14
            }}>
              <strong>📦 סריקת מיקום לכל משטח</strong>
              <div>
                צפוי: {expectedLoading ? "טוען..." : expectedPallets ?? "לא ידוע"}
                {" | "}נסרקו: {locationScans.length}
              </div>
              <button type="button" className="small-add-button"
                disabled={saving || expectedPallets === null || submittedCheckRef.current}
                onClick={startLocationCamera}>
                📷 סרוק QR של מיקום למשטח נוסף
              </button>
              {locationCameraOpen && (
                <div>
                  <video ref={locationVideoRef} autoPlay playsInline muted
                    style={{width:"100%",maxHeight:350,background:"black",borderRadius:12}} />
                  <button type="button" onClick={stopLocationCamera}>ביטול סריקה</button>
                </div>
              )}
              {locationScans.map((scan, index) => (
                <div key={scan.scan_id} style={{display:"flex",gap:10,alignItems:"center"}}>
                  <span>משטח {index + 1}: {scan.location_code}</span>
                  {!submittedCheckRef.current && (
                    <button type="button" disabled={saving} onClick={() =>
                      setLocationScans(prev => prev.filter(x => x.scan_id !== scan.scan_id))
                    }>הסר</button>
                  )}
                </div>
              ))}
              {submittedCheckRef.current && (
                <small>לאחר ניסיון שמירה, אין לשנות את הסריקות. במקרה של שגיאה נסו שוב לשמור.</small>
              )}
            </div>
          )}
          <label>עדכון כמות</label>

            <input
                type="number"
                min="0"
                step="1"
                placeholder="הקלד מספר"
                value={amount}
                onChange={(event) => setAmount(event.target.value)}
            />
              <label>הערות</label>
            <input
                type="text"
               
                
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
            />
            <label>מספר חשבונית</label>
            <h4>יש לסרוק את ברקוד החשבונית</h4>

{!invoiceCameraOpen && (
  <>
    <button
      type="button"
      onClick={startInvoiceCamera}
      style={{
        width: "100%",
        minHeight: "58px",
        fontSize: "20px",
        fontWeight: "bold",
        cursor: "pointer",
      }}
    >
      📷 סרוק חשבונית
    </button>

    {invoice && (
      <div
        style={{
          marginTop: "12px",
          padding: "14px",
          borderRadius: "10px",
          background: "#dcfce7",
          fontSize: "20px",
          fontWeight: "bold",
          textAlign: "center",
        }}
      >
        מספר חשבונית: {invoice}

        <button
          type="button"
          onClick={() => {
            setInvoince("");
            startInvoiceCamera();
          }}
          style={{
            marginRight: "15px",
          }}
        >
          סרוק מחדש
        </button>
      </div>
    )}
  </>
)}
          {invoiceCameraOpen && (
  <div
    style={{
      marginTop: "15px",
    }}
  >
    <div
      style={{
        position: "relative",
        overflow: "hidden",
        borderRadius: "14px",
        background: "#000",
      }}
    >
      <video
        ref={invoiceVideoRef}
        autoPlay
        playsInline
        muted
        style={{
          width: "100%",
          display: "block",
        }}
      />

      <div
        style={{
    position: "absolute",
    left: "5%",
    right: "5%",
    top: "42%",
    height: "16%",
    border: "3px solid white",
    borderRadius: "10px",
    pointerEvents: "none",
}}
      />
    </div>

    <button
      type="button"
      onClick={stopInvoiceCamera}
      style={{
        width: "100%",
        marginTop: "10px",
        padding: "14px",
        fontSize: "18px",
      }}
    >
      ביטול
    </button>
  </div>
)}
    <label>מספר חשבונית - ידני</label>
            <input
                type="text"
               
                
                value={invoice}
                onChange={(event) => setInvoince(event.target.value)}
            />


          <button
            className="save-button"
            type="submit"
            disabled={
              loading ||
              saving ||
              !selectedOrder 
              
            }
          >
            {saving ? "שומר..." : "בדיקת הזמנה"}
          </button>
        </form>
      </div>
    </div>
  );
}