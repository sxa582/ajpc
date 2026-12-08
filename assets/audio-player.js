(() => {
  'use strict';
  const state = window.AJPCAudioState;
  if (!state) return;
  let storage; try { storage = window.localStorage; } catch { storage = null; }
  const registered = new WeakSet(), restored = new WeakSet(), savedAt = new WeakMap();
  const speeds = [.5, .75, 1, 1.25, 1.5, 1.75, 2];
  let preferredRate = state.rate(storage);
  let active = null, dismissed = false, dock = null, dragging = false;
  const source = audio => new URL(audio.getAttribute('src') || audio.currentSrc, document.baseURI).href;
  const title = audio => audio.dataset.audioTitle || audio.getAttribute('aria-label')?.replace(/^Audio briefing:\s*/i, '') || 'AJPC Briefing';
  const clock = value => { const seconds = Math.max(0, Math.floor(Number(value) || 0)); return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`; };
  function persist(audio, force = false) {
    if (!audio || (!force && Date.now() - (savedAt.get(audio) || 0) < 5000)) return;
    state.save(storage, source(audio), audio.currentTime, audio.duration, audio.ended);
    savedAt.set(audio, Date.now());
  }
  function restore(audio, refresh = false) {
    if ((!refresh && restored.has(audio)) || !Number.isFinite(audio.duration) || audio.duration <= 0) return;
    restored.add(audio);
    const position = state.position(storage, source(audio), audio.duration);
    if (position !== null && Math.abs(audio.currentTime - position) > .5 && (refresh || audio.currentTime < 1)) audio.currentTime = position;
  }
  function rateOptions(select, value) {
    if (![...select.options].some(option => Number(option.value) === value)) {
      const option = document.createElement('option'); option.value = value; option.textContent = `${value}×`; select.appendChild(option);
    }
    select.value = String(value);
  }
  function changeRate(value) {
    preferredRate = value;
    state.saveRate(storage, value);
    document.querySelectorAll('audio').forEach(audio => {
      if (audio.defaultPlaybackRate !== value) audio.defaultPlaybackRate = value;
      if (audio.playbackRate !== value) audio.playbackRate = value;
    });
    document.querySelectorAll('[data-audio-rate]').forEach(select => rateOptions(select, value));
  }
  function speedSelect() {
    const select = document.createElement('select'); select.dataset.audioRate = '';
    select.setAttribute('aria-label', 'Briefing playback speed');
    speeds.forEach(rate => { const option = document.createElement('option'); option.value = rate; option.textContent = `${rate}×`; select.appendChild(option); });
    rateOptions(select, preferredRate);
    select.addEventListener('change', () => changeRate(Number(select.value)));
    return select;
  }
  function configure(audio) {
    if (registered.has(audio) || audio.hidden || !audio.getAttribute('src')) return;
    registered.add(audio);
    audio.defaultPlaybackRate = preferredRate;
    audio.playbackRate = preferredRate;
    const control = document.createElement('label'); control.className = 'audio-speed';
    control.append('Playback speed ', speedSelect());
    audio.after(control);
    audio.addEventListener('loadedmetadata', () => { restore(audio); paint(); });
    restore(audio);
  }
  function createDock() {
    if (dock) return;
    dock = document.createElement('section'); dock.id = 'audioDock'; dock.className = 'audio-dock'; dock.hidden = true;
    dock.setAttribute('aria-label', 'Current audio briefing');
    dock.innerHTML = '<div class="audio-dock-title"><span>AJPC Briefing</span><strong></strong></div><button type="button" class="audio-dock-play">Pause</button><div class="audio-dock-progress"><input type="range" min="0" max="0" step="1" value="0" aria-label="Briefing playback position" disabled /><span class="audio-dock-time"></span></div><div class="audio-dock-speed"></div><button type="button" class="audio-dock-close" aria-label="Stop briefing and close compact player">×</button>';
    dock.querySelector('.audio-dock-speed').append(speedSelect());
    dock.querySelector('.audio-dock-play').onclick = () => {
      if (!active) return;
      if (active.paused) active.play().catch(() => paint()); else active.pause();
    };
    dock.querySelector('.audio-dock-close').onclick = () => { if (active) { active.pause(); persist(active, true); } dismissed = true; paint(); };
    const seek = dock.querySelector('input');
    seek.addEventListener('input', () => { dragging = true; if (active && Number.isFinite(active.duration)) active.currentTime = Number(seek.value); });
    seek.addEventListener('change', () => { dragging = false; persist(active, true); paint(); });
    document.body.appendChild(dock);
  }
  function paint() {
    if (!dock) return;
    if (active && !active.isConnected) { persist(active, true); active.pause(); active = null; }
    const rect = active?.getBoundingClientRect();
    const visible = rect && rect.width > 0 && rect.height > 0;
    const inline = visible && rect.top >= 55 && rect.bottom <= window.innerHeight;
    const hidden = !active || dismissed || !visible || inline;
    if (dock.hidden !== hidden) dock.hidden = hidden;
    document.body.classList.toggle('has-audio-dock', !dock.hidden);
    if (!active) return;
    const heading = dock.querySelector('strong'); if (heading.textContent !== title(active)) heading.textContent = title(active); heading.title = title(active);
    const play = dock.querySelector('.audio-dock-play'); const label = active.paused ? 'Play' : 'Pause'; if (play.textContent !== label) play.textContent = label;
    play.setAttribute('aria-label', `${active.paused ? 'Play' : 'Pause'} current briefing`);
    const seek = dock.querySelector('input');
    const duration = Number.isFinite(active.duration) ? active.duration : 0;
    seek.max = duration; seek.disabled = duration <= 0;
    if (!dragging) seek.value = active.currentTime;
    seek.setAttribute('aria-valuetext', `${clock(active.currentTime)} of ${clock(duration)}`);
    const time = dock.querySelector('.audio-dock-time'); const text = `${clock(active.currentTime)} / ${clock(duration)}`; if (time.textContent !== text) time.textContent = text;
    rateOptions(dock.querySelector('select'), active.playbackRate);
  }
  document.addEventListener('play', event => {
    if (event.target.tagName !== 'AUDIO') return;
    const audio = event.target; configure(audio);
    document.querySelectorAll('audio').forEach(other => { if (other !== audio) other.pause(); });
    restore(audio, true); if (audio.playbackRate !== preferredRate) audio.playbackRate = preferredRate;
    active = audio; dismissed = false; createDock(); paint();
  }, true);
  for (const type of ['pause', 'seeked', 'ended', 'timeupdate']) document.addEventListener(type, event => {
    if (event.target.tagName !== 'AUDIO') return;
    persist(event.target, type !== 'timeupdate');
    if (event.target === active) paint();
  }, true);
  document.addEventListener('ratechange', event => {
    if (event.target.tagName !== 'AUDIO') return;
    const value = event.target.playbackRate;
    if (event.target.defaultPlaybackRate !== value) event.target.defaultPlaybackRate = value;
    preferredRate = value;
    state.saveRate(storage, value);
    document.querySelectorAll('[data-audio-rate]').forEach(select => rateOptions(select, value));
    if (event.target === active) paint();
  }, true);
  window.addEventListener('scroll', paint, {passive:true}); window.addEventListener('resize', paint, {passive:true});
  window.addEventListener('pagehide', () => persist(active, true));
  document.addEventListener('visibilitychange', () => { if (document.hidden) persist(active, true); });
  let scheduled = false;
  new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    queueMicrotask(() => { scheduled = false; document.querySelectorAll('audio').forEach(configure); paint(); });
  }).observe(document.body, {childList:true, subtree:true, attributes:true, attributeFilter:['hidden', 'class']});
  document.querySelectorAll('audio').forEach(configure);
})();
