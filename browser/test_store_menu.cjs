// The menu bar from 1211px up on the Store and the binder, at four balances.
const {menu,suite}=require('./store_harness.cjs');

suite([menu],"Menu bar from 1211px: every label on one line, nothing overlapping, at 0, 340, 2,740 and 12,740 Berries on the Store and the binder passed.").catch(e=>{console.error(e);process.exitCode=1;});
