// main-init.js
// Orchestration and initialization

function initOverlayLifecycle() {
  console.log("Initializing Great Sage Overlay...");

  // 1. Initial Setup
  const wrap = document.getElementById('wrap');
  if (wrap) wrap.classList.remove('window-visible');
  window.overlayVisible = false;

  // Boot SFX
  const sfxStartup = new Audio('../assets/sfx/Startup.wav');
  sfxStartup.play().catch(() => {});

  setTimeout(() => {
    const sfxAppear = new Audio('../assets/sfx/Overlay_apear.wav');
    sfxAppear.play().catch(() => {});
  }, 500);

  // 2. Boot Sequence
  bootStartTime = performance.now();

  // 3. Start Render Loop
  startRenderLoop();

  // 4. Initial Mode; keep the visual overlay hidden until the user invokes it.
  window.setMode('standby');
  window.setVisibility(false);

  // Greeting audio may play on startup, but it does not reveal or activate the overlay.
  setTimeout(() => {
    window.setMode('speaking');
    window.setCaption("Greetings. I am the Great Sage. How may I assist you today?");
    window.playVoiceLine('../voice_lines/Great Sage - hello.mp3', 'greeting_hello');
    setTimeout(() => {
      window.setMode('standby');
      window.setCaption("");
      window.setVisibility(false);
    }, 5000);
  }, 2000);

  console.log("Overlay lifecycle started.");
}

// Execute on load
window.addEventListener('DOMContentLoaded', () => {
  initOverlayLifecycle();
});
