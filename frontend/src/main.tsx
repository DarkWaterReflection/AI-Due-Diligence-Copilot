/**
 * Application entrypoint. Mounts <App /> into #root and pulls in the global
 * stylesheet (design tokens + utility primitives). All feature state lives in
 * the store provided by App, so this file stays deliberately thin.
 */

import React from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import './styles/global.css';

const rootEl = document.getElementById('root');
if (!rootEl) throw new Error('Fatal: #root element not found in index.html');

createRoot(rootEl).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
);
