"use client";

import { useEffect, useId, useRef, useState } from "react";

type CalcTab = "discount" | "gst" | "emi" | "roi";

interface DealCalculatorDrawerProps {
  open: boolean;
  onClose: () => void;
  defaultPrice?: number;
}

const FOCUSABLE_SELECTOR =
  'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])';

function fmtInr(val: number): string {
  if (!Number.isFinite(val)) return "₹0";
  return `₹${Math.round(val).toLocaleString("en-IN")}`;
}

export function DealCalculatorDrawer({
  open,
  onClose,
  defaultPrice = 25000,
}: DealCalculatorDrawerProps) {
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const closeBtnRef = useRef<HTMLButtonElement>(null);
  const previouslyFocusedRef = useRef<HTMLElement | null>(null);
  const inertedNodesRef = useRef<Array<{ el: HTMLElement; prevInert: boolean }>>([]);

  const [tab, setTab] = useState<CalcTab>("discount");
  const [price, setPrice] = useState<number>(defaultPrice);
  const [discountPct, setDiscountPct] = useState<number>(10);
  const [gstInclusive, setGstInclusive] = useState<boolean>(false);
  const [gstRate, setGstRate] = useState<number>(18);
  const [tenureMonths, setTenureMonths] = useState<number>(6);
  const [annualRate, setAnnualRate] = useState<number>(0);
  const [monthlyValue, setMonthlyValue] = useState<number>(12000);

  useEffect(() => {
    if (open && defaultPrice > 0) {
      setPrice(defaultPrice);
    }
  }, [open, defaultPrice]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;

    const restoreInert = () => {
      for (const { el, prevInert } of inertedNodesRef.current) {
        if (el.isConnected) {
          el.inert = prevInert;
        }
      }
      inertedNodesRef.current = [];
    };

    const restoreFocus = () => {
      const target = previouslyFocusedRef.current;
      previouslyFocusedRef.current = null;
      if (target && target.isConnected) {
        target.focus();
      }
    };

    if (open) {
      previouslyFocusedRef.current =
        document.activeElement instanceof HTMLElement ? document.activeElement : null;

      if (!dialog.open) {
        if (typeof dialog.showModal === "function") {
          dialog.showModal();
        } else {
          dialog.setAttribute("open", "");
          // Fallback: make sibling root elements inert when showModal() is unavailable
          const saved: Array<{ el: HTMLElement; prevInert: boolean }> = [];
          const parent = dialog.parentElement;
          if (parent) {
            for (const child of Array.from(parent.children)) {
              if (child !== dialog && child instanceof HTMLElement) {
                saved.push({ el: child, prevInert: child.inert });
                child.inert = true;
              }
            }
          }
          inertedNodesRef.current = saved;
        }
      }

      const raf = window.requestAnimationFrame(() => {
        closeBtnRef.current?.focus();
      });

      const onKeyFallback = (e: KeyboardEvent) => {
        if (e.key === "Escape") {
          e.preventDefault();
          onClose();
        }
      };
      if (typeof dialog.showModal !== "function") {
        window.addEventListener("keydown", onKeyFallback);
      }

      return () => {
        window.cancelAnimationFrame(raf);
        if (typeof dialog.showModal !== "function") {
          window.removeEventListener("keydown", onKeyFallback);
        }
        if (dialog.open) {
          if (typeof dialog.close === "function") {
            dialog.close();
          } else {
            dialog.removeAttribute("open");
          }
        }
        restoreInert();
        restoreFocus();
      };
    }

    if (dialog.open) {
      if (typeof dialog.close === "function") {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    }
    restoreInert();
    restoreFocus();
  }, [open, onClose]);

  const handlePanelKeyDown = (e: React.KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "Tab") return;
    const panel = panelRef.current;
    if (!panel) return;
    const focusable = Array.from(
      panel.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)
    ).filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (focusable.length === 0) return;

    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;

    if (e.shiftKey) {
      if (active === first || !panel.contains(active)) {
        e.preventDefault();
        last.focus();
      }
    } else if (active === last || !panel.contains(active)) {
      e.preventDefault();
      first.focus();
    }
  };

  const safePrice = Math.max(0, Number(price) || 0);
  const savings = safePrice * (Math.max(0, Math.min(90, discountPct)) / 100);
  const finalPrice = safePrice - savings;

  const gstBase = gstInclusive ? safePrice / (1 + gstRate / 100) : safePrice;
  const gstAmount = gstInclusive ? safePrice - gstBase : safePrice * (gstRate / 100);
  const gstTotal = gstInclusive ? safePrice : safePrice + gstAmount;

  const monthlyRate = Math.max(0, annualRate) / 12 / 100;
  const n = Math.max(1, tenureMonths);
  const emi =
    monthlyRate === 0
      ? safePrice / n
      : (safePrice * monthlyRate * Math.pow(1 + monthlyRate, n)) /
        (Math.pow(1 + monthlyRate, n) - 1);
  const totalPayable = emi * n;

  const safeMonthlyVal = Math.max(1, Number(monthlyValue) || 1);
  const paybackMonths = safePrice / safeMonthlyVal;
  const annualRoiMultiple = (safeMonthlyVal * 12) / Math.max(1, safePrice);

  return (
    <dialog
      ref={dialogRef}
      aria-modal="true"
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === dialogRef.current) onClose();
      }}
      className="drawer-dialog"
    >
      {open && (
        <div
          ref={panelRef}
          onKeyDown={handlePanelKeyDown}
          onClick={(e) => e.stopPropagation()}
          className="surface-elevated flex h-full w-full flex-col border-l border-sky-200/20 bg-[#0a1528]/95 p-5 text-slate-100"
        >
          <div className="flex items-center justify-between gap-2 border-b border-slate-400/20 pb-3.5">
            <div>
              <h2 id={titleId} className="text-sm font-semibold text-white">
                Deal Calculator
              </h2>
              <p className="text-xs text-slate-400">Quote exact ₹ numbers without leaving the call</p>
            </div>
            <button
              ref={closeBtnRef}
              type="button"
              onClick={onClose}
              className="btn-glass rounded-lg px-2.5 py-1 text-xs font-medium"
            >
              Close
            </button>
          </div>

          <div
            role="tablist"
            aria-label="Calculator mode"
            className="surface-recessed mt-4 grid grid-cols-4 gap-1 rounded-xl p-1 text-xs font-medium"
          >
            {(
              [
                { id: "discount", label: "Discount" },
                { id: "gst", label: "GST" },
                { id: "emi", label: "EMI" },
                { id: "roi", label: "ROI" },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={tab === item.id}
                onClick={() => setTab(item.id)}
                className={`rounded-lg py-1.5 transition ${
                  tab === item.id ? "btn-segment-active" : "btn-segment-idle"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          <div className="mt-4 flex-1 space-y-4 overflow-y-auto text-xs">
            <label className="block space-y-1.5">
              <span className="text-xs font-medium text-slate-300">List / Deal Price (₹)</span>
              <input
                type="number"
                min={0}
                value={price}
                onChange={(e) => setPrice(Number(e.target.value))}
                className="input-field w-full rounded-xl px-3 py-2.5 font-mono text-sm tabular-nums"
              />
            </label>

            {tab === "discount" && (
              <div className="space-y-3">
                <div className="space-y-2">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-medium text-slate-300">Discount %</span>
                    <span className="font-mono font-semibold tabular-nums text-white">{discountPct}%</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={50}
                    step={1}
                    value={discountPct}
                    onChange={(e) => setDiscountPct(Number(e.target.value))}
                    aria-label="Discount percentage"
                    className="w-full accent-sky-400"
                  />
                  <div className="flex gap-1.5">
                    {[5, 10, 15, 25, 40].map((pct) => (
                      <button
                        key={pct}
                        type="button"
                        aria-pressed={discountPct === pct}
                        onClick={() => setDiscountPct(pct)}
                        className={`flex-1 rounded-lg border py-1.5 font-mono text-[11px] font-medium transition ${
                          discountPct === pct
                            ? "border-sky-300/60 bg-sky-400/20 text-sky-100"
                            : "border-slate-400/20 bg-slate-900/50 text-slate-300 hover:border-sky-200/35 hover:text-white"
                        }`}
                      >
                        {pct}%
                      </button>
                    ))}
                  </div>
                </div>

                <div className="space-y-2 rounded-2xl border border-sky-200/15 bg-[#060f1d]/80 p-4 font-mono tabular-nums">
                  <div className="flex items-center justify-between text-slate-300">
                    <span>Original</span>
                    <span className={discountPct > 0 ? "text-rose-300 line-through decoration-rose-400 decoration-2" : "text-white"}>
                      {fmtInr(safePrice)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-rose-300">
                    <span>Discount ({discountPct}%)</span>
                    <span>-{fmtInr(savings)}</span>
                  </div>
                  <div className="flex items-center justify-between border-t border-slate-400/20 pt-2.5 text-base font-bold text-emerald-300">
                    <span>Final Price</span>
                    <span>{fmtInr(finalPrice)}</span>
                  </div>
                </div>

                {discountPct >= 25 && (
                  <div className="rounded-xl border border-rose-400/35 bg-rose-500/12 px-3.5 py-2.5 text-xs leading-relaxed text-rose-200">
                    Margin warning: {discountPct}% off before proving value can trigger discount suspicion with quality-focused buyers.
                  </div>
                )}
              </div>
            )}

            {tab === "gst" && (
              <div className="space-y-3">
                <div className="flex gap-1.5">
                  <button
                    type="button"
                    aria-pressed={!gstInclusive}
                    onClick={() => setGstInclusive(false)}
                    className={`flex-1 rounded-xl border py-2 text-xs font-medium transition ${
                      !gstInclusive
                        ? "border-sky-300/60 bg-sky-400/20 text-sky-100"
                        : "border-slate-400/20 bg-slate-900/50 text-slate-300 hover:border-sky-200/35 hover:text-white"
                    }`}
                  >
                    Exclusive (+ GST)
                  </button>
                  <button
                    type="button"
                    aria-pressed={gstInclusive}
                    onClick={() => setGstInclusive(true)}
                    className={`flex-1 rounded-xl border py-2 text-xs font-medium transition ${
                      gstInclusive
                        ? "border-sky-300/60 bg-sky-400/20 text-sky-100"
                        : "border-slate-400/20 bg-slate-900/50 text-slate-300 hover:border-sky-200/35 hover:text-white"
                    }`}
                  >
                    Inclusive of GST
                  </button>
                </div>
                <div className="flex gap-1.5">
                  {[5, 12, 18, 28].map((r) => (
                    <button
                      key={r}
                      type="button"
                      aria-pressed={gstRate === r}
                      onClick={() => setGstRate(r)}
                      className={`flex-1 rounded-lg border py-1.5 font-mono text-[11px] font-medium transition ${
                        gstRate === r
                          ? "border-sky-300/60 bg-sky-400/20 text-sky-100"
                          : "border-slate-400/20 bg-slate-900/50 text-slate-300 hover:border-sky-200/35 hover:text-white"
                      }`}
                    >
                      {r}%
                    </button>
                  ))}
                </div>
                <div className="space-y-2 rounded-2xl border border-sky-200/15 bg-[#060f1d]/80 p-4 font-mono tabular-nums">
                  <div className="flex justify-between text-slate-300">
                    <span>Base Value</span>
                    <span className="text-white">{fmtInr(gstBase)}</span>
                  </div>
                  <div className="flex justify-between text-amber-300">
                    <span>GST ({gstRate}%)</span>
                    <span>+{fmtInr(gstAmount)}</span>
                  </div>
                  <div className="flex justify-between border-t border-slate-400/20 pt-2.5 text-base font-bold text-white">
                    <span>Total Invoice</span>
                    <span>{fmtInr(gstTotal)}</span>
                  </div>
                </div>
              </div>
            )}

            {tab === "emi" && (
              <div className="space-y-3">
                <div className="space-y-1.5">
                  <span className="text-xs font-medium text-slate-300">Tenure (months)</span>
                  <div className="grid grid-cols-4 gap-1.5">
                    {[3, 6, 9, 12].map((m) => (
                      <button
                        key={m}
                        type="button"
                        aria-pressed={tenureMonths === m}
                        onClick={() => setTenureMonths(m)}
                        className={`rounded-lg border py-1.5 font-mono text-xs font-medium transition ${
                          tenureMonths === m
                            ? "border-sky-300/60 bg-sky-400/20 text-sky-100"
                            : "border-slate-400/20 bg-slate-900/50 text-slate-300 hover:border-sky-200/35 hover:text-white"
                        }`}
                      >
                        {m} mo
                      </button>
                    ))}
                  </div>
                </div>
                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-slate-300">Annual Interest % (0 = No-Cost EMI)</span>
                  <input
                    type="number"
                    min={0}
                    max={36}
                    step={0.5}
                    value={annualRate}
                    onChange={(e) => setAnnualRate(Number(e.target.value))}
                    className="input-field w-full rounded-xl px-3 py-2.5 font-mono text-sm tabular-nums"
                  />
                </label>
                <div className="space-y-2 rounded-2xl border border-sky-200/15 bg-[#060f1d]/80 p-4 font-mono tabular-nums">
                  <div className="flex justify-between text-base font-bold text-emerald-300">
                    <span>Monthly EMI</span>
                    <span>{fmtInr(emi)}/mo</span>
                  </div>
                  <div className="flex justify-between text-slate-300">
                    <span>Total Payable</span>
                    <span className="text-white">{fmtInr(totalPayable)}</span>
                  </div>
                  <div className="flex justify-between text-slate-300">
                    <span>Interest Cost</span>
                    <span className="text-white">{fmtInr(Math.max(0, totalPayable - safePrice))}</span>
                  </div>
                </div>
              </div>
            )}

            {tab === "roi" && (
              <div className="space-y-3">
                <label className="block space-y-1.5">
                  <span className="text-xs font-medium text-slate-300">Estimated Monthly Value / Savings (₹)</span>
                  <input
                    type="number"
                    min={100}
                    value={monthlyValue}
                    onChange={(e) => setMonthlyValue(Number(e.target.value))}
                    className="input-field w-full rounded-xl px-3 py-2.5 font-mono text-sm tabular-nums"
                  />
                </label>
                <div className="space-y-2 rounded-2xl border border-sky-200/15 bg-[#060f1d]/80 p-4 font-mono tabular-nums">
                  <div className="flex justify-between text-base font-bold text-emerald-300">
                    <span>Payback Period</span>
                    <span>{paybackMonths.toFixed(1)} mo</span>
                  </div>
                  <div className="flex justify-between text-slate-300">
                    <span>Annual Value Created</span>
                    <span className="text-white">{fmtInr(safeMonthlyVal * 12)}</span>
                  </div>
                  <div className="flex justify-between border-t border-slate-400/20 pt-2.5 text-amber-300">
                    <span>1-Year ROI Multiple</span>
                    <span>{annualRoiMultiple.toFixed(1)}×</span>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </dialog>
  );
}
