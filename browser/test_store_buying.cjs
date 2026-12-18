// Buying packs: the shop window, odds, shelf, wrapper crops, face-down opening at four sizes, a reload, the free pack,
// five packs with a summary, and reduced motion on a paired phone.
const {buying,suite}=require('./store_harness.cjs');

suite([buying],"Store window and shelf, wrapper crops, Berries, face-down opening at 4 sizes, reload, free pack, five packs with a summary and reduced motion passed.").catch(e=>{console.error(e);process.exitCode=1;});
