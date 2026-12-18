// Payments off and in test with the practice desk, and the browser-only store.
const {paying,browserOnly,suite}=require('./store_harness.cjs');

suite([paying,browserOnly],"Payments off and in test, and the browser-only store passed.").catch(e=>{console.error(e);process.exitCode=1;});
