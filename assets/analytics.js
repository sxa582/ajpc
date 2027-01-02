/* AJPC website analytics. The Google tag is loaded only after explicit opt-in. */
(() => {
  'use strict';
  const measurementId = 'G-L12NTH2P69';
  const consentKey = 'ajpc.analyticsConsent.v1';
  const hosts = ['ajpcardio.com', 'www.ajpcardio.com'];
  if (!hosts.includes(window.location.hostname) || document.getElementById('ajpcAnalyticsPreferences')) return;

  const disabledKey = 'ga-disable-' + measurementId;
  const denied = {analytics_storage:'denied', ad_storage:'denied', ad_user_data:'denied', ad_personalization:'denied'};
  let consent = null, initialized = false, pageRecorded = false;
  try { consent = localStorage.getItem(consentKey); } catch (_) { /* Storage unavailable: default off. */ }
  if (consent !== 'allow' && consent !== 'deny') consent = null;

  const cleanLocation = window.location.origin + window.location.pathname;
  let cleanReferrer = '';
  try {
    const referrer = new URL(document.referrer);
    if (['https:', 'http:'].includes(referrer.protocol)) {
      cleanReferrer = referrer.origin;
    }
  } catch (_) { /* Direct navigation. */ }

  function gtag() { window.dataLayer.push(arguments); }
  function track(name, params = {}) {
    if (consent !== 'allow' || !initialized) return;
    gtag('event', name, {...params, page_location:cleanLocation, page_referrer:cleanReferrer, send_to:measurementId});
  }
  function enableAnalytics() {
    window[disabledKey] = false;
    if (!initialized) {
      window.dataLayer = window.dataLayer || [];
      window.gtag = gtag;
      gtag('consent', 'default', denied);
      gtag('consent', 'update', {...denied, analytics_storage:'granted'});
      gtag('js', new Date());
      gtag('set', {page_location:cleanLocation, page_referrer:cleanReferrer});
      gtag('config', measurementId, {
        send_page_view:false,
        page_location:cleanLocation,
        page_referrer:cleanReferrer,
        allow_google_signals:false,
        allow_ad_personalization_signals:false
      });
      const tag = document.createElement('script');
      tag.id = 'ajpcGoogleTag';
      tag.async = true;
      tag.referrerPolicy = 'no-referrer';
      tag.src = 'https://www.googletagmanager.com/gtag/js?id=' + measurementId;
      document.head.appendChild(tag);
      initialized = true;
    } else {
      gtag('consent', 'update', {...denied, analytics_storage:'granted'});
    }
    if (!pageRecorded) {
      track('page_view');
      pageRecorded = true;
    }
  }
  function disableAnalytics() {
    window[disabledKey] = true;
    if (initialized) gtag('consent', 'update', denied);
    // Expire only this site's GA cookies; leave player and other preferences intact.
    for (const cookie of document.cookie.split(';')) {
      const name = cookie.split('=')[0].trim();
      if (!/^_ga(?:_[A-Za-z0-9]+)?$/.test(name)) continue;
      for (const domain of ['', '; domain=ajpcardio.com', '; domain=' + window.location.hostname]) {
        document.cookie = name + '=; Max-Age=0; path=/' + domain + '; Secure; SameSite=Lax';
      }
    }
  }

  const style = document.createElement('style');
  style.textContent = '#ajpcAnalyticsNotice{background:#f7f5f5;color:#222;border-bottom:1px solid #d9d4d5;padding:10px 0;font:14px/1.45 system-ui,sans-serif}#ajpcAnalyticsNotice[hidden]{display:none!important}#ajpcAnalyticsNotice .container{display:flex;gap:12px;align-items:center;flex-wrap:wrap}#ajpcAnalyticsNotice p{margin:0;flex:1 1 300px}#ajpcAnalyticsNotice button,#ajpcAnalyticsPreferences{font:inherit;cursor:pointer}#ajpcAnalyticsNotice button{padding:7px 12px;background:#fff;color:#222;border:1px solid #767676;border-radius:4px}#ajpcAnalyticsNotice button:hover,#ajpcAnalyticsNotice button:focus-visible{outline:2px solid #a70030;outline-offset:2px}#ajpcAnalyticsPreferences{border:0;background:transparent;color:inherit;text-decoration:underline;padding:4px 0}@media print{#ajpcAnalyticsNotice{display:none!important}}';
  document.head.appendChild(style);
  const notice = document.createElement('section');
  notice.id = 'ajpcAnalyticsNotice';
  notice.setAttribute('aria-label', 'Analytics preferences');
  notice.innerHTML = '<div class="container"><p>Help improve AJPC. With your permission, Google Analytics measures website visits and media engagement using analytics cookies. Advertising tracking is off. You can change this choice anytime in the footer. <a href="https://policies.google.com/privacy" target="_blank" rel="noopener noreferrer">Google privacy policy</a>.</p><button type="button" data-analytics-choice="allow">Allow analytics</button><button type="button" data-analytics-choice="deny">No thanks</button></div>';
  notice.hidden = consent !== null;
  document.body.prepend(notice);
  const prefs = document.createElement('button');
  prefs.id = 'ajpcAnalyticsPreferences';
  prefs.type = 'button';
  prefs.textContent = 'Analytics preferences';
  (document.querySelector('footer .footer-bottom') || document.querySelector('footer') || document.body).appendChild(prefs);
  prefs.addEventListener('click', () => {
    notice.hidden = false;
    notice.scrollIntoView({block:'start'});
    notice.querySelector('button').focus({preventScroll:true});
  });
  function choose(value, persist = true) {
    if (value !== 'allow' && value !== 'deny') return;
    consent = value;
    if (persist) {
      try { localStorage.setItem(consentKey, value); } catch (_) { /* Choice applies to this page. */ }
    }
    notice.hidden = true;
    if (value === 'allow') enableAnalytics();
    else disableAnalytics();
  }
  notice.addEventListener('click', event => {
    const choice = event.target.closest('[data-analytics-choice]')?.dataset.analyticsChoice;
    if (choice) choose(choice);
  });
  window.addEventListener('storage', event => {
    if (event.key === consentKey) {
      if (event.newValue === 'allow' || event.newValue === 'deny') choose(event.newValue, false);
      else { consent = null; disableAnalytics(); notice.hidden = false; }
    }
  });
  if (consent === 'allow') enableAnalytics();
  else if (consent === 'deny') disableAnalytics();
  else window[disabledKey] = true;

  // Listen to native media events (including players inserted by the article scripts).
  // No user input, media URL, search text, or personal information is included.
  const started = new WeakSet(), completed = new WeakSet();
  function mediaId(media) {
    const match = (media.currentSrc || media.getAttribute('src') || window.location.pathname).match(/PMC\d+/i);
    return match ? {content_id:match[0].toUpperCase()} : {};
  }
  document.addEventListener('playing', event => {
    const media = event.target;
    if (consent !== 'allow' || !['AUDIO','VIDEO'].includes(media.tagName) || started.has(media)) return;
    started.add(media);
    track(media.tagName === 'AUDIO' ? 'briefing_start' : 'explainer_start', mediaId(media));
  }, true);
  document.addEventListener('ended', event => {
    const media = event.target;
    if (consent !== 'allow' || !started.has(media) || completed.has(media)) return;
    completed.add(media);
    track(media.tagName === 'AUDIO' ? 'briefing_complete' : 'explainer_complete', mediaId(media));
  }, true);
  document.addEventListener('click', event => {
    if (consent !== 'allow') return;
    const link = event.target.closest?.('a[href]');
    if (!link) return;
    let url;
    try { url = new URL(link.href, window.location.href); } catch (_) { return; }
    if (url.hostname === 'open.spotify.com') track('spotify_click');
    else if (url.hostname === 'www.sciencedirect.com' || url.hostname === 'sciencedirect.com') track('sciencedirect_click');
    else if (link.hasAttribute('download') && /\.mp3$/i.test(url.pathname)) track('briefing_download');
    else if (link.hasAttribute('download') && /\.mp4$/i.test(url.pathname)) track('explainer_download');
  }, true);
})();
