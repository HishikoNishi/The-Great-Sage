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

window.addEventListener('DOMContentLoaded', () => {
  const mic = document.getElementById('micBtn');
  mic?.addEventListener('click', () => {
    const on = mic.getAttribute('aria-pressed') !== 'true';
    mic.setAttribute('aria-pressed', String(on)); mic.textContent = on ? 'MIC ON' : 'MIC OFF';
    window.requestAssistantControl(on ? 'LISTEN' : 'PAUSE');
  });
  document.getElementById('stopBtn')?.addEventListener('click', () => window.requestAssistantControl('STOP'));
  document.getElementById('settingsBtn')?.addEventListener('click', () => document.getElementById('settings-panel').classList.toggle('open'));
  document.getElementById('historyBtn')?.addEventListener('click', () => { renderHistory(); document.getElementById('history-panel').classList.toggle('open'); });
  document.getElementById('clearHistoryBtn')?.addEventListener('click', () => { localStorage.removeItem('sage-history'); renderHistory(); });
  document.getElementById('coreSize')?.addEventListener('input', e => { window.baseCoreScale = Number(e.target.value); localStorage.setItem('sage-core-size', e.target.value); });
  document.getElementById('ringCount')?.addEventListener('input', e => { window.ringCount = Number(e.target.value); localStorage.setItem('sage-ring-count', e.target.value); });
  document.getElementById('starDensity')?.addEventListener('input', e => { window.starDensity = Number(e.target.value); localStorage.setItem('sage-star-density', e.target.value); });
  window.baseCoreScale = Number(localStorage.getItem('sage-core-size') || 180);
  window.ringCount = Number(localStorage.getItem('sage-ring-count') || 3);
  window.starDensity = Number(localStorage.getItem('sage-star-density') || 60);
  document.getElementById('coreSize').value = window.baseCoreScale;
  document.getElementById('ringCount').value = window.ringCount;
  document.getElementById('starDensity').value = window.starDensity;
  renderHistory();
});

window.setMode = function(mode) {
  const modeEl = document.getElementById('mode');
  if (!modeEl) return;

  modeEl.textContent = mode.toUpperCase();
  window.currentMode = mode;

  // SFX for state transitions
  if (mode === 'listening') {
    const sfxOpen = new Audio('../assets/sfx/core_UI_open.wav');
    sfxOpen.play().catch(() => {});
  } else if (mode === 'standby') {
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
  if (window.chrome && window.chrome.webview) {
    window.chrome.webview.postMessage("CAPTION_TRACE:JS_DOM_UPDATED:" + String(trans.textContent));
  }
};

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
