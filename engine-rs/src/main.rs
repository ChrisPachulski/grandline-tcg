//! Command line of the Rust rules core.
//!
//!   grandline-engine serve                  the JSON-lines protocol of engine/serve.py on stdin and stdout
//!   grandline-engine bundle                 every data file as one JSON document, for the WebAssembly build
//!   grandline-engine rerun FILE             answer a file of request lines, clock standing still; each line of
//!                                           output is the named game's state digest, a tab, the reply
//!   grandline-engine compare FILE|- ...     replay recorded Python games (engine/corpus_gen.py), compare every step;
//!                                           fails on no games, on records without their closing line (the recorder
//!                                           died) and, with --expect N, on any other number of games
//!   grandline-engine bench --seeds 1-200 [--decks all|ID,ID] [--pair A:B]   random-legal games per second, each action
//!                                           checked for legality again and its events built, as Python's game.apply
//!                                           does; --lean leaves both out; --no-memo works the legal list and the
//!                                           powers out again at every call instead of remembering them
//!   grandline-engine bench --seeds 1-20 --ai fast|rookie|full[:style]       AI against AI (count-bound; --clocked keeps the level's clocks)
//!   grandline-engine arena A B DECKS SEEDS [procs=N] [out=FILE]             mirrored games between two players (arena.rs)
//!   grandline-engine review TRANSCRIPT SEAT                               the match review with the strong player (review.rs)
//!   grandline-engine blind PLAYER DECKS SEEDS                             does a player's answer change with hidden cards
//!   grandline-engine planted PLAYER DECKS SEEDS                           does the review find a turn thrown away on purpose
//!   grandline-engine gen|drill|statics                                    training games for engine-rs/train (arena.rs)
//!   grandline-engine play --seeds 1-5 [--decks ...]                         final digest per seeded game

use grandline_engine::ai;
use grandline_engine::data;
use grandline_engine::game;
use grandline_engine::pyrand::PyRandom;
use grandline_engine::state::State;
use grandline_engine::value::{dumps, dumps_wire, intern, parse, Sym, V};
use std::io::BufRead;
use std::time::Instant;

#[global_allocator]
static ALLOC: grandline_engine::alloc::Pool = grandline_engine::alloc::Pool;

fn flag(args: &[String], name: &str, default: &str) -> String {
    match args.iter().position(|a| a == name) {
        Some(i) if i + 1 < args.len() => args[i + 1].clone(),
        _ => default.to_string(),
    }
}

fn seed_list(text: &str) -> Vec<i64> {
    let mut out = Vec::new();
    for part in text.split(',') {
        let (low, high) = match part.split_once('-') {
            Some((a, b)) => (a.parse::<i64>().unwrap(), b.parse::<i64>().unwrap()),
            None => (part.parse::<i64>().unwrap(), part.parse::<i64>().unwrap()),
        };
        out.extend(low..=high);
    }
    out
}

fn crc32(bytes: &[u8]) -> u32 {
    let mut crc = 0xffff_ffffu32;
    for b in bytes {
        crc ^= *b as u32;
        for _ in 0..8 {
            crc = if crc & 1 != 0 { (crc >> 1) ^ 0xedb8_8320 } else { crc >> 1 };
        }
    }
    !crc
}

/// random.Random(seed).sample(ids, 2) as CPython 3.13 draws it.
fn sample2(seed: &str, n: usize) -> (usize, usize) {
    let mut rng = PyRandom::from_str(seed);
    if n <= 21 {
        let mut pool: Vec<usize> = (0..n).collect();
        let j = rng.randbelow(n);
        let a = pool[j];
        pool[j] = pool[n - 1];
        let j = rng.randbelow(n - 1);
        (a, pool[j])
    } else {
        let a = rng.randbelow(n);
        let mut b = rng.randbelow(n);
        while b == a {
            b = rng.randbelow(n);
        }
        (a, b)
    }
}

fn deck_ids(wanted: &str) -> Vec<Sym> {
    if wanted != "all" {
        return wanted.split(',').map(intern).collect();
    }
    let d = data::db();
    let mut ids: Vec<Sym> = d
        .formats
        .g("decks")
        .l()
        .iter()
        .filter(|x| d.by_num.contains_key(x.g("leader").s()) && x.g("cards").l().iter().all(|c| d.by_num.contains_key(c.l()[0].s())))
        .map(|x| x.g("id").s())
        .collect();
    ids.sort();
    ids
}

fn pairing(seed: i64, ids: &[Sym], fixed: &str) -> (Sym, Sym) {
    if !fixed.is_empty() {
        let (a, b) = fixed.split_once(':').expect("--pair A:B");
        return (intern(a), intern(b));
    }
    if ids.len() == 1 {
        return (ids[0], ids[0]);
    }
    let (a, b) = sample2(&format!("pair:{seed}"), ids.len());
    (ids[a], ids[b])
}

fn first_of(seed: i64) -> Option<i64> {
    [None, Some(1), Some(2)][seed.rem_euclid(3) as usize]
}

/// One seeded random-legal game played alone: the same choices corpus_gen.py makes.
fn play_alone(seed: i64, a: Sym, b: Sym, max_steps: usize, lean: bool, lim: &Option<ai::Limits>) -> (State, usize) {
    let (cards_a, lead_a) = data::deck_list(a).unwrap_or_else(|| panic!("unknown deck {a}"));
    let (cards_b, lead_b) = data::deck_list(b).unwrap_or_else(|| panic!("unknown deck {b}"));
    let mut st = game::new_game(&cards_a, &cards_b, lead_a, lead_b, seed, first_of(seed), 0).expect("deck");
    st.want_events = !lean;
    let mut rng = PyRandom::from_str(&format!("rl:{seed}"));
    let mut steps = 0;
    while st.phase != "game_over" && steps < max_steps {
        let seat = game::pending_seat(&st);
        match lim {
            Some(l) => {
                let action = ai::ai_choose(&mut st, seat, l).expect("a decision");
                game::apply(&mut st, seat, &action).expect("the AI's action is legal");
            }
            None => {
                let legal = game::legal_actions(&mut st, seat);
                let idx = rng.randbelow(legal.len());
                if lean {
                    game::apply_unchecked(&mut st, seat, &legal[idx]);
                } else {
                    // as Python's game.apply: the action is checked against the legal list again
                    game::apply(&mut st, seat, &legal[idx]).expect("a listed action is legal");
                }
            }
        }
        steps += 1;
    }
    (st, steps)
}

struct Mismatch {
    step: usize,
    what: String,
}

fn compare_game(rec: &V) -> Result<usize, Mismatch> {
    let decks = rec.g("decks").l();
    let cards = |d: &V| -> Vec<Sym> { d.g("cards").l().iter().map(|c| c.s()).collect() };
    let first = match rec.g("first") {
        V::Null => None,
        v => Some(v.i()),
    };
    let sealed = rec.g("sealed").l().iter().fold(0u8, |m, s| m | 1 << (s.i() - 1));
    // a record of engine/corpus_boards.py brings its board; every other one starts from two decks
    let mut st = if rec.has("state") {
        Ok(State::from_v(rec.g("state")))
    } else {
        game::new_game(&cards(&decks[0]), &cards(&decks[1]), decks[0].g("leader").s(), decks[1].g("leader").s(), rec.g("seed"), first, sealed)
    }
    .map_err(|e| Mismatch { step: 0, what: e })?;
    st.want_events = true;
    if rec.g("start").so() != "" && st.digest() != rec.g("start").s() {
        return Err(Mismatch { step: 0, what: format!("start digest {} != {}", st.digest(), rec.g("start").s()) });
    }
    let steps = rec.g("steps").l();
    let lim = match rec.g("ai").so() {
        "" => None,
        name => Some(ai::no_rush(ai::level(name).unwrap_or_else(|| panic!("unknown AI level {name}")))),
    };
    for (k, step) in steps.iter().enumerate() {
        let s = step.l();
        let (seat, action, nlegal, idx, crc, digest) = (s[0].i(), &s[1], s[2].i() as usize, s[3].i(), s[4].i() as u32, s[5].so());
        let fail = |what: String| Mismatch { step: k, what: format!("{what}; action {}", dumps(action)) };
        if game::pending_seat(&st) != seat {
            return Err(fail(format!("pending seat {} != {}", game::pending_seat(&st), seat)));
        }
        let legal = game::legal_actions(&mut st, seat);
        if !digest.is_empty() {
            if legal.len() != nlegal {
                return Err(fail(format!("legal count {} != {}; ours {}", legal.len(), nlegal, dumps(&V::from(legal.clone())))));
            }
            // -1: the AI's action (checked below) or a written test's, which need not be on the list word for word
            if idx >= 0 && legal[idx as usize] != *action {
                return Err(fail(format!("legal[{idx}] is {}", dumps(&legal[idx as usize]))));
            }
            if crc32(dumps(&V::from(legal.clone())).as_bytes()) != crc {
                return Err(fail(format!("legal list differs (crc); ours {}", dumps(&V::from(legal.clone())))));
            }
        }
        if let Some(l) = &lim {
            let ours = ai::ai_choose(&mut st, seat, l).map_err(&fail)?;
            if ours != *action {
                return Err(fail(format!("the AI chose {}", dumps(&ours))));
            }
        }
        // what the engine remembers from one call to the next must equal what it works out again now
        if let Some(what) = game::memo_differs(&mut st) {
            return Err(fail(format!("remembered {what} differ from the recomputed ones")));
        }
        let events = game::apply(&mut st, seat, action).map_err(&fail)?;
        if !digest.is_empty() && st.digest() != digest {
            return Err(fail(format!("digest {} != {}", st.digest(), digest)));
        }
        // records made before events were recorded have six fields to a step
        if !digest.is_empty() && s.len() > 6 {
            let ours = dumps(&V::from(events));
            if crc32(ours.as_bytes()) != s[6].i() as u32 {
                return Err(fail(format!("events differ (crc); ours {ours}")));
            }
        }
    }
    if st.digest() != rec.g("final").s() {
        return Err(Mismatch { step: steps.len(), what: format!("final digest {} != {}", st.digest(), rec.g("final").s()) });
    }
    Ok(steps.len())
}

/// What the compared games exercised: counts per vocabulary entry, and which abilities of which cards never ran.
fn write_coverage(path: &str) {
    let hits = grandline_engine::value::coverage();
    let d = data::db();
    let mut out = String::new();
    let mut groups: Vec<Sym> = hits.iter().map(|h| h.0 .0).filter(|g| *g != "ability").collect();
    groups.dedup();
    for g in groups {
        let names: Vec<String> = hits.iter().filter(|h| h.0 .0 == g).map(|h| format!("{}={}", h.0 .1, h.1)).collect();
        out.push_str(&format!("{g} ({}): {}\n", names.len(), names.join(" ")));
    }
    let ran: std::collections::HashSet<Sym> = hits.iter().filter(|h| h.0 .0 == "ability").map(|h| h.0 .1).collect();
    let mut total = 0;
    let mut missed: Vec<Sym> = Vec::new();
    for c in d.cards.iter() {
        for (k, list) in c.abil.iter().enumerate() {
            if k == data::K_KEYWORD || k == data::K_RULE {
                continue;
            }
            for a in list.iter() {
                total += 1;
                if !ran.contains(a.id) {
                    missed.push(a.id);
                }
            }
        }
    }
    out.push_str(&format!("abilities run (auto, activate, main, counter, trigger, permanent, replacement): {} of {}\n", total - missed.len(), total));
    out.push_str(&format!("never run: {}\n", missed.join(" ")));
    std::fs::write(path, out).expect("coverage file");
    println!("coverage written to {path}");
}

fn cmd_compare(args: &[String]) -> i32 {
    let show: usize = flag(args, "--show", "5").parse().unwrap();
    let dump = args.iter().any(|a| a == "--dump");
    let files: Vec<&String> = args.iter().filter(|a| !a.starts_with("--") && a.parse::<usize>().is_err()).collect();
    let (mut games, mut steps, mut bad) = (0usize, 0usize, 0usize);
    let mut wrong: Vec<String> = Vec::new();
    let started = Instant::now();
    let cover_path = flag(args, "--coverage", "");
    if !cover_path.is_empty() {
        unsafe {
            grandline_engine::value::COVER_ON = true;
        }
    }
    let files: Vec<&String> = files.into_iter().filter(|f| **f != cover_path).collect();
    for file in files {
        let (mut since_end, mut ended) = (0usize, false);
        let reader: Box<dyn BufRead> = if file == "-" {
            Box::new(std::io::BufReader::new(std::io::stdin()))
        } else {
            Box::new(std::io::BufReader::new(std::fs::File::open(file).unwrap_or_else(|e| panic!("{file}: {e}"))))
        };
        for line in reader.lines() {
            let line = line.unwrap();
            if line.trim().is_empty() {
                continue;
            }
            // a line cut short is no JSON: the recorder died in the middle of it
            let rec = match grandline_engine::value::try_parse(&line) {
                Some(r) => r,
                None => {
                    wrong.push(format!("{file}: line {} is cut short", since_end + 1));
                    break;
                }
            };
            if rec.has("end") {
                if rec.g("end").i() != since_end as i64 {
                    wrong.push(format!("{file}: {since_end} games, its closing line says {}", rec.g("end").i()));
                }
                (since_end, ended) = (0, true);
                continue;
            }
            (since_end, ended) = (since_end + 1, false);
            games += 1;
            let seed = dumps(rec.g("seed"));
            let ids = dumps(rec.g("ids"));
            let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| compare_game(&rec)));
            match result {
                Ok(Ok(n)) => steps += n,
                Ok(Err(m)) => {
                    bad += 1;
                    if bad <= show {
                        println!("MISMATCH seed {seed} decks {ids} step {}: {}", m.step, m.what);
                        if dump {
                            println!("{}", line);
                        }
                    }
                }
                Err(_) => {
                    bad += 1;
                    if bad <= show {
                        println!("PANIC seed {seed} decks {ids}");
                    }
                }
            }
        }
        if !ended {
            wrong.push(format!("{file}: no closing line after {since_end} games: the recorder did not finish"));
        }
    }
    let expected = flag(args, "--expect", "");
    if games == 0 {
        wrong.push("no games were compared".to_string());
    } else if !expected.is_empty() && expected != games.to_string() {
        wrong.push(format!("{games} games compared, {expected} asked for"));
    }
    for w in wrong.iter() {
        println!("INCOMPLETE {w}");
    }
    println!(
        "compare: {games} games, {steps} matching steps, {bad} games with a mismatch, {:.1}s",
        started.elapsed().as_secs_f64()
    );
    if !cover_path.is_empty() {
        write_coverage(&cover_path);
    }
    if bad == 0 && wrong.is_empty() {
        0
    } else {
        1
    }
}

/// CPU seconds this process has used (user + system), from /proc; 0 where there is no /proc.
fn cpu_seconds() -> f64 {
    match std::fs::read_to_string("/proc/self/stat") {
        Ok(text) => {
            let rest = text.rsplit(')').next().unwrap_or("");
            let f: Vec<&str> = rest.split_whitespace().collect();
            if f.len() > 13 {
                (f[11].parse::<f64>().unwrap_or(0.0) + f[12].parse::<f64>().unwrap_or(0.0)) / 100.0
            } else {
                0.0
            }
        }
        Err(_) => 0.0,
    }
}

fn cmd_bench(args: &[String], print_each: bool) -> i32 {
    let seeds = seed_list(&flag(args, "--seeds", "1-100"));
    let ids = deck_ids(&flag(args, "--decks", "all"));
    let fixed = flag(args, "--pair", "");
    let max_steps: usize = flag(args, "--max-steps", "3000").parse().unwrap();
    // the default does what Python's game.apply does at every action: the legality check, the events, the power
    // changes. --lean leaves all three out (what a search that only needs the next state pays).
    let lean = args.iter().any(|a| a == "--lean");
    let level = flag(args, "--ai", "");
    let lim = if level.is_empty() {
        None
    } else {
        let l = ai::level(&level).unwrap_or_else(|| panic!("unknown AI level {level}"));
        Some(if args.iter().any(|a| a == "--clocked") { l } else { ai::no_rush(l) })
    };
    let started = Instant::now();
    let cpu_started = cpu_seconds();
    let (mut games, mut steps) = (0usize, 0usize);
    for seed in seeds {
        let (a, b) = pairing(seed, &ids, &fixed);
        let (st, n) = play_alone(seed, a, b, max_steps, lean, &lim);
        games += 1;
        steps += n;
        if print_each {
            println!("{seed} {a} {b} steps={n} phase={} winner={} reason={} turn={} digest={}", st.phase, st.winner, st.reason, st.turn, st.digest());
        }
    }
    let secs = started.elapsed().as_secs_f64();
    let cpu = cpu_seconds() - cpu_started;
    println!(
        "rust{}: {games} games, {steps} decisions, wall {secs:.3}s = {:.1} games/s, cpu {cpu:.2}s = {:.1} games/s per core ({:.4} cpu-s per game)",
        match (lean, grandline_engine::state::memo_on()) {
            (true, _) => " (lean: no legality re-check, no events)",
            (false, true) => "",
            (false, false) => " (nothing remembered between calls)",
        },
        games as f64 / secs,
        if cpu > 0.0 { games as f64 / cpu } else { 0.0 },
        cpu / games as f64
    );
    0
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let cmd = args.first().map(|s| s.as_str()).unwrap_or("");
    if !matches!(
        cmd,
        "compare" | "bench" | "play" | "serve" | "bundle" | "rerun" | "arena" | "gen" | "drill" | "statics" | "blind" | "review" | "planted" | "forecast"
    ) {
        eprintln!("usage: grandline-engine serve | bundle | rerun FILE | compare FILE|- ... | bench --seeds A-B [--decks all|IDS] | play --seeds A-B");
        std::process::exit(2);
    }
    if args.iter().any(|a| a == "--no-memo") || std::env::var("GRANDLINE_NO_MEMO").is_ok_and(|v| v == "1") {
        grandline_engine::state::MEMO_ON.store(false, std::sync::atomic::Ordering::Relaxed);
    }
    if cmd == "bundle" {
        // every data file the engine reads, as one JSON document for web::gl_load
        println!("{}", dumps_wire(&data::bundle(&data::read_sources(&data::find_engine_dir()))));
        return;
    }
    data::load_default();
    if cmd == "rerun" {
        // request lines played again with the clock standing still; after each reply, the digest of the game the
        // request named: what a browser build's log of the same lines is compared with
        ai::CLOCK_OFF.store(true, std::sync::atomic::Ordering::Relaxed);
        let file = args.get(1).expect("rerun FILE");
        for line in std::fs::read_to_string(file).unwrap_or_else(|e| panic!("{file}: {e}")).lines() {
            let reply = grandline_engine::web::request(line);
            let game = match parse(line).g("game") {
                V::Str(id) => *id,
                _ => parse(&reply).g("result").g("game").so(),
            };
            println!("{}\t{}", grandline_engine::web::digest(game), reply);
        }
        return;
    }
    if cmd == "serve" {
        if std::env::var("GRANDLINE_NO_CLOCK").is_ok_and(|v| v == "1") {
            ai::CLOCK_OFF.store(true, std::sync::atomic::Ordering::Relaxed);
        }
        // a crash inside one request is that request's 'internal' reply; the server keeps serving
        std::panic::set_hook(Box::new(|_| {}));
        grandline_engine::serve::serve(std::io::stdin().lock(), std::io::stdout().lock());
        return;
    }
    if cmd == "gen" {
        grandline_engine::arena::cmd_gen(&args[1..]);
        return;
    }
    if cmd == "blind" {
        grandline_engine::arena::cmd_blind(&args[1..]);
        return;
    }
    if cmd == "planted" {
        grandline_engine::arena::cmd_planted(&args[1..]);
        return;
    }
    if cmd == "forecast" {
        // One local, disposable analysis of a private server snapshot. Never an operation of the game server.
        let line = std::io::read_to_string(std::io::stdin()).expect("forecast input");
        match grandline_engine::serve::forecast(&parse(&line)) {
            Ok(report) => println!("{}", dumps_wire(&report)),
            Err(_) => std::process::exit(1),
        }
        return;
    }
    if cmd == "review" {
        grandline_engine::review::cmd_review(&args[1..]);
        return;
    }
    if cmd == "drill" {
        grandline_engine::arena::cmd_drill(&args[1..]);
        return;
    }
    if cmd == "statics" {
        grandline_engine::net::write_statics(&args[1]);
        return;
    }
    if cmd == "arena" {
        grandline_engine::arena::cmd_arena(&args[1..]);
        return;
    }
    let code = match cmd {
        "compare" => cmd_compare(&args[1..]),
        "bench" => cmd_bench(&args[1..], false),
        _ => cmd_bench(&args[1..], true),
    };
    std::process::exit(code);
}
