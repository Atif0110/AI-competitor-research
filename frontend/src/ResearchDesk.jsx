import React, { useEffect, useRef, useState } from 'react';
const MODES = [
  ['topic', 'Web', 'globe'],
  ['papers', 'Papers', 'book'],
  ['url', 'Links', 'link'],
  ['compare', 'Compare', 'compare'],
];

const PROMPTS = [
  ['topic', 'How does urban tree cover reduce heat in cities?'],
  ['papers', 'Retrieval augmented generation and hallucinations'],
  ['compare', 'How do the free plans of Notion and Coda compare?'],
];

const SourceContext = React.createContext({});

function PaperFan() {
  return (
    <svg className="paper-fan" viewBox="0 0 172 82" aria-hidden="true">
      <circle cx="86" cy="34" r="24" fill="#e8804b" />
      {[1, -1].map((side) => (
        <g key={side} transform={`translate(86,76) scale(${side},1)`}>
          {Array.from({length: 13}, (_, i) => (
            <path key={i} d={`M0 0 Q${25 - i * 1.9} ${-12 - i * 3} ${76 - i * 4.7} ${-9 - i * 4.8} L${75 - i * 4.7} ${-5 - i * 4.8} Q${25 - i * 1.9} ${-9 - i * 3} 0 0Z`}
              fill={i < 4 ? '#13574f' : '#f8f8f4'} stroke="#13574f" strokeWidth="1.15" />
          ))}
        </g>
      ))}
    </svg>
  );
}

function ResearchDesk({ api, Icon, mode, exampleQuestion, onMode, onResult, notify, health }) {
  const [question, setQuestion] = useState(exampleQuestion ? PROMPTS[0][1] : '');
  const [directLinks, setDirectLinks] = useState('');
  const [extraLinks, setExtraLinks] = useState('');
  const [links, setLinks] = mode === 'url' ? [directLinks, setDirectLinks] : [extraLinks, setExtraLinks];
  const [subject, setSubject] = useState('');
  const [others, setOthers] = useState('');
  const [pages, setPages] = useState(4);
  const [expand, setExpand] = useState(false);
  const [summary, setSummary] = useState(false);
  const [options, setOptions] = useState(false);
  const [busy, setBusy] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const input = useRef(null);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  const max = health?.deep_research?.max_pages || 4;
  const ready = health?.status === 'ok' && Boolean(health.deep_research?.search_scopes?.includes('papers'));
  const search = health?.deep_research?.search !== false;
  const canSummarize = ready && health.deep_research.enabled &&
    ['gemini', 'groq'].includes(health.active_llm_provider) &&
    health.llm_provider_chain?.every((provider) => ['gemini', 'groq'].includes(provider));

  useEffect(() => {
    if (!busy) return;
    const start = Date.now();
    const timer = setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => clearInterval(timer);
  }, [busy]);

  function example(id, text) {
    onMode(id);
    setQuestion(text);
    setExtraLinks('');
    setSummary(false);
    setSubject(id === 'compare' ? 'Notion' : '');
    setOthers(id === 'compare' ? 'Coda' : '');
    input.current?.focus();
  }

  async function submit(event) {
    event.preventDefault();
    if (busy) return;
    if (!ready) return notify('Waiting for the updated research API. Refresh once the service is ready.');
    const urls = links.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    const comparison = mode === 'compare';
    const direct = mode === 'url';
    const ask = question.trim();
    const peers = others.split(',').map(s => s.trim()).filter(Boolean);
    if (urls.some(url => !/^https?:\/\/[^\s]+$/i.test(url))) return notify('Use a full http or https address on each line.');
    if (direct && !urls.length) return notify('Add at least one public link.');
    if (!direct && !comparison && !ask) return notify('Enter a question or keywords.');
    if (comparison && new Set([subject, ...peers].map(value => value.trim().toLowerCase())).size !== peers.length + 1) {
      return notify('Use a different name for each item you want to compare.');
    }
    if (comparison && (!subject.trim() || !peers.length || peers.length > 4)) return notify('Enter a subject and one to four alternatives.');
    const budget = Math.min(pages, max);
    if (urls.length > Math.min(10, budget)) return notify('Reduce the number of links or increase the page limit.');
    if (!search && !urls.length) return notify('Search is disabled. Add links in Options.');
    setBusy(true);
    setElapsed(0);
    try {
      const data = await api('/research/deep', {
        method: 'POST',
        body: JSON.stringify({
          mode: direct ? 'url' : comparison ? 'compare' : 'topic',
          url: direct ? urls.shift() : null,
          source_urls: urls,
          topic: comparison ? subject.trim() : direct ? null : ask.slice(0, 200),
          competitors: comparison ? peers : [],
          question: ask,
          max_pages: budget,
          max_depth: direct && !expand || mode === 'papers' ? 0 : Math.min(health.deep_research.max_depth ?? 1, 2),
          use_search: search && (!direct || expand),
          search_scope: mode === 'papers' ? 'papers' : 'web',
          use_llm: Boolean(summary && canSummarize),
        }),
      });
      if (mounted.current) onResult(data);
      else notify('Your research finished. Open History to read the brief.');
    } catch (error) {
      notify(error.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="desk">
      <div className="desk-title">
        <PaperFan />
        <h1>What are you <em>researching?</em></h1>
        <p>Search the web, read papers and trace each finding to its source.</p>
      </div>
      <form onSubmit={submit} className="composer">
        <fieldset disabled={busy}>
          <div className="modes" role="group" aria-label="Research mode">
            {MODES.map(([id, name, icon]) => (
              <button type="button" key={id} aria-pressed={mode === id} onClick={() => onMode(id)}>
                <Icon name={icon} size={16} />{name}
              </button>
            ))}
          </div>
          {mode === 'compare' && <div className="subjects">
            <input required aria-label="Main subject" maxLength={150} placeholder="Main subject, e.g. Notion" value={subject} onChange={e => setSubject(e.target.value)} />
            <input required aria-label="Alternatives" maxLength={600} placeholder="Compare with Coda, Obsidian…" value={others} onChange={e => setOthers(e.target.value)} />
          </div>}
          {mode === 'url' && <textarea required rows={2} aria-label="Links to read" placeholder="Paste one public website or PDF link per line" value={links} onChange={e => setLinks(e.target.value)} />}
          <textarea className="ask" ref={input} rows={mode === 'topic' || mode === 'papers' ? 3 : 2}
            aria-label="Research question" value={question} maxLength={1000}
            onKeyDown={e => {
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                e.currentTarget.form.requestSubmit();
              }
            }}
            onChange={e => setQuestion(e.target.value)}
            placeholder={({topic: 'Ask a research question…', papers: 'Search paper abstracts by topic or keywords…', url: 'What should I look for in these sources? (optional)', compare: 'What should I compare? (optional)'})[mode]} />
          {options && <div className="desk-options">
            {mode !== 'url' && <label>Include specific sources
              <textarea rows={2} placeholder="One public URL per line" value={links} onChange={e => setLinks(e.target.value)} />
            </label>}
            <label>Page limit · {Math.min(pages, max)}
              <input type="range" min="1" max={max} value={Math.min(pages, max)} onChange={e => setPages(Number(e.target.value))} />
            </label>
            {mode === 'url' && <label><input type="checkbox" checked={expand} onChange={e => setExpand(e.target.checked)} /> Follow links and search for additional sources</label>}
            {canSummarize && <label><input type="checkbox" checked={summary} onChange={e => setSummary(e.target.checked)} /> Add an AI summary using the server’s model quota</label>}
          </div>}
          <div className="compose-actions">
            <button type="button" className="open-options" onClick={() => setOptions(!options)} aria-expanded={options}>
              <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true"><path d="M2 6h5m4 0h7M2 14h9m4 0h3"/><circle cx="9" cy="6" r="2"/><circle cx="13" cy="14" r="2"/></svg>
              Options
            </button>
            <span>{Math.min(pages,max)} {Math.min(pages,max) === 1 ? 'source' : 'sources'} max{links.trim() && mode !== 'url' ? ' · Links added' : ''}</span>
            <button className="submit-research" type="submit" disabled={!ready}>
              {busy ? `Reading · ${elapsed}s` : 'Research'} <Icon name="arrow" size={18} />
            </button>
          </div>
        </fieldset>
      </form>
      <div className="desk-meta" role="status">
        {busy ? 'Gathering sources and checking passages. Keep this page open.' :
          !health ? 'Connecting to the research service…' :
          !ready ? 'Research is unavailable. Check the connection and try again.' :
          summary && canSummarize ? 'AI summary enabled. This uses the server’s model quota.' :
          mode === 'papers' ? 'Searches Crossref and arXiv abstracts. Use Links for full PDFs.' :
          mode === 'url' && !expand ? 'Only the links you provide will be read.' :
          'Uses source excerpts without AI tokens.'}
        {health?.public_workspace && <span>Public workspace. Only enter information you can share.</span>}
      </div>
      {!busy && <section className="inspiration">
        <h2>Try a question</h2>
        {PROMPTS.map(([id, text]) => {
          const [, name, icon] = MODES.find(([key]) => key === id);
          return <button key={id} onClick={() => example(id, text)}>
            <Icon name={icon} size={17}/><span>{text}</span><small>{name}</small><Icon name="arrow" size={15}/>
          </button>;
        })}
      </section>}
    </section>
  );
}

export { ResearchDesk, SourceContext };
