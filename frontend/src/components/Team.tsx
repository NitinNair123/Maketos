"use client";

import { useEffect, useState } from "react";
import { Fluency, type FluencyReport } from "./Fluency";
import { API_BASE, apiFetch } from "@/lib/api";

type Person = {id:string; name:string; username:string; admin?:boolean};
type Note = {id:string; date:string; message:string; acknowledged:boolean};
type Overview = {trainees:Person[]; coach:Person|null; notes:Note[]};
type Roster = {people:Person[]; links:Record<string,string>};
type Call = FluencyReport & {sections?: {tone?:string; tone_cue?:string; start_s?:number; end_s?:number; confidence?:number; modulation?:number; tip?:string}[]; date:string; kind:string; outcome:string; method:number|null; confidence:number|null; modulation:number|null; skills:Record<string,number>};
type Progress = {trainee:Person; calls:Call[]; notes:Note[]};

async function team<T>(path:string, method="GET", body?:object):Promise<T> {
  const result = await apiFetch(API_BASE+"/api/team"+path, {
    method, cache:"no-store", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  });
  if (!result.ok) throw Error("Could not complete this action. Check the assignment and try again.");
  return result.json();
}

const panel = "glass-panel rounded-3xl p-5 sm:p-6";
const field = "input-field rounded-xl px-3 py-2.5 text-sm w-full min-w-0";
const button = "btn-primary rounded-xl px-4 py-2.5 text-sm disabled:opacity-50";

export function Assignments({version}:{version:string}) {
  const [roster,setRoster] = useState<Roster>();
  const [trainee,setTrainee] = useState("");
  const [coach,setCoach] = useState("");
  const [message,setMessage] = useState("");
  const [busy,setBusy] = useState(false);
  useEffect(()=>{
    let active=true;
    team<Roster>("/assignments").then(data=>{
      if(active){setRoster(data);setTrainee("");setCoach("");}
    }).catch(()=>setMessage("Could not load coaching accounts."));
    return ()=>{active=false;};
  },[version]);
  return <section className={panel}>
    <h2 className="text-lg font-bold">Senior coaching</h2>
    <p className="mt-1 mb-4 text-sm text-slate-300">Assign one senior per trainee. Seniors can see recent scores and send suggestions. Choose the first option to remove access.</p>
    <form className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]" onSubmit={async e=>{
      e.preventDefault();setBusy(true);setMessage("");
      try {
        await team("/assignments/"+trainee,"PUT",{coach_id:coach||null});
        setRoster(old=>old && {...old,links:{...old.links,[trainee]:coach}});
        setMessage(coach?"Senior assigned.":"Access removed.");
      } catch {setMessage("Could not save. Check that both accounts are active and in the same organization.");}
      finally{setBusy(false);}
    }}>
      <label className="min-w-0 text-sm">Trainee
        <select className={field} required disabled={busy} value={trainee} onChange={e=>{setTrainee(e.target.value);setCoach(roster?.links[e.target.value]||"");setMessage("");}}>
          <option value="">Choose trainee</option>
          {roster?.people.filter(p=>!p.admin).map(p=><option key={p.id} value={p.id}>{p.name} · {p.username}</option>)}
        </select>
      </label>
      <label className="min-w-0 text-sm">Senior salesperson
        <select className={field} disabled={!trainee||busy} value={coach} onChange={e=>setCoach(e.target.value)}>
          <option value="">No senior assigned</option>
          {roster?.people.filter(p=>p.id!==trainee).map(p=><option key={p.id} value={p.id}>{p.name} · {p.username}</option>)}
        </select>
      </label>
      <button className={button} disabled={busy||!trainee}>Save assignment</button>
    </form>
    <p role="status" className="mt-2 text-sm text-teal-200">{message}</p>
    <a className="text-sm text-sky-200 underline" href="/team">Open senior dashboard</a>
  </section>;
}

function Notes({notes,ack}:{notes:Note[];ack?:(id:string)=>void}) {
  return <div className="space-y-2">{notes.map(note=><div key={note.id} className="surface-recessed rounded-xl p-3">
    <p className="whitespace-pre-wrap break-words text-sm">{note.message}</p>
    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
      {note.date}
      {note.acknowledged?"Acknowledged":ack?<button className="btn-glass rounded-lg px-3 py-2" onClick={()=>ack(note.id)}>Mark as read</button>:"Awaiting acknowledgement"}
    </div>
  </div>)}</div>;
}

export function CoachingInbox() {
  const [data,setData]=useState<Overview>();
  const [error,setError]=useState("");
  useEffect(()=>{team<Overview>("").then(setData).catch(()=>setError("Could not load coaching updates."));},[]);
  if(error) return <p role="alert">{error}</p>;
  if(!data || (!data.coach && !data.trainees.length)) return null;
  return <section className={panel+" mb-4 space-y-3"}>
    {!!data.trainees.length && <a className="inline-block text-sm font-semibold text-teal-200" href="/team">Senior dashboard · {data.trainees.length} assigned →</a>}
    {data.coach && <><h2>Coaching from {data.coach.name}</h2>
      {!data.notes.length && <p className="text-sm text-slate-300">Your senior can review your scores. Suggestions will appear here.</p>}
      <div className="max-h-56 overflow-y-auto"><Notes notes={data.notes} ack={async id=>{
        try {await team("/acknowledge/"+id,"POST");setData(await team<Overview>(""));}
        catch {setError("Could not update suggestions. Reload to retry.");}
      }}/></div>
    </>}
  </section>;
}

function Trend({name,scores}:{name:string;scores:(number|null)[]}) {
  const values=scores.filter((s):s is number=>typeof s==="number");
  const change=values.length>1?values[0]-values[1]:null;
  return <div className="surface-recessed rounded-xl p-3">
    <div className="text-xs text-slate-300">{name}</div>
    <div className="my-2 flex items-center gap-2 font-mono text-xl">{values[0]??"—"}
      {change!==null && <span className={"text-xs "+(change<0?"text-amber-200":"text-teal-200")}>{change>0?"+":""}{change} pts</span>}
    </div>
    <div className="flex h-10 items-end gap-1">{values.slice().reverse().map((v,i)=>
      <div key={i} title={String(v)} className="max-w-6 flex-1 rounded-t bg-gradient-to-t from-sky-600 to-teal-300" style={{height:Math.max(2,v)+"%"}}/>)}</div>
  </div>;
}

export function SeniorDashboard() {
  const [people,setPeople]=useState<Person[]>();
  const [id,setId]=useState("");
  const [progress,setProgress]=useState<Progress>();
  const [draft,setDraft]=useState("");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [filter,setFilter]=useState("");
  useEffect(()=>{team<Overview>("").then(data=>{setPeople(data.trainees);setId(data.trainees[0]?.id||"");}).catch(()=>setError("Sign in to check your assignments."));},[]);
  useEffect(()=>{
    if(!id)return;
    let active=true;
    team<Progress>("/progress/"+id).then(data=>{if(active)setProgress(data);}).catch(()=>{if(active)setError("No access to this trainee. Reload your assignments.");});
    return ()=>{active=false;};
  },[id]);
  const current=progress?.trainee.id===id?progress:undefined;
  const calls=(current?.calls||[]).filter(c=>!filter||c.kind===filter);
  const skills=Object.entries(calls[0]?.skills||{}).sort((a,b)=>a[1]-b[1]);
  return <main className="mx-auto max-w-5xl space-y-5 px-4 py-8">
    <a href="/" className="text-sm text-sky-200">← PitchCraft</a>
    <header className={panel+" workspace-intro animate-fade-up mt-4"}>
      <h1 className="text-3xl font-bold">Senior dashboard</h1>
      <p className="mt-2 text-sm text-slate-300">Review your trainees’ last 20 completed calls. Branch retries are excluded.</p>
      {people && !people.length && <p className="mt-4">No trainees assigned yet. An admin can link accounts under Senior coaching.</p>}
      {!!people?.length && <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <select className={field} aria-label="Trainee" disabled={busy} value={id} onChange={e=>{setDraft("");setProgress(undefined);setError("");setId(e.target.value);}}>
          {people.map(p=><option key={p.id} value={p.id}>{p.name} · {p.username}</option>)}
        </select>
        <select className={field} aria-label="Call type" value={filter} onChange={e=>setFilter(e.target.value)}>
          <option value="">All calls</option><option value="cold_call">Cold calls</option><option value="warm_inbound">Warm leads</option>
        </select>
      </div>}
    </header>
    {error && <p role="alert" className="text-amber-200">{error}</p>}
    {current && <>
      <section className={panel}>
        <h2 className="text-lg font-semibold">Progress · {calls.length} calls</h2>
        <p className="my-3 text-sm text-slate-300">Latest rated score out of 100 and change from the previous rated call. Bars run oldest to newest. Voice scores reflect sampled delivery. New confidence ratings estimate vocal steadiness from timing and phrase endings. Scoring has changed over time. Use the personal baseline for comparable calls.</p>
        <div className="grid gap-3 sm:grid-cols-3">
          <Trend name="Sales technique" scores={calls.map(c=>c.method)}/>
          <Trend name="Vocal confidence" scores={calls.map(c=>c.confidence)}/>
          <Trend name="Modulation" scores={calls.map(c=>c.modulation)}/>
        </div>
        {!!skills.length && <><h3 className="mt-5 mb-2 font-semibold">For your next one-on-one</h3>
          <p className="mb-4 text-sm text-teal-200">Role-play {skills[0][0].toLowerCase()} together. Ask {current.trainee.name} to try a second approach, then compare the next call.</p>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">{skills.map(([name])=><Trend key={name} name={name} scores={calls.map(c=>c.skills[name]??null)}/>)}</div></>}
        <details className="mt-4"><summary>Call history</summary>
          {calls.map((c,i)=><div key={i} className="flex flex-wrap justify-between gap-2 border-b border-white/10 py-3 text-sm">
            <span>{c.date} · {c.kind?.replaceAll("_"," ")}</span><span>{c.outcome.replaceAll("_"," ")}</span>
            <span>Sales {c.method??"—"} · Confidence {c.confidence??"—"} · Modulation {c.modulation??"—"}</span>
            <Fluency report={c} />
            {c.sections?.map((s,i)=>s.tip && <p key={i} className="col-span-full text-sm text-slate-300">Mic sample {s.start_s}–{s.end_s}s · Confidence {s.confidence} · Modulation {s.modulation} {s.tone && <span className="text-teal-200"> · {s.tone} · {s.tone_cue}</span>} — {s.tip}</p>)}
          </div>)}
        </details>
      </section>
      <section className={panel+" space-y-3"}>
        <h2 className="font-semibold">Suggestions for {current.trainee.name}</h2>
        <form onSubmit={async e=>{
          e.preventDefault();setBusy(true);setError("");
          try {
            await team("/suggest/"+id,"POST",{message:draft.trim()});setDraft("");
            setProgress(await team<Progress>("/progress/"+id));
          } catch {setError("Could not confirm the update. Reload before retrying.");}
          finally{setBusy(false);}
        }}>
          <textarea aria-label="Private suggestion" className={field} rows={3} disabled={busy} maxLength={800} value={draft} onChange={e=>setDraft(e.target.value)} placeholder="Suggest one specific change for the next call…"/>
          <button disabled={busy||!draft.trim()} className={button+" mt-2"}>Send to trainee dashboard</button>
        </form>
        <Notes notes={current.notes}/>
      </section>
    </>}
  </main>;
}
