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
      className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-[3px] transition-opacity"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      aria-label="Deal Calculator"
    >
      <div
        className="animate-slide-in-right flex h-full w-full max-w-[400px] flex-col border-l border-sky-200/25 bg-[#0a2545]/82 p-5 text-sky-50 shadow-[inset_1px_0_0_rgba(255,255,255,0.22),0_20px_50px_rgba(2,14,30,0.75)] backdrop-blur-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-2 border-b border-sky-200/15 pb-3.5">
          <div>
            <h2 className="text-sm font-bold text-white">Deal Calculator</h2>
            <p className="text-[11px] text-sky-200/75">Quote exact ₹ numbers without leaving the call</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg border border-sky-200/20 bg-sky-100/[0.08] px-2.5 py-1 text-xs text-sky-100 transition hover:bg-sky-100/[0.16] hover:text-white"
          >
            Close
          </button>
        </div>

        <div className="mt-4 grid grid-cols-4 gap-1 rounded-xl border border-sky-200/20 bg-[#071c36]/60 p-1 text-[11px] font-medium">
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
                  ? "bg-sky-400/25 text-white shadow-[inset_0_1px_0_rgba(255,255,255,0.28)] ring-1 ring-sky-300/45"
                  : "text-sky-200/70 hover:text-white"
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="mt-4 flex-1 space-y-4 overflow-y-auto text-xs">
          <label className="block space-y-1">
            <span className="text-[11px] text-zinc-400">List / Deal Price (₹)</span>
            <input
              type="number"
              min={0}
              value={price}
              onChange={(e) => setPrice(Number(e.target.value))}
              className="w-full rounded-xl border border-sky-200/[0.22] bg-[#071f3b]/65 px-3 py-2 font-mono text-sm text-white focus:border-emerald-500/60 focus:outline-none"
            />
          </label>

          {tab === "discount" && (
            <div className="space-y-3">
              <div className="space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-zinc-400">Discount %</span>
                  <span className="font-mono font-semibold text-white">{discountPct}%</span>
                </div>
                <input
                  type="range"
                  min={0}
                  max={50}
                  step={1}
                  value={discountPct}
                  onChange={(e) => setDiscountPct(Number(e.target.value))}
                  className="w-full accent-rose-500"
                />
                <div className="flex gap-1.5">
                  {[5, 10, 15, 25, 40].map((pct) => (
                    <button
                      key={pct}
                      type="button"
                      onClick={() => setDiscountPct(pct)}
                      className={`flex-1 rounded-lg border py-1 font-mono text-[10px] transition ${
                        discountPct === pct
                          ? "border-rose-500/50 bg-rose-500/15 text-rose-200"
                          : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400 hover:text-zinc-200"
                      }`}
                    >
                      {pct}%
                    </button>
                  ))}
                </div>
              </div>

              <div className="space-y-2 rounded-2xl border border-sky-200/[0.18] bg-[#0f3660]/64 p-4 font-mono">
                <div className="flex items-center justify-between text-zinc-400">
                  <span>Original</span>
                  <span className={discountPct > 0 ? "text-rose-300/90 line-through decoration-rose-500 decoration-2" : ""}>
                    {fmtInr(safePrice)}
                  </span>
                </div>
                <div className="flex items-center justify-between text-rose-300">
                  <span>Discount ({discountPct}%)</span>
                  <span>-{fmtInr(savings)}</span>
                </div>
                <div className="flex items-center justify-between border-t border-sky-200/[0.18] pt-2 text-base font-bold text-emerald-300">
                  <span>Final Price</span>
                  <span>{fmtInr(finalPrice)}</span>
                </div>
              </div>

              {discountPct >= 25 && (
                <div className="rounded-xl border border-rose-500/35 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200">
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
                      ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                      : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400"
                  }`}
                >
                  Exclusive (+ GST)
                </button>
                <button
                  type="button"
                  onClick={() => setGstInclusive(true)}
                  className={`flex-1 rounded-xl border py-2 text-[11px] font-medium transition ${
                    gstInclusive
                      ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                      : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400"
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
                    className={`flex-1 rounded-lg border py-1 font-mono text-[10px] ${
                      gstRate === r
                        ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                        : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400"
                    }`}
                  >
                    {r}%
                  </button>
                ))}
              </div>
              <div className="space-y-2 rounded-2xl border border-sky-200/[0.18] bg-[#0f3660]/64 p-4 font-mono">
                <div className="flex justify-between text-zinc-300">
                  <span>Base Value</span>
                  <span>{fmtInr(gstBase)}</span>
                </div>
                <div className="flex justify-between text-amber-300">
                  <span>GST ({gstRate}%)</span>
                  <span>+{fmtInr(gstAmount)}</span>
                </div>
                <div className="flex justify-between border-t border-sky-200/[0.18] pt-2 text-base font-bold text-white">
                  <span>Total Invoice</span>
                  <span>{fmtInr(gstTotal)}</span>
                </div>
              </div>
            </div>
          )}

          {tab === "emi" && (
            <div className="space-y-3">
              <div className="space-y-1">
                <span className="text-[11px] text-zinc-400">Tenure (months)</span>
                <div className="grid grid-cols-4 gap-1.5">
                  {[3, 6, 9, 12].map((m) => (
                    <button
                      key={m}
                      type="button"
                      onClick={() => setTenureMonths(m)}
                      className={`rounded-lg border py-1.5 font-mono text-[11px] ${
                        tenureMonths === m
                          ? "border-emerald-500/45 bg-emerald-500/15 text-emerald-200"
                          : "border-sky-200/[0.18] bg-white/[0.03] text-zinc-400"
                      }`}
                    >
                      {m} mo
                    </button>
                  ))}
                </div>
              </div>
              <label className="block space-y-1">
                <span className="text-[11px] text-zinc-400">Annual Interest % (0 = No-Cost EMI)</span>
                <input
                  type="number"
                  min={0}
                  max={36}
                  step={0.5}
                  value={annualRate}
                  onChange={(e) => setAnnualRate(Number(e.target.value))}
                  className="w-full rounded-xl border border-sky-200/[0.22] bg-[#071f3b]/65 px-3 py-2 font-mono text-sm text-white focus:border-emerald-500/60 focus:outline-none"
                />
              </label>
              <div className="space-y-2 rounded-2xl border border-sky-200/[0.18] bg-[#0f3660]/64 p-4 font-mono">
                <div className="flex justify-between text-base font-bold text-emerald-300">
                  <span>Monthly EMI</span>
                  <span>{fmtInr(emi)}/mo</span>
                </div>
                <div className="flex justify-between text-zinc-400">
                  <span>Total Payable</span>
                  <span>{fmtInr(totalPayable)}</span>
                </div>
                <div className="flex justify-between text-zinc-400">
                  <span>Interest Cost</span>
                  <span>{fmtInr(Math.max(0, totalPayable - safePrice))}</span>
                </div>
              </div>
            </div>
          )}

          {tab === "roi" && (
            <div className="space-y-3">
              <label className="block space-y-1">
                <span className="text-[11px] text-zinc-400">Estimated Monthly Value / Savings (₹)</span>
                <input
                  type="number"
                  min={100}
                  value={monthlyValue}
                  onChange={(e) => setMonthlyValue(Number(e.target.value))}
                  className="w-full rounded-xl border border-sky-200/[0.22] bg-[#071f3b]/65 px-3 py-2 font-mono text-sm text-white focus:border-emerald-500/60 focus:outline-none"
                />
              </label>
              <div className="space-y-2 rounded-2xl border border-sky-200/[0.18] bg-[#0f3660]/64 p-4 font-mono">
                <div className="flex justify-between text-base font-bold text-emerald-300">
                  <span>Payback Period</span>
                  <span>{paybackMonths.toFixed(1)} mo</span>
                </div>
                <div className="flex justify-between text-zinc-300">
                  <span>Annual Value Created</span>
                  <span>{fmtInr(safeMonthlyVal * 12)}</span>
                </div>
                <div className="flex justify-between border-t border-sky-200/[0.18] pt-2 text-amber-300">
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
