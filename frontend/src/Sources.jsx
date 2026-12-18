import React, { useMemo, useState } from 'react';

function Excerpt({ text, term }) {
  if (!term) return text;
  const index = text.toLowerCase().indexOf(term);
  if (index < 0) return text;
  return <>{text.slice(0, index)}<mark>{text.slice(index, index + term.length)}</mark>{text.slice(index + term.length)}</>;
}

export default function Sources({ result, Icon }) {
  const [query, setQuery] = useState('');
  const term = query.trim().toLowerCase();
  const sources = useMemo(() => {
    const items = new Map((result.citations || []).map(c => [c.ref, { ...c, passages: [] }]));
    for (const section of result.sections || []) {
      if (!section.content || !section.source_ref) continue;
      if (!items.has(section.source_ref)) {
        items.set(section.source_ref, { ref: section.source_ref, url: section.url, title: section.title, passages: [] });
      }
      items.get(section.source_ref).passages.push(section.content);
    }
    return Array.from(items.values()).map(item => {
      if (!item.passages.length && item.snippet) item.passages.push(item.snippet);
      return item;
    });
  }, [result]);
  const matches = sources.flatMap(source => {
    if (!term) return [source];
    const passages = source.passages.filter(text => text.toLowerCase().includes(term));
    if (passages.length) return [{ ...source, passages }];
    return [source.title, source.heading, source.url, source.ref].some(text => text?.toLowerCase().includes(term)) ? [source] : [];
  });
  return (
    <section className="source-reader">
      <label>
        <Icon name="search" size={18}/>
        <input type="search" aria-label="Search saved sources" value={query} maxLength={200}
          placeholder="Find a phrase, title or source…" onChange={event => setQuery(event.target.value)}/>
      </label>
      <p role="status">{matches.length} of {sources.length} sources · Searches text saved with this brief</p>
      {Object.keys(result.coverage?.source_signals || {}).length > 0 &&
        <p>One point each for a title, an institutional domain or research identifier, a dated heading and a quoted passage. These checks cannot verify accuracy.</p>}
      {matches.map(source => (
        <article key={source.ref}>
          <a href={source.url} target="_blank" rel="noreferrer">
            <span className="ref">{source.ref}</span>
            <span>{source.title || source.url}<small>{source.heading || source.url}</small></span>
            <Icon name="external" size={17}/>
          </a>
          {result.coverage?.source_signals?.[source.ref] && (
            <p className="source-checks">
              <b>Source signals · {result.coverage.source_signals[source.ref].length}/4</b>
              {' '}{result.coverage.source_signals[source.ref].join(' · ')}
            </p>
          )}
          {source.passages.length > 0 && (
            <details key={term ? 'matching' : 'all'} open={Boolean(term)}>
              <summary>Saved passages ({source.passages.length})</summary>
              {source.passages.map((text, index) => <p key={index}><Excerpt text={text} term={term}/></p>)}
            </details>
          )}
        </article>
      ))}
      {!matches.length && <p>{term ? 'No match in the saved text. Try a shorter phrase.' : 'No sources were captured.'}</p>}
    </section>
  );
}
