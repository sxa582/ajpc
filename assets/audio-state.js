(function(root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.AJPCAudioState = api;
})(typeof window === 'undefined' ? globalThis : window, () => {
  'use strict';
  const key = 'ajpc-audio-progress-v1', speedKey = 'ajpc-audio-speed-v1';
  function read(storage) { try { const value = JSON.parse(storage.getItem(key) || '{}'); return value && typeof value === 'object' && !Array.isArray(value) ? value : {}; } catch { return {}; } }
  function rate(storage) { try { const value = Number(storage.getItem(speedKey)); return value >= .5 && value <= 2 ? value : 1; } catch { return 1; } }
  function saveRate(storage, value) { if (value < .5 || value > 2 || !Number.isFinite(value)) return; try { storage.setItem(speedKey, String(value)); } catch {} }
  function position(storage, url, duration) {
    const value = read(storage)[url];
    if (!value || !Number.isFinite(value.time) || value.time < 0 || !Number.isFinite(duration) || duration <= 0) return null;
    return value.time < duration - 3 ? value.time : 0;
  }
  function save(storage, url, time, duration, ended = false) {
    if (!url || !Number.isFinite(time) || !Number.isFinite(duration) || duration <= 0) return;
    const values = read(storage);
    values[url] = {time:ended || time < 1 || time >= duration - 3 ? 0 : time, duration, updated:Date.now()};
    try { storage.setItem(key, JSON.stringify(values)); } catch {}
  }
  return {position, save, rate, saveRate};
});
