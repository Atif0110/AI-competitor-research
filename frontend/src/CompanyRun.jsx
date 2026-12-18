import React, { useEffect, useRef, useState } from 'react';
import './company.css';

const terminal = new Set(['completed', 'failed', 'interrupted']);
const stages = [
  ['Discovery', ['discovery_started', 'discovery_complete', 'region_fanout_ready']],
  ['Fetching', ['scrape_started', 'scrape_fetch_completed', 'scrape_succeeded', 'scrape_fetch_failed']],
  ['Extraction', ['extraction_started', 'extraction_succeeded', 'extraction_failed', 'extraction_skipped', 'review_extraction_completed']],
  ['Saving', ['run_completed', 'chat_indexing_started']],
];

function Progress({ job, Icon, pretty, short }) {
  const events = job.events || [];
  const seen = new Set([...events.map(e => e.event), job.current_event?.event]);
  const reached = stages.reduce((latest, [, keys], i) =>
    keys.some(key => seen.has(key)) ? i : latest, 0);
  const done = terminal.has(job.status);
  const counts = job.result?.metrics;
  const pages = counts?.urls_succeeded ?? new Set(events
    .filter(e => ['scrape_fetch_completed', 'scrape_succeeded'].includes(e.event) && e.url)
    .map(e => [e.url, e.region].join('|'))).size;
  const offers = job.result?.offers_captured ?? events.filter(e => e.event === 'extraction_succeeded').length;
  return <section className="pipeline-viz" aria-label="Research progress">
    <ol className="pipeline-track">
      {stages.map(([label], i) => {
        const completed = job.status === 'completed' || i < reached;
        const current = !done && job.status === 'running' && i === reached;
        return <li key={label} aria-current={current ? 'step' : undefined}
          className={'pipeline-stage is-' + (completed ? 'complete' : current ? 'current' : 'pending')}>
          <span className="pipeline-dot">{completed ? <Icon name="check" size={14}/> : i + 1}</span>
          <span className="stage-label">{label}</span>
        </li>;
      })}
    </ol>
    <span className="pipeline-counts">{pages} pages fetched · {offers} offers captured</span>
    {events.length > 0 && <details className="recent-events">
      <summary>Recent activity</summary>
      <ol className="pipeline-events">
        {events.slice(-4).reverse().map((event, i) => (
          <li className="event-row" key={i}>
            {event.timestamp && <span className="event-time mono">{new Date(event.timestamp).toLocaleTimeString()}</span>}
            <span className="event-name">{pretty(event.event)}</span>
            <small>{event.reason || event.error || event.product_name || event.company || event.website}</small>
            {event.url && <a className="event-url mono" href={event.url} target="_blank" rel="noreferrer">{short(event.url, 64)}</a>}
          </li>
        ))}
      </ol>
    </details>}
  </section>;
}

function Clock({ startedAt }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  return <span className="mono run-clock">{Math.max(0, Math.floor((now - Date.parse(startedAt)) / 1000))}s elapsed</span>;
}

function RunStatus({ api, runId, onClearRun, onViewEvidence, onAsk, Icon, Badge, pretty, short, num, onBusy }) {
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  const heading = useRef(null);
  useEffect(() => {
    heading.current.focus({ preventScroll: true });
    if (window.matchMedia('(max-width: 900px)').matches || heading.current.getBoundingClientRect().top < 90) {
      heading.current.scrollIntoView({ block: 'start' });
    }
  }, []);
  useEffect(() => {
    let live = true, timer, pending = false, stopped = false;
    async function poll() {
      clearTimeout(timer);
      if (document.hidden || pending || stopped) return;
      pending = true;
      try {
        const data = await api('/research/jobs/' + runId);
        if (!live) return;
        if (data?.job_id !== runId) throw new Error('Unexpected run ID. Check the status again.');
        setJob(data);
        if (terminal.has(data.status)) {
          stopped = true;
          onBusy(false);
        } else timer = setTimeout(poll, 2500);
      } catch (e) {
        if (!live) return;
        stopped = true;
        setError(e.message);
      } finally {
        pending = false;
      }
    }
    poll();
    document.addEventListener('visibilitychange', poll);
    return () => {
      live = false;
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', poll);
    };
  }, [api, runId, attempt, onBusy]);

  const done = terminal.has(job?.status);
  const current = job?.current_event;
  return <section className="panel run-status" aria-labelledby="status-title">
    <div className="panel-head">
      <h2 ref={heading} id="status-title" tabIndex={-1}>Run status</h2>
      {job && <Badge tone={job.status === 'completed' ? 'good' : done ? 'bad' : 'busy'}>{job.status}</Badge>}
    </div>
    <div className="run-identity">
      <strong>{job?.target?.company}</strong><span className="mono">{runId}</span>
    </div>
    {error ? <div role="alert" className="run-load-error">
      <p>{error}</p>
      <button className="btn-ghost" onClick={() => { setError(''); setAttempt(n => n + 1); }}>Retry status</button>
    </div> : !job && <p role="status">Opening this run…</p>}
    {job && <>
      <Progress job={job} Icon={Icon} pretty={pretty} short={short}/>
      <div className="run-state">
        {!done && !error && <>
          {job.started_at && <Clock startedAt={job.started_at}/>}
          <p className="muted" role="status">{current?.event
            ? pretty(current.event) + (current.company ? ' · ' + current.company : '') : 'Waiting for the worker to start.'}</p>
          {current?.url && <a className="current-source" href={current.url} target="_blank" rel="noreferrer" title={current.url}>{short(current.url, 72)}</a>}
        </>}
        {job.error && <p className="error-text">{job.error}</p>}
        {done && job.status !== 'completed' && !job.error && <p>This run stopped before finishing. Check the websites and try again.</p>}
        {job.result?.mode === 'demo' && <p role="note">These are demo offers. Use the research desk for live sources.</p>}
        {job.status === 'completed' && job.result?.offers_captured === 0 &&
          <p role="status">No priced offers were confirmed. Check the captured pages or broaden your product search.</p>}
        {job.result && (
          <dl className="facts">
            <div><dt>Runtime</dt><dd className="mono">{num(job.result.duration_s)}s</dd></div>
            <div><dt>Source pages</dt><dd className="mono">{num(job.result.metrics?.urls_succeeded)} fetched · {num(job.result.metrics?.urls_failed)} failed</dd></div>
            <div><dt>Extraction</dt><dd className="mono">{num(job.result.metrics?.extraction_successes)} passed · {num(job.result.metrics?.extraction_failures)} failed · {num(job.result.metrics?.extractions_skipped)} skipped</dd></div>
            <div><dt>Compute</dt><dd className="mono">{num(job.result.metrics?.llm_calls)} LLM calls · {job.result.metrics?.estimated_tokens ? `~${num(job.result.metrics.estimated_tokens)} estimated tokens` : job.result.metrics?.llm_calls === 0 ? '0 estimated tokens' : 'token estimate unavailable'}</dd></div>
            {job.result.offers_captured != null && (
              <div><dt>Offers captured</dt><dd className="mono">{num(job.result.offers_captured)}</dd></div>
            )}
            {job.result.runs != null && (
              <div><dt>Runs recorded</dt><dd className="mono">{num(job.result.runs)}</dd></div>
            )}
            {job.result.reviews != null && (
              <div><dt>Reviews stored</dt><dd className="mono">{num(job.result.reviews)}</dd></div>
            )}
            {job.result.extractions_skipped > 0 && (
              <div><dt>Pages without priced offers</dt><dd className="mono">{num(job.result.extractions_skipped)}</dd></div>
            )}
          </dl>
        )}
        {job.result?.metrics?.errors?.length > 0 && (
          <div className="run-notes" role="status">
            <strong>Research notes</strong>
            <ul>{job.result.metrics.errors.slice(0, 5).map((message, index) => <li key={index}>{message}</li>)}</ul>
          </div>
        )}
        {job.status === 'completed' && (
          <div className="run-actions">
            <button className="btn-ghost" onClick={onViewEvidence}><Icon name="layers" size={15} /> View captured evidence</button>
            <button className="btn-primary" onClick={() => onAsk(runId)} disabled={job.chat_ready === false}>
              <Icon name="chat" size={15} /> Ask this run
            </button>
            {job.chat_error && <p className="error-text">Run completed, but chat indexing failed: {job.chat_error}</p>}
          </div>
        )}
      </div>
    </>}
    <button className="btn-ghost dismiss-run" onClick={onClearRun}>
      {done ? 'Back to preview' : error ? 'Hide status' : 'Hide status · Run continues in background'}
    </button>
  </section>;
}

function Preview({ company, competitors, regions, products, demo, Icon }) {
  const names = competitors.map(c => c.name.trim()).filter(Boolean);
  return <aside className="panel run-preview" aria-label="Run preview">
    <div className="preview-header">
      <div><span className="preview-label">DRAFT</span><h2>Run preview</h2></div>
      <svg width="124" height="96" viewBox="0 0 124 96" aria-hidden="true" fill="none">
        <circle cx="91" cy="21" r="17" fill="#fa9963"/>
        <g transform="rotate(-14 49 50)">
          <rect x="12" y="14" width="53" height="68" rx="6" fill="#a2d8bd" stroke="#163f39" strokeWidth="2"/>
          <path d="M22 27h22M22 35h32M22 43h26M22 51h32" stroke="#236b5b" strokeWidth="3"/>
        </g>
        <g transform="rotate(9 78 57)">
          <rect x="46" y="21" width="58" height="69" rx="6" fill="#fffbec" stroke="#163f39" strokeWidth="2"/>
          <path d="M57 34h21M57 41h35" stroke="#256352" strokeWidth="3"/>
          <path d="M61 77V65M73 77V55M85 77V49" stroke="#227966" strokeWidth="8"/>
          <path d="M73 77V55" stroke="#f48650" strokeWidth="8"/>
        </g>
      </svg>
    </div>
    <dl>
      {[['target', 'Company', company.trim() || 'Add a company'],
        ['compare', 'Competitors', names.join(', ') || 'None added'],
        ['layers', 'Products', products.trim() || 'All products'],
        ['globe', 'Regions', regions.join(' · ')]].map(([icon, label, value]) =>
          <div key={label}><dt><Icon name={icon} size={17}/>{label}</dt><dd>{value}</dd></div>)}
    </dl>
    <p>{demo ? 'Demo mode uses sample offers.' :
      'This comparison uses the server’s AI quota to extract offers from public pages.'}
      {' '}<a href="#compare">Compare sources without AI tokens</a>.</p>
  </aside>;
}

function parseWebsite(value) {
  const input = value.trim();
  if (!input || /[\s,]/.test(input)) return null;
  try {
    const url = new URL(input.includes('://') ? input : 'https://' + input);
    if (!['http:', 'https:'].includes(url.protocol) || !url.hostname.includes('.') ||
        url.username || url.password || url.port) return null;
    return url.href;
  } catch { return null; }
}

export default function CompanyRun(props) {
  const { health, regionOptions, Icon, runId, onStart, onClearRun } = props;
  const [company, setCompany] = useState('');
  const [website, setWebsite] = useState('');
  const [products, setProducts] = useState('');
  const nextRow = useRef(1);
  const [rivals, setRivals] = useState([{ id: 0, name: '', site: '' }]);
  const [regions, setRegions] = useState(['US']);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const [busy, setBusy] = useState(Boolean(runId));
  const submitting = useRef(false);
  const maxRivals = health?.public_workspace === false ? 50 : 4;
  const maxRegions = health?.public_workspace === false ? regionOptions.length : 3;
  function update(id, patch) {
    setRivals(rows => rows.map(row => row.id === id ? { ...row, ...patch } : row));
  }
  function toggle(region) {
    setRegions(selection => selection.includes(region)
      ? selection.filter(value => value !== region) : [...selection, region]);
  }
  async function submit(e) {
    e.preventDefault();
    if (busy || submitting.current) return;
    const url = parseWebsite(website);
    if (!company.trim() || !url) return setError('Enter a company name and a public website, such as acme.com.');
    const focus = products.split(',').map(value => value.trim()).filter(Boolean);
    if (focus.length > 10 || focus.some(value => value.length > 200)) return setError('Use up to 10 products, each under 201 characters.');
    const competitors = [];
    const names = new Set([company.trim().toLowerCase()]);
    for (const row of rivals) {
      if (!row.name.trim() && !row.site.trim()) continue;
      const site = parseWebsite(row.site);
      if (!row.name.trim() || !site) return setError('Each competitor needs a name and a valid public website.');
      const name = row.name.trim().toLowerCase();
      if (names.has(name)) return setError('Use a distinct name for each company.');
      names.add(name);
      competitors.push({ name: row.name.trim(), website: site });
    }
    setError('');
    submitting.current = true;
    setSending(true);
    try {
      const accepted = await onStart({ company: company.trim(), website: url, focus_products: focus, competitors, regions });
      if (accepted) setBusy(true);
    } finally {
      submitting.current = false;
      setSending(false);
    }
  }
  return <div className="company-workspace">
    <header className="company-intro">
      <h1>Compare companies</h1>
      <p>Track product prices and availability across markets.</p>
    </header>
    <div className="split company-grid">
      <section className="panel company-setup">
        <form onSubmit={submit} onChange={() => setError('')}>
          <div className="setup-group">
            <h2><Icon name="target"/>Company details</h2>
            <div className="company-pair">
              <label>Company name<input required maxLength={150} value={company} onChange={e => setCompany(e.target.value)} placeholder="Acme Audio"/></label>
              <label>Website<input required inputMode="url" autoCapitalize="none" spellCheck={false} value={website}
                onChange={e => setWebsite(e.target.value)} placeholder="https://acme.com"/></label>
            </div>
            <label>Products or category <small>Optional</small>
              <input value={products} onChange={e => setProducts(e.target.value)} placeholder="Headphones, wireless earbuds"/>
            </label>
          </div>
          <div className="setup-group">
            <div className="rival-title">
              <h2><Icon name="compare"/>Competitors</h2>
              <button type="button" className="add-rival" disabled={rivals.length >= maxRivals}
                onClick={() => setRivals([...rivals, { id: nextRow.current++, name: '', site: '' }])}>
                <Icon name="plus" size={16}/> Add competitor
              </button>
            </div>
            {rivals.map(({ id, name, site }, i) =>
              <fieldset className="company-pair rival-row" key={id} aria-label={'Competitor ' + (i + 1)}>
                <label>Name<input autoFocus={id > 0} maxLength={150} value={name} onChange={e => update(id, { name: e.target.value })} placeholder="Bose"/></label>
                <label>Website<input inputMode="url" autoCapitalize="none" spellCheck={false} value={site} onChange={e => update(id, { site: e.target.value })} placeholder="https://bose.com"/></label>
                {(rivals.length > 1 || name || site) && <button type="button" className="remove-rival" aria-label={'Remove competitor ' + (i + 1)}
                  onClick={() => setRivals(rivals.length === 1 ? [{ id, name: '', site: '' }] : rivals.filter(row => row.id !== id))}>×</button>}
              </fieldset>)}
          </div>
          <div className="setup-group region-picker" role="group" aria-labelledby="region-title">
            <h2 id="region-title"><Icon name="globe"/>Regions <small>Choose up to {maxRegions}</small></h2>
            <div className="market-options">
              {regionOptions.map(code => {
                const selected = regions.includes(code);
                return <button type="button" key={code} aria-pressed={selected} onClick={() => toggle(code)}
                  disabled={selected ? regions.length === 1 : regions.length >= maxRegions}>{code}</button>;
              })}
            </div>
          </div>
          {error && <p role="alert">{error}</p>}
          <button className="btn-primary start-company" disabled={busy || sending || health?.status !== 'ok'} type="submit">
            {sending ? 'Starting…' : busy ? 'Run in progress' : 'Start comparison'} <Icon name="arrow" size={18}/>
          </button>
        </form>
      </section>
      {runId ? <RunStatus key={runId} {...props} onBusy={setBusy} onClearRun={() => { setBusy(false); onClearRun(); }}/> :
        <Preview company={company} products={products} competitors={rivals} regions={regions} Icon={Icon}
          demo={health?.demo_mode || health?.active_llm_provider === 'demo'}/>}
    </div>
  </div>;
}
