// A set invented in a temporary roster: the binder, set claims and owned cards in the deck builder.
const {collected,suite}=require('./store_harness.cjs');

suite([collected],"Binder sets and claims and owned cards in the builder passed.").catch(e=>{console.error(e);process.exitCode=1;});
