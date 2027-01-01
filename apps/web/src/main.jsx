import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
import actions from "../../actions.json";

function Dashboard({ session, highlight, setFilter }) {
  const { header, line_items } = session.extraction;
  const hasGross =
    session.price_basis === "gross" ||
    line_items.some((row) => row.gross_total != null);
  const hasVat = line_items.some((row) => row.vat_rate != null);
  const labels = {
    invoice_number: "Số hóa đơn",
    currency: "Tiền tệ",
    net_terms: "Thanh toán",
    tax_rate: "Thuế suất",
  };
  return (
    <div className="dashboard">
      <h2>{actions[session.decision]}</h2>
      <div className="metrics">
        {Object.entries(labels).map(([key, label]) => (
          <button
            key={key}
            disabled={!header[key]}
            onClick={() => highlight(header[key].evidence)}
          >
            <small>{label}</small>
            {header[key]?.value ?? "Chưa đọc được"}
          </button>
        ))}
      </div>
      <section>
        {["Critical", "Warning", "Info"].map((level) => (
          <button
            key={level}
            className={level}
            onClick={() => {
              setFilter(level);
              highlight(null);
              document
                .querySelector("article")
                .scrollIntoView({ behavior: "smooth" });
            }}
          >
            {level} ·{" "}
            {session.discrepancies.filter((x) => x.severity === level).length}
          </button>
        ))}
      </section>
      {hasGross && (
        <p>
          Đối chiếu đơn giá{" "}
          <strong>
            {session.price_basis === "gross"
              ? "sau thuế (tổng sau thuế ÷ số lượng)"
              : "trước thuế"}
          </strong>
        </p>
      )}
      <div className="rows">
        <table>
          <thead>
            <tr>
              <th>Dòng</th>
              <th>SKU</th>
              <th>Sản phẩm</th>
              <th>Số lượng</th>
              <th>{hasVat ? "Đơn giá trước thuế" : "Đơn giá trên hóa đơn"}</th>
              <th>{hasVat ? "Tổng trước thuế" : "Thành tiền"}</th>
              {hasGross && (
                <>
                  <th>Đơn giá sau thuế</th>
                  <th>Tổng sau thuế</th>
                </>
              )}
              <th>Sai lệch</th>
              <th>Nguồn</th>
            </tr>
          </thead>
          <tbody>
            {line_items.map((row, i) => {
              const issues = session.discrepancies.filter(
                (x) => x.line === i + 1,
              );
              return (
                <tr key={i}>
                  <td>{i + 1}</td>
                  <td>{row.sku || "—"}</td>
                  <td>{row.description}</td>
                  <td>{row.qty}</td>
                  <td>{row.unit_price}</td>
                  <td>{row.line_total}</td>
                  {hasGross && (
                    <>
                      <td>{row.gross_unit_price ?? "—"}</td>
                      <td>{row.gross_total ?? "—"}</td>
                    </>
                  )}
                  <td>
                    {issues.length
                      ? issues.map((x, j) => (
                          <div className={x.severity} key={j}>
                            {x.code}
                          </div>
                        ))
                      : "—"}
                  </td>
                  <td>
                    <button
                      className="light"
                      onClick={() => highlight(row.evidence)}
                    >
                      Trang {row.evidence.page_number}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {!line_items.length && (
        <p>Không đọc được dòng hàng. Vui lòng kiểm tra bản gốc.</p>
      )}
    </div>
  );
}

import fixture from "../../../contracts/v1/fixtures/mock_session_completed.json";
import page1 from "../../../contracts/v1/fixtures/1.png";
import page2 from "../../../contracts/v1/fixtures/2.png";
const mock = new URLSearchParams(location.search).has("mock");

async function request(url, options = {}, binary = false) {
  const res = await fetch(url, {
    signal: AbortSignal.timeout(30000),
    ...options,
    credentials: "same-origin",
  });
  if (!res.ok) {
    if (res.status === 401 && url !== "/me" && url !== "/auth/login")
      location.reload();
    const body = await res.json().catch(() => ({}));
    throw Error(
      [body.error_code, body.message || res.statusText]
        .filter(Boolean)
        .join(" · "),
    );
  }
  return binary ? res.blob() : res.json();
}

function PageImage({ src, ...props }) {
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);
  React.useEffect(() => {
    if (mock) return;
    let objectUrl,
      disposed = false;
    request(src, {}, true)
      .then((blob) => {
        if (!disposed) {
          objectUrl = URL.createObjectURL(blob);
          setUrl(objectUrl);
        }
      })
      .catch(() => {
        if (!disposed) setFailed(true);
      });
    return () => {
      disposed = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [src]);
  if (failed) return <p role="alert">Không tải được {props.alt}</p>;
  return mock || url ? (
    <img {...props} src={mock ? src : url} />
  ) : (
    <p>Đang tải {props.alt}…</p>
  );
}

function App() {
  const [auth, setAuth] = useState(null);
  const [reason, setReason] = useState("");
  const retry = React.useRef(null);
  const api = request;
  const [checking, setChecking] = useState(!mock);
  React.useEffect(() => {
    if (mock) return;
    request("/me")
      .then(setAuth)
      .catch(() => setAuth(null))
      .finally(() => setChecking(false));
  }, []);
  const [session, setSession] = useState(mock ? fixture : {});
  const [active, setActive] = useState(null);
  const [filter, setFilter] = useState("All");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const base = "/sessions/" + session.session_id;
  const issues = session.discrepancies || [];
  const done = session.status === "COMPLETED";

  async function run(data, sid, restart = false) {
    retry.current = { data, sid };
    setReason("");
    setBusy(true);
    setActive(null);
    setError("");
    setSession({});
    setFilter("All");
    try {
      if (!data && !sid) {
        data = new FormData();
        for (const file of ["invoice.pdf", "contract.json"]) {
          const res = await fetch("/samples/" + file);
          if (!res.ok) throw Error("Thiếu dữ liệu mẫu");
          const type = file.endsWith(".pdf")
            ? "application/pdf"
            : "application/json";
          data.append(
            file.split(".")[0],
            new Blob([await res.blob()], { type }),
            file,
          );
        }
      }
      const signal = AbortSignal.timeout(240000);
      const timeout = () => {
        throw Error("Hết thời gian chờ. Thử lại để kiểm tra phiên.");
      };
      const load = async (url, opts) => {
        try {
          return await api(url, { ...opts, signal });
        } catch (e) {
          if (signal.aborted) timeout();
          throw e;
        }
      };
      let s = restart
        ? await load("/sessions/" + encodeURIComponent(sid) + "/retry", {
            method: "POST",
          })
        : sid
          ? await load("/sessions/" + encodeURIComponent(sid))
          : await load("/sessions", { method: "POST", body: data });
      retry.current = { sid: s.session_id };
      let delay = Math.min(2000, Math.max(1000, s.poll_after_ms || 1200));
      while (
        ["OCR_RUNNING", "MATCHING_RUNNING", "QUEUED", "PROCESSING"].includes(
          s.status,
        )
      ) {
        setSession(s);
        await new Promise((resolve) => setTimeout(resolve, delay));
        if (signal.aborted) timeout();
        s = await load("/sessions/" + s.session_id);
        delay = Math.min(2000, delay * 1.3);
      }
      setSession(s);
      if (s.status === "FAILED") setError([s.error_code, s.error].join(" · "));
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
          body: JSON.stringify({
            schema_version: "1.0",
            decision,
            reason: reason.trim(),
            actor_id: auth.actor_id,
            snapshot_hash: session.snapshot_hash,
          }),
        }),
      );
      setReason("");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function download(format) {
    setError("");
    setBusy(true);
    try {
      const blob = await request(
        base +
          "/report?format=" +
          format +
          "&snapshot_hash=" +
          session.snapshot_hash +
          "&actor_id=" +
          encodeURIComponent(auth.actor_id),
        {},
        true,
      );
      const link = document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download =
        session.session_id + "-v" + session.version + "." + format;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 10000);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (checking) return <main role="status">Đang kiểm tra phiên…</main>;
  if (!mock && !auth)
    return (
      <main className="login">
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            const fields = e.currentTarget.elements;
            const username = fields.username.value.trim();
            const password = fields.password.value;
            setError("");
            setBusy(true);
            try {
              setAuth(
                await request("/auth/login", {
                  method: "POST",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({ username, password }),
                }),
              );
            } catch (e) {
              fields.password.value = "";
              setError(e.message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <header>◈ Invoice Desk</header>
          <h1>Đăng nhập</h1>
          <p>Đối soát hóa đơn và kiểm tra chứng từ.</p>
          <label>
            Tên đăng nhập
            <input
              type="text"
              name="username"
              autoComplete="username"
              required
              maxLength={100}
            />
          </label>
          <label>
            Mật khẩu
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              required
              maxLength={256}
            />
          </label>
          {error && <p role="alert">{error}</p>}
          <button disabled={busy}>
            {busy ? "Đang đăng nhập…" : "Đăng nhập"}
          </button>
          <a href="?mock">Xem mẫu chỉ đọc</a>
        </form>
      </main>
    );

  function scrollToEvidence() {
    document.getElementById("marker")?.scrollIntoView({
      behavior: "smooth",
      block: "center",
    });
  }

  function highlight(ev) {
    setActive(ev);
    if (ev) requestAnimationFrame(scrollToEvidence);
  }
  return (
    <main>
      <header>
        ◈ &nbsp; Invoice Desk <small> / Kiểm soát thanh toán</small>
      </header>
      <h1>Đối soát hóa đơn</h1>
      {auth && (
        <section>
          <b>
            {auth.actor_id} · {auth.role}
          </b>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              run(null, e.currentTarget.elements.sid.value.trim());
            }}
          >
            <input
              name="sid"
              required
              placeholder="Mã phiên"
              aria-label="Mã phiên"
              pattern="ses_[0-9]{8}_[0-9a-f]{12}"
            />
            <button disabled={busy}>Mở phiên</button>
          </form>
          <button
            disabled={busy}
            className="light"
            onClick={async () => {
              setBusy(true);
              try {
                await request("/auth/logout", { method: "POST" });
                location.reload();
              } catch (e) {
                setError(e.message);
                setBusy(false);
              }
            }}
          >
            Đăng xuất
          </button>
        </section>
      )}
      {mock ? (
        <p>Chế độ fixture · chỉ xem</p>
      ) : auth.role === "viewer" ? null : (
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
      {session.session_id && (
        <p role="status">
          Phiên <code>{session.session_id}</code> · {session.status}
          {session.snapshot_hash && (
            <span title={session.snapshot_hash}>
              {" "}
              · v{session.version} · {session.snapshot_hash.slice(0, 12)}
            </span>
          )}
        </p>
      )}
      {error && <pre role="alert">{error}</pre>}
      {error && !busy && (
        <button
          onClick={() =>
            done
              ? run(null, session.session_id)
              : run(
                  retry.current.data,
                  retry.current.sid,
                  session.status === "FAILED" && auth.role !== "viewer",
                )
          }
        >
          {done || auth.role === "viewer" ? "Tải lại phiên" : "Thử lại"}
        </button>
      )}
      {!done && !error && !session.session_id && auth?.role !== "viewer" && (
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
          <Dashboard
            session={session}
            highlight={highlight}
            setFilter={setFilter}
          />
          <article>
            <aside>
              <h2>
                Sai lệch{" "}
                <select
                  value={filter}
                  onChange={(e) => {
                    setFilter(e.target.value);
                    setActive(null);
                  }}
                >
                  {["All", "Critical", "Warning", "Info"].map((x) => (
                    <option key={x}>{x}</option>
                  ))}
                </select>
              </h2>
              {!issues.length && <p>Chưa phát hiện sai lệch.</p>}
              {!!issues.length &&
                filter !== "All" &&
                !issues.some((x) => x.severity === filter) && (
                  <p>Không có sai lệch mức {filter}.</p>
                )}
              {issues.map(
                (x, i) =>
                  (filter === "All" || filter === x.severity) && (
                    <button
                      key={i}
                      className="issue"
                      aria-pressed={!!active && active === x.evidence}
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
                      {x.code === "PRICE_VARIANCE" &&
                        session.price_basis === "gross" &&
                        x.line && (
                          <small>
                            Gross worth ÷ Qty ·{" "}
                            {
                              session.extraction.line_items[x.line - 1]
                                .gross_total
                            }{" "}
                            ÷ {session.extraction.line_items[x.line - 1].qty}
                            <br />
                          </small>
                        )}
                      Thực tế {x.actual} → Yêu cầu {x.expected}
                      <b>
                        {actions[x.severity] ||
                          actions[x.code] ||
                          actions.fallback}
                      </b>
                    </button>
                  ),
              )}
              {active && (
                <section aria-live="polite">
                  <b>
                    Trang {active.page_number} ·{" "}
                    {active.source === "ocr" ? "OCR" : "Văn bản PDF"}
                  </b>
                  <pre>{active.raw_text}</pre>
                  <small>
                    bbox [{active.bbox.map((v) => v.toFixed(4)).join(", ")}]
                  </small>
                </section>
              )}
              <details>
                <summary>Dữ liệu trích xuất</summary>
                <pre>{JSON.stringify(session.extraction, null, 2)}</pre>
              </details>
              <details>
                <summary>Email dự thảo</summary>
                <pre>{session.draft_email}</pre>
              </details>
              {auth?.role === "reviewer" && (
                <label>
                  Lý do quyết định
                  <textarea
                    rows={3}
                    maxLength={1000}
                    value={reason}
                    onChange={(e) => setReason(e.target.value)}
                  />
                </label>
              )}
              <section>
                {["APPROVE", "REVIEW", "REJECT"].map((d) => (
                  <button
                    key={d}
                    disabled={
                      busy || auth?.role !== "reviewer" || !reason.trim()
                    }
                    onClick={() => decide(d)}
                  >
                    {d}
                  </button>
                ))}
              </section>
              {session.reviews.map((r) => (
                <p key={r.audit_id}>
                  <b>
                    {r.actor_id} · {r.decision}
                  </b>{" "}
                  · {r.created_at}
                  <br />
                  {r.reason}
                  <br />
                  <small>{r.audit_id}</small>
                </p>
              ))}
              {!mock && (
                <section>
                  Tải báo cáo
                  <button
                    className="light"
                    disabled={busy}
                    onClick={() => download("json")}
                  >
                    JSON
                  </button>
                  <button
                    className="light"
                    disabled={busy}
                    onClick={() => download("md")}
                  >
                    Markdown
                  </button>
                </section>
              )}
            </aside>
            <div className="viewer">
              {Array.from({ length: session.extraction.page_count }, (_, i) => {
                const [x, y, r, b] = active?.bbox || [];
                return (
                  <div className="page" key={session.session_id + i}>
                    <PageImage
                      onLoad={() => {
                        if (active && i + 1 <= active.page_number)
                          scrollToEvidence();
                      }}
                      alt={"Trang " + (i + 1)}
                      src={
                        mock
                          ? [page1, page2][i]
                          : session.artifacts.pdf_pages_url + "/" + (i + 1)
                      }
                    />
                    {active?.page_number === i + 1 && (
                      <svg
                        className="overlay"
                        viewBox="0 0 1 1"
                        preserveAspectRatio="none"
                        aria-hidden="true"
                      >
                        <rect
                          id="marker"
                          x={x}
                          y={y}
                          width={r - x}
                          height={b - y}
                        />
                      </svg>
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
