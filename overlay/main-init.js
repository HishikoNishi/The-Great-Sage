// main-init.js
// Orchestration and initialization

function initOverlayLifecycle() {
  console.log("Initializing Great Sage Overlay...");

  // 1. Initial Setup
  const wrap = document.getElementById('wrap');
  if (wrap) {
    wrap.classList.add('window-visible');
  }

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

  // 4. Initial Mode
  window.setMode('standby');

  // 5. Greeting Sequence with specific voice line
  setTimeout(() => {
    window.setMode('speaking');
    window.setCaption("Greetings. I am the Great Sage. How may I assist you today?");

    // Play the specific greeting voice line
    // The voice_lines folder is a sibling of overlay/.
    window.playVoiceLine('../voice_lines/Great Sage - hello.mp3', 'greeting_hello');

    // Return to standby after the greeting finishes (approx 5 seconds)
    setTimeout(() => {
      window.setMode('standby');
      setTimeout(() => {
        window.setCaption("");
      }, 3000);
    }, 5000);
  }, 2000);

  console.log("Overlay lifecycle started.");
}

// Execute on load
window.addEventListener('DOMContentLoaded', () => {
  initOverlayLifecycle();
});
