// Optional browser regression suite. Uses an existing Playwright and Chromium.
// Card art, the moving water, the inspect dialog and three matches on landscape phones and a large screen.
const {MATCHES, run} = require('./gui_harness.cjs');

run(MATCHES.phones, true, 'Card art, water motion, inspect dialog and '+MATCHES.phones.length+' matches (844x390, 667x375, 1440x900) passed.')
  .catch(e=>{console.error(e);process.exitCode=1});
