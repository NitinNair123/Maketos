type Comparison = {median:number; change:number};
export type FluencyReport = {
  fluency?: {language:string; fillers:number; repetitions:number; restarts:number;
    repeat_turns?:number[]; per_minute:number; seconds:number; drill:string|null} | null;
  baseline?: {calls:number; confidence?:Comparison; modulation?:Comparison; per_minute?:Comparison} | null;
};

export function Fluency({report}: {report: FluencyReport}) {
  const {fluency:f, baseline:b} = report;
  if (!f) return null;
  const stats = [
    ["Confidence", b?.confidence], ["Modulation", b?.modulation], ["Events/min", b?.per_minute],
  ] as const;
  return <div className="my-4 w-full min-w-0 rounded-2xl border border-white/10 bg-slate-950/30 p-4 text-sm">
    <div className="flex flex-wrap justify-between gap-2">
      <h3 className="font-semibold">Speech flow · <span className="capitalize">{f.language}</span></h3>
      <span className="text-teal-200">{f.per_minute} events/min</span>
    </div>
    <p className="mt-2 text-slate-200">Fillers {f.fillers} · Repetitions {f.repetitions} · Restarts {f.restarts}</p>
    <p className="mt-1 text-xs text-slate-400">Estimates from {f.seconds}s of sampled audio. Deliberate repetition can sound similar. Counts do not affect scores.</p>
    {!!f.repeat_turns?.length && <p className="mt-2 text-xs text-slate-300">Possible repeated starts in the full voice transcript · turn {f.repeat_turns.join(", ")}. These separate hints are excluded from audio counts.</p>}
    {f.drill && <p className="mt-3 text-teal-100">{f.drill}</p>}
    <div className="mt-4 border-t border-white/10 pt-3">
      <h4 className="font-semibold">Personal baseline</h4>
      {b && b.calls >= 3 ? <>
        <p className="mt-1 text-xs text-slate-400">Median of the last {b.calls} comparable calls in this language and change this call.</p>
        <div className="mt-2 grid gap-2 sm:grid-cols-3">
          {stats.map(([label, stat])=>stat && <div key={label} className="rounded-lg bg-white/5 px-3 py-2">
            <div className="text-xs text-slate-300">{label}</div>
            <strong>{stat.median}</strong> <span className="ml-1 text-teal-200">{stat.change>0?"+":""}{stat.change}</span>
          </div>)}
        </div>
      </> : <p className="mt-1 text-xs text-slate-300">{b ? `${b.calls} of 3 prior calls available. ` : ""}
        Comparisons start after three reviewed calls in this language with at least 30 seconds of usable audio each. Practice branches are excluded.</p>}
    </div>
  </div>;
}
