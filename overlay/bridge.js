// bridge.js
// Interface between Python (pywebview) and JavaScript

window.setVisibility = function(visible) {
  const wrap = document.getElementById('wrap');
  if (!wrap) return;
  if (visible) {
    wrap.classList.add('window-visible');
    window.overlayVisible = true;
  } else {
    wrap.classList.remove('window-visible');
    window.overlayVisible = false;
  }
};

window.requestAssistantControl = function(command) {
  if (window.chrome && window.chrome.webview) window.chrome.webview.postMessage(`UI:${command}`);
};

window.dismissVisualGallery = function() {
  const gallery = document.getElementById('related-visuals');
  if (gallery) {
    gallery.replaceChildren();
    gallery.classList.remove('visible');
  }
  window.setVisibility(false);
  window.requestAssistantControl('CLOSE_VISUAL_GALLERY');
};

window.recordConversation = function(role, text) {
  const rows = JSON.parse(localStorage.getItem('sage-history') || '[]');
  rows.push({role, text: String(text).slice(0, 500), at: Date.now()});
  localStorage.setItem('sage-history', JSON.stringify(rows.slice(-30)));
  renderHistory();
};

function renderHistory() {
  const list = document.getElementById('history-list');
  if (!list) return;
  list.replaceChildren(...JSON.parse(localStorage.getItem('sage-history') || '[]').slice(-12).map(row => {
    const li = document.createElement('li'); li.textContent = `${row.role}: ${row.text}`; return li;
  }));
}

window.applyVisualSettings = function(settings) {
  window.baseCoreScale = Number(settings.coreSize || 180);
  window.ringCount = Number(settings.ringCount || 3);
  window.starDensity = Number(settings.starDensity || 60);
  localStorage.setItem('sage-core-size', window.baseCoreScale);
  localStorage.setItem('sage-ring-count', window.ringCount);
  localStorage.setItem('sage-star-density', window.starDensity);
};

window.addEventListener('DOMContentLoaded', () => {
  window.baseCoreScale = Number(localStorage.getItem('sage-core-size') || 180);
  window.ringCount = Number(localStorage.getItem('sage-ring-count') || 3);
  window.starDensity = Number(localStorage.getItem('sage-star-density') || 60);
  renderHistory();
});

window.setMode = function(mode) {
  const modeEl = document.getElementById('mode');
  if (!modeEl) return;

  const previousMode = window.currentMode;
  modeEl.textContent = mode.toUpperCase();
  window.currentMode = mode;

  // SFX for state transitions
  if (mode === 'listening' && previousMode !== 'listening') {
    const sfxOpen = new Audio('../assets/sfx/core_UI_open.wav');
    sfxOpen.play().catch(() => {});
  } else if (mode === 'standby' && previousMode && previousMode !== 'standby') {
    const sfxClose = new Audio('../assets/sfx/Core_UI_Close.wav');
    sfxClose.play().catch(() => {});
  }

  // Visual state triggers based on mode
  switch(mode) {
    case 'standby':
      targetScale = 180;
      targetRotateX = 0.2;
      targetRotateY = 0.3;
      break;
    case 'listening':
      targetScale = 220;
      targetRotateX = 0.5;
      targetRotateY = 0.8;
      startRingPulse('open');
      break;
    case 'thinking':
      targetScale = 200;
      targetRotateX = 1.2;
      targetRotateY = 1.5;
      break;
    case 'speaking':
      targetScale = 190;
      targetRotateX = 0.1;
      targetRotateY = 0.2;
      break;
  }
};

window.setCaption = function(text) {
  if (window.chrome && window.chrome.webview) {
    window.chrome.webview.postMessage("CAPTION_TRACE:JS_ENTER:" + String(text));
  }
  const trans = document.getElementById('transcript');
  if (!trans) {
    console.error("[BRIDGE_DEBUG] #transcript element not found!");
    return;
  }
  trans.textContent = text;
  const match = String(text).match(/^(Notice|Answer|Confirmed|Report)[.,]/i);
  trans.dataset.tag = match ? match[1].toUpperCase() : (text ? 'GREAT SAGE' : '');
  if (window.chrome && window.chrome.webview) {
    window.chrome.webview.postMessage("CAPTION_TRACE:JS_DOM_UPDATED:" + String(trans.textContent));
  }
};

window.setRelatedVisuals = function(items) {
  const gallery = document.getElementById('related-visuals');
  if (!gallery) return;
  gallery.replaceChildren();
  if (!Array.isArray(items) || !items.length) {
    gallery.classList.remove('visible');
    return;
  }

  const heading = document.createElement('div');
  heading.id = 'related-visuals-title';
  heading.textContent = 'POSSIBLE VISUAL MATCHES';
  gallery.appendChild(heading);

  const close = document.createElement('button');
  close.id = 'related-visuals-close';
  close.type = 'button';
  close.setAttribute('aria-label', 'Hide related images');
  close.title = 'Hide images';
  close.textContent = '×';
  close.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();
    window.dismissVisualGallery();
  });
  gallery.appendChild(close);

  items.slice(0, 5).forEach((item, index) => {
    const imageUrl = String(item && item.image_url || '');
    if (!(
      imageUrl.startsWith('https://upload.wikimedia.org/') ||
      imageUrl.startsWith('https://commons.wikimedia.org/wiki/Special:FilePath/')
    )) return;
    const card = document.createElement('div');
    card.className = `related-visual-card related-visual-card-${index + 1}`;
    const image = document.createElement('img');
    image.src = imageUrl;
    image.alt = item.label || 'Related example';
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    image.onerror = () => card.remove();
    const label = document.createElement('div');
    label.className = 'related-visual-label';
    label.textContent = item.label || 'Possible match';
    const credit = document.createElement('div');
    credit.className = 'related-visual-credit';
    credit.textContent = `${item.source || 'Wikimedia Commons'} · ${item.license || 'See source license'}`;
    credit.title = item.source_url || '';
    const artist = document.createElement('div');
    artist.className = 'related-visual-credit';
    artist.textContent = `By ${item.artist || 'Commons contributor'}`;
    artist.title = artist.textContent;
    card.append(image, label, credit, artist);
    gallery.appendChild(card);
  });
  gallery.classList.toggle('visible', gallery.querySelectorAll('.related-visual-card').length > 0);
};

document.addEventListener('keydown', event => {
  const gallery = document.getElementById('related-visuals');
  if (event.key === 'Escape' && gallery && gallery.classList.contains('visible')) {
    window.dismissVisualGallery();
  }
});

window.playVoiceLine = function(url, audioId) {
  const audio = document.getElementById('sage-audio');
  if (!audio) return;

  // 1. Register handlers BEFORE assigning src and calling play()
  audio.onplay = () => {
    console.log(`Audio playback started. ID: ${audioId}`);
  };

  audio.onended = () => {
    console.log(`[AUDIO_TRACE] JS onended id=${audioId}`);
    console.log(`[AUDIO_TRACE] JS postMessage AUDIO_ENDED:${audioId}`);
    console.log(`Audio playback ended. ID: ${audioId}`);
    // Report event with ID to WPF Host via WebView2 bridge
    if (window.chrome && window.chrome.webview) {
      window.chrome.webview.postMessage(`AUDIO_ENDED:${audioId}`);
    } else {
      console.warn("WebView2 bridge not available");
    }
  };

  audio.onerror = (e) => {
    console.error(`[AUDIO_TRACE] JS onerror id=${audioId}:`, e);
    console.error(`Audio playback error for ID ${audioId}:`, e);
    if (window.chrome && window.chrome.webview) {
      window.chrome.webview.postMessage(`AUDIO_ERROR:${audioId}`);
    }
  };

  // 2. Assign source
  audio.src = url;

  // 3. Play
  audio.play().catch(e => console.error(`Audio playback failed for ID ${audioId}:`, e));
};

window.stopVoiceLine = function() {
  const audio = document.getElementById('sage-audio');
  if (audio) { audio.pause(); audio.currentTime = 0; }
};

window.playUiSfx = function(key) {
  const sfxMap = {
    'interfaceClick': 'sfx-interface-click',
    'startup': 'sfx-startup',
    'overlayAppear': 'sfx-overlay-appear',
    'coreOpen': 'sfx-core-open',
    'coreClose': 'sfx-core-close',
    'thinking': 'sfx-thinking',
    'fail': 'sfx-fail',
    'crack': 'sfx-crack',
    'shatter': 'sfx-shatter'
  };
  const id = sfxMap[key];
  if (!id) return;
  const el = document.getElementById(id);
  if (el) el.play().catch(e => console.error(`SFX ${key} failed:`, e));
};

window.triggerSuccess = function() {
  startRingPulse('close');
  outcomeGlowTarget = 1.5;
  outcomeGlowUntil = performance.now() + 1000;
};

window.triggerFailure = function() {
  startRingPulse('open');
  outcomeGlowTarget = 0.5;
  outcomeGlowUntil = performance.now() + 1000;
  spawnFailureParticles();

  // Failure SFX
  const sfxFail = new Audio('../assets/sfx/fail.ogg');
  sfxFail.play().catch(() => {});
};
