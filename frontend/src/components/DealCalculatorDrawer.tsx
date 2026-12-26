"use client";

import { useEffect, useState } from "react";

type CalcTab = "discount" | "gst" | "emi" | "roi";

interface DealCalculatorDrawerProps {
  open: boolean;
  onClose: () => void;
  defaultPrice?: number;
}

function fmtInr(val: number): string {
  if (!Number.isFinite(val)) return "₹0";
  return `₹${Math.round(val).toLocaleString("en-IN")}`;
}

export function DealCalculatorDrawer({
  open,
  onClose,
  defaultPrice = 25000,
}: DealCalculatorDrawerProps) {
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
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;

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
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/25 backdrop-blur-[2px] transition-opacity"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Deal Calculator"
    >
      <div
        className="animate-slide-in-right flex h-full w-full max-w-[400px] flex-col border-l border-slate-200 bg-white p-5 text-slate-900 shadow-[0_20px_60px_-15px_rgba(15,23,42,0.18)]"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 pb-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Deal Calculator</h2>
            <p className="text-[11px] text-slate-500">Quote exact ₹ numbers without leaving the call</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-50 hover:text-slate-900"
          >
            Close
          </button>
        </div>

        <div className="mt-4 grid grid-cols-4 gap-1 rounded-xl border border-slate-200/80 bg-slate-100 p-1 text-[11px] font-medium">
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
              onClick={() => setTab(item.id)}
              className={`rounded-lg py-1.5 transition ${
                tab === item.id
                  ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200/70"
                  : "text-slate-600 hover:text-slate-900"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="mt-4 flex-1 space-y-4 overflow-y-auto text-xs">
          <label className="block space-y-1.5">
            <span className="text-[11px] font-medium text-slate-600">List / Deal Price (₹)</span>
            <input
              type="number"
              min={0}
              value={price}
              onChange={(e) => setPrice(Number(e.target.value))}
              className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-sm text-slate-900 transition focus:border-sky-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/15"
            />
          </label>

          {tab === "discount" && (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-medium text-slate-600">Discount %</span>
                  <span className="font-mono font-semibold text-slate-900">{discountPct}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={50}
                  step={1}
                  value={discountPct}
                  onChange={(e) => setDiscountPct(Number(e.target.value))}
                  className="w-full accent-sky-600"
                />
                <div className="flex gap-1.5">
                  {[5, 10, 15, 25, 40].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => setDiscountPct(pct)}
                      className={`flex-1 rounded-lg border py-1 font-mono text-[10px] font-medium transition ${
                        discountPct === pct
                          ? "border-sky-300 bg-sky-50 text-sky-700"
                          : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      {pct}%
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 font-mono">
                <div className="flex items-center justify-between text-slate-600">
                  <span>Original</span>
                  <span className={discountPct > 0 ? "text-rose-600 line-through decoration-rose-500 decoration-2" : "text-slate-900"}>
                    {fmtInr(safePrice)}
                  </span>
                </div>
                <div className="flex items-center justify-between text-rose-600">
                  <span>Discount ({discountPct}%)</span>
                  <span>-{fmtInr(savings)}</span>
                </div>
                <div className="flex items-center justify-between border-t border-slate-200 pt-2 text-base font-bold text-emerald-700">
                  <span>Final Price</span>
                  <span>{fmtInr(finalPrice)}</span>
                </div>
              </div>

              {discountPct >= 25 && (
                <div className="rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-700">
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
                  onClick={() => setGstInclusive(false)}
                  className={`flex-1 rounded-xl border py-2 text-[11px] font-medium transition ${
                    !gstInclusive
                      ? "border-sky-300 bg-sky-50 text-sky-700"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  Exclusive (+ GST)
                </button>
                <button
                  type="button"
                  onClick={() => setGstInclusive(true)}
                  className={`flex-1 rounded-xl border py-2 text-[11px] font-medium transition ${
                    gstInclusive
                      ? "border-sky-300 bg-sky-50 text-sky-700"
                      : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900"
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
                    onClick={() => setGstRate(r)}
                    className={`flex-1 rounded-lg border py-1 font-mono text-[10px] font-medium transition ${
                      gstRate === r
                        ? "border-sky-300 bg-sky-50 text-sky-700"
                        : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                    }`}
                  >
                    {r}%
                  </button>
                ))}
              </div>
              <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 font-mono">
                <div className="flex justify-between text-slate-600">
                  <span>Base Value</span>
                  <span className="text-slate-900">{fmtInr(gstBase)}</span>
                </div>
                <div className="flex justify-between text-amber-700">
                  <span>GST ({gstRate}%)</span>
                  <span>+{fmtInr(gstAmount)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-bold text-slate-900">
                  <span>Total Invoice</span>
                  <span>{fmtInr(gstTotal)}</span>
                </div>
              </div>
            </div>
          )}

          {tab === "emi" && (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <span className="text-[11px] font-medium text-slate-600">Tenure (months)</span>
                <div className="grid grid-cols-4 gap-1.5">
                  {[3, 6, 9, 12].map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setTenureMonths(m)}
                      className={`rounded-lg border py-1.5 font-mono text-[11px] font-medium transition ${
                        tenureMonths === m
                          ? "border-sky-300 bg-sky-50 text-sky-700"
                          : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      {m} mo
                    </button>
                  ))}
                </div>
              </div>
              <label className="block space-y-1.5">
                <span className="text-[11px] font-medium text-slate-600">Annual Interest % (0 = No-Cost EMI)</span>
                <input
                  type="number"
                  min={0}
                  max={36}
                  step={0.5}
                  value={annualRate}
                  onChange={(e) => setAnnualRate(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-sm text-slate-900 transition focus:border-sky-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/15"
                />
              </label>
              <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 font-mono">
                <div className="flex justify-between text-base font-bold text-emerald-700">
                  <span>Monthly EMI</span>
                  <span>{fmtInr(emi)}/mo</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Total Payable</span>
                  <span className="text-slate-900">{fmtInr(totalPayable)}</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Interest Cost</span>
                  <span className="text-slate-900">{fmtInr(Math.max(0, totalPayable - safePrice))}</span>
                </div>
              </div>
            </div>
          )}

          {tab === "roi" && (
            <div className="space-y-3">
              <label className="block space-y-1.5">
                <span className="text-[11px] font-medium text-slate-600">Estimated Monthly Value / Savings (₹)</span>
                <input
                  type="number"
                  min={100}
                  value={monthlyValue}
                  onChange={(e) => setMonthlyValue(Number(e.target.value))}
                  className="w-full rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 font-mono text-sm text-slate-900 transition focus:border-sky-500 focus:bg-white focus:outline-none focus:ring-2 focus:ring-sky-500/15"
                />
              </label>
              <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/80 p-4 font-mono">
                <div className="flex justify-between text-base font-bold text-emerald-700">
                  <span>Payback Period</span>
                  <span>{paybackMonths.toFixed(1)} mo</span>
                </div>
                <div className="flex justify-between text-slate-600">
                  <span>Annual Value Created</span>
                  <span className="text-slate-900">{fmtInr(safeMonthlyVal * 12)}</span>
                </div>
                <div className="flex justify-between border-t border-slate-200 pt-2 text-amber-700">
                  <span>1-Year ROI Multiple</span>
                  <span>{annualRoiMultiple.toFixed(1)}×</span>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
