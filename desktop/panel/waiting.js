'use strict';

// Shown in the window until the server answers, and again if it stops.
const { invoke } = window.__TAURI__.core;
const told = document.getElementById('told'), again = document.getElementById('again');
let still = 0;

async function look() {
  const now = await invoke('glance'), busy = now.running || now.starting;
  // It's neither for a moment when the app opens, so only believe that the second time.
  still = busy ? 0 : still + 1;
  told.textContent = busy ? 'Starting…' : now.error || (still > 1 ? 'Quick Reply is paused. Your watch can’t reach it.' : '');
  again.hidden = busy || !(now.error || still > 1);
}
again.addEventListener('click', async () => { again.hidden = true; told.textContent = 'Starting…'; still = 0; await invoke('act', { what: 'power' }); });
setInterval(look, 700);
look();
