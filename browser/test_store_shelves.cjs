// Starter decks and their lists, sleeves and playmats, and every Store tab at eight sizes.
const {shelves,suite}=require('./store_harness.cjs');

suite([shelves],"Starter lists, sleeves and playmats, and every Store tab at 8 sizes passed.").catch(e=>{console.error(e);process.exitCode=1;});
