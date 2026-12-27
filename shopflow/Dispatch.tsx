import { useEffect, useState } from "react";
import { useLive } from "./LiveStore";
import { request } from "./api";
import "./dispatch.css";
type Verdict = "verify" | "short" | "covered";
interface Scan {
  summary: Record<Verdict, number>;
  urgent: number;
  total: number;
  at: string;
  truncated: boolean;
  items: {
    order: string;
    shop: string;
    kind: Verdict;
    due: string | null;
    late: boolean;
    urgent: boolean;
    shortage: Record<string, number>;
    reasons: string[];
  }[];
}
const labels = { verify: "待核实", short: "有缺口", covered: "可覆盖" };
export default function Dispatch() {
  const { state, shopScope, ask, navigate, loading } = useLive();
  const [percent, setPercent] = useState(100);
  const [hours, setHours] = useState(12),
    [refresh, setRefresh] = useState(0);
  const [data, setData] = useState<Scan>(),
    [err, setErr] = useState("");
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (loading) return;
    const ctrl = new AbortController();
    setErr("");
    setData(undefined);
    request<Scan>(
      "/api/shopflow/triage?scope=" +
        encodeURIComponent(shopScope || "all") +
        "&hours=" +
        hours +
        "&limit=30&percent=" +
        percent,
      { signal: ctrl.signal },
    )
      .then((d) => {
        if (!ctrl.signal.aborted) setData(d);
      })
      .catch((e) => {
        if (!ctrl.signal.aborted) setErr(e.message);
      });
    return () => ctrl.abort();
  }, [
    loading,
    state.orders,
    state.products,
    shopScope,
    hours,
    percent,
    refresh,
  ]);
  return (
    <section className="sf">
      <div className="sf-top">
        <div>
          <span className="sf-tag">SHOPFLOW　/　DISPATCH</span>
          <h2>履约优先级</h2>
        </div>
        <div className="sf-actions">
          <select
            aria-label="库存情景"
            value={percent}
            onChange={(e) => setPercent(+e.target.value)}
          >
            <option value={100}>当前库存</option>
            <option value={50}>压力试算 · 可用 50%</option>
            <option value={10}>压力试算 · 可用 10%</option>
          </select>
          <select
            aria-label="临期阈值"
            value={hours}
            onChange={(e) => setHours(Number(e.target.value))}
          >
            {[6, 12, 24, 48].map((n) => (
              <option key={n} value={n}>
                {n} 小时内
              </option>
            ))}
          </select>
          <button onClick={() => setRefresh((t) => t + 1)}>重新试算</button>
          <button
            onClick={() =>
              ask(
                "请使用 shopflow-triage 技能，调用 scan_fulfillment 按 percent=" +
                  percent +
                  " 只读核对当前范围 " +
                  hours +
                  " 小时内的临期订单和库存缺口。请区分预留与试算，列出优先处理事项。",
                [],
                { mode: "draft" },
              )
            }
          >
            ✦ 生成核查提问
          </button>
        </div>
      </div>
      {err ? (
        <p role="alert">{err}</p>
      ) : !data ? (
        <p>正在核对可用库存…</p>
      ) : (
        <>
          <div className="sf-numbers">
            {[
              ["临期及逾期", data.urgent],
              ["资料待核实", data.summary.verify],
              ["库存有缺口", data.summary.short],
              ["库存可覆盖", data.summary.covered],
            ].map(([k, v]) => (
              <div key={k}>
                <span>{k}</span>
                <b>{v}</b>
              </div>
            ))}
          </div>
          <div className="sf-top">
            <span>
              {percent !== 100 ? "假设仅可用 " + percent + "% · " : ""}共{" "}
              {data.total} 单 ·{" "}
              {shopScope === "all" ? "跨店共享主仓" : "仅模拟所选店铺"} ·
              按截止时间整单试算，未锁库
            </span>
            <button aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "收起明细" : "查看依据"}
            </button>
          </div>
          {open && (
            <div className="sf-list">
              {data.items.map((row, index) => (
                <div key={row.shop + "/" + row.order + "/" + index}>
                  <span>
                    {state.shops.find((s) => s.id === row.shop)?.name} ·{" "}
                    {state.orders.find(
                      (o) => o.id === row.order && o.shopId === row.shop,
                    )?.externalId || row.order}
                  </span>
                  <span>
                    {row.late ? "已逾期 " : row.urgent ? "临期 " : ""}
                    {row.due
                      ? new Date(row.due).toLocaleString("zh-CN")
                      : "无时限"}
                  </span>
                  <span>
                    {labels[row.kind]} {row.reasons.join("、")}
                    {Object.entries(row.shortage)
                      .map(([k, v]) => k + " 缺 " + v + " 件")
                      .join(" / ")}
                  </span>
                </div>
              ))}
              <div>
                <span>
                  {data.truncated ? "仅展示前 30 条 · " : ""}快照{" "}
                  {new Date(data.at).toLocaleTimeString()}
                </span>
                <button onClick={() => navigate("orders")}>
                  去订单中心核对 →
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
