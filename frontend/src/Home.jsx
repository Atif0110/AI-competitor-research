import React, { useState } from 'react';
import Frontispiece from './Frontispiece';
import './home.css';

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

export function Wordmark() {
  return <a href="#home" className="wordmark" aria-label="Folio home"><img src="/folio.svg" alt="" width="42" height="42"/>Folio</a>;
}

function PricingBrief({ Icon }) {
  const [people, setPeople] = useState(5);
  const verdict = people <= 2 ? 'Both plans fit this team size.' :
    people <= 10 ? 'Only Trello fits this team size for free.' :
    'Neither free plan fits this team size.';
  return (
    <section className="pricing-brief" id="pricing" aria-labelledby="pricing-title">
      <div>
        <div className="folio-label">Competitor brief · 18 Dec 2026</div>
        <h2 id="pricing-title">Trello or Asana <em>for free?</em></h2>
        <p>How many people need to work together? Change the team size to see which free plan covers everyone.</p>
        <label htmlFor="headcount">Team size <output htmlFor="headcount">{people} {people === 1 ? 'person' : 'people'}</output></label>
        <input id="headcount" type="range" min="1" max="15" value={people} onChange={event => setPeople(Number(event.target.value))}/>
        <p className="verdict" role="status">{verdict}</p>
        <a className="try-brief" href={'#compare/plans/' + people}>Research this comparison <Icon name="arrow"/></a>
        <div><a href="/competitor-analysis-template.html">Get the free competitor analysis template <Icon name="doc" size={16}/></a></div>
      </div>
      <div className="plan-grid">
        {[
          ['Trello Free', 10, 'collaborators per workspace', 'Up to 10 boards per workspace', 'https://trello.com/pricing'],
          ['Asana Personal', 2, 'users', 'Unlimited projects and tasks', 'https://asana.com/pricing'],
        ].map(([name, limit, unit, detail, url]) => (
          <article key={name}>
            <h3>{name}</h3>
            <span className={people <= limit ? 'fits' : 'over'}>{people <= limit ? 'Fits' : 'Over limit'}</span>
            <p><strong>{limit}</strong> {unit} · {detail}</p>
            <a href={url} target="_blank" rel="noreferrer">Check {name.split(' ')[0]} pricing <Icon name="external" size={14}/></a>
          </article>
        ))}
        <small>This example compares team size only. Check the linked plans for changes and feature limits.</small>
      </div>
    </section>
  );
}

function ClientOffer({ Icon }) {
  return (
    <section className="client-offer" id="services" aria-labelledby="offer-title">
      <div>
        <div className="folio-label">Custom research for founders</div>
        <h2 id="offer-title">What would make a customer choose <em>your product?</em></h2>
        <p>I’m Mohd Atif, the builder of Folio. I can compare your competitors’ pricing, product features and positioning, then put the findings and sources in a brief for your team.</p>
      </div>
      <div>
        <h3>Request a competitor brief</h3>
        <p>Send me your website, two competitors and the decision you’re making. I’ll suggest a scope and quote before we start.</p>
        <a className="start" href="https://atif0110.github.io/Portfolio/#contact" target="_blank" rel="noreferrer">Contact Atif <Icon name="external" size={17}/></a>
        <a className="social" href="https://www.linkedin.com/in/mohd-atif01/" target="_blank" rel="noreferrer">LinkedIn <Icon name="external" size={15}/></a>
      </div>
    </section>
  );
}

export default function Home({ Icon, children }) {
  return (
    <div className="home">
        <section className="cover">
          <div className="cover-copy">
            <div className="folio-label">Web · Papers · Competitors</div>
            <h1>Research with<br/><em>a paper trail.</em></h1>
            <p>Compare products, read papers and turn public sources into a brief you can check.</p>
            <div className="cover-actions">
              <a className="start" href="#research">Start research <Icon name="arrow" size={19}/></a>
              <a href="#pricing"><Icon name="book" size={19}/> See a sample brief</a>
            </div>
          </div>
          <Frontispiece/>
        </section>
        {children}
        <PricingBrief Icon={Icon}/>
        <ClientOffer Icon={Icon}/>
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
      <footer>
        <Wordmark/>
        <a href="https://github.com/Atif0110/AI-competitor-research" target="_blank" rel="noreferrer">GitHub <Icon name="external" size={15}/></a>
        <a href="/hubspot-vs-zoho-free-crm.html">HubSpot vs Zoho CRM</a>
        <a href="#services">Custom research <Icon name="arrow" size={17}/></a>
      </footer>
    </div>
  );
}
