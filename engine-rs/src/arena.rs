//! Mirrored games between two players: `grandline-engine arena A B DECKS SEEDS [procs=2] [out=FILE] [record=DIR]`.
//! Each seed draws two decks and a first player, then plays twice with the players
//! swapped. DECKS is `train` (formats.json index % 5 in 1, 2), `tune` (3), `train+tune`, `final` (4), `heldout` (0, for the
//! checker only), a comma list of deck ids or a path to a JSON list of ids. SEEDS is a-b, a comma list or a path to
//! a JSON list. Rows go to FILE as they finish; a rerun plays only the seeds missing there. record
//! writes one transcript a game (engine/replay.py's format), which `grandline-engine review` reads.
//! Players: an ai.rs level with its clocks off (`full`), with them on (`full@clock`), with
//! only the search of a defence cut at 20 ms (`full@quick`, training games), `admiral`
//! (the player of strong.rs as it ships) or `strong[:key=value,...]` (the same with other settings).

use crate::ai;
use crate::data;
use crate::game;
use crate::net;
use crate::pyrand::PyRandom;
use crate::state::State;
use crate::strong;
use crate::value::*;
use std::collections::HashSet;
use std::io::{BufRead, Write};

/// A game that goes on past either is a draw.
const TURN_CAP: i64 = 60;
const CALL_CAP: i64 = 5000;

pub enum Player {
    Old(ai::Limits),
    Strong(Box<strong::Config>),
}

pub fn player(name: &str) -> Player {
    if name == strong::LEVEL {
        return Player::Strong(Box::new(strong::Config::parse(strong::SHIPPED)));
    }
    if let Some(rest) = name.strip_prefix("strong") {
        return Player::Strong(Box::new(strong::Config::parse(rest.trim_start_matches(':'))));
    }
    if let Some(l) = name.strip_suffix("@quick") {
        return Player::Old(ai::Limits { sub_total: 0.02, ..ai::no_rush(ai::level(l).unwrap()) });
    }
    let (level, clocked) = match name.strip_suffix("@clock") {
        Some(l) => (l, true),
        None => (name, false),
    };
    let lim = ai::level(level).unwrap_or_else(|| panic!("unknown player {name}"));
    Player::Old(if clocked { lim } else { ai::no_rush(lim) })
}

pub fn decide(p: &Player, st: &mut State, seat: i64) -> V {
    match p {
        Player::Old(l) => ai::ai_choose(st, seat, l).expect("a decision"),
        Player::Strong(c) => strong::choose(st, seat, c).expect("a decision"),
    }
}

/// CPU seconds of this thread.
pub fn cpu_now() -> f64 {
    #[cfg(target_os = "linux")]
    {
        #[repr(C)]
        struct Ts {
            s: i64,
            n: i64,
        }
        extern "C" {
            fn clock_gettime(id: i32, ts: *mut Ts) -> i32;
        }
        let mut t = Ts { s: 0, n: 0 };
        unsafe {
            clock_gettime(3, &mut t); // CLOCK_THREAD_CPUTIME_ID
        }
        return t.s as f64 + t.n as f64 / 1e9;
    }
    #[allow(unreachable_code)]
    ai::now()
}

pub fn decks(spec: &str) -> Vec<Sym> {
    let d = data::db();
    let part: &[usize] = match spec {
        "train" => &[1, 2],
        "tune" => &[3],
        "train+tune" => &[1, 2, 3],
        "final" => &[4],
        "heldout" => &[0],
        _ => &[],
    };
    if !part.is_empty() {
        let rows = d.formats.g("decks").l().iter().enumerate();
        return rows
            .filter(|(i, x)| {
                part.contains(&(i % 5)) && d.by_num.contains_key(x.g("leader").s()) && x.g("cards").l().iter().all(|c| d.by_num.contains_key(c.l()[0].s()))
            })
            .map(|(_, x)| x.g("id").s())
            .collect();
    }
    if std::path::Path::new(spec).is_file() {
        return parse(&std::fs::read_to_string(spec).unwrap()).l().iter().map(|x| x.s()).collect();
    }
    spec.split(',').map(intern).collect()
}

pub fn seeds(spec: &str) -> Vec<i64> {
    if std::path::Path::new(spec).is_file() {
        return parse(&std::fs::read_to_string(spec).unwrap()).l().iter().map(|x| x.i()).collect();
    }
    let mut out = Vec::new();
    for part in spec.split(',') {
        let (a, b) = part.split_once('-').unwrap_or((part, part));
        out.extend(a.parse::<i64>().unwrap()..=b.parse::<i64>().unwrap());
    }
    out
}

fn two_of(seed: &str, n: usize) -> (usize, usize) {
    let mut rng = PyRandom::from_str(seed);
    let a = rng.randbelow(n);
    loop {
        let b = rng.randbelow(n);
        if b != a {
            return (a, b);
        }
    }
}

#[derive(Default, Clone, Copy)]
struct Side {
    cpu: f64,
    calls: i64,
    real: i64,
    slow: f64,
}

/// One game: winner seat (0 for a draw), turns, and per seat the CPU time and the decisions (all, and those with
/// more than one legal answer).
fn game_of(seed: i64, ids: (Sym, Sym), first: i64, seats: [&Player; 2], mut log: Option<&mut Vec<V>>) -> (i64, i64, [Side; 2]) {
    let (a, la) = data::deck_list(ids.0).unwrap_or_else(|| panic!("unknown deck {}", ids.0));
    let (b, lb) = data::deck_list(ids.1).unwrap_or_else(|| panic!("unknown deck {}", ids.1));
    let mut st = game::new_game(&a, &b, la, lb, seed, Some(first), 0).expect("deck");
    st.want_events = false;
    let mut side = [Side::default(); 2];
    while st.phase != "game_over" && st.turn <= TURN_CAP && side[0].calls + side[1].calls < CALL_CAP {
        let seat = game::pending_seat(&st);
        let k = (seat - 1) as usize;
        let real = game::legal_actions(&mut st, seat).len() > 1;
        let t = cpu_now();
        let act = decide(seats[k], &mut st, seat);
        let took = cpu_now() - t;
        side[k].cpu += took;
        side[k].calls += 1;
        side[k].real += real as i64;
        side[k].slow = side[k].slow.max(took);
        if let Some(rows) = log.as_mut() {
            rows.push(crate::dict! {"step" => rows.len() as i64 + 1, "seat" => seat, "action" => act.clone()});
        }
        game::apply(&mut st, seat, &act).expect("a player's action is legal");
    }
    (if st.phase == "game_over" && !st.draw { st.winner } else { 0 }, st.turn, side)
}

/// A played game as engine/replay.py and review.rs read it.
pub fn transcript(seed: i64, ids: (Sym, Sym), first: i64, actions: Vec<V>, winner: i64) -> V {
    let deck = |id: Sym| {
        let (cards, leader) = data::deck_list(id).unwrap();
        crate::dict! {"leader" => leader, "cards" => cards.into_iter().map(V::Str).collect::<Vec<V>>()}
    };
    crate::dict! {"version" => 1i64, "seed" => seed, "first" => first, "decks" => vec![deck(ids.0), deck(ids.1)], "actions" => actions,
    "winner" => winner, "deck_ids" => vec![V::Str(ids.0), V::Str(ids.1)]}
}

pub fn wilson(wins: f64, n: f64) -> (f64, f64) {
    if n == 0.0 {
        return (0.0, 1.0);
    }
    let (p, z) = (wins / n, 1.96f64);
    let d = 1.0 + z * z / n;
    let c = p + z * z / (2.0 * n);
    let h = z * (p * (1.0 - p) / n + z * z / (4.0 * n * n)).sqrt();
    ((c - h) / d, (c + h) / d)
}

fn flag<'a>(args: &'a [String], name: &str, default: &'a str) -> &'a str {
    args.iter().find_map(|a| a.strip_prefix(name).and_then(|r| r.strip_prefix('='))).unwrap_or(default)
}

/// Runs this same command as n processes, each given shard=i/n (the engine's shared values belong to one thread).
pub fn spread(cmd: &str, args: &[String], procs: usize) {
    let exe = std::env::current_exe().unwrap();
    let kids: Vec<_> = (0..procs)
        .map(|i| {
            let rest = args.iter().filter(|a| !a.starts_with("procs="));
            std::process::Command::new(&exe).arg(cmd).args(rest).arg(format!("shard={i}/{procs}")).spawn().expect("worker")
        })
        .collect();
    for mut k in kids {
        assert!(k.wait().unwrap().success(), "a worker failed");
    }
}

pub fn shard(args: &[String]) -> (usize, usize) {
    let (i, n) = flag(args, "shard", "0/1").split_once('/').unwrap();
    (i.parse().unwrap(), n.parse().unwrap())
}

pub fn cmd_arena(args: &[String]) {
    let (a, b) = (args[0].as_str(), args[1].as_str());
    let ids = decks(&args[2]);
    let all = seeds(&args[3]);
    let out = flag(args, "out", "arena.rows").to_string();
    let record = flag(args, "record", "").to_string();
    let procs: usize = flag(args, "procs", "1").parse().unwrap();
    let worker = args.iter().any(|x| x.starts_with("shard="));
    if procs > 1 {
        spread("arena", args, procs);
    } else {
        let done: HashSet<i64> = read_rows(&out).iter().map(|r| r.g("seed").i()).collect();
        let (i, n) = shard(args);
        let (pa, pb) = (player(a), player(b));
        let mut sink = std::fs::OpenOptions::new().create(true).append(true).open(&out).expect("out");
        for (k, seed) in all.iter().enumerate() {
            if k % n != i || done.contains(seed) {
                continue;
            }
            let (x, y) = two_of(&format!("arena-levels:{seed}"), ids.len());
            let pair = (ids[x], ids[y]);
            let first = 1 + seed.rem_euclid(2);
            let mut games: Vec<V> = Vec::new();
            for a_seat in [1i64, 2] {
                let seats = if a_seat == 1 { [&pa, &pb] } else { [&pb, &pa] };
                let mut log: Vec<V> = Vec::new();
                let (winner, turns, side) = game_of(*seed, pair, first, seats, if record.is_empty() { None } else { Some(&mut log) });
                if !record.is_empty() {
                    std::fs::create_dir_all(&record).unwrap();
                    let doc = transcript(*seed, pair, first, log, winner);
                    std::fs::write(format!("{record}/{seed}_{a_seat}.json"), dumps_wire(&doc)).unwrap();
                }
                let (sa, sb) = (side[(a_seat - 1) as usize], side[(2 - a_seat) as usize]);
                games.push(crate::dict! {"a_seat" => a_seat, "winner" => if winner == 0 { "" } else if winner == a_seat { "A" } else { "B" },
                "turns" => turns, "cpu" => vec![us(sa.cpu), us(sb.cpu)], "calls" => vec![sa.calls, sb.calls],
                "real" => vec![sa.real, sb.real], "slow" => vec![us(sa.slow), us(sb.slow)]});
            }
            let row = crate::dict! {"seed" => *seed, "decks" => vec![V::Str(pair.0), V::Str(pair.1)], "first" => first, "games" => games};
            writeln!(sink, "{}", dumps_wire(&row)).unwrap();
        }
    }
    if !worker {
        println!("{}", summary(a, b, &args[2], &args[3], &all, &read_rows(&out)));
    }
}

fn read_rows(path: &str) -> Vec<V> {
    match std::fs::File::open(path) {
        Ok(f) => std::io::BufReader::new(f).lines().map_while(Result::ok).filter(|l| !l.trim().is_empty()).map(|l| parse(&l)).collect(),
        Err(_) => Vec::new(),
    }
}

/// Seconds as whole microseconds, and back.
fn us(x: f64) -> i64 {
    (x * 1e6) as i64
}

fn fl(v: &V) -> f64 {
    v.i() as f64 / 1e6
}

fn summary(a: &str, b: &str, decks: &str, seeds: &str, wanted: &[i64], rows: &[V]) -> String {
    let rows: Vec<&V> = rows.iter().filter(|r| wanted.contains(&r.g("seed").i())).collect();
    let (mut wa, mut wb, mut draws) = (0.0, 0.0, 0.0);
    let mut split = [0; 3];
    let (mut cpu, mut calls, mut real, mut slow) = ([0.0; 2], [0i64; 2], [0i64; 2], [0.0f64; 2]);
    let mut per_pair: Vec<f64> = Vec::new();
    for r in rows.iter() {
        let mut mine = 0.0;
        let mut whole = 0;
        for g in r.g("games").l() {
            match g.g("winner").s() {
                "A" => {
                    wa += 1.0;
                    mine += 1.0;
                    whole += 1;
                }
                "B" => wb += 1.0,
                _ => {
                    draws += 1.0;
                    mine += 0.5;
                }
            }
            for k in 0..2 {
                cpu[k] += fl(&g.g("cpu").l()[k]);
                calls[k] += g.g("calls").l()[k].i();
                real[k] += g.g("real").l()[k].i();
                slow[k] = slow[k].max(fl(&g.g("slow").l()[k]));
            }
        }
        split[whole] += 1;
        per_pair.push(mine / 2.0);
    }
    let n = wa + wb;
    let (lo, hi) = wilson(wa, n);
    let m = per_pair.iter().sum::<f64>() / per_pair.len().max(1) as f64;
    let sd = (per_pair.iter().map(|x| (x - m) * (x - m)).sum::<f64>() / (per_pair.len().max(2) - 1) as f64).sqrt();
    let se = 1.96 * sd / (per_pair.len().max(1) as f64).sqrt();
    let ms = |k: usize| (1000.0 * cpu[k] / calls[k].max(1) as f64, 1000.0 * cpu[k] / real[k].max(1) as f64, slow[k]);
    format!(
        "arena {a} vs {b} on {decks}, seeds {seeds}: {} games, A won {wa}, B won {wb}, draws {draws}; A rate {:.3} (Wilson 95% {:.3}-{:.3}; by pairs {:.3}-{:.3}); \
         pairs won both {} split {} lost both {}; CPU ms per decision (all, with a choice), slowest s: A {:.1} {:.1} {:.2}, B {:.1} {:.1} {:.2}; CPU s per game {:.2}",
        n + draws, wa / n.max(1.0), lo, hi, m - se, m + se, split[2], split[1], split[0], ms(0).0, ms(0).1, ms(0).2, ms(1).0, ms(1).1, ms(1).2,
        (cpu[0] + cpu[1]) / (n + draws).max(1.0)
    )
}

// ---------- training games ----------

/// A made-up deck of a random Leader: mostly fours from every card of its colours, leaning by chance more or less
/// towards the Leader's own types and towards what training decks of those colours run.
fn made_deck(rng: &mut strong::Rng, leaders: &[u16]) -> (Vec<Sym>, Sym) {
    let d = data::db();
    let lead = leaders[rng.below(leaders.len())];
    let info = data::info(lead);
    let (kin, liked) = (rng.unit() * rng.unit() * 40.0, rng.unit() * rng.unit() * 6.0);
    let mut total = 0.0;
    let mut pool: Vec<(u16, f64)> = Vec::new();
    for k in 0..d.cards.len() as u16 {
        let c = data::info(k);
        if !matches!(c.category, "character" | "event" | "stage") || c.banned || !c.colors.iter().all(|x| info.colors.contains(x)) || !data::implemented(k) {
            continue;
        }
        let same = c.types.iter().any(|t| info.types.contains(t));
        total += 1.0 + if same { kin } else { 0.0 } + liked * strong::seen_in(lead, k) as f64;
        pool.push((k, total));
    }
    let mut nums: Vec<u16> = Vec::new();
    while nums.len() < 50 {
        let at = rng.unit() * total;
        let num = pool[pool.partition_point(|p| p.1 <= at).min(pool.len() - 1)].0;
        let have = nums.iter().filter(|n| **n == num).count();
        let want = if rng.below(4) > 0 { 4 } else { 1 + rng.below(3) };
        for _ in have..want.min(have + 50 - nums.len()) {
            nums.push(num);
        }
    }
    (nums.iter().map(|n| data::info(*n).number).collect(), info.number)
}

/// `gen PLAYERS SEEDS out=FILE [stray=0.05] [made=0.4] [keep=0.5]`: games between players drawn from a list split by
/// `|`, on the training decks and made-up ones, written as training records. stray: the chance that a decision is
/// played at random (such a decision is never a policy example). keep: the share of decisions written.
pub fn cmd_gen(args: &[String]) {
    let procs: usize = flag(args, "procs", "1").parse().unwrap();
    if procs > 1 {
        return spread("gen", args, procs);
    }
    let (i, n) = shard(args);
    let names: Vec<&str> = args[0].split('|').collect();
    let players: Vec<Player> = names.iter().map(|x| player(x)).collect();
    let (stray, made, keep): (f64, f64, f64) =
        (flag(args, "stray", "0.05").parse().unwrap(), flag(args, "made", "0.4").parse().unwrap(), flag(args, "keep", "0.5").parse().unwrap());
    let ids = decks("train");
    let leaders: Vec<u16> = (0..data::db().cards.len() as u16).filter(|k| data::info(*k).category == "leader" && data::implemented(*k)).collect();
    let out = flag(args, "out", "gen.bin");
    let mut sink = std::io::BufWriter::new(std::fs::OpenOptions::new().create(true).append(true).open(format!("{out}.{i}")).unwrap());
    let (mut games, mut rows) = (0, 0);
    for (k, seed) in seeds(&args[1]).into_iter().enumerate() {
        if k % n != i {
            continue;
        }
        let mut rng = strong::Rng::new(seed as u64 ^ 0x5eed_0000_0000);
        let mut draw = || {
            if rng.unit() < made {
                made_deck(&mut rng, &leaders)
            } else {
                data::deck_list(ids[rng.below(ids.len())]).unwrap()
            }
        };
        let (a, b) = (draw(), draw());
        let Ok(mut st) = game::new_game(&a.0, &b.0, a.1, b.1, seed, Some(1 + (seed & 1)), 0) else { continue };
        st.want_events = false;
        let who = [rng.below(players.len()), rng.below(players.len())];
        let mut buf: Vec<u8> = Vec::new();
        let mut spots: Vec<(usize, i64)> = Vec::new();
        let mut last_turn = 0;
        while st.phase != "game_over" && st.turn <= TURN_CAP {
            let seat = game::pending_seat(&st);
            let legal = game::legal_actions(&mut st, seat);
            if legal.len() == 1 {
                game::apply_unchecked(&mut st, seat, &legal[0]);
                continue;
            }
            // the seat that waits sees each turn's first Main Phase decision too: where a search stops looking
            if st.turn != last_turn && game::pending(&st).g("kind").s() == "main" {
                last_turn = st.turn;
                let viewer = 3 - seat;
                let at = net::record(&mut buf, &net::encode(&st, viewer), seed as u32, viewer, st.turn, 255, -1.0);
                spots.push((at, viewer));
            }
            let off = rng.unit() < stray;
            let act = if off { legal[rng.below(legal.len())].clone() } else { decide(&players[who[(seat - 1) as usize]], &mut st, seat) };
            if rng.unit() < keep {
                let mut enc = net::encode(&st, seat);
                net::encode_acts(&st, seat, &mut enc, &legal);
                let chosen = if off { 255 } else { legal.iter().position(|l| *l == act).unwrap_or(255) };
                let at = net::record(&mut buf, &enc, seed as u32, seat, st.turn, chosen, -1.0);
                spots.push((at, seat));
            }
            game::apply(&mut st, seat, &act).expect("legal");
        }
        for (at, viewer) in spots.iter() {
            let won = if st.phase != "game_over" || st.draw { 0.5 } else { (st.winner == *viewer) as i32 as f32 };
            net::patch(&mut buf, *at, won);
        }
        sink.write_all(&buf).unwrap();
        games += 1;
        rows += spots.len();
        if games % 500 == 0 {
            eprintln!("gen {i}: {games} games, {rows} records, {:.0}s", ai::now());
        }
    }
}

/// `drill NET[|OTHER...] SEEDS out=FILE [self=0.7] [heat=1.0] [made=0.5]`: games of the policy network alone, each
/// answer drawn from its own chances, against itself or (one game in 1 - self) one of the others. old=0.15 plays that
/// share of the games against the ai.rs level named by foe= (full@quick). Every decision of
/// NET's seats is written, with the log of the chance its answer had where a search value would stand. starts=1 writes
/// only each turn's first free choice, as both seats see it: the positions a search's play-outs end in.
pub fn cmd_drill(args: &[String]) {
    let procs: usize = flag(args, "procs", "1").parse().unwrap();
    if procs > 1 {
        return spread("drill", args, procs);
    }
    let (i, n) = shard(args);
    let nets: Vec<&net::Net> = args[0].split('|').map(net::net).collect();
    let (own, heat, made): (f64, f32, f64) =
        (flag(args, "self", "0.7").parse().unwrap(), flag(args, "heat", "1").parse().unwrap(), flag(args, "made", "0.5").parse().unwrap());
    let (old, foe): (f64, Player) = (flag(args, "old", "0").parse().unwrap(), player(flag(args, "foe", "full@quick")));
    let starts = flag(args, "starts", "0") == "1";
    let ids = decks(flag(args, "decks", "train"));
    let leaders: Vec<u16> = (0..data::db().cards.len() as u16).filter(|k| data::info(*k).category == "leader" && data::implemented(*k)).collect();
    let mut sink = std::io::BufWriter::new(std::fs::File::create(format!("{}.{i}", flag(args, "out", "drill.bin"))).unwrap());
    let (mut wins, mut against, mut old_wins, mut old_games) = (0, 0, 0, 0);
    for (k, seed) in seeds(&args[1]).into_iter().enumerate() {
        if k % n != i {
            continue;
        }
        let mut rng = strong::Rng::new(seed as u64 ^ 0xd811_0000_0000);
        let mut draw = || {
            if rng.unit() < made {
                made_deck(&mut rng, &leaders)
            } else {
                data::deck_list(ids[rng.below(ids.len())]).unwrap()
            }
        };
        let (a, b) = (draw(), draw());
        let Ok(mut st) = game::new_game(&a.0, &b.0, a.1, b.1, seed, Some(1 + (seed & 1)), 0) else { continue };
        st.want_events = false;
        let other = if nets.len() > 1 && rng.unit() >= own { 1 + rng.below(nets.len() - 1) } else { 0 };
        let versus = rng.unit() < old;
        let other = if versus { nets.len() } else { other };
        let me = 1 + rng.below(2) as i64;
        let who = |seat: i64| if seat == me { 0 } else { other };
        let mut buf: Vec<u8> = Vec::new();
        let mut spots: Vec<(usize, i64)> = Vec::new();
        let (mut last_turn, mut steps) = (0, 0);
        while st.phase != "game_over" && st.turn <= TURN_CAP && steps < 1200 {
            steps += 1;
            let seat = game::pending_seat(&st);
            let legal = net::telling(&mut st, seat);
            if legal.len() == 1 {
                game::apply_unchecked(&mut st, seat, &legal[0]);
                continue;
            }
            if st.turn != last_turn && game::pending(&st).g("kind").s() == "main" {
                last_turn = st.turn;
                let viewer = 3 - seat;
                for viewer in [viewer, seat] {
                    if who(viewer) != 0 || (viewer == seat && !starts) {
                        continue;
                    }
                    let at = net::record(&mut buf, &net::encode(&st, viewer), seed as u32, viewer, st.turn, 255, 0.0);
                    spots.push((at, viewer));
                }
            }
            if versus && seat != me {
                let act = decide(&foe, &mut st, seat);
                game::apply_unchecked(&mut st, seat, &act);
                continue;
            }
            let net = nets[who(seat)];
            let mut enc = net::encode(&st, seat);
            net::encode_acts(&st, seat, &mut enc, &legal);
            let scores = net.logits(&net.trunk(&enc), &enc);
            let (pick, logp) = net::draw_of(&scores[..scores.len().min(250)], heat, rng.unit());
            if who(seat) == 0 && !starts {
                let at = net::record(&mut buf, &enc, seed as u32, seat, st.turn, pick, logp);
                spots.push((at, seat));
            }
            game::apply_unchecked(&mut st, seat, &legal[pick]);
        }
        if steps >= 1200 {
            if std::env::var("GRANDLINE_ENDLESS").is_ok() {
                let seat = game::pending_seat(&st);
                println!("seed {seed}: {}", dumps(&V::from(net::telling(&mut st, seat))));
            }
            continue; // an effect that can be used without end, used without end: nothing to learn from
        }
        let result = |viewer: i64| if st.phase != "game_over" || st.draw { 0.5 } else { (st.winner == viewer) as i32 as f32 };
        for (at, viewer) in spots.iter() {
            net::patch(&mut buf, *at, result(*viewer));
        }
        if versus {
            old_games += 1;
            old_wins += (result(me) == 1.0) as i32;
        } else if other != 0 {
            against += 1;
            wins += (result(me) == 1.0) as i32;
        }
        sink.write_all(&buf).unwrap();
    }
    sink.flush().unwrap();
    println!("drill {i}: won {wins} of {against} against the others, {old_wins} of {old_games} against the old level, {:.0}s", cpu_now());
}

/// `blind PLAYER DECKS SEEDS [sealed=N]`: at every decision of the player's own, a twin of the game in which every card it
/// cannot see is another card (the opponent's hand, deck and face-down Life at random from all cards; its own deck
/// and face-down Life in another order; another seed). The answer and what the networks read must not change.
/// sealed names the sealed seats as State does (1, 2 or 3 for both): a solo match in the client seals seat 2.
pub fn blind(p: &Player, ids: &[Sym], seeds: &[i64], sealed: u8) -> (usize, usize) {
    let all: Vec<u16> = (0..data::db().cards.len() as u16).filter(|k| matches!(data::info(*k).category, "character" | "event" | "stage")).collect();
    let (mut asked, mut differ) = (0, 0);
    for seed in seeds {
        let (x, y) = two_of(&format!("arena-levels:{seed}"), ids.len());
        let ((a, la), (b, lb)) = (data::deck_list(ids[x]).unwrap(), data::deck_list(ids[y]).unwrap());
        let mut st = game::new_game(&a, &b, la, lb, *seed, Some(1 + (seed & 1)), sealed).expect("deck");
        st.want_events = false;
        let mut rng = strong::Rng::new(*seed as u64);
        while st.phase != "game_over" && st.turn <= TURN_CAP {
            let seat = game::pending_seat(&st);
            let act = decide(p, &mut st, seat);
            let mut twin = strong::disguise(&st, seat, &all, &mut rng);
            let other = decide(p, &mut twin, seat);
            asked += 1;
            if other != act || net::encode(&st, seat).scalars != net::encode(&twin, seat).scalars {
                differ += 1;
                println!("seed {seed} turn {}: {} but {} with other hidden cards", st.turn, dumps(&act), dumps(&other));
            }
            game::apply(&mut st, seat, &act).expect("legal");
        }
    }
    (asked, differ)
}

pub fn cmd_blind(args: &[String]) {
    let (asked, differ) = blind(&player(&args[0]), &decks(&args[1]), &seeds(&args[2]), flag(args, "sealed", "0").parse().unwrap());
    println!("blind: {asked} decisions asked twice, {differ} answers changed with the hidden cards");
    if differ > 0 {
        std::process::exit(1);
    }
}

/// `planted PLAYER DECKS SEEDS [player=SETTINGS]`: games in which seat 1 or 2 passes one whole turn in the middle of
/// the game (its third to sixth), reviewed for that seat: how often the passed turn is marked, and is the worst.
pub fn cmd_planted(args: &[String]) {
    let (p, ids) = (player(&args[0]), decks(&args[1]));
    let cfg = strong::Config::parse(flag(args, "player", strong::REVIEW));
    let (mut games, mut marked, mut worst, mut planted_loss, mut other_loss, mut other_turns) = (0, 0, 0, 0.0, 0.0, 0.0);
    let started = cpu_now();
    for seed in seeds(&args[2]) {
        let (x, y) = two_of(&format!("arena-levels:{seed}"), ids.len());
        let pair = (ids[x], ids[y]);
        let ((a, la), (b, lb)) = (data::deck_list(pair.0).unwrap(), data::deck_list(pair.1).unwrap());
        let first = 1 + (seed & 1);
        let mut st = game::new_game(&a, &b, la, lb, seed, Some(first), 0).expect("deck");
        st.want_events = false;
        let (me, nth) = (1 + (seed / 2) % 2, 3 + (seed / 4) % 4);
        let (mut log, mut passed): (Vec<V>, i64) = (Vec::new(), 0);
        while st.phase != "game_over" && st.turn <= TURN_CAP {
            let seat = game::pending_seat(&st);
            let mut act = decide(&p, &mut st, seat);
            let free = game::pending(&st).g("kind").s() == "main" && act.g("kind").s() != "end_turn";
            if seat == me && st.turns[(me - 1) as usize] == nth && free && (passed == 0 || passed == st.turn) {
                passed = st.turn;
                act = crate::dict! {"kind" => "end_turn"};
            }
            log.push(crate::dict! {"step" => log.len() as i64 + 1, "seat" => seat, "action" => act.clone()});
            game::apply(&mut st, seat, &act).expect("legal");
        }
        if passed == 0 {
            continue; // the game was over before that turn, or the turn held nothing to do
        }
        let doc = transcript(seed, pair, first, log, st.winner);
        let out = crate::review::review(&doc, me, 3, &cfg).expect("a game that replays");
        let lost = |t: &V| match t.g("lost") {
            V::Float(x) => *x,
            v => v.i() as f64,
        };
        games += 1;
        marked += out.g("marked").has_int(passed) as i32;
        worst += (out.g("marked").l().first() == Some(&V::Int(passed))) as i32;
        for t in out.g("turns").l() {
            if t.g("turn").i() == passed {
                planted_loss += lost(t);
            } else {
                other_loss += lost(t);
                other_turns += 1.0;
            }
        }
    }
    println!(
        "planted: {games} games with one turn passed; that turn marked in {marked}, the worst in {worst}; mean loss {:.2} on it, {:.3} on every other turn; {:.1} CPU s a game",
        planted_loss / games as f64,
        other_loss / other_turns,
        (cpu_now() - started) / games as f64
    );
}
