// V3 extensions: new tabs + sections that augment v2_app.jsx without
// rewriting it. Loaded AFTER v2_app.jsx so `window` has its components.
// Exports onto `window.V3` for use from the root app shim.
(() => {
  const { useState, useEffect, useMemo, useRef } = React;
  if (!window.NUITableSort) {
    function _tableSortValue(v){
      if (v == null || v === "") return null;
      if (Array.isArray(v)) return v.map(_tableSortValue);
      var n = Number(v);
      if (typeof v !== "boolean" && isFinite(n) && String(v).trim() !== "") return n;
      return String(v).toLowerCase();
    }
    function _compareTableValues(a, b){
      a = _tableSortValue(a);
      b = _tableSortValue(b);
      if (Array.isArray(a) || Array.isArray(b)) {
        a = Array.isArray(a) ? a : [a];
        b = Array.isArray(b) ? b : [b];
        var n = Math.max(a.length, b.length);
        for (var i = 0; i < n; i++) {
          var c = _compareTableValues(a[i], b[i]);
          if (c !== 0) return c;
        }
        return 0;
      }
      if (a == null && b == null) return 0;
      if (a == null) return 1;
      if (b == null) return -1;
      if (typeof a === "number" && typeof b === "number") return a === b ? 0 : (a < b ? -1 : 1);
      return String(a).localeCompare(String(b), undefined, {numeric:true, sensitivity:"base"});
    }
    function _ntSortRows(rows, sort, getters){
      var arr = Array.isArray(rows) ? rows : [];
      var key = sort && sort.key;
      var dir = sort && sort.dir === "desc" ? -1 : 1;
      var getter = getters && getters[key];
      if (!getter) return arr.slice();
      return arr.map(function (row, idx) { return {row:row, idx:idx}; })
        .sort(function (a, b) {
          var cmp = _compareTableValues(getter(a.row), getter(b.row));
          return cmp ? cmp * dir : a.idx - b.idx;
        })
        .map(function (x) { return x.row; });
    }
    function _ntUseTableSort(defaultKey, defaultDir){
      const [sort, setSort] = React.useState({key: defaultKey, dir: defaultDir || "asc"});
      const onSort = React.useCallback(function (key) {
        setSort(function (prev) {
          if (prev.key !== key) return {key:key, dir:"asc"};
          return {key:key, dir: prev.dir === "asc" ? "desc" : "asc"};
        });
      }, []);
      return [sort, onSort];
    }
    function _ntSortHeader({id, label, sort, onSort, className, title}){
      const active = sort && sort.key === id;
      const dir = active ? sort.dir : "";
      return (
        <th className={className || ""} aria-sort={active ? (dir === "asc" ? "ascending" : "descending") : "none"} title={title || "Sort column"}>
          <button type="button" onClick={()=>onSort(id)} className="sort-hdr">
            <span>{label}</span>
            <span className={"sort-mark"+(active ? " on" : "")}>{active ? (dir === "asc" ? "ASC" : "DESC") : "SORT"}</span>
          </button>
        </th>
      );
    }
    window.NUITableSort = { SortHeader: _ntSortHeader, sortRows: _ntSortRows, useTableSort: _ntUseTableSort };
  }
  const SortHeader = window.NUITableSort && window.NUITableSort.SortHeader;
  const sortRows = window.NUITableSort && window.NUITableSort.sortRows;
  const useTableSort = window.NUITableSort && window.NUITableSort.useTableSort;

  // ===== Unified system-status chip (one indicator, popover lists every service) =====
  function SystemStatus(){
    const [open,setOpen] = useState(false);
    const ref = useRef(null);
    useEffect(()=>{
      const h = e => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
      document.addEventListener("mousedown", h);
      return ()=>document.removeEventListener("mousedown", h);
    },[]);
    const dp = NTStore.dataPipeline;
    const fresh = dp.upnlStream.freshS;
    // INT-029: /component-health returns {components: [{component_id, state,
    // severity, …}]} — an ARRAY, not the {name: {state, note}} shape the
    // OLD code assumed. Map to the chip-friendly shape; severity-derived
    // tone respects RUNNING/DEGRADED/STOPPED states.
    const ch = NTData._componentHealth || {};
    const componentRows = Array.isArray(ch.components) ? ch.components : [];
    const liveServices = componentRows.map(c => {
      const st = String(c.state || "").toUpperCase();
      const norm = st === "RUNNING" ? "running" : st === "DEGRADED" ? "degraded" : st === "STOPPED" || st === "ERROR" ? "stopped" : "unknown";
      return {
        k:     c.component_type ? c.component_type.replace(/_NTStrategy$/, "") : c.component_id,
        state: norm,
        note:  (c.trader_id || "") + (c.severity ? " · " + c.severity : ""),
      };
    });
    // INT-029: also surface the three /admin/health subsystems (sqlite, pg,
    // pg_upnl) so the operator's "ALL SYSTEMS N/M" tally reflects the
    // backend-reported subsystem count, not just the SSE-stream pseudo-row.
    const adminH = (NTData._adminHealth && NTData._adminHealth.subsystems) || {};
    const subsystemRows = ["sqlite","pg","pg_upnl"].map(k => {
      const s = adminH[k];
      if (!s || !s.configured) return null;
      const norm = s.ok ? "running" : "stopped";
      return { k, state: norm, note: s.reason ? String(s.reason).slice(0,80) : "ok" };
    }).filter(Boolean);
    const services = [
      { k:"SSE / uPnL stream", state: fresh<1?"running":fresh<5?"degraded":"stopped",
        note: "fresh "+fresh.toFixed(1)+"s · "+dp.sseClients.length+" client(s)"
              + (liveServices.length ? " · "+dp.upnlStream.inEvtS.toFixed(1)+" evt/s" : "") },
      ...subsystemRows,
      ...liveServices,
    ];
    const degraded = services.filter(s=>s.state==="degraded").length;
    const down = services.filter(s=>s.state==="stopped").length;
    const tone = down>0 ? "error" : degraded>0 ? "paused" : "running";
    const label = down>0 ? "ISSUES" : degraded>0 ? "DEGRADED" : "ALL SYSTEMS";
    const okCount = services.filter(s=>s.state==="running").length;
    return (
      <div ref={ref} style={{position:"relative"}}>
        <button
          className="chip"
          onClick={()=>setOpen(v=>!v)}
          title="Live system status · click for details"
          style={{fontSize:10,padding:"4px 10px",display:"inline-flex",alignItems:"center",gap:8,cursor:"pointer",background:"var(--bg-3)",border:"1px solid var(--line)",height:30}}
        >
          <span className={"s-dot "+tone} style={{width:6,height:6}}/>
          <span className="mono" style={{letterSpacing:"0.06em",fontWeight:500}}>{label}</span>
          <span className="dim" style={{fontFamily:"var(--font-mono)",fontSize:10}}>{okCount}/{services.length}</span>
        </button>
        {open && (
          <div style={{position:"absolute",right:0,top:"calc(100% + 8px)",width:320,background:"var(--bg-2)",border:"1px solid var(--line-2)",borderRadius:"var(--radius)",padding:"10px 0",zIndex:120,boxShadow:"0 12px 32px rgba(0,0,0,0.22)"}}>
            <div style={{padding:"4px 14px 10px",display:"flex",alignItems:"center",justifyContent:"space-between",borderBottom:"1px solid var(--line)"}}>
              <div>
                <div style={{fontSize:12,fontWeight:600}}>System status</div>
                <div className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)",marginTop:2}}>
                  {okCount} ok · {degraded} degraded · {down} down
                </div>
              </div>
              <span className="chip" style={{fontSize:9,padding:"2px 6px"}}>LIVE · Binance Demo</span>
            </div>
            <div style={{maxHeight:360,overflow:"auto"}}>
              {services.map((svc,i)=>(
                <div key={i} style={{display:"flex",alignItems:"flex-start",gap:10,padding:"8px 14px",borderBottom: i<services.length-1?"1px dashed color-mix(in oklab, var(--line) 60%, transparent)":"none"}}>
                  <span className={"s-dot "+(svc.state==="running"?"running":svc.state==="degraded"?"paused":"error")} style={{width:6,height:6,flexShrink:0,marginTop:5}}/>
                  <div style={{flex:1,minWidth:0}}>
                    <div className="mono" style={{fontSize:12,fontWeight:500}}>{svc.k}</div>
                    <div className="dim" style={{fontSize:10.5,marginTop:1,lineHeight:1.4}}>{svc.note}</div>
                  </div>
                  <span className="mono" style={{fontSize:10,color: svc.state==="running"?"var(--pos)":svc.state==="degraded"?"var(--warn)":"var(--neg)",textTransform:"uppercase",letterSpacing:"0.04em",flexShrink:0,marginTop:1}}>{svc.state==="running"?"ok":svc.state}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    );
  }

  // ===== SSE status dot (global freshness indicator) =====
  function SSEDot(){
    const dp = NTStore.dataPipeline;
    const fresh = dp.upnlStream.freshS;
    const tone = fresh < 1 ? "pos" : fresh < 5 ? "warn" : "neg";
    const comp = dp.upnlStream.compStates;
    const label = tone==="pos" ? "LIVE" : tone==="warn" ? "LAG" : "STALE";
    return (
      <span
        className="chip"
        title={`SSE clients ${dp.sseClients.length} · uPnL stream fresh ${fresh.toFixed(1)}s ago · components ${comp.running}/${comp.running+comp.degraded+comp.stopped} running`}
        style={{fontSize:10,padding:"2px 7px",display:"inline-flex",alignItems:"center",gap:6,cursor:"help"}}
      >
        <span className={"s-dot "+(tone==="pos"?"running":tone==="warn"?"paused":"error")}/>
        <span className="mono" style={{letterSpacing:"0.06em"}}>{label}</span>
        <span className="dim" style={{fontFamily:"var(--font-mono)"}}>· {dp.sseClients.length} cli</span>
      </span>
    );
  }

  // ===== Component states chip strip (condensed summary + popover on click) =====
  function CompStatesChips(){
    const [open,setOpen] = useState(false);
    const ref = useRef(null);
    const liveHealth = NTData._componentHealth || {};
    const states = Object.keys(liveHealth).length > 0 ? liveHealth : {
      NUIBridge:  { state:"unknown", note:"awaiting data…" },
      ExecEngine: { state:"unknown", note:"awaiting data…" },
      RiskEngine: { state:"unknown", note:"awaiting data…" },
      DataEngine: { state:"unknown", note:"awaiting data…" },
      MessageBus: { state:"unknown", note:"awaiting data…" },
    };
    useEffect(()=>{
      const h = e => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
      document.addEventListener("mousedown", h);
      return ()=>document.removeEventListener("mousedown", h);
    },[]);
    const entries = Object.entries(states);
    const degraded = entries.filter(([,v])=>v.state==="degraded").length;
    const running  = entries.filter(([,v])=>v.state==="running").length;
    const tone = degraded > 0 ? "paused" : "running";
    return (
      <div ref={ref} style={{position:"relative"}}>
        <button
          className="chip"
          title="NT components · click for details"
          onClick={()=>setOpen(v=>!v)}
          style={{fontSize:10,padding:"2px 8px",display:"inline-flex",alignItems:"center",gap:6,cursor:"pointer",background:"var(--bg-3)",border:"1px solid var(--line)"}}
        >
          <span className={"s-dot "+tone} style={{width:5,height:5}}/>
          <span className="mono" style={{letterSpacing:"0.04em"}}>{running}/{entries.length} comp</span>
        </button>
        {open && (
          <div style={{position:"absolute",right:0,top:"calc(100% + 6px)",width:260,background:"var(--bg-2)",border:"1px solid var(--line-2)",borderRadius:"var(--radius)",padding:10,zIndex:120,boxShadow:"0 8px 28px rgba(0,0,0,0.20)"}}>
            <div className="uc dim mb" style={{fontSize:10,marginBottom:8}}>NT components</div>
            {entries.map(([k,v])=>(
              <div key={k} style={{display:"flex",alignItems:"center",gap:8,padding:"5px 0",borderBottom:"1px dashed color-mix(in oklab, var(--line) 50%, transparent)"}}>
                <span className={"s-dot "+(v.state==="running"?"running":v.state==="degraded"?"paused":"error")} style={{width:6,height:6,flexShrink:0}}/>
                <span className="mono" style={{fontSize:11,fontWeight:500,minWidth:80}}>{k}</span>
                <span className="dim" style={{fontSize:10,fontFamily:"var(--font-mono)"}}>{v.note}</span>
              </div>
            ))}
          </div>
        )}
      </div>
    );
  }

  // ===== Performance tab (merges Profit · Stats · PnL periods) =====
  // (T-P2-07: the Execution quality sub-panel was removed — endpoint + view dropped.)
  // Combined per the user direction: "combine where necessary".
  // Audit-FIX: paginated + searchable extended-stats block. The /stats
  // endpoint returns up to thousands of per-symbol stat names; rendering
  // them all at once dragged the browser. This block paginates 50 at a
  // time with a search filter; no behaviour change for strategies with
  // <50 stats.
  function ExtendedStatsBlock({s}){
    const [q, setQ] = useState("");
    const [limit, setLimit] = useState(50);
    const all = (window.NTData && NTData._portfolioStatsAll) || {};
    const bucket = all[s.id] || all[s.code] || null;
    if (!bucket) return null;
    const rs = bucket.returns_stats || {};
    const ps = bucket.pnl_stats     || {};
    const allRows = [...Object.entries(rs), ...Object.entries(ps)]
      .sort((a,b) => a[0].localeCompare(b[0]));
    if (!allRows.length) return null;
    const ql = q.trim().toLowerCase();
    const filtered = ql
      ? allRows.filter(([name]) => name.toLowerCase().includes(ql))
      : allRows;
    const visible = filtered.slice(0, limit);
    const hidden = filtered.length - visible.length;
    return (<>
      <div className="sect" style={{display:"flex",alignItems:"baseline",justifyContent:"space-between",flexWrap:"wrap",gap:8}}>
        <span>Statistics · portfolio_stats table
          <span className="dim" style={{fontWeight:400,fontSize:11,marginLeft:8,textTransform:"none",letterSpacing:0}}>
            {visible.length} of {filtered.length}{filtered.length !== allRows.length ? ` (filtered from ${allRows.length})` : ""}
          </span>
        </span>
        <input className="input search" placeholder="search statistic…"
          value={q} onChange={e=>{setQ(e.target.value); setLimit(50);}}
          style={{maxWidth:240,fontSize:11}}/>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto",maxHeight:320}}>
        <table className="row-tbl">
          <thead><tr><th>Statistic</th><th className="r">Value</th><th>Calculated at</th></tr></thead>
          <tbody>
            {visible.map(([name, row])=>(
              <tr key={name}>
                <td className="mono" style={{fontSize:11}}>{name}</td>
                <td className="r mono">{Number.isFinite(+row.value)?(+row.value).toFixed(4):String(row.value)}</td>
                <td className="mono dim" style={{fontSize:10}}>{row.calculated_at}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {hidden > 0 && (
        <div style={{marginTop:6,fontSize:11}}>
          <button className="ibtn" onClick={()=>setLimit(l => l + 200)} style={{fontSize:11}}>
            Show {Math.min(200, hidden)} more
          </button>
          <span className="dim" style={{marginLeft:10}}>{hidden} more — type to filter or click to load</span>
        </div>
      )}
    </>);
  }

  function PerformanceTab({s}){
    const [period,setPeriod] = useState("daily"); // daily | weekly | monthly
    const daily = NTStore.pnlPeriods[s.id] || [];
    const weekly = NTStore.pnlWeekly[s.id] || [];
    const monthly = NTStore.pnlMonthly[s.id] || [];
    const aggregated = useMemo(()=>{
      if (period==="daily") return daily;
      if (period==="weekly") return weekly;
      if (period==="monthly") return monthly;
      return [];
    },[daily,weekly,monthly,period]);
    const knownDaily = daily.filter(d=>Number.isFinite(Number(d.v)));
    const winN = knownDaily.filter(d=>d.v>0).length;
    const lossN = knownDaily.filter(d=>d.v<=0).length;
    const winRate = winN / Math.max(1, knownDaily.length);
    const avgWin = knownDaily.filter(d=>d.v>0).reduce((a,x)=>a+x.v,0) / Math.max(1,winN);
    const avgLoss = knownDaily.filter(d=>d.v<=0).reduce((a,x)=>a+x.v,0) / Math.max(1,lossN);
    // T-P2-07: the "Execution quality" panel + its execQuality helpers were removed.
    // The /execution_quality endpoint + the execution_quality view over the dead
    // order_attempts table were dropped (Q-P2i); the source had never carried data.

    return (<>
      {/* Summary strip */}
      <div className="kpi-strip" style={{gridTemplateColumns:"repeat(6, 1fr)"}}>
        <div className="kpi"><div className="k-l">Sharpe · 30d</div><div className="k-v tnum">{Number.isFinite(+s.sharpe)?(+s.sharpe).toFixed(2):"—"}</div><div className="k-s">calmar {Number.isFinite(+s.calmar)?(+s.calmar).toFixed(2):"—"}</div></div>
        <div className="kpi"><div className="k-l">Max drawdown</div><div className="k-v tnum" style={{color:"var(--neg)"}}>{Number.isFinite(s.mdd)?s.mdd.toFixed(2)+"%":"Unavailable"}</div><div className="k-s">from peak {$fmt.usd(s.peakEquity,0)}</div></div>
        <div className="kpi"><div className="k-l">Win rate · daily</div><div className="k-v tnum">{(winRate*100).toFixed(0)}%</div><div className="k-s">{winN} up · {lossN} down</div></div>
        <div className="kpi"><div className="k-l">Avg win / loss</div><div className="k-v tnum" style={{fontSize:17}}><span style={{color:"var(--pos)"}}>{$fmt.signedUsd(avgWin,0)}</span> / <span style={{color:"var(--neg)"}}>{$fmt.signedUsd(avgLoss,0)}</span></div><div className="k-s">payoff {(Math.abs(avgWin/avgLoss)||0).toFixed(2)}×</div></div>
        <div className="kpi"><div className="k-l">Trades</div><div className="k-v tnum">{Number.isFinite(+s.trades)?s.trades:"—"}</div><div className="k-s">since deploy</div></div>
        <div className="kpi"><div className="k-l">MTD</div><div className="k-v tnum" style={{color: (+s.pnlMtd)>=0?"var(--pos)":"var(--neg)"}}>{$fmt.signedUsd(s.pnlMtd,0)}</div><div className="k-s">pct {Number.isFinite(+s.pnlMtd/+s.initEquity)?((+s.pnlMtd/+s.initEquity)*100).toFixed(2)+"%":"—"}</div></div>
      </div>

      {/* PnL periods chart */}
      <div className="sect" style={{display:"flex",alignItems:"baseline",justifyContent:"space-between"}}>
        <span>PnL by period</span>
        <div className="view-seg">
          {["daily","weekly","monthly"].map(p=>(
            <button key={p} className={period===p?"on":""} onClick={()=>setPeriod(p)}>{p[0].toUpperCase()+p.slice(1)}</button>
          ))}
        </div>
      </div>
      <PnlBars rows={aggregated} period={period}/>

      {/* T-P2-07: "Execution quality · last 24h" hl-grid removed (endpoint + view
          dropped; source table order_attempts was dead — never carried data). */}

      {/* Extended portfolio_stats — Audit-FIX: backend can return thousands
          of per-symbol stat names (NS4 had 7540 pnl_stats with names like
          "Win Rate_币安人生"). Rendering 7K rows in a non-paginated table
          dragged the browser. Show 50 by default + a search filter +
          rendered count, so operators can drill in without freezing. */}
      <ExtendedStatsBlock s={s}/>

      {/* Per-strategy comparison table */}
      <div className="sect">Peer comparison · all strategies</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}}>
        <table className="row-tbl">
          {/* T-P2-07: Slippage / Fill latency / Rejects columns removed — they were
              fed by the retired execQuality store (/execution_quality endpoint deleted). */}
          <thead><tr><th>Strategy</th><th className="r">Sharpe</th><th className="r">MDD</th><th className="r">Calmar</th></tr></thead>
          <tbody>
            {NTStore.strategies.map(x=>{
              const hilite = x.code===s.code ? { background:"var(--bg-3)" } : {};
              return (
                <tr key={x.id} style={hilite}>
                  <td className="mono" style={{fontWeight:500,fontSize:12}}>{x.code} <span className="dim" style={{fontSize:11,fontWeight:400}}>· {x.name}</span></td>
                  <td className="r mono">{x.sharpe.toFixed(2)}</td>
                  <td className="r mono" style={{color:"var(--neg)"}}>{Number.isFinite(x.mdd)?x.mdd.toFixed(1)+"%":"Unavailable"}</td>
                  <td className="r mono">{x.calmar.toFixed(2)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>);
  }

  function PnlBars({rows, period}){
    const w = 900, h = 140, pad = 4;
    if (!rows || rows.length===0) return <div className="dim" style={{padding:20}}>No data.</div>;
    const fmtDate = (t) => {
      if (!t) return "unknown";
      const d = new Date(t);
      return Number.isFinite(d.getTime()) ? d.toISOString().slice(0,10) : "unknown";
    };
    const vals = rows.map(r=>Number(r.v)).filter(Number.isFinite);
    const max = Math.max(...vals, 1), min = Math.min(...vals, -1);
    const range = max - min;
    const barW = (w - pad*2) / rows.length - 1.5;
    const zeroY = pad + (max/range) * (h - pad*2);
    return (
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:"14px 16px"}}>
        <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" style={{display:"block",width:"100%",height:h}}>
          <line x1={pad} x2={w-pad} y1={zeroY} y2={zeroY} stroke="var(--line-2)" strokeWidth="0.5"/>
          {rows.map((r,i)=>{
            const x = pad + i*((w - pad*2)/rows.length) + 1;
            const value = Number(r.v);
            if (!Number.isFinite(value)) {
              return <g key={i}>
                <line x1={x + Math.max(1,barW)/2} x2={x + Math.max(1,barW)/2} y1={pad} y2={h-pad} stroke="var(--warn)" strokeWidth="1.2" strokeDasharray="3 3"/>
                <circle cx={x + Math.max(1,barW)/2} cy={zeroY} r="3" fill="var(--bg-2)" stroke="var(--warn)" strokeWidth="1.4"/>
                <title>{r.label || fmtDate(r.t)} · Unknown bucket · closed coverage {r.coverage_known||0}/{r.coverage_total||0} · not plotted as zero</title>
              </g>;
            }
            const valFromZero = value;
            const barH = Math.abs(valFromZero/range) * (h - pad*2);
            const y = value >= 0 ? zeroY - barH : zeroY;
            const color = value >= 0 ? "var(--pos)" : "var(--neg)";
            return <rect key={i} x={x} y={y} width={Math.max(1,barW)} height={Math.max(1,barH)} fill={color} opacity={0.85}>
              <title>{r.label || fmtDate(r.t)} · {value>=0?"+":""}{value.toFixed(0)} · {r.trade_count||0} trades</title>
            </rect>;
          })}
        </svg>
        <div className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)",display:"flex",justifyContent:"space-between",marginTop:6}}>
          <span>{rows[0].label || fmtDate(rows[0].t)}</span>
          <span>{rows.length} {period==="daily"?"days":period==="weekly"?"weeks":"months"} · Σ {$fmt.signedUsd(rows.reduce((a,x)=>Number.isFinite(Number(x.v))?a+Number(x.v):a,0),0)}</span>
          <span>{rows[rows.length-1].label || fmtDate(rows[rows.length-1].t)}</span>
        </div>
      </div>
    );
  }

  // ===== Commands tab (expanded action surface — all 9 controls + Locks embed) =====
  function CommandsTab({s, onAction}){
    const locks = NTStore.locks.filter(l => l.strat === s.code);
    const A = (opts) => () => onAction(opts);
    const controls = [
      { k:"start",     label:"Start strategy",  desc:"Boot the container if it isn't running. State → RUNNING.",
        tone:"", btn:"Start", sev:"med", scope:s.code,
        eff:["docker start "+s.container, "Actor reconnects to MessageBus", "State rehydrated from PG"],
        enabled: s.status==="stopped" },
      { k:"stop",      label:"Stop strategy",   desc:"Stop the container. Positions remain on Binance.",
        tone:"neg", btn:"Stop", sev:"high", scope:s.code,
        eff:["docker stop "+s.container,"Strategy process killed","Open positions NOT closed"],
        confirmWord:"STOP", enabled: s.status!=="stopped" },
      { k:"pause",     label:"Pause entries",   desc:"Block new entries; existing legs keep running.",
        tone:"warn", btn:"Pause", sev:"med", scope:s.code,
        eff:["New signals → rejected","Exits + stops → still active"],
        enabled: s.status==="running" },
      { k:"resume",    label:"Resume entries",  desc:"Re-enable new signals.",
        tone:"", btn:"Resume", sev:"med", scope:s.code,
        eff:["New signals accepted","Strategy state → RUNNING"],
        enabled: s.status!=="running" },
      { k:"force-exit",label:"Force-exit all",  desc:"Flatten every open leg on this strategy. Choose market or limit — unfilled limit legs escalate to market after 30s.",
        tone:"neg", btn:"Force exit", sev:"high", scope:s.code+" · "+s.openPositions+" legs",
        eff:(v)=>[s.openPositions+" positions → "+(v.orderType==="limit"?"post at mark (30s timeout)":"market-close"),"Unrealised "+$fmt.signedUsd(s.pnlUnrealised)+" realised","Entries paused after"],
        inputs:[{
          key:"orderType", kind:"radio", label:"Order type", default:"market",
          options:[{value:"market",label:"Market · all legs"},{value:"limit",label:"Limit @ mark · 30s"}],
          hint:(v)=> v==="limit" ? "Each leg posts at its own LTP. Unfilled legs escalate to market after 30s." : "All "+s.openPositions+" legs hit market simultaneously."
        }],
        confirmWord:"EXIT "+s.code, enabled: s.openPositions>0 },
      { k:"kill",      label:"Kill strategy",   desc:"Emergency halt — force-exit (market, all legs) + pause + flag.",
        tone:"neg", btn:"Kill", sev:"high", scope:s.code,
        eff:["Force-exit all legs at MARKET","Entries halted","kill flag set in nui_metadata","No container restart"],
        confirmWord:"KILL "+s.code },
      { k:"reset-halt",label:"Reset drawdown halt", desc:"Clear a tripped drawdown halt. Entries resume after cooldown.",
        tone:"warn", btn:"Reset halt", sev:"high", scope:s.code,
        eff:["halt_tripped flag → false","Cooldown timer starts (15m)","Audit entry written"],
        confirmWord:"RESET" },
      { k:"reload",    label:"Reload config (hot)", desc:"Re-read strategy YAML; apply runtime-safe keys only.",
        tone:"", btn:"Reload", sev:"med", scope:s.code,
        eff:["YAML reparsed","Hot-reload keys applied","Restart-required keys ignored with warning"] },
      { k:"reconcile", label:"Force reconciliation", desc:"Run a reconciliation cycle against Binance positionRisk now.",
        tone:"", btn:"Reconcile", sev:"low", scope:s.code,
        eff:["Fetch positions from Binance","Compare vs PG live_trades","Drift → reconciliation_log"] },
    ];
    return (<>
      <div className="sect" style={{marginTop:0}}>Controls <span className="dim" style={{fontWeight:400,fontSize:11,marginLeft:8,textTransform:"none",letterSpacing:0}}>9 actions · severity-gated · every click lands in the audit log</span></div>
      <div className="ctl-grid">
        <div className="ctl-card">
          <h4>Runtime</h4>
          {controls.slice(0,4).map(c=>(
            <div key={c.k} className="ctl-row">
              <div><div className="ctl-t">{c.label}</div><div className="ctl-d">{c.desc}</div></div>
              <button className={"ibtn "+c.tone} disabled={c.enabled===false}
                onClick={A({title:c.label,scope:c.scope,severity:c.sev,description:c.desc,effects:c.eff,confirmWord:c.confirmWord,confirmLabel:c.btn,inputs:c.inputs})}>{c.btn}</button>
            </div>
          ))}
        </div>
        <div className="ctl-card">
          <h4>Recovery &amp; emergency</h4>
          {controls.slice(4,7).map(c=>(
            <div key={c.k} className="ctl-row">
              <div><div className="ctl-t">{c.label}</div><div className="ctl-d">{c.desc}</div></div>
              <button className={"ibtn "+c.tone} disabled={c.enabled===false}
                onClick={A({title:c.label,scope:c.scope,severity:c.sev,description:c.desc,effects:c.eff,confirmWord:c.confirmWord,confirmLabel:c.btn,inputs:c.inputs})}>{c.btn}</button>
            </div>
          ))}
        </div>
        <div className="ctl-card" style={{gridColumn:"1 / -1"}}>
          <h4>Configuration</h4>
          {controls.slice(7).map(c=>(
            <div key={c.k} className="ctl-row">
              <div><div className="ctl-t">{c.label}</div><div className="ctl-d">{c.desc}</div></div>
              <button className={"ibtn "+c.tone}
                onClick={A({title:c.label,scope:c.scope,severity:c.sev,description:c.desc,effects:c.eff,confirmWord:c.confirmWord,confirmLabel:c.btn,inputs:c.inputs})}>{c.btn}</button>
            </div>
          ))}
        </div>
      </div>

      {/* Locks embedded */}
      <div className="sect">Instrument locks &amp; cooldowns <span className="dim" style={{fontWeight:400,fontSize:11,marginLeft:8,textTransform:"none",letterSpacing:0}}>{locks.length} symbol{locks.length===1?"":"s"} currently gated for this strategy</span></div>
      <LocksTable rows={locks} onAction={onAction}/>
    </>);
  }

  // ===== Locks table (per-symbol gates) =====
  function LocksTable({rows, onAction, showStrat=false}){
    if (!rows || rows.length===0){
      return <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:24,textAlign:"center",color:"var(--text-3)"}}>No active locks · all symbols tradeable.</div>;
    }
    const stateMap = {
      LOCKED:   { cls:"neg",  tip:"Entries blocked" },
      WATCH:    { cls:"warn", tip:"Flagged · entries still allowed" },
      COOLDOWN: { cls:"info", tip:"Auto-clears when timer expires" },
    };
    return (
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}}>
        <table className="row-tbl">
          <thead><tr>
            <th>Symbol</th>{showStrat && <th>Strategy</th>}
            <th>State</th><th>Reason</th><th>Since</th><th>Until</th><th>Note</th><th className="r">Action</th>
          </tr></thead>
          <tbody>
            {rows.map((l,i)=>{
              const sm = stateMap[l.state] || stateMap.WATCH;
              const untilMs = l.until ? l.until - Date.now() : null;
              return (
                <tr key={i}>
                  <td className="mono" style={{fontWeight:500}}>{l.sym}</td>
                  {showStrat && <td className="mono" style={{fontSize:12}}>{l.strat}</td>}
                  <td><span className={"chip "+sm.cls} style={{fontSize:10}} title={sm.tip}>{l.state}</span></td>
                  <td className="mono dim" style={{fontSize:11}}>{l.reason}</td>
                  <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(l.since)}</td>
                  <td className="mono dim" style={{fontSize:11}}>
                    {untilMs==null ? <span>manual</span> : untilMs<0 ? <span className="pos">clearing…</span> : fmtDur(untilMs)}
                  </td>
                  <td className="dim" style={{fontSize:12}}>{l.note}</td>
                  <td className="r">
                    <div className="ibtn-row" style={{justifyContent:"flex-end"}}>
                      <button className="ibtn warn" onClick={()=>onAction && onAction({title:"Clear lock",scope:l.strat+" · "+l.sym,severity:"med",description:"Manually clear this lock and allow entries immediately.",effects:["Lock "+l.state+" → cleared","Next signal on "+l.sym+" will be accepted","Audit entry written"],confirmLabel:"Clear"})}>Clear</button>
                      {l.state!=="LOCKED" && <button className="ibtn" title="Force-lock this symbol">Lock</button>}
                    </div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    );
  }
  function fmtDur(ms){
    const s = Math.round(ms/1000);
    if (s < 60) return s+"s";
    if (s < 3600) return Math.round(s/60)+"m";
    if (s < 86400) return Math.round(s/3600)+"h "+Math.round((s%3600)/60)+"m";
    return Math.round(s/86400)+"d";
  }

  // ===== Metadata tab =====
  function MetadataTab({s}){
    const md = s.metadata || {};
    return (<>
      <div className="sect" style={{marginTop:0}}>Strategy metadata</div>
      <div className="hl-grid">
        <div className="hl-cell"><div className="h-l">Class</div><div className="h-v" style={{fontFamily:"var(--font-mono)",fontSize:14}}>{md.class}</div><div className="h-s">{s.container}</div></div>
        <div className="hl-cell"><div className="h-l">Git SHA</div><div className="h-v" style={{fontFamily:"var(--font-mono)",fontSize:14}}>{md.gitSha}</div><div className="h-s">YAML hash {md.ymlHash}</div></div>
        <div className="hl-cell"><div className="h-l">Deployed</div><div className="h-v">{$fmt.ago(md.deployedAt)}</div><div className="h-s">by {md.deployer}</div></div>
        <div className="hl-cell"><div className="h-l">Bar period</div><div className="h-v">{md.barPeriod}</div><div className="h-s">universe {md.universeSize} sym</div></div>
      </div>

      <div className="sect">nui_metadata (system-wide k-v)</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        <table className="row-tbl">
          <thead><tr><th>Key</th><th>Value</th><th>Scope</th><th className="r">Updated</th><th className="r">Edit</th></tr></thead>
          <tbody>
            {NTStore.nuiMetadata.map((m,i)=>(
              <tr key={i}>
                <td className="mono" style={{fontWeight:500,fontSize:12}}>{m.k}</td>
                <td className="mono">{m.v}</td>
                <td><span className="chip" style={{fontSize:10}}>{m.scope}</span></td>
                <td className="r mono dim" style={{fontSize:11}}>{$fmt.ago(m.updated)}</td>
                <td className="r">{m.editable ? <button className="ibtn">Edit</button> : <span className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)"}}>read-only</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>);
  }

  // ===== Orders tab (extends original — adds order_events stream) =====
  function OrdersTab({s}){
    const myFills  = NTStore.fills.filter(f => f.strat === s.code);
    const myEvents = NTStore.orderEvents.filter(e => e.strat === s.code);
    const [view,setView] = useState("fills"); // fills | events
    return (<>
      <div style={{display:"flex",alignItems:"baseline",justifyContent:"space-between",marginBottom:10}}>
        <div className="uc dim">Order activity</div>
        <div className="view-seg">
          <button className={view==="fills"?"on":""} onClick={()=>setView("fills")}>Fills</button>
          <button className={view==="events"?"on":""} onClick={()=>setView("events")}>Event stream</button>
        </div>
      </div>
      {view==="fills" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
          <table className="row-tbl">
            <thead><tr><th>When</th><th>Symbol</th><th>Side</th><th>Kind</th><th className="r">Px</th><th className="r">Qty</th><th className="r">Fee</th><th>Status</th></tr></thead>
            <tbody>
              {myFills.length===0 && <tr><td colSpan="8" style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No recent fills.</td></tr>}
              {myFills.map((f,i)=>(
                <tr key={i}>
                  <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(f.t)}</td>
                  <td className="mono" style={{fontWeight:500}}>{f.sym}</td>
                  <td><span className={"chip "+(f.side.includes("sell")?"neg":"pos")} style={{fontSize:10}}>{f.side}</span></td>
                  <td className="mono dim" style={{fontSize:11}}>{f.kind}</td>
                  <td className="r mono">{$fmt.qty(f.px)}</td>
                  <td className="r mono">{$fmt.qty(f.qty)}</td>
                  <td className="r mono dim">{f.fee.toFixed(3)}</td>
                  <td><span className="chip pos" style={{fontSize:10}}>FILLED</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {view==="events" && (
        <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}}>
          <table className="row-tbl">
            <thead><tr><th>When</th><th>Order id</th><th>Symbol</th><th>Side</th><th>Type</th><th>State</th><th className="r">Qty</th><th className="r">Filled</th><th className="r">Avg px</th><th>Note</th></tr></thead>
            <tbody>
              {myEvents.length===0 && <tr><td colSpan="10" style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No events.</td></tr>}
              {myEvents.map((e,i)=>{
                const stTone = e.state==="FILLED"?"pos":e.state==="REJECTED"||e.state==="CANCELLED"?"neg":e.state==="PARTIAL"?"warn":"info";
                return (
                  <tr key={i}>
                    <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(e.t)}</td>
                    <td className="mono dim" style={{fontSize:11}}>{e.orderId}</td>
                    <td className="mono">{e.sym}</td>
                    <td><span className={"chip "+(e.side==="buy"?"pos":"neg")} style={{fontSize:10}}>{e.side}</span></td>
                    <td className="mono dim" style={{fontSize:11}}>{e.type}</td>
                    <td><span className={"chip "+stTone} style={{fontSize:10}}>{e.state}</span></td>
                    <td className="r mono">{$fmt.qty(e.qty)}</td>
                    <td className="r mono">{$fmt.qty(e.filled)}{e.filled>0 && <span className="dim" style={{fontSize:10}}> · {Math.round(e.filled/e.qty*100)}%</span>}</td>
                    <td className="r mono">{e.avg!=null?$fmt.qty(e.avg):<span className="dim">—</span>}</td>
                    <td className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)"}}>{e.reason || (e.kind==="stop" ? "SL" : "")}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </>);
  }

  // ===== Data pipeline section (folded into Health) =====
  function DataPipelineSection(){
    const dp = NTStore.dataPipeline;
    return (<>
      <div className="sect">Data pipeline · SSE / uPnL / PG subscribers</div>
      <div className="hl-grid">
        <div className="hl-cell"><div className="h-l">uPnL stream freshness</div><div className="h-v" style={{color: dp.upnlStream.freshS<1?"var(--pos)":"var(--warn)"}}>{dp.upnlStream.freshS.toFixed(1)}<span className="dim" style={{fontSize:12}}> s</span></div><div className="h-s">p95 lag {dp.upnlStream.lagP95Ms}ms</div></div>
        <div className="hl-cell"><div className="h-l">Event throughput</div><div className="h-v">{Number.isFinite(dp.upnlStream.inEvtS)?dp.upnlStream.inEvtS.toFixed(1):"—"}<span className="dim" style={{fontSize:12}}> /s in</span></div><div className="h-s">{Number.isFinite(dp.upnlStream.outEvtS)?dp.upnlStream.outEvtS.toFixed(1):"—"} /s out · fan-out {dp.upnlStream.inEvtS>0?((dp.upnlStream.outEvtS/dp.upnlStream.inEvtS).toFixed(2)+"×"):"—"}</div></div>
        <div className="hl-cell"><div className="h-l">SSE clients</div><div className="h-v">{dp.sseClients.length}</div><div className="h-s">{dp.sseClients.map(c=>c.id).join(" · ")}</div></div>
        <div className="hl-cell"><div className="h-l">Portfolio stats</div><div className="h-v">{dp.portfolioStats.lastPublishS.toFixed(1)}<span className="dim" style={{fontSize:12}}> s</span></div><div className="h-s">compute {dp.portfolioStats.computeMs}ms · {dp.portfolioStats.clientsReceiving} rx</div></div>
      </div>

      <div style={{display:"grid",gridTemplateColumns:"1.2fr 1fr",gap:0,border:"1px solid var(--line)",background:"var(--bg-2)",marginTop:14}}>
        <div style={{padding:14,borderRight:"1px solid var(--line)"}}>
          <div className="uc dim mb">SSE topics</div>
          <table className="row-tbl" style={{marginTop:4}}>
            <thead><tr><th>Topic</th><th className="r">evt/s</th><th className="r">Last</th><th className="r">Clients</th></tr></thead>
            <tbody>
              {dp.sseTopics.map((t,i)=>(
                <tr key={i}>
                  <td className="mono" style={{fontSize:12,fontWeight:500}}>{t.topic}</td>
                  <td className="r mono">{t.evtPerS.toFixed(2)}</td>
                  <td className="r mono dim" style={{fontSize:11}}>{$fmt.ago(t.lastEvt)}</td>
                  <td className="r mono">{t.clients}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div style={{padding:14}}>
          <div className="uc dim mb">PostgreSQL subscribers</div>
          <table className="row-tbl" style={{marginTop:4}}>
            <thead><tr><th>Writer</th><th>State</th><th className="r">Last write</th><th className="r">rows/min</th></tr></thead>
            <tbody>
              {dp.pgSubs.map((p,i)=>(
                <tr key={i}>
                  <td className="mono" style={{fontSize:12,fontWeight:500}}>{p.name}</td>
                  <td><span className="chip pos" style={{fontSize:10}}>{p.state.toUpperCase()}</span></td>
                  <td className="r mono dim" style={{fontSize:11}}>{p.lastWriteS}s ago</td>
                  <td className="r mono">{p.rowsPerMin}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>);
  }

  // ===== Recon panel (expanded) =====
  function ReconPanel({ onAction }){
    const recon = NTStore.systemHealth.recon;
    const accountingPool = NTStore.account && NTStore.account.pool;
    const accountingResetPoolId = accountingPool && accountingPool.id;
    const accountingRecon = NTStore.accountingReconciliation;
    const capitalSummary = NTStore.capitalSummary || {};
    const strategyAccounting = capitalSummary.strategy_accounting || {};
    const reservationHealth = strategyAccounting.reservation_health || null;
    const capitalPoolId = reservationHealth && reservationHealth.pool_id;
    const capitalPanelPoolId = capitalPoolId || accountingResetPoolId
      || (strategyAccounting.pool && strategyAccounting.pool.key);
    const reservationMode = ["off","observe","enforce"].includes(String(strategyAccounting.reservation_mode || "off").toLowerCase())
      ? String(strategyAccounting.reservation_mode || "off").toLowerCase() : "off";
    const accountingFresh = !!(window.NTData && NTData._capitalSummaryIsFresh
      && NTData._capitalSummaryIsFresh(capitalSummary));
    const reservationHealthAsOf = Date.parse(reservationHealth && reservationHealth.source_fresh_at || "");
    const reservationMaxAgeSeconds = Number(strategyAccounting.display_max_age_seconds);
    const reservationHealthAgeMs = Date.now() - reservationHealthAsOf;
    const reservationStrategiesValid = !!reservationHealth
      && Array.isArray(reservationHealth.strategies);
    const reservationHealthFresh = !!reservationHealth
      && reservationStrategiesValid
      && Number.isFinite(reservationHealthAsOf)
      && Number.isInteger(reservationMaxAgeSeconds)
      && reservationMaxAgeSeconds >= 1 && reservationMaxAgeSeconds <= 30
      && reservationHealthAgeMs >= -1000
      && reservationHealthAgeMs <= reservationMaxAgeSeconds * 1000;
    const capitalRows = reservationStrategiesValid
      ? reservationHealth.strategies : [];
    const exactMaxDeployable = value => /^(0|[1-9][0-9]*)(?:\.[0-9]+)?$/.test(
      String(value == null ? "" : value)
    );
    const canonicalStrategyId = value => /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(
      String(value == null ? "" : value)
    );
    const fixed3 = value => {
      const match = /^(0|[1-9][0-9]*)(?:\.([0-9]+))?$/.exec(String(value == null ? "" : value));
      if (!match) return "";
      const fraction = (match[2] || "").padEnd(3, "0");
      if (/[^0]/.test(fraction.slice(3))) return "";
      return match[1]+"."+fraction.slice(0,3);
    };
    const capitalRowsReady = capitalRows.length > 0 && capitalRows.every(row =>
      row && row.block_reason == null && exactMaxDeployable(row.max_deployable)
    );
    const capitalOperationsReady = accountingFresh
      && !!capitalPoolId
      && reservationHealthFresh
      && !reservationHealth.block_reason
      && capitalRowsReady;
    const resetStrategyIds = capitalRows.map(row=>row && row.strategy_id).sort();
    const resetRowsReady = capitalRows.length > 0
      && new Set(resetStrategyIds).size === capitalRows.length
      && capitalRows.every(row => row && canonicalStrategyId(row.strategy_id)
        && exactMaxDeployable(row.realized_wallet));
    const accountingResetReady = String(strategyAccounting.mode || "").toLowerCase() === "display"
      && reservationHealthFresh
      && reservationHealth.epoch_state === "ACTIVE"
      && reservationHealth.pool_eligibility === "ELIGIBLE"
      && capitalPoolId === accountingResetPoolId
      && !!accountingRecon
      && typeof reservationHealth.epoch_id === "string"
      && reservationHealth.epoch_id.length > 0
      && reservationHealth.epoch_id === accountingRecon.epoch_id
      && resetRowsReady;
    const recoveryActionsReady = capitalOperationsReady && reservationMode === "enforce";
    const reservationRows = capitalRows.reduce((rows, strategy) => rows.concat(
      (Array.isArray(strategy.reservations) ? strategy.reservations : []).map(reservation =>
        Object.assign({strategy_id:strategy.strategy_id}, reservation)
      )
    ), []);
    useEffect(()=>{
      if (!accountingResetPoolId || !window.NTBus || !NTBus.refreshAccountingReconciliation) return;
      NTBus.refreshAccountingReconciliation(accountingResetPoolId).catch(function(error){
        NTBus.toast("Accounting reconciliation unavailable", String(error && error.message || error), "warn");
      });
    },[accountingResetPoolId]);
    const perStrat = NTStore.strategies.map(s => ({
      code: s.code, name: s.name, r: s.reconcile
    }));
    const stateTone = (st) => ({clean:"pos",pending:"warn",drift:"warn",conflict:"neg"}[st] || "info");
    return (<>
      <div className="sect">Reconciliation · Binance as source of truth</div>
      <div className="hl-grid">
        <div className="hl-cell"><div className="h-l">Last cycle</div><div className="h-v">{recon.lastRunS}<span className="dim" style={{fontSize:12}}> s ago</span></div><div className="h-s">next in {Math.max(0,60-recon.lastRunS)}s · every 60s</div></div>
        <div className="hl-cell"><div className="h-l">Symbols checked</div><div className="h-v">{recon.symbolsChecked}</div><div className="h-s">across {(NTStore.strategies||[]).length} strategies</div></div>
        <div className="hl-cell"><div className="h-l">Conflicts</div><div className="h-v" style={{color: recon.conflicts>0?"var(--warn)":"var(--pos)"}}>{recon.conflicts}</div><div className="h-s">drift &gt; tolerance</div></div>
        <div className="hl-cell"><div className="h-l">State</div><div className="h-v" style={{textTransform:"capitalize"}}>{recon.state}</div><div className="h-s">{recon.detail}</div></div>
      </div>

      {accountingResetPoolId && <div data-testid="accounting-reset-controls" style={{border:"1px solid var(--line)",background:"var(--bg-2)",marginTop:14,padding:14}}>
        <div style={{display:"flex",alignItems:"center",justifyContent:"space-between",gap:12,flexWrap:"wrap"}}>
          <div>
            <div className="uc dim mb">Accounting pool reset · explicit signed proof</div>
            <div style={{display:"flex",gap:8,alignItems:"center",flexWrap:"wrap"}}>
              <span className="chip info">{accountingRecon ? accountingRecon.status : "LOADING"}</span>
              {accountingRecon && accountingRecon.epoch_state && <span className="chip pos">{accountingRecon.epoch_state}</span>}
              <span className="mono dim" style={{fontSize:11}}>{accountingResetPoolId}</span>
            </div>
            <div className="dim" style={{fontSize:11,marginTop:6}}>
              {accountingRecon && accountingRecon.entry_authorization_enabled
                ? "Entry authorization enabled"
                : "Entries remain blocked until an independent authorization step"}
            </div>
          </div>
          <button className="btn danger" disabled={!accountingResetReady} onClick={()=>onAction({
            title:"Fetch signed reset preview",
            scope:"Accounting pool · "+accountingResetPoolId,
            severity:"med",
            description:"Fetch fresh signed Binance evidence and bind one complete absolute target-realized-wallet vector. This step does not mutate an epoch.",
            inputs:[{
              key:"reason",kind:"text",label:"Required reason",default:"operator-requested reset",required:true,mono:false,
              placeholder:"Operational reason for this accounting reset",
            }].concat(capitalRows.map(row=>({
              key:"target:"+row.strategy_id,kind:"text",label:row.strategy_id+" target realized wallet",
              testId:"accounting-reset-target-"+row.strategy_id,
              default:fixed3(row.realized_wallet),required:true,pattern:"^(?:0|[1-9][0-9]*)\\.[0-9]{3}$",
              placeholder:"0.000",
            }))),
            effects:["Require fresh, flat, orderless signed evidence","Bind the complete sorted strategy target vector","Create a short-lived immutable preview","Write an operator audit record"],
            confirmLabel:"Fetch signed preview",
            _accountingAction:"preview",
            _accountingPoolId:accountingResetPoolId,
            _accountingStrategyIds:resetStrategyIds,
          })}>Preview accounting reset</button>
        </div>
        {!accountingResetReady && <div className="chip neg" style={{marginTop:10}}>Reset target authority unavailable</div>}
      </div>}

      {capitalPanelPoolId && <div data-testid="capital-adjustment-controls" style={{border:"1px solid var(--line)",background:"var(--bg-2)",marginTop:14,padding:14}}>
        <div style={{display:"flex",alignItems:"center",justifyContent:"space-between",gap:12,flexWrap:"wrap"}}>
          <div>
            <div className="uc dim mb">Fixed-capital operations · complete absolute targets</div>
            <div className="dim" style={{fontSize:11,maxWidth:760}}>
              Deposits and withdrawals remain HOUSE cash movements. A strategy reduction can Prepare HOUSE capital; the actual manual external withdrawal appears only after signed venue ingestion.
            </div>
          </div>
          <div style={{display:"flex",gap:8,alignItems:"center",flexWrap:"wrap"}}>
          <span className={"chip "+(reservationMode === "enforce" ? "pos" : "info")}>RESERVATION {reservationMode.toUpperCase()}</span>
          <button className="btn primary" disabled={!capitalOperationsReady} onClick={()=>onAction({
            title:"Preview fixed-capital adjustment",
            scope:"Accounting pool · "+capitalPanelPoolId,
            severity:"med",
            description:"Submit one complete absolute target-realized-wallet vector. This preview is immutable, short-lived, and does not write capital transfers.",
            inputs:[{
              key:"reason",kind:"text",label:"Required reason",default:"",required:true,mono:false,
              placeholder:"Operational reason for this capital adjustment",
            }].concat(capitalRows.map(row=>({
              key:"target:"+row.strategy_id,kind:"text",label:row.strategy_id+" target realized wallet",
              testId:"capital-target-"+row.strategy_id,
              default:fixed3(row.realized_wallet),required:true,pattern:"^(?:0|[1-9][0-9]*)\\.[0-9]{3}$",
              placeholder:"0.000",
            }))),
            effects:["Validate the complete sorted strategy vector","Preview exact deltas and resulting HOUSE capital","No raw delta write or external withdrawal"],
            confirmLabel:"Create preview",
            _capitalAdjustmentAction:"preview",
            _accountingPoolId:capitalPoolId,
            _capitalAdjustmentStrategyIds:capitalRows.map(row=>row.strategy_id).sort(),
          })}>Preview capital targets</button>
          </div>
        </div>
        {!reservationHealthFresh && <div className="chip neg" style={{marginTop:10}}>Reservation health unavailable</div>}
        {reservationHealth && reservationHealth.block_reason && <div className="chip neg" style={{marginTop:10}}>BLOCKED · {reservationHealth.block_reason}</div>}
        <div style={{overflow:"auto",marginTop:12}}>
          <table className="row-tbl">
            <thead><tr><th>Strategy</th><th className="r">Fixed opening</th><th className="r">Net contributed</th><th className="r">Trading contribution</th><th className="r">Realized wallet</th><th className="r">Downside uPnL</th><th className="r">Held</th><th className="r">Committed</th><th className="r">Max deployable</th></tr></thead>
            <tbody>{capitalRows.length ? capitalRows.map(row=><tr key={row.strategy_id}>
              <td className="mono">{row.strategy_id}</td>
              <td className="r mono">{row.opening_allocation == null ? "—" : row.opening_allocation}</td>
              <td className="r mono">{row.net_contributed_capital == null ? "—" : row.net_contributed_capital}</td>
              <td className="r mono">{row.trading_contribution == null ? "—" : row.trading_contribution}</td>
              <td className="r mono">{row.realized_wallet == null ? "—" : row.realized_wallet}</td>
              <td className="r mono">{row.downside_unrealized_pnl == null ? "—" : row.downside_unrealized_pnl}</td>
              <td className="r mono">{row.held == null ? "—" : row.held}</td>
              <td className="r mono">{row.committed == null ? "—" : row.committed}</td>
              <td className="r mono">{row.max_deployable == null ? "—" : row.max_deployable}</td>
            </tr>) : <tr><td colSpan="9" className="dim" style={{padding:12}}>Bounded reservation health is unavailable.</td></tr>}</tbody>
          </table>
        </div>
        <div data-testid="reservation-health" style={{marginTop:12}}>
          <div className="uc dim mb">Reservation health</div>
          {reservationRows.length ? reservationRows.map(reservation=><div key={reservation.reservation_id} style={{borderTop:"1px solid var(--line)",padding:"8px 0",display:"flex",justifyContent:"space-between",gap:10,alignItems:"center",flexWrap:"wrap"}}>
            <div className="mono" style={{fontSize:11}}>{reservation.strategy_id} · {reservation.reservation_id} · {reservation.state || "UNKNOWN"}</div>
            {reservation.orphan_recovery_candidate === true && recoveryActionsReady
              ? <button className="ibtn warn" onClick={()=>onAction({
                  title:"Recover proven orphan reservation",scope:reservation.strategy_id+" · "+reservation.reservation_id,severity:"high",
                  description:"The database will re-prove terminal/no-fill orphan state under locks and append the audit record atomically.",
                  inputs:[{key:"reason",kind:"text",label:"Required recovery reason",default:"",required:true,mono:false}],
                  effects:["Re-prove the orphan invariant","Release only this reservation","Append one atomic audit event"],
                  confirmWord:"RECOVER",confirmLabel:"Recover reservation",
                  _reservationRecoveryAction:true,_accountingPoolId:capitalPoolId,_capitalReservationId:reservation.reservation_id,
                })}>Recover proven orphan</button>
              : <span className="chip info">{reservation.orphan_recovery_candidate === true && reservationMode !== "enforce" ? "RECOVERY REQUIRES ENFORCE" : "RECOVERY BLOCKED"}</span>}
          </div>) : <div className="dim" style={{fontSize:11}}>No active or recoverable reservations.</div>}
        </div>
      </div>}

      <div style={{display:"grid",gridTemplateColumns:"2fr 1fr",gap:0,border:"1px solid var(--line)",background:"var(--bg-2)",marginTop:14}}>
        <div style={{padding:0,borderRight:"1px solid var(--line)"}}>
          <table className="row-tbl">
            <thead><tr><th>Strategy</th><th>State</th><th className="r">Confirmed</th><th className="r">Pending</th><th className="r">Conflict</th><th className="r">Unmanaged</th><th className="r">Last run</th></tr></thead>
            <tbody>
              {perStrat.map((x,i)=>{
                if (!x.r) return null;
                // INT-022 follow-up: state may be null when reconciliation
                // has not reported yet (post-INT-022, awaiting first cycle).
                // Render the same "RECON · awaiting" semantics here as
                // ReconChip; same goes for lastRunS = null.
                const stateUpper = x.r.state ? String(x.r.state).toUpperCase() : "AWAITING";
                const lastRunDisplay = (x.r.lastRunS != null && Number.isFinite(x.r.lastRunS))
                  ? x.r.lastRunS + "s ago" : "—";
                return (
                  <tr key={i}>
                    <td className="mono" style={{fontWeight:500,fontSize:12}}>{x.code}</td>
                    <td><span className={"chip "+(x.r.state ? stateTone(x.r.state) : "")} style={{fontSize:10, opacity: x.r.state ? 1 : 0.6}}>{stateUpper}</span></td>
                    <td className="r mono">{x.r.confirmed}</td>
                    <td className="r mono">{x.r.pending>0 ? <span className="warn">{x.r.pending}</span> : x.r.pending}</td>
                    <td className="r mono">{x.r.conflict>0 ? <span className="neg">{x.r.conflict}</span> : x.r.conflict}</td>
                    <td className="r mono">{x.r.unmanaged>0 ? <span className="warn">{x.r.unmanaged}</span> : x.r.unmanaged}</td>
                    <td className="r mono dim" style={{fontSize:11}}>{lastRunDisplay}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div style={{padding:14}}>
          <div className="uc dim mb" style={{display:"flex",alignItems:"baseline",justifyContent:"space-between"}}>
            <span>Action queue</span>
            <span className="mono dim" style={{fontSize:10,textTransform:"none",letterSpacing:0}}>
              {(window.NTData && NTData._actionQueue || []).length} items
            </span>
          </div>
          <div style={{fontSize:12,lineHeight:1.6,marginTop:4}}>
            {(window.NTData && NTData._actionQueue || []).length === 0 && (
              <div className="dim" style={{padding:"14px 4px",textAlign:"center",fontSize:12}}>
                No reconciliation actions pending · all positions confirmed
              </div>
            )}
            {(window.NTData && NTData._actionQueue || []).map((q, i, arr) => {
              const toneCls = q.state === "UNMG" ? "warn"
                            : q.state === "CONF" ? "neg"
                            : q.state === "ALERT" ? "neg" : "warn";
              const actionLabel = q._recon === "unmanaged" ? "Adopt"
                                : q._recon === "conflict"  ? "Accept"
                                : q._recon === "pending"   ? "Inspect"
                                :                            "Inspect";
              const actionTitle = q._recon === "unmanaged" ? "Adopt unmanaged position"
                                : q._recon === "conflict"  ? "Accept exchange size"
                                                           : "Inspect recon diff";
              return (
                <div key={q.sym + "|" + (q.strat||"")+ "|" + i}
                     style={{display:"flex",alignItems:"center",gap:8,padding:"6px 0",
                             borderBottom: i < arr.length - 1 ? "1px dashed var(--line)" : "none"}}>
                  <span className={"chip "+toneCls} style={{fontSize:10}}>{q.state}</span>
                  <span className="mono">{q.sym}</span>
                  <span className="dim" style={{fontSize:11}}>{q.strat} · {q.note}</span>
                  <button className="ibtn" style={{marginLeft:"auto"}} onClick={()=>onAction({
                    title:        actionTitle,
                    scope:        q.strat + " · " + q.sym,
                    severity:     q._recon === "conflict" ? "high" : "med",
                    _strategyId:  q.strategy_id,
                    _symbol:      q.sym,
                    _direction:   q.dir,
                    _qty:         q.qty,
                    _entry:       q.entry,
                    description:  actionTitle + " for "+q.sym+" on "+q.strat+".",
                    effects:      q._recon === "unmanaged"
                                    ? ["Position added to live_trades","Recon state → CONFIRMED","Strategy begins managing exits"]
                                    : q._recon === "conflict"
                                    ? ["PG live_trades updated to match exchange","Recon state → CONFIRMED"]
                                    : ["Show the full diff: exchange vs PG vs expected"],
                    confirmLabel: actionLabel,
                    inputs: q._recon === "unmanaged" ? [
                      {key:"qty",         kind:"number", label:"Quantity",     step:0.000001, default:q.qty || 0},
                      {key:"entry_price", kind:"number", label:"Entry price",  step:0.01,     default:q.entry || 0},
                    ] : q._recon === "conflict" ? [
                      {key:"qty", kind:"number", label:"Exchange quantity (accept)", step:0.000001, default:q.qty || 0},
                    ] : null,
                  })}>{actionLabel}</button>
                </div>
              );
            })}
          </div>
          <button className="ibtn" style={{marginTop:14,width:"100%"}} onClick={()=>onAction({title:"Reconcile all strategies",scope:(NTStore.strategies||[]).length+" strategies · "+(NTStore.positions||[]).length+" legs",severity:"low",description:"Run an on-demand reconciliation cycle across every strategy against Binance.",effects:["Fetch all positions","Diff vs PG","Write any drift to reconciliation_log"],confirmLabel:"Run reconciliation"})}>Run reconciliation now</button>
        </div>
      </div>

      {(()=>{
        const extOrders = (window.NTData && NTData._externalOrders) || [];
        if (!extOrders.length) return null;
        return (<>
          <div className="sect" style={{marginTop:14}}>External orders detected <span className="chip neg" style={{fontSize:10,marginLeft:6}}>{extOrders.length}</span></div>
          <div style={{border:"1px solid var(--neg)",background:"var(--bg-2)",overflow:"hidden"}}>
            <table className="row-tbl">
              <thead><tr><th>When</th><th>Instrument</th><th>Side</th><th className="r">Qty</th><th className="r">Price</th><th>Strategy</th></tr></thead>
              <tbody>
                {extOrders.slice(0,10).map((o,i)=>{
                  const tsMs = o.ts_event ? Math.floor(o.ts_event/1e6) : (o.ts ? o.ts : Date.now());
                  const agoS = Math.max(0, (Date.now() - tsMs) / 1000);
                  const agoStr = agoS < 3600 ? Math.floor(agoS/60)+"m ago" : Math.floor(agoS/3600)+"h ago";
                  const sym = (o.instrument_id||o.symbol||"—").replace(/\..*$/,"");
                  return (
                    <tr key={i} style={{background:"color-mix(in oklab,var(--neg) 5%,transparent)"}}>
                      <td className="mono dim" style={{fontSize:11}}>{agoStr}</td>
                      <td className="mono">{sym}</td>
                      <td><span className={"chip "+(o.side==="buy"||o.side==="SELL"?"pos":"neg")} style={{fontSize:9}}>{(o.side||"—").toUpperCase()}</span></td>
                      <td className="r mono">{o.quantity||o.qty||"—"}</td>
                      <td className="r mono">{o.price ? "$"+Number(o.price).toFixed(2) : "—"}</td>
                      <td className="mono dim" style={{fontSize:11}}>{o.strategy_id||"unknown"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>);
      })()}
    </>);
  }

  // ===== Bell popover (notifications inline) =====
  function BellPopover({open, onClose, setRoute, readIds, onMarkRead, onMarkAllRead}){
    const [tab,setTab] = useState("feed"); // feed | config
    const [enabled,setEnabled] = useState(()=>{
      const o = {};
      Object.entries(NTStore.notifSettings).forEach(([k,v])=>{ o[k] = v.enabled; });
      return o;
    });
    const handleClick = (n) => {
      onMarkRead(n.id||n.t);
      if (n.strat && setRoute) { setRoute("strategy:"+n.strat); onClose && onClose(); }
    };
    const toggle = (k) => setEnabled(v => {
      const next = !v[k];
      if (window.NTBus && NTBus.setNotifConfig) {
        NTBus.setNotifConfig(k, next).catch(e => console.warn("[notif-config]", e));
      }
      return {...v, [k]: next};
    });
    if (!open) return null;
    const unread = NTStore.notifFeed.filter(n => !readIds.has(n.id || n.t)).length;
    return (
      <div style={{position:"fixed",inset:0,zIndex:200}} onClick={onClose}>
        <div style={{position:"absolute",right:14,top:60,width:400,maxWidth:"calc(100vw - 24px)",maxHeight:"calc(100vh - 80px)",background:"var(--bg-2)",border:"1px solid var(--line)",borderRadius:"var(--radius)",display:"flex",flexDirection:"column",boxShadow:"0 14px 40px rgba(0,0,0,0.24)"}} onClick={e=>e.stopPropagation()}>
          <div style={{padding:"10px 14px",borderBottom:"1px solid var(--line)",display:"flex",alignItems:"center",justifyContent:"space-between",gap:10}}>
            <div style={{fontWeight:600,fontSize:13,display:"flex",alignItems:"center",gap:8}}>
              Notifications
              {unread>0 && <span className="chip warn" style={{fontSize:9,padding:"1px 6px",fontFamily:"var(--font-mono)"}}>{unread} new</span>}
            </div>
            <div style={{display:"flex",alignItems:"center",gap:8}}>
              {tab==="feed" && unread>0 && <button className="ibtn" onClick={onMarkAllRead} style={{height:24,fontSize:10,padding:"0 8px"}}>Mark all read</button>}
              <div className="view-seg">
                <button className={tab==="feed"?"on":""} onClick={()=>setTab("feed")}>Feed</button>
                <button className={tab==="config"?"on":""} onClick={()=>setTab("config")}>Config</button>
              </div>
            </div>
          </div>
          <div style={{flex:1,overflow:"auto",padding:tab==="feed"?"4px 0":"10px 14px"}}>
            {tab==="feed" && NTStore.notifFeed.map((n,i)=>{
              const isRead = readIds.has(n.id||n.t);
              const isClickable = !!n.strat;
              return (
                <div
                  key={i}
                  onClick={isClickable? ()=>handleClick(n) : undefined}
                  style={{padding:"10px 14px",borderBottom:"1px solid var(--line)",cursor:isClickable?"pointer":"default",position:"relative",opacity:isRead?0.62:1,transition:"opacity 120ms, background 120ms"}}
                  onMouseEnter={e=>{ if(isClickable) e.currentTarget.style.background="var(--bg-3)"; }}
                  onMouseLeave={e=>{ if(isClickable) e.currentTarget.style.background="transparent"; }}
                >
                  {!isRead && <span style={{position:"absolute",left:5,top:16,width:4,height:4,borderRadius:"50%",background:"var(--info)"}}/>}
                  <div style={{display:"flex",alignItems:"center",gap:8,marginBottom:3,flexWrap:"wrap"}}>
                    <span className={"chip "+(n.kind.includes("halt")||n.kind==="reject"?"warn":n.kind.includes("fill")?"pos":"info")} style={{fontSize:10,fontFamily:"var(--font-mono)"}}>{n.kind}</span>
                    {n.strat && <span className="mono" style={{fontSize:11,color:"var(--text-2)"}}>{n.strat}</span>}
                    {n.sym && <span className="mono" style={{fontSize:11,color:"var(--text-2)"}}>· {n.sym}</span>}
                    <span className="mono dim" style={{fontSize:10,marginLeft:"auto"}}>{$fmt.ago(n.t)}</span>
                  </div>
                  <div style={{fontSize:12.5,fontWeight:500}}>{n.title}</div>
                  <div className="dim" style={{fontSize:11,marginTop:2}}>{n.body}</div>
                  <div style={{display:"flex",gap:6,marginTop:5,alignItems:"center"}}>
                    {n.sent.map(c=><span key={c} className="chip" style={{fontSize:9,padding:"1px 5px"}}>{c}</span>)}
                    {n.sent.length===0 && <span className="chip dim" style={{fontSize:9,padding:"1px 5px"}}>skipped</span>}
                    {isClickable && <span className="mono dim" style={{fontSize:10,marginLeft:"auto"}}>open →</span>}
                  </div>
                </div>
              );
            })}
            {tab==="config" && <>
              <div className="dim" style={{fontSize:11,marginBottom:10,lineHeight:1.5}}>Per-event-type toggles. Changes apply immediately to the Telegram relay.</div>
              {Object.entries(NTStore.notifSettings).map(([k,v])=>(
                <div key={k} style={{display:"flex",alignItems:"center",gap:10,padding:"8px 0",borderBottom:"1px solid color-mix(in oklab, var(--line) 60%, transparent)"}}>
                  <label style={{position:"relative",width:32,height:18,flexShrink:0,cursor:"pointer"}}>
                    <input type="checkbox" checked={!!enabled[k]} onChange={()=>toggle(k)} style={{position:"absolute",inset:0,opacity:0,cursor:"pointer",margin:0}}/>
                    <span style={{position:"absolute",inset:0,background: enabled[k] ? "var(--pos)" : "var(--bg-4)",borderRadius:9,border:"1px solid var(--line-2)",transition:"background 120ms"}}/>
                    <span style={{position:"absolute",top:2,left: enabled[k]? 16 : 2,width:12,height:12,background:"var(--bg)",borderRadius:"50%",transition:"left 120ms"}}/>
                  </label>
                  <div style={{flex:1}}>
                    <div className="mono" style={{fontSize:12,fontWeight:500}}>{k}</div>
                    <div className="dim" style={{fontSize:11}}>{v.desc}</div>
                  </div>
                  <div style={{display:"flex",gap:4}}>
                    {v.chan.map(c=><span key={c} className="chip" style={{fontSize:9,padding:"1px 5px"}}>{c}</span>)}
                  </div>
                </div>
              ))}
            </>}
          </div>
          <div style={{padding:"8px 14px",borderTop:"1px solid var(--line)",display:"flex",justifyContent:"space-between",alignItems:"center"}}>
            <span className="mono dim" style={{fontSize:10}}>{NTStore.notifFeed.length} recent · {NTStore.notifFeed.filter(n=>n.state==="delivered").length} delivered</span>
            <button className="ibtn" onClick={onClose}>Close</button>
          </div>
        </div>
      </div>
    );
  }

  // ===== Session chip (user + timeout) =====
  function SessionChip(){
    const [open,setOpen] = useState(false);
    const ref = useRef(null);
    useEffect(()=>{
      const h = e => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
      document.addEventListener("mousedown", h);
      return ()=>document.removeEventListener("mousedown", h);
    },[]);
    const s = NTStore.session;
    const timeoutH = Math.round(s.sessionTimeoutMin / 60);
    const sessionExpires = Date.now() + s.sessionTimeoutMin*60_000 - (Date.now() - s.lastActivity);
    return (
      <div ref={ref} style={{position:"relative"}}>
        <button className="ibtn" onClick={()=>setOpen(v=>!v)} style={{height:30,padding:"0 10px",display:"inline-flex",alignItems:"center",gap:6}} title={s.user+" · role "+s.role}>
          <span className="s-dot running" style={{width:5,height:5}}/>
          <span className="mono" style={{fontSize:10,textTransform:"none",letterSpacing:0}}>{s.user.split("@")[0]}</span>
        </button>
        {open && (
          <div style={{position:"absolute",right:0,top:"calc(100% + 6px)",width:280,background:"var(--bg-2)",border:"1px solid var(--line)",borderRadius:"var(--radius)",padding:14,zIndex:100,boxShadow:"0 8px 32px rgba(0,0,0,0.18)"}}>
            <div style={{display:"flex",alignItems:"center",gap:10,marginBottom:12}}>
              <div style={{width:36,height:36,background:"var(--bg-3)",border:"1px solid var(--line-2)",display:"grid",placeItems:"center",fontFamily:"var(--font-display)",fontSize:14,fontWeight:600}}>O</div>
              <div style={{flex:1}}>
                <div style={{fontSize:13,fontWeight:500}}>{s.user}</div>
                <div className="dim" style={{fontSize:11,fontFamily:"var(--font-mono)"}}>role · {s.role}</div>
              </div>
            </div>
            <div style={{fontSize:11,color:"var(--text-2)",fontFamily:"var(--font-mono)",lineHeight:1.7}}>
              <div>logged in <span className="dim">{$fmt.ago(s.loginAt)}</span></div>
              <div>last active <span className="dim">{$fmt.ago(s.lastActivity)}</span></div>
              <div>timeout <span className="dim">{timeoutH}h (long session)</span></div>
              <div>session expires <span className="dim">{Math.round(sessionExpires/3600_000)}h {Math.round((sessionExpires%3600_000)/60_000)}m from now</span></div>
              <div style={{display:"flex",gap:10,marginTop:4}}>
                <span className={s.csrfOk?"pos":"neg"}>● csrf {s.csrfOk?"ok":"fail"}</span>
                <span className={s.mfaOk?"pos":"neg"}>● mfa {s.mfaOk?"ok":"—"}</span>
              </div>
            </div>
            <div style={{display:"flex",gap:6,marginTop:14}}>
              <button className="ibtn" style={{flex:1}} onClick={()=>{
                if (window.NTBus && NTBus.refreshData) NTBus.refreshData();
                if (window.NTBus && NTBus.toast) NTBus.toast("Session refreshed","Token will auto-renew on activity","info");
                setOpen(false);
              }}>Extend session</button>
              <button className="ibtn warn" style={{flex:1}} onClick={()=>{
                if (window.NTBus && NTBus.logout) NTBus.logout();
                setOpen(false);
              }}>Log out</button>
            </div>
          </div>
        )}
      </div>
    );
  }

  // ===== Audit log table =====
  function AuditLog(){
    const [q,setQ] = useState("");
    const [sev,setSev] = useState("all");
    const rows = useMemo(()=>NTStore.audit.filter(a =>
      (sev==="all" || a.severity===sev) &&
      (!q || a.user.includes(q) || a.action.includes(q) || a.target.toLowerCase().includes(q.toLowerCase()))
    ),[sev,q,NTStore.audit]);
    return (<>
      <div className="filter-bar">
        <span className="lbl">severity</span>
        {["all","low","med","high"].map(x=>(
          <button key={x} className={"chipf"+(sev===x?" on":"")} onClick={()=>setSev(x)}>{x}</button>
        ))}
        <input className="input search" placeholder="user / action / target…" value={q} onChange={e=>setQ(e.target.value)}/>
        <button className="ibtn">Export CSV</button>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}}>
        <table className="row-tbl">
          <thead><tr><th>When</th><th>User</th><th>IP</th><th>Action</th><th>Target</th><th>Severity</th><th>Note</th></tr></thead>
          <tbody>
            {rows.map((a,i)=>(
              <tr key={i}>
                <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(a.t)}</td>
                <td className="mono" style={{fontSize:12}}>{a.user}</td>
                <td className="mono dim" style={{fontSize:11}}>{a.ip}</td>
                <td className="mono" style={{fontSize:12,fontWeight:500}}>{a.action}</td>
                <td className="mono" style={{fontSize:12}}>{a.target}</td>
                <td><span className={"chip "+(a.severity==="high"?"neg":a.severity==="med"?"warn":"info")} style={{fontSize:10}}>{a.severity.toUpperCase()}</span></td>
                <td className="dim" style={{fontSize:12}}>{a.note}</td>
              </tr>
            ))}
            {rows.length===0 && <tr><td colSpan="7" style={{padding:30,textAlign:"center",color:"var(--text-3)"}}>No audit entries match.</td></tr>}
          </tbody>
        </table>
      </div>
    </>);
  }

  // ===== Positions table (for Reports merge) =====
  function shouldHideDustPosition(p, hideDust){
    return hideDust && Number.isFinite(p.notional) && p.notional > 0 && p.notional < 1;
  }

  function PositionsReport({ onJump }){
    const [strat,setStrat] = useState("all");
    const [q,setQ] = useState("");
    const [hideDust,setHideDust] = useState(true);
    const [expanded,setExpanded] = useState(null);  // key = `${strat}|${sym}`
    const [positionSort, setPositionSort] = useTableSort("default", "asc");
    // NTStore.positions is reassigned to a new array on every fetchAllData
    // (see nt_data._applyPortfolio), so including it in deps invalidates the
    // memo on data refresh. Without the dep the table body stays frozen at
    // whatever it filtered on first mount (typically the empty initial array).
    const rows = useMemo(()=>NTStore.positions.filter(p =>
      (strat==="all" || p.strat===strat) &&
      (!q || p.sym.toLowerCase().includes(q.toLowerCase())) &&
      !shouldHideDustPosition(p, hideDust)
    ),[strat,q,hideDust,NTStore.positions]);
    const positionRows = useMemo(function () {
      return sortRows(rows, positionSort, {
        default:  function (p) { return [p.strat, p.sym, p.dir, p.entryMs, p._nt_position_id]; },
        symbol:   function (p) { return [p.sym, p.strat, p.dir]; },
        strategy: function (p) { return [p.strat, p.sym, p.dir]; },
        dir:      function (p) { return [p.dir, p.strat, p.sym]; },
        qty:      function (p) { return p.qty; },
        entry:    function (p) { return p.entry; },
        ltp:      function (p) { return p.ltp; },
        pnl:      function (p) { return p.pnl; },
        notional: function (p) { return p.notional; },
        recon:    function (p) { return [p.recon, p.strat, p.sym]; },
        age:      function (p) { return p.entryMs || 0; },
      });
    }, [rows, positionSort.key, positionSort.dir]);
    const clickable = typeof onJump === "function";
    return (<>
      <div className="filter-bar">
        <span className="lbl">strategy</span>
        {[{id:"all",code:"all"}, ...(NTStore.strategies||[]).map(s=>({id:s.id,code:s.code}))].map(x=>(
          <button key={x.id} className={"chipf"+(strat===x.code?" on":"")} onClick={()=>setStrat(x.code)}>{x.code}</button>
        ))}
        <input className="input search" placeholder="symbol…" value={q} onChange={e=>setQ(e.target.value)}/>
        <label style={{display:"inline-flex",alignItems:"center",gap:6,fontSize:11,color:"var(--text-2)",cursor:"pointer"}}>
          <input type="checkbox" checked={hideDust} onChange={e=>setHideDust(e.target.checked)} style={{margin:0}}/>
          {"Hide < $1"}
        </label>
        <button className="ibtn">Export CSV</button>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}} aria-live="polite" aria-atomic="false">
        <table className="row-tbl">
          <thead><tr>
            <th style={{width:1}}></th>
            <SortHeader id="symbol" label="Symbol" sort={positionSort} onSort={setPositionSort}/>
            <SortHeader id="strategy" label="Strategy" sort={positionSort} onSort={setPositionSort}/>
            <SortHeader id="dir" label="Dir" sort={positionSort} onSort={setPositionSort}/>
            <SortHeader id="qty" label="Qty" sort={positionSort} onSort={setPositionSort} className="r"/>
            <SortHeader id="entry" label="Entry" sort={positionSort} onSort={setPositionSort} className="r"/>
            <SortHeader id="ltp" label="LTP" sort={positionSort} onSort={setPositionSort} className="r"/>
            <SortHeader id="pnl" label="PnL · %" sort={positionSort} onSort={setPositionSort} className="r"/>
            {/* Item 53: capital blocked per leg + slice utilization. */}
            <SortHeader id="notional" label="Capital · slice" sort={positionSort} onSort={setPositionSort} className="r" title="Notional locked in this leg (qty x LTP) and percent of strategy slice"/>
            <SortHeader id="recon" label="Recon" sort={positionSort} onSort={setPositionSort}/>
            <SortHeader id="age" label="Age" sort={positionSort} onSort={setPositionSort}/>
            {clickable && <th className="r" style={{width:1}}></th>}
          </tr></thead>
          <tbody>
            {positionRows.map((p,i)=>{
              const rowKey = p._nt_position_id || p.strat+"|"+p.sym+"|"+p.dir;
              const isExp = expanded === rowKey;
              const fills = isExp
                ? (NTStore.orderEvents||[]).filter(e =>
                    e.sym && p._iid && e.sym.indexOf(p._iid) !== -1 && e.strat === p.strat
                  ).slice(0,20)
                : [];
              return (<React.Fragment key={rowKey}>
              <tr
                className={clickable?"clickable":""}
                title={clickable?"Open "+p.strat+" with "+p.sym+" highlighted":""}
                onClick={clickable?()=>onJump(p.strat,p.sym):undefined}>
                <td style={{width:1}}>
                  <button className="ibtn" aria-label={isExp?"Collapse fills":"Expand fills"}
                    style={{fontSize:10,padding:"0 6px",height:20}}
                    onClick={(e)=>{e.stopPropagation(); setExpanded(isExp?null:rowKey);}}>{isExp?"▾":"▸"}</button>
                </td>
                <td data-label="Symbol" className="mono" style={{fontWeight:500}}>
                  {p.sym}
                  {(()=>{
                    const sym = (p.sym||"").replace("-","").toUpperCase();
                    const al = (window.NTData && NTData._instrumentAlerts || []).find(a =>
                      (a.instrument_id||"").toUpperCase().includes(sym)
                    );
                    if (!al) return null;
                    const st = (al.status || al.trading_state || "").toUpperCase();
                    if (st === "HALT" || st === "HALTED") return <span className="chip neg" style={{fontSize:9,marginLeft:4}}>HALT</span>;
                    if (st === "SUSPEND" || st === "PRE_DELIVERING") return <span className="chip warn" style={{fontSize:9,marginLeft:4}}>SUSPEND</span>;
                    return null;
                  })()}
                </td>
                <td data-label="Strategy" className="mono" style={{fontSize:12}}>{p.strat}</td>
                <td data-label="Dir"><span className={"chip "+(p.dir==="long"?"pos":"neg")} style={{fontSize:10}}>{p.dir.toUpperCase()}</span></td>
                <td data-label="Qty" className="r mono">{$fmt.qty(p.qty)}</td>
                <td data-label="Entry" className="r mono">{$fmt.qty(p.entry)}<div className="dim" style={{fontSize:10}}>stop {p.stop!=null?$fmt.qty(p.stop):"—"}</div></td>
                <td data-label="LTP" className="r mono">
                  {(() => {
                    // Staleness dot (synced with StrategyOverview): green ≤30s,
                    // amber 30–120s, red >120s, grey if no price ever received.
                    // Source: live_trades.last_price_ts from NUIBridgeActor's
                    // on_mark_price / on_trade_tick handlers.
                    const ss = p.staleSecs;
                    let cls = "neg", tip = "No price ever received";
                    if (ss != null) {
                      if (ss <= 30)       { cls = "pos";  tip = `Fresh · ${ss.toFixed(0)}s ago`; }
                      else if (ss <= 120) { cls = "warn"; tip = `Slow · ${ss.toFixed(0)}s ago`; }
                      else                { cls = "neg";  tip = `Stale · ${(ss/60).toFixed(0)} min ago`; }
                    }
                    return <span className={"chip "+cls} title={tip}
                      style={{display:"inline-block",width:6,height:6,borderRadius:"50%",marginRight:6,padding:0,verticalAlign:"middle"}}/>;
                  })()}
                  {p.ltp == null ? <span className="dim">unknown</span> : $fmt.qty(p.ltp)}
                  <div className="dim" style={{fontSize:10}}>atr {p.atr!=null?$fmt.qty(p.atr):"—"}</div>
                </td>
                <td data-label="PnL · %" className="r mono" style={{color:p.pnl == null ? "var(--text-2)" : (p.pnl>=0?"var(--pos)":"var(--neg)")}}>
                  {p.pnl == null ? <span className="dim">unknown</span> : $fmt.signedUsd(p.pnl)} <span className="dim" style={{fontSize:10}}>{p.pnl == null ? "mark missing" : $fmt.pct(p.pnlPct)}</span>
                </td>
                <td data-label="Capital · slice" className="r mono">
                  {p.notional > 0 ? <>
                    {/* Audit-FIX: adaptive-precision so sub-cent notionals
                        render with meaningful digits, not rounded to "$0". */}
                    {$fmt.usdSmart(p.notional)}
                    <div style={{fontSize:10,fontFamily:"var(--font-mono)",opacity:.75,
                                   color: (p.slicePct != null && p.slicePct > 50) ? "var(--warn)" : "inherit"}}
                         title={p.slicePct != null ? `${p.slicePct.toFixed(4)}% of strategy slice` : "Slice % unavailable"}>
                      {p.slicePct != null ? $fmt.pctSmart(p.slicePct) : "—"}
                    </div>
                  </> : <span className="dim">—</span>}
                </td>
                <td data-label="Recon"><span className={"chip "+({confirmed:"pos",pending:"warn",conflict:"neg",unmanaged:"info"}[p.recon])} style={{fontSize:10}}>{p.recon.toUpperCase()}</span></td>
                <td data-label="Age" className="mono dim" style={{fontSize:11}}>{p.age}</td>
                {clickable && <td className="r dim" style={{fontSize:14,width:1,whiteSpace:"nowrap"}}>→</td>}
              </tr>
              {isExp && (
                <tr><td colSpan={clickable?12:11} style={{background:"var(--bg)",padding:"8px 14px"}}>
                  <div className="uc dim mb" style={{fontSize:10}}>Fills · {fills.length} order event{fills.length===1?"":"s"} matched</div>
                  {fills.length === 0
                    ? <div className="dim" style={{fontSize:11,padding:4}}>No matching order events in the current 200-event window.</div>
                    : <table className="row-tbl" style={{fontSize:11}}>
                        <thead><tr><th>When</th><th>State</th><th>Side</th><th className="r">Qty</th><th className="r">Filled</th><th className="r">Avg px</th><th>Order id</th></tr></thead>
                        <tbody>
                          {fills.map((f,j)=>(
                            <tr key={j}>
                              <td className="mono dim">{$fmt.ago(f.t)}</td>
                              <td className="mono">{f.state}</td>
                              <td><span className={"chip "+(f.side==="buy"?"pos":"neg")} style={{fontSize:9}}>{f.side.toUpperCase()}</span></td>
                              <td className="r mono">{$fmt.qty(f.qty)}</td>
                              <td className="r mono">{$fmt.qty(f.filled)}</td>
                              <td className="r mono">{f.avg!=null?$fmt.qty(f.avg):"—"}</td>
                              <td className="mono dim" style={{fontSize:10}}>{f.orderId.slice(0,12)}…</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>}
                </td></tr>
              )}
              </React.Fragment>);
            })}
          </tbody>
        </table>
      </div>
    </>);
  }

  // ===== Account report (balances) =====
  function AccountReport(){
    const a = NTStore.account;
    const authoritative = a.displayAuthoritative === true;
    const state = String(a.status || "missing");
    const states = {
      fresh: {label:"FRESH", tone:"pos", detail:"Binance signed account observation"},
      stale: {label:"STALE", tone:"warn", detail:"Last observation exceeded the freshness limit"},
      reconstructing: {label:"RECONSTRUCTING", tone:"warn", detail:"Active epoch is rebuilding from venue evidence"},
      missing: {label:"MISSING", tone:"neg", detail:"No signed account observation is available"},
      invalid_mode: {label:"INVALID MODE", tone:"neg", detail:"Futures Single-Asset Mode could not be proven"},
    };
    const stateView = states[state] || states.missing;
    const money = v => v != null ? NTDecimal.usd(v, 2) : "—";
    const negative = v => v != null && NTDecimal.isNegative(v);
    const epoch = a.epoch || {};
    return (<>
      <div data-testid="account-authority-state" style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:"10px 14px",marginBottom:12,display:"flex",justifyContent:"space-between",gap:16,alignItems:"center"}}>
        <div>
          <span className={"chip "+stateView.tone} style={{marginRight:8}}>{stateView.label}</span>
          <b>Binance Futures USDT account</b>
          <div className="dim" style={{fontSize:11,marginTop:4}}>{stateView.detail}</div>
        </div>
        <div className="mono dim" style={{fontSize:10,textAlign:"right"}}>
          <div>source {a.source || "binance_futures_signed_account"}</div>
          <div>epoch {epoch.id || "none"} · event {a.sourceEventTime ? $fmt.ago(Date.parse(a.sourceEventTime)) : "unknown"} · fetched {a.fetchedAt ? $fmt.ago(Date.parse(a.fetchedAt)) : "unknown"}</div>
        </div>
      </div>
      <div className="hl-grid">
        <div className="hl-cell" data-testid="account-wallet-balance"><div className="h-l">Wallet balance</div><div className="h-v">{authoritative ? money(a.total) : "—"}</div><div className="h-s">{authoritative && a.asOf ? "as of "+$fmt.ago(a.asOf) : stateView.label.toLowerCase()}</div></div>
        <div className="hl-cell"><div className="h-l">Available</div><div className="h-v">{authoritative ? money(a.free) : "—"}</div><div className="h-s">{authoritative ? "signed account value" : "authoritative value unavailable"}</div></div>
        <div className="hl-cell"><div className="h-l">Realized · active epoch</div><div className="h-v" style={{color:authoritative && negative(a.realizedPnl)?"var(--neg)":"var(--text)"}}>{authoritative ? money(a.realizedPnl) : "—"}</div><div className="h-s">realized PnL + funding + commission</div></div>
        <div className="hl-cell"><div className="h-l">Unrealized</div><div className="h-v" style={{color:authoritative && negative(a.unrealizedPnl)?"var(--neg)":"var(--text)"}}>{authoritative ? money(a.unrealizedPnl) : "—"}</div><div className="h-s">fresh signed observation only</div></div>
      </div>

      <div className="sect">{authoritative ? "Authoritative asset balance" : "Diagnostic comparison"}</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"hidden"}}>
        {!authoritative && <div className="dim" style={{padding:"10px 14px",borderBottom:"1px solid var(--line)",fontSize:11}}>
          legacy journal estimate — not account authority
        </div>}
        <table className="row-tbl">
          <thead><tr><th>Asset</th><th className="r">Total</th><th className="r">Free</th><th className="r">Used</th><th className="r">USD value</th></tr></thead>
          <tbody>
            {a.balances.map((b,i)=>(
              <tr key={i}>
                <td className="mono" style={{fontWeight:600}}>{b.asset}</td>
                <td className="r mono">{b.total != null ? NTDecimal.number(b.total,4) : "—"}</td>
                <td className="r mono">{b.free != null ? NTDecimal.number(b.free,4) : "—"}</td>
                <td className="r mono">{b.used != null ? NTDecimal.number(b.used,4) : "—"}</td>
                <td className="r mono">{NTDecimal.usd(b.usd != null ? b.usd : b.total,0)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* INT-018: backend does not expose a /reports/transfers endpoint yet,
          so a.transfers is always empty. Render an honest placeholder
          instead of a table whose schema implies data is being fetched.
          Filed as INT-018-FOLLOWUP in NUI_FIX_PLAN.md. */}
      <div className="sect">Transfers · last 30d</div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:"10px 14px",fontSize:12,color:"var(--text-2)"}}>
        {a.transfers && a.transfers.length > 0 ? (
          <table className="row-tbl">
            <thead><tr><th>When</th><th>Asset</th><th>Direction</th><th className="r">Amount</th><th>Note</th></tr></thead>
            <tbody>
              {a.transfers.map((x,i)=>(
                <tr key={i}>
                  <td className="mono dim" style={{fontSize:11}}>{$fmt.ago(x.t)}</td>
                  <td className="mono" style={{fontWeight:500}}>{x.asset}</td>
                  <td><span className={"chip "+(x.dir==="in"?"pos":"neg")} style={{fontSize:10}}>{x.dir.toUpperCase()}</span></td>
                  <td className="r mono">{x.amt.toLocaleString()}</td>
                  <td className="dim" style={{fontSize:12}}>{x.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <div className="dim" style={{fontStyle:"italic"}}>
            No deposit/withdrawal data wired yet. The /reports/transfers endpoint is on the
            roadmap (INT-018-FOLLOWUP); until then, check the venue UI for cash-flow history.
          </div>
        )}
      </div>
    </>);
  }

  // INT-005 (2026-04-25): V3TweaksPanel intentionally removed from deployment.
  // Operator decision: design-only feature, dropped permanently. The CSS rules
  // that read data-density/data-table-lines/data-kpi-accent/data-mono attrs
  // (defined in ui_assets.py inline <style>) are preserved but never trigger
  // since nothing sets those attrs anymore. See docs/INTEGRATION_CHECKLIST.md
  // INT-005 + nui/manager/static/v3/components/README.md.

  // ===== P3-4 · Orphan control panel (HealthPage) =====
  function OrphanPanel({ onAction }){
    const [rows,setRows]   = useState([]);
    const [picked,setPicked] = useState(new Set());
    const [busy,setBusy]   = useState(false);
    const [stale,setStale] = useState(24);
    const refresh = () => {
      if (!window.NTBus || !NTBus.listOrphans) return;
      setBusy(true);
      NTBus.listOrphans(stale).then(d => {
        setRows((d && d.orphans) || []);
        setPicked(new Set());
      }).finally(()=>setBusy(false));
    };
    useEffect(()=>{ refresh(); }, [stale]);
    if (!rows.length && !busy) {
      return (<>
        <div className="sect">Orphan live_trades · operator review</div>
        <div className="dim" style={{padding:14,border:"1px solid var(--line)",background:"var(--bg-2)",fontSize:12}}>
          No orphan candidates. Clean state. <button className="ibtn" style={{marginLeft:8}} onClick={refresh}>Refresh</button>
        </div>
      </>);
    }
    const pickedIds = Array.from(picked);
    const closedPicks = pickedIds.filter(id =>
      (rows.find(r => r.id === id) || {}).status === "closed_orphan");
    const openPicks = pickedIds.filter(id =>
      (rows.find(r => r.id === id) || {}).status === "open");
    const toggle = (id) => setPicked(p => {
      const next = new Set(p);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
    const kindTone = (k) => k === "closed_orphan" ? "info"
                          : k === "legacy_null"   ? "warn" : "neg";
    return (<>
      <div className="sect" style={{display:"flex",alignItems:"baseline",gap:10}}>
        <span>Orphan live_trades · operator review <span className="dim" style={{fontWeight:400,fontSize:11,marginLeft:6,textTransform:"none",letterSpacing:0}}>{rows.length} candidate{rows.length===1?"":"s"}</span></span>
        <span style={{flex:1}}/>
        <span className="dim" style={{fontSize:11,textTransform:"none",letterSpacing:0}}>stale threshold</span>
        {[6,12,24,72].map(h => (
          <button key={h} className={"chipf"+(stale===h?" on":"")} onClick={()=>setStale(h)}>{h}h</button>
        ))}
        <button className="ibtn" onClick={refresh} disabled={busy}>{busy?"…":"Refresh"}</button>
      </div>
      <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflow:"auto"}}>
        <table className="row-tbl">
          <thead><tr>
            <th style={{width:1}}></th><th>Kind</th><th>Strategy</th><th>Symbol</th>
            <th>Dir</th><th className="r">Qty</th><th className="r">Entry</th>
            <th>Entry ts</th><th>Exit ts</th><th>Status</th><th className="mono">nt_position_id</th>
          </tr></thead>
          <tbody>
            {rows.map(r => {
              const on = picked.has(r.id);
              return (
                <tr key={r.id}>
                  <td><input type="checkbox" checked={on} onChange={()=>toggle(r.id)} aria-label={"select row "+r.id}/></td>
                  <td><span className={"chip "+kindTone(r.orphan_kind)} style={{fontSize:9}}>{r.orphan_kind.replace("_"," ").toUpperCase()}</span></td>
                  <td className="mono" style={{fontSize:12}}>{r.strategy_id}</td>
                  <td className="mono">{r.symbol||"—"}</td>
                  <td className="mono dim">{r.pos_dir||"—"}</td>
                  <td className="r mono">{r.qty!=null?$fmt.qty(+r.qty):"—"}</td>
                  <td className="r mono">{r.entry_price!=null?$fmt.usd(+r.entry_price):"—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{r.entry_ts ? $fmt.ago(new Date(r.entry_ts).getTime()) : "—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{r.exit_ts  ? $fmt.ago(new Date(r.exit_ts).getTime())  : "—"}</td>
                  <td className="mono dim" style={{fontSize:11}}>{r.status}</td>
                  <td className="mono dim" style={{fontSize:10}}>{(r.nt_position_id||"").slice(0,16) || "null"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div style={{display:"flex",gap:8,marginTop:10,fontSize:12}}>
        <span className="dim" style={{alignSelf:"center"}}>{picked.size} selected · {openPicks.length} open · {closedPicks.length} closed_orphan</span>
        <span style={{flex:1}}/>
        <button className="ibtn warn"
                disabled={!openPicks.length}
                onClick={()=>onAction({
                  title:"Mark orphans closed",
                  scope: openPicks.length+" live_trades row(s)",
                  severity:"med",
                  description:"UPDATE live_trades SET status='closed_orphan', exit_ts=now() for the selected open rows.",
                  effects:["Rows marked closed_orphan","exit_ts set to now()","Reversible via DB UPDATE"],
                  confirmLabel:"Mark closed",
                  _orphanIds: openPicks,
                  _orphanAction:"mark-closed",
                })}>
          Mark closed ({openPicks.length})
        </button>
        <button className="ibtn neg"
                disabled={!closedPicks.length}
                onClick={()=>onAction({
                  title:"Purge orphans",
                  scope: closedPicks.length+" closed_orphan row(s)",
                  severity:"high",
                  description:"DELETE FROM live_trades WHERE id IN (...) AND status='closed_orphan'. Irreversible.",
                  effects:["Rows permanently removed","No rollback","Audit log entry written"],
                  confirmWord:"PURGE",
                  confirmLabel:"Purge forever",
                  _orphanIds: closedPicks,
                  _orphanAction:"purge",
                })}>
          Purge ({closedPicks.length})
        </button>
      </div>
    </>);
  }

  // ===== Task 19 · Reconciliation identity repair (Health page) =====
  const IDENTITY_REPAIR_REQUIRED_CHECKS = Object.freeze([
    "native_readiness",
    "identity_mismatch",
    "position_mode_matches",
    "position_mode_source",
    "opening_order_matches",
    "direction_matches",
    "quantity_matches",
    "entry_price_matches",
    "no_conflicting_candidate",
    "freshness_validated_at_observation",
  ]);
  const IDENTITY_REPAIR_REQUIRED_SCOPE = Object.freeze([
    "manager_strategy_id",
    "nt_strategy_id",
    "venue",
    "account_id",
    "position_mode",
    "journal_position_mode_source",
    "readiness_client_id",
    "instrument_id",
    "journal_cache_position_id",
    "cache_position_id",
    "reported_position_id",
    "opening_client_order_id",
    "direction",
  ]);
  function identityRepairEvidenceReady(row,detail){
    if (!row || !detail || !detail.repair ||
        detail.repair.repair_id !== row.repair_id ||
        detail.repair.candidate_version !== row.candidate_version) return false;
    if (row.command_eligible !== true || detail.repair.command_eligible !== true) return false;
    for (const key of IDENTITY_REPAIR_REQUIRED_SCOPE) {
      const detailValue = detail.repair[key];
      if (typeof detailValue !== "string" || !detailValue || detailValue.trim() !== detailValue ||
          detailValue !== row[key]) return false;
    }
    if (detail.repair.journal_position_mode_source !== "runner_config" ||
        !["HEDGING","NETTING"].includes(detail.repair.position_mode) ||
        !["LONG","SHORT"].includes(detail.repair.direction) ||
        detail.repair.cache_position_id !== detail.repair.reported_position_id ||
        detail.repair.journal_cache_position_id === detail.repair.cache_position_id) return false;
    const checks = detail.repair.evidence_checks;
    if (!checks || typeof checks !== "object" || Array.isArray(checks)) return false;
    const keys = Object.keys(checks);
    return keys.length === IDENTITY_REPAIR_REQUIRED_CHECKS.length &&
      IDENTITY_REPAIR_REQUIRED_CHECKS.every(key =>
        Object.prototype.hasOwnProperty.call(checks,key) && checks[key] === true
      );
  }
  function IdentityRepairPanel({onAction}){
    const store = NTStore.identityRepairs || {};
    const rows = Array.isArray(store.rows) ? store.rows : [];
    const [selected,setSelected] = useState(null);
    const selectedId = selected ? selected.repairId : null;
    const selectedVersion = selected ? selected.candidateVersion : null;
    const revokeDetail = () => {
      if (window.NTBus && NTBus.revokeIdentityRepairDetail) {
        NTBus.revokeIdentityRepairDetail();
      }
    };
    const detail = store.detail && store.detail.repair &&
      store.detail.repair.repair_id === selectedId &&
      store.detail.repair.candidate_version === selectedVersion ? store.detail : null;
    const stateLabel = (row) => {
      if (row.automated_decision === "hard_block" || row.scope_complete === false) return "Hard blocked";
      if (row.command_status === "pending" || row.command_status === "processing") return "Fresh proof queued";
      if (row.lifecycle_state === "repairing") return "Fresh proof queued";
      if (row.verification_state === "manual_review_required") return "Manual review required";
      if (row.lifecycle_state === "pending_verification") return "Pending verification";
      if (row.lifecycle_state === "verification_failed") return "Verification failed";
      if (row.lifecycle_state === "operator_repaired") return "Operator repaired";
      if (row.lifecycle_state === "auto_repaired") return "Auto repaired";
      return row.command_eligible ? "Needs decision" : String(row.lifecycle_state || "Unavailable");
    };
    const stateTone = (label) => {
      if (label === "Operator repaired" || label === "Auto repaired") return "pos";
      if (label === "Hard blocked" || label === "Verification failed") return "neg";
      return "warn";
    };
    useEffect(() => () => revokeDetail(), []);
    useEffect(() => {
      if (selectedId === null) return;
      const row = rows.find(item => item.repair_id === selectedId);
      if (!row) {
        revokeDetail();
        setSelected(null);
        return;
      }
      if (row.candidate_version !== selectedVersion) {
        setSelected({repairId:row.repair_id,candidateVersion:row.candidate_version});
        if (window.NTBus && NTBus.fetchIdentityRepairDetail) {
          NTBus.fetchIdentityRepairDetail(row.repair_id,row.candidate_version).catch(function (e) {
            NTBus.toast("Identity repair detail", (e && e.message) || "Unavailable", "neg");
          });
        }
      }
    }, [rows, selectedId, selectedVersion]);
    const review = (row) => {
      const same = selectedId === row.repair_id && selectedVersion === row.candidate_version;
      if (same) {
        revokeDetail();
        setSelected(null);
        return;
      }
      setSelected({repairId:row.repair_id,candidateVersion:row.candidate_version});
      if (window.NTBus && NTBus.fetchIdentityRepairDetail) {
        NTBus.fetchIdentityRepairDetail(row.repair_id,row.candidate_version).catch(function (e) {
          NTBus.toast("Identity repair detail", (e && e.message) || "Unavailable", "neg");
        });
      }
    };

    return (
      <section data-testid="identity-repair-panel" style={{marginTop:18}}>
        <div className="sect" style={{display:"flex",alignItems:"center",justifyContent:"space-between",gap:8,flexWrap:"wrap"}}>
          <span>Position identity repair <span className="dim" style={{fontWeight:400,textTransform:"none",letterSpacing:0,marginLeft:8,fontSize:11}}>exact account · mode · instrument · opening order</span></span>
          <span className={"chip "+(store.autoEnqueueEnabled?"neg":"pos")} style={{fontSize:9}}>
            {store.autoEnqueueEnabled ? "AUTO ENQUEUE ON · RELEASE BLOCKED" : "AUTO ENQUEUE OFF"}
          </span>
        </div>

        {store.loading && <div className="dim" style={{padding:"16px 14px",border:"1px solid var(--line)"}}>Loading identity-repair candidates…</div>}
        {store.available === false && <div role="alert" style={{padding:"14px",border:"1px solid var(--warn)",background:"var(--bg-2)"}}>
          <div style={{fontWeight:600}}>Identity-repair capability unavailable</div>
          <div className="dim" style={{fontSize:11,marginTop:4}}>No repair action is possible. Check the dedicated manager secret, role, and migration before retrying.</div>
        </div>}
        {store.available === true && rows.length === 0 && <div className="dim" style={{padding:"16px 14px",border:"1px solid var(--line)"}}>No identity mismatches need review.</div>}

        {store.available === true && rows.length > 0 && <div style={{border:"1px solid var(--line)",background:"var(--bg-2)",overflowX:"auto"}}>
          <table className="row-tbl" style={{fontSize:11}}>
            <thead><tr><th>Scope</th><th>Journal → native identity</th><th>Evidence</th><th>Status</th><th className="r">Operator action</th></tr></thead>
            <tbody>
              {rows.map(row => {
                const label = stateLabel(row);
                const reasons = Array.isArray(row.decision_reason_codes) ? row.decision_reason_codes : [];
                const open = selectedId === row.repair_id && selectedVersion === row.candidate_version;
                const evidenceReady = identityRepairEvidenceReady(row,detail);
                return <React.Fragment key={row.repair_id}>
                  <tr data-testid={"identity-repair-row-"+row.repair_id}>
                    <td>
                      <div style={{fontWeight:600}}>{row.manager_strategy_id || "—"}</div>
                      <div className="mono dim" style={{fontSize:10}}>{[row.venue,row.account_id,row.position_mode].filter(Boolean).join(" · ")}</div>
                      <div className="mono dim" style={{fontSize:10}}>{row.instrument_id || "—"} · {row.direction || "—"}</div>
                    </td>
                    <td className="mono" style={{fontSize:10}}>
                      <div>{row.journal_cache_position_id || "—"}</div>
                      <div style={{color:"var(--accent)"}}>→ {row.reported_position_id || row.cache_position_id || "—"}</div>
                      <div className="dim">opening {row.opening_client_order_id || "—"}</div>
                    </td>
                    <td>
                      <div>version <span className="mono">{row.candidate_version}</span> · seen {row.occurrence_count || 1}×</div>
                      <div className="dim">qty {row.cache_quantity || "—"} / {row.reported_quantity || "—"}</div>
                      <div style={{display:"flex",gap:4,flexWrap:"wrap",marginTop:4}}>
                        {reasons.map(reason=><span key={reason} className="chip info" style={{fontSize:8}}>{String(reason).replaceAll("_"," ")}</span>)}
                      </div>
                    </td>
                    <td><span className={"chip "+stateTone(label)} style={{fontSize:9}}>{label}</span></td>
                    <td className="r">
                      <div style={{display:"flex",gap:6,justifyContent:"flex-end",flexWrap:"wrap"}}>
                        <button className="ibtn" onClick={()=>review(row)}>{open?"Hide":"Review"}</button>
                        <button data-testid="identity-repair-confirm" className="ibtn warn"
                          disabled={!row.command_eligible || store.autoEnqueueEnabled || !evidenceReady}
                          onClick={()=>onAction({
                            title:"Queue identity repair",
                            scope:"Repair #"+row.repair_id+" · candidate version "+row.candidate_version,
                            severity:"high",
                            description:"Approve this displayed candidate version and queue a fresh Core readiness proof. The database will still reject stale or changed ownership evidence.",
                            effects:["Record authenticated operator approval","Queue one idempotent command for candidate version "+row.candidate_version,"Acquire fresh raw-native proof","Commit only by database compare-and-swap","Run separate post-commit verification","This does not mark the position repaired"],
                            confirmWord:"REPAIR "+row.repair_id,
                            confirmLabel:"Queue fresh proof",
                            _identityRepairId:row.repair_id,
                            _identityRepairVersion:row.candidate_version,
                          })}>Queue fresh proof</button>
                      </div>
                    </td>
                  </tr>
                  {open && <tr><td colSpan="5" style={{background:"var(--bg-3)",padding:12}}>
                    {!detail && <span className="dim">Loading exact evidence and audit timeline…</span>}
                    {detail && <div style={{display:"grid",gridTemplateColumns:"minmax(260px,1fr) minmax(260px,1fr)",gap:14}}>
                      <div>
                        <div className="uc dim" style={{fontSize:9,marginBottom:6}}>immutable identity</div>
                        <div className="mono" style={{fontSize:10}}>manager StrategyId {detail.repair.manager_strategy_id || "—"}</div>
                        <div className="mono" style={{fontSize:10}}>NT StrategyId {detail.repair.nt_strategy_id || "—"}</div>
                        <div className="mono" style={{fontSize:10}}>mode source {detail.repair.journal_position_mode_source || "—"}</div>
                        <div className="mono" style={{fontSize:10,marginTop:4}}>journal PositionId {detail.repair.journal_cache_position_id || "—"}</div>
                        <div className="mono" style={{fontSize:10}}>current cache PositionId {detail.repair.cache_position_id || "—"}</div>
                        <div className="mono" style={{fontSize:10,marginBottom:10}}>native reported PositionId {detail.repair.reported_position_id || "—"}</div>
                        <div className="uc dim" style={{fontSize:9,marginBottom:6}}>cache / native / journal</div>
                        <div className="mono" style={{fontSize:10}}>qty {detail.repair.cache_quantity || "—"} / {detail.repair.reported_quantity || "—"} / {detail.repair.journal_quantity || "—"}</div>
                        <div className="mono" style={{fontSize:10}}>entry price {detail.repair.cache_entry_price || "—"} / {detail.repair.reported_entry_price || "—"} / {detail.repair.journal_entry_price || "—"}</div>
                        <div className="mono dim" style={{fontSize:10,marginTop:4}}>native observed {detail.repair.reported_observed_at || "—"}</div>
                        <div className="mono dim" style={{fontSize:10}}>receipt accepted {detail.repair.readiness_evidence_received_at || "—"}</div>
                        <div className="mono dim" style={{fontSize:10,marginBottom:10}}>fresh when recorded {(detail.repair.evidence_checks || {}).freshness_validated_at_observation ? "pass" : "fail"} · journal revision {detail.repair.journal_identity_revision || "—"}</div>
                        <div className="uc dim" style={{fontSize:9,marginBottom:6}}>Evidence checks</div>
                        {Object.entries(detail.repair.evidence_checks || {}).map(([key,value])=><div key={key} style={{display:"flex",justifyContent:"space-between",gap:12,borderBottom:"1px solid var(--line)",padding:"3px 0"}}><span>{key.replaceAll("_"," ")}</span><span className={value?"pos":"neg"}>{value?"pass":"fail"}</span></div>)}
                      </div>
                      <div>
                        <div className="uc dim" style={{fontSize:9,marginBottom:6}}>Audit timeline</div>
                        {(detail.audit || []).slice(0,8).map(event=><div key={event.audit_id} style={{borderBottom:"1px solid var(--line)",padding:"4px 0"}}><span className="mono">{event.event_type}</span><span className="dim"> · {event.actor || "system"} · v{event.candidate_version || "—"}</span></div>)}
                        {(!detail.audit || detail.audit.length===0) && <span className="dim">No audit events.</span>}
                      </div>
                    </div>}
                  </td></tr>}
                </React.Fragment>;
              })}
            </tbody>
          </table>
        </div>}
      </section>
    );
  }

  // ===== P2-5 · Runbooks page (Logs & Reports → Runbooks sub-tab) =====
  function RunbooksPage(){
    const [open,setOpen] = useState(null);  // expanded RB code
    const rbs = NTStore.runbooks || [];
    const tone = (sev) => sev === "high" ? "neg" : sev === "med" ? "warn" : "info";
    if (!rbs.length) {
      return <div className="dim" style={{padding:20}}>No runbooks loaded.</div>;
    }
    return (<>
      <div className="sect" style={{marginTop:0}}>On-call runbooks <span className="dim" style={{fontWeight:400,fontSize:11,marginLeft:8,textTransform:"none",letterSpacing:0}}>{rbs.length} playbooks · click to expand</span></div>
      <div style={{display:"grid",gridTemplateColumns:"repeat(auto-fit, minmax(340px, 1fr))",gap:10}}>
        {rbs.map(rb => {
          const isOpen = open === rb.code;
          return (
            <div key={rb.code}
                 style={{border:"1px solid var(--line)",background:"var(--bg-2)",padding:"12px 14px",cursor:"pointer"}}
                 onClick={()=>setOpen(isOpen ? null : rb.code)}>
              <div style={{display:"flex",alignItems:"baseline",gap:8}}>
                <span className="mono" style={{fontSize:11,fontWeight:600,color:"var(--text-2)"}}>{rb.code}</span>
                <span style={{fontSize:14,fontWeight:500,flex:1}}>{rb.title}</span>
                <span className={"chip "+tone(rb.severity)} style={{fontSize:9}}>{rb.severity.toUpperCase()}</span>
                <span className="mono dim" style={{fontSize:10}}>{rb.rto}</span>
              </div>
              {isOpen && (
                <div style={{marginTop:12,paddingTop:12,borderTop:"1px solid var(--line)",fontSize:12,lineHeight:1.6}}>
                  <div className="uc dim" style={{fontSize:10,marginBottom:4}}>Symptoms</div>
                  <ul style={{margin:"0 0 10px 0",paddingLeft:18}}>
                    {(rb.symptoms||[]).map((s,i)=>(<li key={i}>{s}</li>))}
                  </ul>
                  <div className="uc dim" style={{fontSize:10,marginBottom:4}}>Steps</div>
                  <ol style={{margin:"0 0 10px 0",paddingLeft:20}}>
                    {(rb.steps||[]).map((s,i)=>(<li key={i}>{s}</li>))}
                  </ol>
                  {rb.escalate && (<>
                    <div className="uc dim" style={{fontSize:10,marginBottom:4}}>Escalate</div>
                    <div style={{color:"var(--warn)"}}>{rb.escalate}</div>
                  </>)}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </>);
  }

  // Export — V3TweaksPanel removed per INT-005 (operator decision)
  window.V3 = {
    SSEDot, CompStatesChips, SystemStatus,
    PerformanceTab, CommandsTab, MetadataTab, OrdersTab,
    DataPipelineSection, ReconPanel, OrphanPanel, IdentityRepairPanel,
    RunbooksPage,
    BellPopover, SessionChip,
    AuditLog, PositionsReport, AccountReport,
    LocksTable,
  };
})();
