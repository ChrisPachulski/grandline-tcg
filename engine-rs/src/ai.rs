//! The AI of engine2/ai.py on the Rust core: a card-agnostic evaluator, a beam search over the AI's own turn
//! on determinized samples, 1-ply decisions elsewhere, and an exact counter and block solver. Count-bound
//! levels choose exactly what the Python AI chooses; clocked limits cut a search the same way when they bind.

use crate::core::*;
use crate::data::*;
use crate::dict;
use crate::game;
use crate::pyrand::PyRandom;
use crate::state::*;
use crate::value::*;
use std::collections::HashSet;
#[cfg(not(target_arch = "wasm32"))]
use std::time::Instant;

const TERMINAL: f64 = 1_000_000.0;
const ROLLOUT_CAP: usize = 120;

#[derive(Clone, Debug)]
pub struct Limits {
    pub width: usize,
    pub depth: usize,
    pub samples: usize,
    pub children: usize,
    pub plans: usize,
    pub main_beam: f64,
    pub main_total: f64,
    pub sub_samples: usize,
    pub options: usize,
    pub counter_sets: usize,
    pub sim_options: usize,
    pub macros: bool,
    pub sub_total: f64,
    pub margin: i64,
    pub style: &'static str,
    /// In how many of twelve positions it looks at its Counter cards at all, and whether it blocks (opponents for beginners)
    pub counters: i64,
    pub blocks: bool,
}

pub const LIMITS: Limits = Limits {
    width: 3,
    depth: 12,
    samples: 3,
    children: 400,
    plans: 4,
    main_beam: 0.8,
    main_total: 1.2,
    sub_samples: 2,
    options: 24,
    counter_sets: 4,
    sim_options: 6,
    macros: true,
    sub_total: 0.15,
    margin: 2,
    style: "",
    counters: 12,
    blocks: true,
};

pub fn fast() -> Limits {
    Limits { width: 2, depth: 4, samples: 1, children: 24, plans: 2, sub_samples: 1, options: 6, counter_sets: 2, sim_options: 3, ..LIMITS }
}

pub fn no_rush(l: Limits) -> Limits {
    Limits { main_beam: 40.0, main_total: 60.0, sub_total: 30.0, ..l }
}

pub fn rookie() -> Limits {
    Limits { width: 1, depth: 1, children: 10, plans: 1, options: 3, counter_sets: 1, sim_options: 2, macros: false, ..no_rush(fast()) }
}

pub fn deckhand() -> Limits {
    Limits { counters: 0, blocks: false, ..rookie() }
}

/// The limits of a level name as serve.py's AI_LEVELS maps it; None for an unknown name.
pub fn level(name: &str) -> Option<Limits> {
    let (base, style) = match name.split_once(':') {
        Some((b, s)) => (b, s),
        None => (name, ""),
    };
    let style: &'static str = match style {
        "" => "",
        "pressure" => "pressure",
        "control" => "control",
        "guard" => "guard",
        _ => return None,
    };
    let lim = match (base, style) {
        // the rival whose whole manner is blocking
        ("deckhand", "guard") => Limits { blocks: true, ..deckhand() },
        ("deckhand", _) => deckhand(),
        ("sailor", _) => Limits { counters: 5, ..rookie() },
        ("mate", _) => Limits { counters: 10, ..rookie() },
        ("rookie", _) => rookie(),
        ("full", _) => LIMITS,
        ("fast", "") => no_rush(fast()),
        ("fast", _) => Limits { margin: 0, ..no_rush(fast()) },
        ("lesson", "") => Limits { macros: false, ..no_rush(fast()) },
        _ => return None,
    };
    Some(Limits { style, ..lim })
}

pub const LEVEL_NAMES: [&str; 25] = [
    "deckhand", "deckhand:control", "deckhand:guard", "deckhand:pressure",
    "fast", "fast:control", "fast:guard", "fast:pressure", "full", "full:control", "full:guard", "full:pressure", "lesson",
    "mate", "mate:control", "mate:guard", "mate:pressure", "rookie",
    "rookie:control", "rookie:guard", "rookie:pressure", "sailor", "sailor:control", "sailor:guard", "sailor:pressure",
];

#[cfg(not(target_arch = "wasm32"))]
thread_local! {
    static CLOCK: Instant = Instant::now();
}

/// Set: the clock stands still, so every search ends on its counts and a game can be played again move for move.
pub static CLOCK_OFF: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

/// Seconds on a clock that only moves forward.
#[cfg(not(target_arch = "wasm32"))]
pub fn now() -> f64 {
    if CLOCK_OFF.load(std::sync::atomic::Ordering::Relaxed) {
        return 0.0;
    }
    CLOCK.with(|c| c.elapsed().as_secs_f64())
}

#[cfg(target_arch = "wasm32")]
#[link(wasm_import_module = "env")]
extern "C" {
    /// The host's clock, in seconds.
    fn gl_now() -> f64;
}

/// WebAssembly has no clock of its own: the page lends one.
#[cfg(target_arch = "wasm32")]
pub fn now() -> f64 {
    if CLOCK_OFF.load(std::sync::atomic::Ordering::Relaxed) {
        return 0.0;
    }
    unsafe { gl_now() }
}

/// Python's sum() over floats (compensated since 3.12).
fn py_sum(values: impl Iterator<Item = f64>) -> f64 {
    let (mut total, mut c) = (0.0f64, 0.0f64);
    for x in values {
        let t = total + x;
        if total.abs() >= x.abs() {
            c += (total - t) + x;
        } else {
            c += (x - t) + total;
        }
        total = t;
    }
    if c != 0.0 && c.is_finite() {
        total += c;
    }
    total
}

/// statistics.fmean: the exactly rounded sum over the count.
fn fmean(values: &[f64]) -> f64 {
    let mut partials: Vec<f64> = Vec::new();
    for &v in values {
        let mut x = v;
        let mut kept = 0;
        for k in 0..partials.len() {
            let mut y = partials[k];
            if x.abs() < y.abs() {
                std::mem::swap(&mut x, &mut y);
            }
            let hi = x + y;
            let lo = y - (hi - x);
            if lo != 0.0 {
                partials[kept] = lo;
                kept += 1;
            }
            x = hi;
        }
        partials.truncate(kept);
        partials.push(x);
    }
    // the partials do not overlap; summing them from the largest down rounds once for the sizes met here
    let mut total = 0.0;
    for p in partials.iter().rev() {
        total += p;
    }
    total / values.len() as f64
}

pub(crate) fn sim_apply(st: &mut State, seat: i64, action: &V) {
    if action.g("kind").s() == "give_don" && action.has("don") {
        let mut a = action.clone();
        a.remove("don");
        game::apply_unchecked(st, seat, &a);
    } else {
        game::apply_unchecked(st, seat, action);
    }
}

pub(crate) fn copy_state(st: &State) -> State {
    let mut out = st.clone();
    out.want_events = false;
    out
}

pub(crate) fn kept_ids(st: &State, seat: i64) -> HashSet<i64> {
    let mut out = HashSet::new();
    for f in st.frames.iter() {
        out.extend(f.g("last").g("revealed").ints());
        if f.g("controller").i() == seat {
            out.extend(f.g("looked").ints());
        }
    }
    out
}

/// Sample k: a copy where the identities of the cards seat cannot see are redealt among their hidden places.
pub fn determinize(st: &State, seat: i64, k: usize) -> State {
    let mut out = copy_state(st);
    let keep = kept_ids(st, seat);
    let mut rng = PyRandom::from_str(&format!("{}:ai:{}:{}:{}:{}", st.seed.as_py_str(), st.turn, st.batch, seat, k));
    for p in out.players.iter_mut() {
        let zones: &[u8] = if p.seat == seat { &[Z_DECK, Z_LIFE] } else { &[Z_DECK, Z_LIFE, Z_HAND] };
        let mut slots: Vec<(i64, u8, usize)> = Vec::new();
        for z in zones {
            for (i, c) in p.zones[*z as usize].iter().enumerate() {
                if !keep.contains(&c.iid) && !(*z == Z_LIFE && c.face_up) {
                    slots.push((c.iid, *z, i));
                }
            }
        }
        slots.sort();
        let mut nums: Vec<(Sym, u16)> = slots.iter().map(|s| p.zones[s.1 as usize][s.2].num).map(|n| (info(n).number, n)).collect();
        nums.sort();
        rng.shuffle(&mut nums);
        for (slot, num) in slots.iter().zip(nums.iter()) {
            p.zones[slot.1 as usize][slot.2].num = num.1;
        }
    }
    out.seed = V::Int(rng.randbelow(1usize << 31) as i64);
    out.zones_changed();
    out.memo = Memo::default(); // the hidden cards were dealt again: nothing remembered holds
    out
}

// ---------- evaluator ----------

pub(crate) struct Row {
    pub(crate) rested: bool,
    pub(crate) power: i64,
    pub(crate) blocker: bool,
    pub(crate) value: f64,
}

fn expires_now(st: &State, row: &V) -> bool {
    let (u, tp) = (row.g("until"), st.active);
    let at = u.g("at").s();
    at == "battle" || (at == "end" && matches!(u.g("seat"), V::Int(s) if *s == tp) && u.g("n").i() <= st.turns[(tp - 1) as usize])
}

pub(crate) fn lasting_power(st: &State, seat: i64, zone: u8, obj: &Card) -> i64 {
    let mut power = power_at(st, seat, zone, obj, 0);
    if st.active == seat {
        power -= 1000 * obj.att.len() as i64;
    }
    let mut gone = 0;
    for r in rows(st, "power") {
        if expires_now(st, r) && row_covers(st, r, seat, zone, obj, 0) {
            gone += r.g("amount").i();
        }
    }
    power - gone
}

fn kw_weight(k: &str) -> i64 {
    match k {
        "Blocker" => 800,
        "Double Attack" => 1500,
        "Banish" => 500,
        "Unblockable" => 700,
        _ => 0,
    }
}

pub(crate) fn row_of(st: &State, seat: i64, zone: u8, obj: &Card) -> Row {
    let kws = keywords_at(st, seat, zone, obj, 0);
    let power = lasting_power(st, seat, zone, obj);
    let cost = if zone == Z_CHARACTERS { info(obj.num).cost.unwrap_or(0) } else { 0 };
    let blocker = kws.contains(&"Blocker");
    let mut value = (500 * power) as f64 / 1000.0 + (400 * cost) as f64 + kws.iter().map(|k| kw_weight(k)).sum::<i64>() as f64;
    if blocker && !obj.rested {
        value += 400.0;
    }
    Row { rested: obj.rested, power, blocker, value }
}

pub(crate) fn board(st: &State, seat: i64) -> Vec<Row> {
    let p = st.p(seat);
    let mut out = vec![row_of(st, seat, Z_LEADER, p.leader())];
    out.extend(p.z(Z_CHARACTERS).iter().map(|c| row_of(st, seat, Z_CHARACTERS, c)));
    out
}

pub(crate) fn life_value(n: i64) -> i64 {
    (1..=n).map(|k| 3000 + 1500 * (5 - k).max(0)).sum()
}

fn side_value(st: &State, seat: i64, rows: &[Row]) -> f64 {
    let p = st.p(seat);
    let mut value = life_value(p.z(Z_LIFE).len() as i64) as f64 + py_sum(rows[1..].iter().map(|r| r.value));
    value += py_sum(p.z(Z_HAND).iter().map(|c| 1300.0 + 1.0 * info(c.num).counter.unwrap_or(0) as f64));
    value += (400 * zone_count(st, seat, "don_field") + 600 * p.z(Z_STAGE).len() as i64) as f64;
    value - (200 * p.z(Z_LIFE).iter().filter(|c| c.face_up).count() as i64) as f64 - (2000 * (5 - p.z(Z_DECK).len() as i64).max(0)) as f64
}

pub(crate) fn threat(attack: &[Row], guard: &[Row], walls: i64) -> i64 {
    (attack.iter().filter(|r| r.power >= guard[0].power).count() as i64 - walls).max(0)
}

pub fn evaluate(st: &State, seat: i64, style: &str) -> f64 {
    if st.phase == "game_over" {
        return if st.draw {
            0.0
        } else if st.winner == seat {
            TERMINAL
        } else {
            -TERMINAL
        };
    }
    let act = if st.active != 0 { st.active } else { 1 };
    let idle = other(act);
    let (rows_act, rows_idle) = (board(st, act), board(st, idle));
    let lives = |s: i64| st.p(s).z(Z_LIFE).len() as i64;
    let walls_act = rows_act[1..].iter().filter(|r| r.blocker && !r.rested).count() as i64;
    let walls_idle = rows_idle[1..].iter().filter(|r| r.blocker).count() as i64;
    let soon = threat(&rows_idle, &rows_act, walls_act) * if lives(act) <= 2 { 2 } else { 1 };
    let later = threat(&rows_act, &rows_idle, walls_idle) * if lives(idle) <= 2 { 2 } else { 1 };
    let edge = (side_value(st, act, &rows_act) - side_value(st, idle, &rows_idle)) + 1200.0 * (0.5 * later as f64 - soon as f64);
    let mut value = if seat == act { edge } else { -edge };
    if !style.is_empty() {
        let rival = other(seat);
        let (mine, theirs) = if seat == act { (&rows_act, &rows_idle) } else { (&rows_idle, &rows_act) };
        match style {
            "pressure" => {
                value -= (4100 * lives(rival)) as f64;
                value += (900 * mine[1..].iter().filter(|r| r.power >= theirs[0].power).count() as i64) as f64;
            }
            "control" => {
                value -= 1.35 * py_sum(theirs[1..].iter().map(|r| r.value));
                value += (600 * mine.len() as i64) as f64;
            }
            "guard" => {
                value += (2600 * lives(seat) + 500 * st.p(seat).z(Z_HAND).len() as i64) as f64;
                value += (2100 * mine[1..].iter().filter(|r| r.blocker && !r.rested).count() as i64) as f64;
            }
            _ => {}
        }
    }
    value
}

pub(crate) fn potential(st: &State, seat: i64) -> f64 {
    let opp = other(seat);
    let goal = power_at(st, opp, Z_LEADER, st.p(opp).leader(), 0);
    let n = game::attackers(st, seat).iter().filter(|(iid, zone, ok)| *ok && power_at(st, seat, *zone, find(st, *iid).2, 0) >= goal).count();
    (2000 * n as i64) as f64
}

// ---------- analytic defence ----------

pub(crate) fn keep_worth(num: u16) -> i64 {
    let rec = info(num);
    400 * rec.cost.unwrap_or(0) + rec.power.unwrap_or(0).div_euclid(2)
}

pub(crate) struct Facts {
    pub(crate) a_power: i64,
    pub(crate) t_power: i64,
    pub(crate) t_zone: u8,
    pub(crate) t_iid: i64,
    pub(crate) double: bool,
    pub(crate) banish: bool,
}

pub(crate) fn battle_facts(st: &State) -> Facts {
    let a = find(st, st.battle.g("attacker").i());
    let t = find(st, st.battle.g("target").i());
    Facts {
        a_power: power_at(st, a.0, a.1, a.2, 0),
        t_power: power_at(st, t.0, t.1, t.2, 0),
        t_zone: t.1,
        t_iid: t.2.iid,
        double: has_keyword(st, a.0, a.1, a.2, 0, "Double Attack"),
        banish: has_keyword(st, a.0, a.1, a.2, 0, "Banish"),
    }
}

pub(crate) fn hit_loss(st: &State, seat: i64, f: &Facts) -> f64 {
    if f.t_zone != Z_LEADER {
        return row_of(st, seat, f.t_zone, find(st, f.t_iid).2).value;
    }
    let life = st.p(seat).z(Z_LIFE).len() as i64;
    if life == 0 {
        return TERMINAL;
    }
    let n = (if f.double { 2 } else { 1 }).min(life);
    (life_value(life) - life_value(life - n) - if f.banish { 0 } else { n * 1300 }) as f64
}

/// (Counter value, iid) of seat's Counter cards for the attacked card, least worth keeping first.
pub(crate) fn counter_cards(st: &mut State, seat: i64) -> Vec<(i64, i64)> {
    let target = st.battle.g("target").clone();
    let ids: Vec<i64> = game::counter_actions(st).iter().filter(|a| *a.g("target") == target).map(|a| a.g("iid").i()).collect();
    let mut cards: Vec<(i64, i64, i64)> =
        st.p(seat).z(Z_HAND).iter().filter(|c| ids.contains(&c.iid)).map(|c| (counter_at(st, seat, c, 0), keep_worth(c.num), c.iid)).collect();
    cards.sort_by_key(|c| (c.0, c.1));
    cards.into_iter().map(|c| (c.0, c.2)).collect()
}

/// Minimal sets of Counter cards reaching need, one per value mix, fewest cards and least Counter first.
fn counter_sets(cards: &[(i64, i64)], need: i64, cap: usize) -> Vec<Vec<i64>> {
    let mut values: Vec<i64> = cards.iter().map(|c| c.0).collect();
    values.sort();
    values.dedup();
    let groups: Vec<Vec<i64>> = values.iter().map(|v| cards.iter().filter(|c| c.0 == *v).map(|c| c.1).collect()).collect();
    let mut found: Vec<(i64, i64, Vec<i64>)> = Vec::new();
    let mut counts = vec![0usize; values.len()];
    loop {
        let total: i64 = counts.iter().zip(values.iter()).map(|(c, v)| *c as i64 * v).sum();
        let least = counts.iter().zip(values.iter()).filter(|(c, _)| **c > 0).map(|(_, v)| *v).min();
        if let Some(least) = least {
            if total >= need && need > total - least {
                let set: Vec<i64> = counts.iter().zip(groups.iter()).flat_map(|(c, g)| g[..*c].iter().cloned()).collect();
                found.push((counts.iter().sum::<usize>() as i64, total, set));
            }
        }
        // itertools.product order: the last value's count moves fastest
        let mut k = values.len();
        loop {
            if k == 0 {
                found.sort_by_key(|t| (t.0, t.1));
                return found.into_iter().take(cap).map(|t| t.2).collect();
            }
            k -= 1;
            if counts[k] < groups[k].len() {
                counts[k] += 1;
                break;
            }
            counts[k] = 0;
        }
    }
}

pub(crate) fn quick_counter(st: &mut State, seat: i64) -> V {
    let f = battle_facts(st);
    let sets = if f.a_power >= f.t_power { counter_sets(&counter_cards(st, seat), f.a_power - f.t_power + 1, 1) } else { Vec::new() };
    if sets.is_empty() {
        return dict! {"kind" => "no_counter"};
    }
    let price = py_sum(sets[0].iter().map(|i| 1300.0 + 1.0 * counter_at(st, seat, find(st, *i).2, 0) as f64));
    if price >= hit_loss(st, seat, &f) {
        return dict! {"kind" => "no_counter"};
    }
    dict! {"kind" => "counter", "iid" => sets[0][0], "target" => st.battle.g("target")}
}

pub(crate) fn quick_block(st: &mut State, seat: i64) -> V {
    let blockers = game::legal_blockers(st);
    let f = battle_facts(st);
    if blockers.is_empty() || f.a_power < f.t_power {
        return dict! {"kind" => "no_block"};
    }
    let mut best: Option<(f64, i64)> = None;
    for b in blockers {
        let card = find(st, b).2;
        let price = if f.a_power >= power_at(st, seat, Z_CHARACTERS, card, 0) { row_of(st, seat, Z_CHARACTERS, card).value } else { 0.0 };
        if best.map_or(true, |x| (price, b) < x) {
            best = Some((price, b));
        }
    }
    let (price, iid) = best.unwrap();
    if price >= hit_loss(st, seat, &f) {
        return dict! {"kind" => "no_block"};
    }
    dict! {"kind" => "block", "iid" => iid}
}

pub(crate) fn stop_kind(kind: &str) -> bool {
    matches!(kind, "game_over" | "main" | "mulligan" | "first_player")
}

pub(crate) fn fast_answer(st: &mut State, pend: &V) -> V {
    let seat = pend.g("seat").i();
    match pend.g("kind").s() {
        "block" => quick_block(st, seat),
        "counter" => quick_counter(st, seat),
        _ => game::legal_actions(st, seat).swap_remove(0),
    }
}

pub(crate) fn rollout(st: &mut State, turn: i64) {
    for _ in 0..ROLLOUT_CAP {
        let pend = game::pending(st);
        if stop_kind(pend.g("kind").s()) || st.turn != turn {
            return;
        }
        let act = fast_answer(st, &pend);
        sim_apply(st, pend.g("seat").i(), &act);
    }
}

// ---------- 1-ply decisions and the exact counter and block solver ----------

pub(crate) fn played(sample: &State, seat: i64, plan: &[V]) -> State {
    let mut st = copy_state(sample);
    for act in plan {
        if !game::is_legal(&mut st, seat, act) {
            break;
        }
        sim_apply(&mut st, seat, act);
    }
    st
}

fn trial(sample: &State, seat: i64, plan: &[V], lim: &Limits) -> f64 {
    let mut st = played(sample, seat, plan);
    rollout(&mut st, sample.turn);
    evaluate(&st, seat, lim.style)
}

fn best_plan(st: &State, seat: i64, plans: &[Vec<V>], lim: &Limits, deadline: f64) -> Vec<V> {
    let samples: Vec<State> = (0..lim.sub_samples).map(|k| determinize(st, seat, k)).collect();
    let mut best = (f64::NEG_INFINITY, 0usize);
    for (i, plan) in plans.iter().enumerate() {
        if i > 0 && now() > deadline {
            break;
        }
        let values: Vec<f64> = samples.iter().map(|s| trial(s, seat, plan, lim)).collect();
        let mean = fmean(&values);
        if mean > best.0 {
            best = (mean, i);
        }
    }
    plans[best.1].clone()
}

fn share(deadline: f64, left: usize) -> f64 {
    let t = now();
    t + (deadline - t).max(0.0) / left as f64
}

pub(crate) fn countering(st: &State, seat: i64) -> bool {
    st.battle.t() && st.battle.g("step").s() == "counter" && other(st.battle.g("seat").i()) == seat
}

pub(crate) fn counter_branches(st: &mut State, seat: i64, lim: &Limits, floor: Sym) -> Vec<(Vec<V>, Sym)> {
    let f = battle_facts(st);
    let target = st.battle.g("target").clone();
    let sets = if f.a_power >= f.t_power { counter_sets(&counter_cards(st, seat), f.a_power - f.t_power + 1, lim.counter_sets) } else { Vec::new() };
    let mut out: Vec<(Vec<V>, Sym)> = vec![(vec![dict! {"kind" => "no_counter"}], floor)];
    for cards in sets {
        let mut plan: Vec<V> = cards.iter().map(|i| dict! {"kind" => "counter", "iid" => *i, "target" => &target}).collect();
        plan.push(dict! {"kind" => "no_counter"});
        out.push((plan, floor));
    }
    let mut events: Vec<(Sym, V)> = Vec::new();
    for act in game::counter_actions(st) {
        let num = find(st, act.g("iid").i()).2.number();
        if !act.has("target") && num >= floor && !events.iter().any(|e| e.0 == num) {
            events.push((num, act));
        }
    }
    events.sort_by_key(|e| e.0);
    out.extend(events.into_iter().map(|(num, act)| (vec![act], num)));
    out
}

fn defend(mut st: State, seat: i64, lim: &Limits, deadline: f64, floor: Sym) -> f64 {
    let mut pend = V::Null;
    let mut mine = false;
    for _ in 0..ROLLOUT_CAP {
        pend = game::pending(&st);
        if stop_kind(pend.g("kind").s()) || !countering(&st, seat) {
            let turn = st.turn;
            rollout(&mut st, turn);
            return evaluate(&st, seat, lim.style);
        }
        if pend.g("seat").i() == seat {
            mine = true;
            break;
        }
        let act = fast_answer(&mut st, &pend);
        sim_apply(&mut st, pend.g("seat").i(), &act);
    }
    if !mine {
        return evaluate(&st, seat, lim.style);
    }
    let branches: Vec<(Vec<V>, Sym)> = if pend.g("kind").s() == "counter" {
        counter_branches(&mut st, seat, lim, floor)
    } else {
        game::legal_actions(&mut st, seat).into_iter().take(lim.sim_options).map(|a| (vec![a], floor)).collect()
    };
    let mut best = f64::NEG_INFINITY;
    for (i, (plan, low)) in branches.iter().enumerate() {
        if i > 0 && now() > deadline {
            break;
        }
        let v = defend(played(&st, seat, plan), seat, lim, deadline, low);
        if v > best {
            best = v;
        }
    }
    best
}

fn defence_choice(st: &State, seat: i64, branches: &[(Vec<V>, Sym)], lim: &Limits, deadline: f64) -> Vec<V> {
    let samples: Vec<State> = (0..lim.sub_samples).map(|k| determinize(st, seat, k)).collect();
    let mut best = (f64::NEG_INFINITY, 0usize);
    for (i, (plan, low)) in branches.iter().enumerate() {
        if i > 0 && now() > deadline {
            break;
        }
        let end = share(deadline, branches.len() - i);
        let values: Vec<f64> =
            samples.iter().enumerate().map(|(k, s)| defend(played(s, seat, plan), seat, lim, share(end, samples.len() - k), low)).collect();
        let mean = fmean(&values);
        if mean > best.0 {
            best = (mean, i);
        }
    }
    branches[best.1].0.clone()
}

// ---------- beam search over the AI's own turn ----------

pub(crate) fn my_main(st: &State, seat: i64) -> bool {
    let pend = game::pending(st);
    pend.g("kind").s() == "main" && pend.g("seat").i() == seat
}

pub(crate) fn greedy(st: &mut State, seat: i64, lim: &Limits) -> V {
    let mut acts = game::legal_actions(st, seat);
    acts.truncate(lim.sim_options);
    if acts.len() == 1 {
        return acts.swap_remove(0);
    }
    let mut best: Option<(f64, usize)> = None;
    for (i, act) in acts.iter().enumerate() {
        let mut copy = copy_state(st);
        sim_apply(&mut copy, seat, act);
        let v = evaluate(&copy, seat, lim.style);
        if best.map_or(true, |b| v > b.0) {
            best = Some((v, i));
        }
    }
    acts.swap_remove(best.unwrap().1)
}

pub(crate) fn settle(st: &mut State, seat: i64, lim: &Limits) {
    let turn = st.turn;
    for _ in 0..ROLLOUT_CAP {
        let pend = game::pending(st);
        let kind = pend.g("kind").s();
        if stop_kind(kind) || st.turn != turn {
            return;
        }
        let own = pend.g("seat").i() == seat && kind != "block" && kind != "counter";
        let act = if own { greedy(st, seat, lim) } else { fast_answer(st, &pend) };
        sim_apply(st, pend.g("seat").i(), &act);
    }
}

/// A canonical position: which DON!! went where and hand order are ignored, so transposed plans meet.
pub(crate) fn position_key(st: &State) -> Vec<u8> {
    position_key_of(st, false)
}

/// once: an effect that stands several times counts once
pub(crate) fn position_key_of(st: &State, once: bool) -> Vec<u8> {
    let mut out: Vec<u8> = Vec::with_capacity(1024);
    let mut cards: Vec<(i64, bool, usize, bool, Vec<Sym>)> = Vec::new();
    for p in st.players.iter() {
        for z in [Z_LEADER, Z_CHARACTERS, Z_STAGE, Z_HAND, Z_TRASH] {
            cards.clear();
            for c in p.z(z).iter() {
                let mut opt: Vec<Sym> = c.opt.iter().map(|o| o.0).collect();
                opt.sort();
                cards.push((c.iid, c.rested, c.att.len(), c.face_up, opt));
            }
            cards.sort();
            for c in cards.iter() {
                out.extend_from_slice(&(c.0 as u16).to_le_bytes());
                out.push(c.1 as u8 | (c.3 as u8) << 1 | (c.2 as u8) << 2);
                for o in c.4.iter() {
                    out.extend_from_slice(&(o.as_ptr() as usize).to_le_bytes());
                }
                out.push(0xfe);
            }
            out.push(0xff);
        }
        for c in p.z(Z_LIFE).iter() {
            out.extend_from_slice(&(c.iid as u16).to_le_bytes());
            out.push(c.face_up as u8);
        }
        out.push(0xff);
        for c in p.z(Z_DECK).iter() {
            out.extend_from_slice(&(c.iid as u16).to_le_bytes());
        }
        out.push(0xff);
        out.push(p.z(Z_COST_AREA).iter().filter(|d| d.rested).count() as u8);
        out.push(p.z(Z_COST_AREA).len() as u8);
        out.push(p.z(Z_DON_DECK).len() as u8);
    }
    if !st.effects.is_empty() {
        let mut rows: Vec<String> = st
            .effects
            .iter()
            .map(|r| dumps(&V::from(r.d().iter().filter(|(k, _)| *k != "id" && *k != "ctx").cloned().collect::<Vec<(Sym, V)>>())))
            .collect();
        rows.sort();
        if once {
            rows.dedup();
        }
        for r in rows {
            out.extend_from_slice(r.as_bytes());
            out.push(0xff);
        }
    }
    out.extend_from_slice(&st.turn.to_le_bytes());
    out.extend_from_slice(&(st.phase.as_ptr() as usize).to_le_bytes());
    out.push(st.winner as u8);
    out
}

fn replay(sample: &State, seat: i64, path: &[V], lim: &Limits) -> f64 {
    let mut st = copy_state(sample);
    for act in path {
        if !my_main(&st, seat) || !game::is_legal(&mut st, seat, act) {
            break;
        }
        sim_apply(&mut st, seat, act);
        settle(&mut st, seat, lim);
    }
    evaluate(&st, seat, lim.style)
}

pub(crate) fn don_attacks(st: &State, seat: i64, margin: i64) -> Vec<V> {
    let active = zone_count(st, seat, "don_active");
    let mut out = Vec::new();
    if active == 0 {
        return out;
    }
    for act in game::attack_actions(st, seat) {
        let gap = power(st, act.g("target").i()) - power(st, act.g("iid").i());
        let need = (-((-gap).div_euclid(1000))).max(0);
        for k in need..=need + margin {
            if 0 < k && k <= active {
                let mut steps: Vec<V> = (0..k).map(|_| dict! {"kind" => "give_don", "target" => act.g("iid")}).collect();
                steps.push(act.clone());
                out.push(dict! {"kind" => "macro", "steps" => steps});
            }
        }
    }
    out
}

pub(crate) fn beam_actions(st: &mut State, seat: i64, lim: &Limits) -> Vec<V> {
    let acts = game::legal_actions(st, seat);
    if !lim.macros {
        return acts;
    }
    let mut out: Vec<V> = acts.iter().filter(|a| a.g("kind").s() == "attack").cloned().collect();
    out.extend(don_attacks(st, seat, lim.margin));
    out.extend(acts.into_iter().filter(|a| a.g("kind").s() != "attack"));
    out
}

pub(crate) type Plan = (f64, i64, Vec<V>);

pub(crate) fn beam(base: &State, seat: i64, lim: &Limits, until: f64) -> Vec<Plan> {
    let mut done: Vec<Plan> = vec![(evaluate(base, seat, lim.style), 0, Vec::new())];
    let mut frontier: Vec<(f64, Vec<V>, State)> = vec![(0.0, Vec::new(), copy_state(base))];
    let mut seen: HashSet<Vec<u8>> = HashSet::new();
    seen.insert(position_key(base));
    let mut tried = 0;
    for _ in 0..lim.depth {
        let mut kids: Vec<(f64, Vec<V>, State)> = Vec::new();
        for (_, path, st) in frontier.iter_mut() {
            for act in beam_actions(st, seat, lim) {
                if tried >= lim.children || now() > until {
                    break;
                }
                if act.g("kind").s() == "end_turn" {
                    continue;
                }
                let mut child = copy_state(st);
                let steps: Vec<V> = if act.has("steps") { act.g("steps").l().to_vec() } else { vec![act.clone()] };
                for step in steps.iter() {
                    if !my_main(&child, seat) || !game::is_legal(&mut child, seat, step) {
                        break;
                    }
                    sim_apply(&mut child, seat, step);
                    settle(&mut child, seat, lim);
                }
                tried += 1;
                if !seen.insert(position_key(&child)) {
                    continue;
                }
                let value = evaluate(&child, seat, lim.style);
                let mut full = path.clone();
                full.extend(steps.iter().cloned());
                done.push((value, -(full.len() as i64), full.clone()));
                if my_main(&child, seat) {
                    kids.push((value + potential(&child, seat), full, child));
                }
            }
        }
        kids.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap());
        kids.truncate(lim.width);
        frontier = kids;
        if frontier.is_empty() {
            break;
        }
    }
    done
}

fn better(a: (f64, i64), b: (f64, i64)) -> bool {
    a.0 > b.0 || (a.0 == b.0 && a.1 > b.1)
}

fn plan_turn(st: &State, seat: i64, lim: &Limits, start: f64) -> V {
    let samples: Vec<State> = (0..lim.samples).map(|k| determinize(st, seat, k)).collect();
    let mut firsts: Vec<(String, Plan)> = Vec::new();
    for (value, neg_len, path) in beam(&samples[0], seat, lim, start + lim.main_beam) {
        let key = dumps(&V::from(path.iter().take(1).cloned().collect::<Vec<V>>()));
        match firsts.iter_mut().find(|f| f.0 == key) {
            Some(f) => {
                if better((value, neg_len), (f.1 .0, f.1 .1)) {
                    f.1 = (value, neg_len, path);
                }
            }
            None => firsts.push((key, (value, neg_len, path))),
        }
    }
    let mut cands: Vec<Plan> = firsts.into_iter().map(|f| f.1).collect();
    cands.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap().then(b.1.cmp(&a.1)));
    cands.truncate(lim.plans);
    let mut scored: Vec<Plan> = Vec::new();
    if samples.len() > 1 && cands.len() > 1 {
        for (value, neg_len, path) in cands.iter() {
            let mut values = vec![*value];
            for sample in samples[1..].iter() {
                if now() > start + lim.main_total {
                    break;
                }
                values.push(replay(sample, seat, path, lim));
            }
            if values.len() < samples.len() {
                break;
            }
            scored.push((fmean(&values), *neg_len, path.clone()));
        }
    }
    let pool = if scored.is_empty() { &cands } else { &scored };
    let mut best = &pool[0];
    for p in pool.iter().skip(1) {
        if better((p.0, p.1), (best.0, best.1)) {
            best = p;
        }
    }
    match best.2.first() {
        Some(a) => a.clone(),
        None => dict! {"kind" => "end_turn"},
    }
}

/// One legal action for seat within the limits' think time.
pub fn ai_choose(st: &mut State, seat: i64, lim: &Limits) -> Result<V, String> {
    let start = now();
    let mut acts = game::legal_actions(st, seat);
    if acts.is_empty() {
        return Err(format!("seat {seat} has no decision: {}", dumps(&game::pending(st))));
    }
    let pend = game::pending(st);
    let kind = pend.g("kind").s();
    if kind == "mulligan" {
        let cheap = st.p(seat).z(Z_HAND).iter().filter(|c| category(c) == "character" && cost_at(st, seat, Z_HAND, c, 0) <= 3).count();
        return Ok(dict! {"kind" => if cheap >= 2 { "keep" } else { "mulligan" }});
    }
    if kind == "first_player" {
        return Ok(dict! {"kind" => "go_first", "first" => true});
    }
    if acts.len() == 1 {
        return Ok(acts.swap_remove(0));
    }
    if kind == "block" && !lim.blocks {
        return Ok(dict! {"kind" => "no_block"});
    }
    if kind == "counter" {
        let own = st.p(seat);
        if (7 * st.turn + 3 * own.z(Z_HAND).len() as i64 + own.z(Z_LIFE).len() as i64) % 12 >= lim.counters {
            return Ok(dict! {"kind" => "no_counter"});
        }
    }
    // the AI thinks in a game that skips the questions with one answer: sealing costs no search
    let mut unsealed;
    let st = if st.sealed != 0 {
        unsealed = st.clone();
        unsealed.sealed = 0;
        unsealed.memo = Memo::default();
        &mut unsealed
    } else {
        st
    };
    if kind == "main" {
        return Ok(plan_turn(st, seat, lim, start));
    }
    let deadline = start + lim.sub_total;
    if kind == "block" {
        let mut branches: Vec<(Vec<V>, Sym)> = vec![(vec![dict! {"kind" => "no_block"}], "")];
        branches.extend(game::legal_blockers(st).iter().map(|i| (vec![dict! {"kind" => "block", "iid" => *i}], "")));
        return Ok(defence_choice(st, seat, &branches, lim, deadline).swap_remove(0));
    }
    acts.truncate(lim.options);
    let answers: Vec<(Vec<V>, Sym)> = acts.into_iter().map(|a| (vec![a], "")).collect();
    if countering(st, seat) {
        let branches = if kind == "counter" { counter_branches(st, seat, lim, "") } else { answers };
        return Ok(defence_choice(st, seat, &branches, lim, deadline).swap_remove(0));
    }
    let plans: Vec<Vec<V>> = answers.into_iter().map(|a| a.0).collect();
    Ok(best_plan(st, seat, &plans, lim, deadline).swap_remove(0))
}
