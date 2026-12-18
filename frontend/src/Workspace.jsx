import React, { useEffect, useRef, useState } from 'react';

const storageKey = 'folio-private-key';

function readKey() {
  try { return sessionStorage.getItem(storageKey) || ''; }
  catch { return ''; }
}

// Fixed for this page lifetime. Switching accounts discards all in-memory reports.
export const accessKey = readKey();

export function Account({ api, Icon }) {
  const dialog = useRef(null);
  const [key, setKey] = useState('');
  const [created, setCreated] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function change(action) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      if (action === 'create') {
        const account = await api('/accounts', { method: 'POST' });
        setKey(account.key);
        setCreated(true);
        return;
      }
      if (action === 'enter') {
        const token = key.trim();
        const checked = await api('/accounts/check', {
          method: 'POST', headers: { Authorization: 'Bearer ' + token },
        });
        if (!checked?.private) throw new Error('Private workspaces are unavailable.');
        sessionStorage.setItem(storageKey, token);
      } else sessionStorage.removeItem(storageKey);
      window.history.replaceState(null, '', '#research');
      window.location.reload();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return <>
    <button className="account-control" onClick={() => dialog.current.showModal()}>
      <Icon name="key" size={16}/>{accessKey ? 'Private' : 'Sign in'}
    </button>
    <dialog className="account-panel" ref={dialog} aria-labelledby="workspace-title"
      onClose={() => { setError(''); setCreated(false); setKey(''); }}
      onCancel={e => { if (busy) e.preventDefault(); }}>
      <button className="close-account" aria-label="Close" disabled={busy} onClick={() => dialog.current.close()}>×</button>
      <h2 id="workspace-title">Private workspace</h2>
      <p>Only people with your key can open your saved briefs and chats. Search providers still receive queries. Public history stays public.</p>
      {accessKey ? <>
        <p>Your key is stored in this tab. Keep a copy before signing out. Shared monitoring tools are available in the public workspace.</p>
        <button className="btn-primary" onClick={() => change('leave')}>Sign out</button>
      </> : <form onSubmit={e => { e.preventDefault(); change('enter'); }}>
        {created && <p role="status">Save this key in a password manager now. Folio cannot recover it.</p>}
        <label>{created ? 'Your new access key' : 'Access key'}
          <input type={created ? 'text' : 'password'} autoComplete="off" value={key} readOnly={created}
            onFocus={e => e.target.select()} onChange={e => setKey(e.target.value)} required/>
        </label>
        <div>
          <button className="btn-primary" disabled={busy || !key.trim()}>{created ? 'I saved my key · Enter' : 'Sign in'}</button>
          {!created && <button type="button" className="btn-ghost" disabled={busy} onClick={() => change('create')}>Create workspace</button>}
        </div>
      </form>}
      {error && <p role="alert">{error}</p>}
    </dialog>
  </>;
}

const stages = {
  queued: 'Waiting for a worker', planning: 'Planning the search', run_started: 'Finding sources',
  crawl_started: 'Opening sources', page_processed: 'Reading sources',
  refining: 'Checking gaps with another search', synthesizing: 'Checking citations and writing your brief',
  interrupted: 'The worker stopped before finishing', failed: 'Research could not finish',
};

export function Progress({ api, id }) {
  const [task, setTask] = useState(null);
  const [error, setError] = useState('');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let live = true, timer;
    async function poll() {
      try {
        const data = await api('/research/tasks/' + id);
        if (!live) return;
        if (['completed', 'partial'].includes(data.status)) {
          window.location.replace('#report/' + id);
          return;
        }
        setTask(data);
        if (['queued', 'running'].includes(data.status)) timer = setTimeout(poll, 1800);
      } catch (e) {
        if (live) setError(e.message);
      }
    }
    poll();
    return () => { live = false; clearTimeout(timer); };
  }, [id, attempt]);
  const stopped = ['failed', 'interrupted'].includes(task?.status);
  return <section className="job-card">
    <div className="folio-label">Research · {task?.pages || 0} pages read</div>
    <h1 role="status">{error ? 'Could not check progress' : stages[task?.stage] || 'Checking progress'}</h1>
    {error ? <>
      <p role="alert">{error}</p>
      <button className="btn-ghost" onClick={() => { setError(''); setAttempt(n => n + 1); }}>Retry status</button>
    </> : stopped ? <>
      <p>Try a more specific question or add a direct link.</p><a href="#research">Start new research</a>
    </> : <>
      <progress aria-label="Research in progress"/>
      <p>You can leave this page. Find the job in <a href="#history">History</a> while it runs.</p>
    </>}
  </section>;
}

export function ActiveTasks({ api, onFinish }) {
  const [tasks, setTasks] = useState([]);
  useEffect(() => {
    let live = true, timer, previous = [];
    async function poll() {
      try {
        const next = await api('/research/tasks');
        if (!live) return;
        if (previous.some(t => !next.some(x => x.id === t.id))) onFinish();
        previous = next;
        setTasks(next);
      } catch {
        // Saved runs remain available if the progress endpoint is unavailable.
      }
      if (live) timer = setTimeout(poll, previous.length ? 3000 : 15000);
    }
    poll();
    return () => { live = false; clearTimeout(timer); };
  }, [api, onFinish]);
  return tasks.map(t => <a className="active-job" key={t.id} href={'#job/' + t.id}>
    {stages[t.stage] || 'In progress'} · {t.pages} pages · {new Date(t.created * 1000).toLocaleTimeString()} →
  </a>);
}
