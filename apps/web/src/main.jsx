import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";

import fixture from "../../../contracts/v1/fixtures/mock_session_completed.json";
import page1 from "../../../contracts/v1/fixtures/1.png";
import page2 from "../../../contracts/v1/fixtures/2.png";
const mock = new URLSearchParams(location.search).has("mock");

async function api(url, options) {
  const res = await fetch(url, options);
  const body = await res.json();
  if (!res.ok) throw Error(JSON.stringify(body.message || body));
  return body;
}

function App() {
  const [session, setSession] = useState(mock ? fixture : {});
  const [active, setActive] = useState(null);
  const [filter, setFilter] = useState("All");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = "/sessions/" + session.session_id;
  const issues = session.discrepancies || [];
  const done = session.status === "COMPLETED";

  async function run(data) {
    setBusy(true);
    setActive(null);
    setError("");
    setSession({});
    setFilter("All");
    try {
      if (!data) {
        data = new FormData();
        for (const file of ["invoice.pdf", "contract.json"]) {
          const res = await fetch("/samples/" + file);
          if (!res.ok) throw Error("Thiếu dữ liệu mẫu");
          data.append(file.split(".")[0], await res.blob(), file);
        }
      }
      let s = await api("/sessions", { method: "POST", body: data });
      do {
        if (s.status !== "COMPLETED") setSession(s);
        if (s.status !== "COMPLETED")
          await new Promise((resolve) => setTimeout(resolve, s.poll_after_ms));
        s = await api("/sessions/" + s.session_id);
      } while (
        ["OCR_RUNNING", "MATCHING_RUNNING", "QUEUED"].includes(s.status)
      );
      setSession(s);
      if (s.error) setError(s.error);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function decide(decision) {
    setBusy(true);
    setError("");
    try {
      setSession(
        await api(base + "/decision", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ schema_version: "1.0", decision }),
        }),
      );
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  function highlight(ev) {
    setActive(ev);
    if (ev)
      requestAnimationFrame(() =>
        document
          .getElementById("marker")
          ?.scrollIntoView({ behavior: "smooth", block: "center" }),
      );
  }
  return (
    <main>
      <header>
        ◈ &nbsp; Invoice Desk <small> / Kiểm soát thanh toán</small>
      </header>
      <h1>Đối soát hóa đơn</h1>
      {mock ? (
        <p>Chế độ fixture · chỉ xem</p>
      ) : (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            run(new FormData(e.target));
          }}
        >
          <label>
            Hóa đơn · PDF, PNG, JPG
            <input
              name="invoice"
              required
              type="file"
              accept=".pdf,.png,.jpg,.jpeg"
            />
          </label>
          <label>
            Hợp đồng · JSON
            <input name="contract" required type="file" accept=".json" />
          </label>
          <button disabled={busy}>Đối soát</button>
          <button
            disabled={busy}
            type="button"
            className="light"
            onClick={() => run()}
          >
            Chạy mẫu
          </button>
        </form>
      )}
      {error && <pre role="alert">{error}</pre>}
      {!done && (
        <p>
          {busy
            ? session.status || "Đang tải…"
            : "Chọn hai tệp hoặc chạy mẫu để xem kết quả."}
        </p>
      )}
      {done && (
        <>
          <section>
            <strong className={session.decision}>{session.decision}</strong>{" "}
            {session.contract_id}
            <b>{session.extraction.line_items.length} dòng hàng</b>
            <b>{issues.length} sai lệch</b>
            <small>
              OCR {session.latency_ms.ocr_ms} ms · Khớp{" "}
              {session.latency_ms.match_ms} ms · Tổng{" "}
              {session.latency_ms.total_ms} ms
            </small>
          </section>
          <article>
            <aside>
              <h2>
                Sai lệch{" "}
                <select
                  value={filter}
                  onChange={(e) => setFilter(e.target.value)}
                >
                  {["All", "Critical", "Warning", "Info"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </h2>
              {!issues.length && <p>Chưa phát hiện sai lệch.</p>}
              {issues.map(
                (x, i) =>
                  (filter === "All" || filter === x.severity) && (
                    <button
                      key={i}
                      className="issue"
                      onClick={() => highlight(x.evidence)}
                    >
                      <small className={x.severity}>
                        {x.severity} ·{" "}
                        {x.evidence
                          ? "Trang " + x.evidence.page_number
                          : "Thiếu bằng chứng"}{" "}
                        {x.line && "· Dòng " + x.line}
                      </small>
                      <b>{x.code}</b>
                      {x.actual} → {x.expected}
                    </button>
                  ),
              )}
              <details>
                <summary>Dữ liệu trích xuất</summary>
                <pre>{JSON.stringify(session.extraction, null, 2)}</pre>
              </details>
              <details>
                <summary>Email dự thảo</summary>
                <pre>{session.draft_email}</pre>
              </details>
              <section>
                {["APPROVE", "REVIEW", "REJECT"].map((d) => (
                  <button
                    key={d}
                    disabled={busy || mock}
                    onClick={() => decide(d)}
                  >
                    {d}
                  </button>
                ))}
              </section>
              {session.reviews.length > 0 && (
                <p>Đã lưu · {session.reviews.at(-1).decision}</p>
              )}
              {!mock && (
                <>
                  Tải báo cáo &nbsp; <a href={base + "/report"}>JSON</a> ·{" "}
                  <a href={base + "/report?format=md"}>Markdown</a>
                </>
              )}
            </aside>
            <div className="viewer">
              {Array.from({ length: session.extraction.page_count }, (_, i) => {
                const [x, y, r, b] = active?.bbox || [];
                return (
                  <div className="page" key={i}>
                    <img
                      alt={"Trang " + (i + 1)}
                      src={
                        mock
                          ? [page1, page2][i]
                          : session.artifacts.pdf_pages_url + "/" + (i + 1)
                      }
                    />
                    {active?.page_number === i + 1 && (
                      <div
                        id="marker"
                        style={{
                          left: x * 100 + "%",
                          top: y * 100 + "%",
                          width: (r - x) * 100 + "%",
                          height: (b - y) * 100 + "%",
                        }}
                      />
                    )}
                  </div>
                );
              })}
            </div>
          </article>
        </>
      )}
    </main>
  );
}
createRoot(document.getElementById("root")).render(<App />);
