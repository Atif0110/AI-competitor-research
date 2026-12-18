import React, { useState } from 'react';
import Frontispiece from './Frontispiece';
import './home.css';

const entries = [
  ['research', 'globe', 'Search the web', 'Explore a question across public sites.'],
  ['papers', 'book', 'Find papers', 'Search abstracts on arXiv and Crossref.'],
  ['links', 'link', 'Read links', 'Bring your own pages and PDFs.'],
  ['compare', 'compare', 'Compare', 'Check products or companies side by side.'],
];

const studies = [
  {
    label: 'Air temperature',
    finding: 'In Madison, Wisconsin, researchers found the strongest daytime cooling where tree canopy covered more than 40% of the surrounding area.',
    detail: 'Researchers measured air temperature by bicycle. The relationship was strongest at about the scale of a city block. The 40% figure is specific to this study.',
    citation: 'Ziter et al. · PNAS · 2019',
    url: 'https://pubmed.ncbi.nlm.nih.gov/30910972/',
  },
  {
    label: 'Surface temperature',
    finding: 'Across 293 European cities, summer surfaces under trees were generally cooler than built-up areas. The size of the difference varied by region.',
    detail: 'The researchers used satellite data. Surface temperatures describe what the satellite sees, so they cannot tell us exactly how cool the air felt to someone walking below.',
    citation: 'Schwaab et al. · Nature Communications · 2021',
    url: 'https://pmc.ncbi.nlm.nih.gov/articles/PMC8611034/',
  },
];

function Sample({ Icon }) {
  const [active, select] = useState(0);
  const study = studies[active];
  return (
    <section className="sample" id="example" aria-labelledby="example-title">
      <div>
        <div className="folio-label">Sample brief</div>
        <h2 id="example-title">How do trees cool a city?</h2>
        <p className="sample-help">Select a finding to see how the researchers measured it.</p>
        {studies.map(({finding}, i) => (
          <button className="finding" key={i} aria-pressed={i === active} onClick={() => select(i)}>
            <span>S{i + 1}</span>{finding}
          </button>
        ))}
      </div>
      <aside aria-live="polite">
        <div className="folio-label">Source 0{active + 1} / 02</div>
        <h3>{study.label}</h3>
        <p>{study.detail}</p>
        <a href={study.url} rel="noreferrer" target="_blank">{study.citation} <Icon name="external" size={16}/></a>
      </aside>
      <a className="try-brief" href="#research/trees">Try this question in Folio <Icon name="arrow"/></a>
    </section>
  );
}

function Wordmark() {
  return <a href="#home" className="wordmark" aria-label="Folio home"><img src="/folio.svg" alt="" width="42" height="42"/>Folio</a>;
}

export default function Home({ Icon }) {
  return (
    <div className="home">
      <header className="cover-bar">
        <Wordmark/>
        <nav aria-label="Explore Folio">
          <a href="#how">How it works</a>
          <a href="#example">Sample brief</a>
          <a href="#history">History</a>
        </nav>
        <a className="open-desk" href="#research">Open workspace <Icon name="arrow" size={17}/></a>
      </header>
      <main>
        <section className="cover">
          <div className="cover-copy">
            <div className="folio-label">Open research workspace</div>
            <h1>Research with<br/><em>a paper trail.</em></h1>
            <p>Turn a question, a paper or a set of links into a research brief. Follow each finding back to the original source.</p>
            <div className="cover-actions">
              <a className="start" href="#research">Start research <Icon name="arrow" size={19}/></a>
              <a href="#example"><Icon name="book" size={19}/> View sample brief</a>
            </div>
          </div>
          <Frontispiece/>
        </section>
        <nav className="entry-points" aria-label="Research tools">
          {entries.map(([path, icon, title, description]) => (
            <a key={path} href={'#' + path}>
              <Icon name={icon} size={25}/><Icon name="arrow" size={17}/>
              <strong>{title}</strong><span>{description}</span>
            </a>
          ))}
        </nav>
        <section id="how" className="walkthrough">
          <div className="folio-label">How it works</div>
          <h2>From question to <em>evidence.</em></h2>
          <ol>
            <li><h3>Choose your sources</h3><p>Ask a question or paste public links. Set a page limit to control how much Folio reads.</p></li>
            <li><h3>Check the findings</h3><p>Folio ranks passages and groups them into a brief. Open a citation to check the original or review gaps in the evidence.</p></li>
            <li><h3>Keep digging</h3><p>Ask a follow-up about the saved sources, share the brief or download a copy. The default workflow uses no paid AI tokens.</p></li>
          </ol>
        </section>
        <Sample Icon={Icon}/>
      </main>
      <footer>
        <Wordmark/>
        <a href="https://github.com/Atif0110/AI-competitor-research" target="_blank" rel="noreferrer">GitHub <Icon name="external" size={15}/></a>
        <a href="#research">Start research <Icon name="arrow" size={17}/></a>
      </footer>
    </div>
  );
}
