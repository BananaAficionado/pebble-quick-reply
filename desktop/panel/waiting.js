'use strict';

// Shown in the window until the server answers, and again if it stops.
const { invoke } = window.__TAURI__.core;
const told = document.getElementById('told'), again = document.getElementById('again');
let quiet = 0;

again.addEventListener('click', () => { quiet = 0; told.textContent = 'Starting…'; again.hidden = true; invoke('act', { what: 'power' }); });
setInterval(async () => {
  const now = await invoke('glance');
  if (now.running) return;
  quiet++;
  if (now.error) told.textContent = now.error;
  else if (quiet > 12) told.textContent = 'Quick Reply is paused. Your watch can’t reach it.';
  again.hidden = !now.error && quiet <= 12;
}, 1000);
