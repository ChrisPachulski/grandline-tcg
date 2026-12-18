// Optional browser regression suite. Uses an existing Playwright and Chromium.
// Four more matches: a laptop, a portrait phone, a tablet and a full-strength computer at 1280x800.
const {MATCHES, run} = require('./gui_harness.cjs');

run(MATCHES.screens, false, MATCHES.screens.length+' matches (1366x768, 390x844, 1024x768, 1280x800 at full strength) passed.')
  .catch(e=>{console.error(e);process.exitCode=1});
