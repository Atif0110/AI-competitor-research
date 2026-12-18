import React from 'react';
import { readFileSync, writeFileSync } from 'node:fs';
import { renderToString } from 'react-dom/server';
import { App } from './main';

// Only render the public front page. Saved reports load in the browser.
const path = 'dist/index.html';
const html = readFileSync(path, 'utf8');
const mount = '<div id="root"></div>';
if (!html.includes(mount)) throw new Error('Missing Folio mount point');
writeFileSync(path, html.replace(mount, () => '<div id="root">' + renderToString(<App />) + '</div>'));
