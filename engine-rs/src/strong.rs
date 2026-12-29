//! A player that sees only public information and looks past its own turn: it deals the hidden cards many times
//! from what its seat may know, plays each candidate out on every deal with a quick policy for both seats, and
//! takes the candidate that wins most. The opponent's hand, deck and face-down Life are never read.

use crate::ai;
use crate::data::*;
use crate::dict;
use crate::game;
use crate::net::{self, Net};
use crate::state::*;
use crate::value::*;
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};

pub mod forecast;

const COPIES: u8 = 4;
const LEADER_WEIGHT: u32 = 8;

// ---------- random numbers ----------

pub struct Rng(pub u64);

impl Rng {
    pub fn new(seed: u64) -> Rng {
        Rng(seed ^ 0x9e37_79b9_7f4a_7c15)
    }
    pub fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e37_79b9_7f4a_7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58_476d_1ce4_e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d0_49bb_1331_11eb);
        z ^ (z >> 31)
    }
    pub fn below(&mut self, n: usize) -> usize {
        ((self.next() >> 32) * n as u64 >> 32) as usize
    }
    pub fn unit(&mut self) -> f64 {
        (self.next() >> 11) as f64 / (1u64 << 53) as f64
    }
    pub fn shuffle<T>(&mut self, x: &mut [T]) {
        for i in (1..x.len()).rev() {
            let j = self.below(i + 1);
            x.swap(i, j);
        }
    }
}

// ---------- the opponent's hidden cards, guessed ----------

struct Prior {
    /// per Leader: card numbers and cumulative weights
    pools: HashMap<u16, (Vec<u16>, Vec<u32>)>,
    raw: V,
}

thread_local! {
    static PRIOR: RefCell<Option<Prior>> = const { RefCell::new(None) };
}

fn with_pool<T>(leader: u16, f: impl FnOnce(&[u16], &[u32]) -> T) -> T {
    PRIOR.with(|p| {
        let mut p = p.borrow_mut();
        let prior = p.get_or_insert_with(|| {
            let path = db().engine_dir.join("engine2").join("ai_prior.json");
            let raw = std::fs::read_to_string(&path).map(|t| parse(&t)).unwrap_or(V::Null);
            Prior { pools: HashMap::new(), raw }
        });
        if !prior.pools.contains_key(&leader) {
            let mut table: HashMap<u16, u32> = HashMap::new();
            let mut add = |rows: &V, w: u32| {
                if let V::Dict(d) = rows {
                    for (num, n) in d.iter() {
                        if let Some(k) = db().by_num.get(num) {
                            *table.entry(*k).or_insert(0) += w * n.i() as u32;
                        }
                    }
                }
            };
            for color in info(leader).colors.iter() {
                add(prior.raw.g("colors").g(color), 1);
            }
            add(prior.raw.g("leaders").g(info(leader).number), LEADER_WEIGHT);
            if table.is_empty() {
                for (k, c) in db().cards.iter().enumerate() {
                    if matches!(c.category, "character" | "event" | "stage") && c.colors.iter().any(|x| info(leader).colors.contains(x)) {
                        table.insert(k as u16, 1);
                    }
                }
            }
            let mut rows: Vec<(u16, u32)> = table.into_iter().collect();
            rows.sort();
            let mut total = 0;
            let sums = rows.iter().map(|r| {
                total += r.1;
                total
            });
            let sums: Vec<u32> = sums.collect();
            prior.pools.insert(leader, (rows.iter().map(|r| r.0).collect(), sums));
        }
        let (nums, sums) = &prior.pools[&leader];
        f(nums, sums)
    })
}

/// n card numbers for a player's hidden cards: the unseen copies of the cards seen, then draws from the prior.
fn guess_hidden(leader: u16, seen: &HashMap<u16, u8>, n: usize, rng: &mut Rng) -> Vec<u16> {
    let mut rows: Vec<(u16, u8)> = seen.iter().map(|(k, v)| (*k, *v)).collect();
    rows.sort();
    let mut rest: Vec<u16> = Vec::new();
    for (num, k) in rows.iter() {
        for _ in *k..COPIES {
            rest.push(*num);
        }
    }
    rng.shuffle(&mut rest);
    if rest.len() >= n {
        rest.truncate(n);
        return rest;
    }
    let mut count = seen.clone();
    for num in rest.iter() {
        *count.entry(*num).or_insert(0) += 1;
    }
    with_pool(leader, |nums, sums| {
        let total = *sums.last().unwrap() as usize;
        for _ in 0..4000 {
            if rest.len() >= n {
                break;
            }
            let r = rng.below(total) as u32;
            let num = nums[sums.partition_point(|s| *s <= r)];
            // decks run cards in threes and fours: a number drawn once is taken up to its fourth copy
            let c = count.entry(num).or_insert(0);
            while *c < COPIES && rest.len() < n {
                *c += 1;
                rest.push(num);
                if rng.below(8) == 0 {
                    break;
                }
            }
        }
        while rest.len() < n {
            rest.push(nums[0]);
        }
    });
    rng.shuffle(&mut rest);
    rest
}

/// How much the training decks of this Leader's colours run a card.
pub fn seen_in(leader: u16, num: u16) -> u32 {
    with_pool(leader, |nums, sums| match nums.binary_search(&num) {
        Ok(k) => sums[k] - if k > 0 { sums[k - 1] } else { 0 },
        Err(_) => 0,
    })
}

/// The cards in hidden places that seat has been shown: by an effect being resolved, or its own Life card when it is
/// asked whether to use the [Trigger].
fn shown(st: &State, seat: i64) -> HashSet<i64> {
    let mut out = ai::kept_ids(st, seat);
    if st.choice.t() && st.choice.g("kind").s() == "trigger" && st.choice.g("seat").i() == seat {
        if let V::Int(iid) = st.choice.g("source") {
            out.insert(*iid);
        }
    }
    out
}

/// One deal of everything the seat cannot see. The numbers of the opponent's hidden cards are overwritten unread;
/// the seat's own deck and Life are dealt again from its own list.
/// The [Trigger] card seat is being asked about stays itself only when `trigger` says so.
pub fn deal(st: &State, seat: i64, trigger: bool, rng: &mut Rng) -> State {
    let mut out = ai::copy_state(st);
    let keep = if trigger { shown(st, seat) } else { ai::kept_ids(st, seat) };
    for p in out.players.iter_mut() {
        let own = p.seat == seat;
        let zones: &[u8] = if own { &[Z_DECK, Z_LIFE] } else { &[Z_DECK, Z_LIFE, Z_HAND] };
        let mut slots: Vec<(i64, u8, usize)> = Vec::new();
        for z in zones {
            for (i, c) in p.zones[*z as usize].iter().enumerate() {
                if !keep.contains(&c.iid) && !(*z == Z_LIFE && c.face_up) {
                    slots.push((c.iid, *z, i));
                }
            }
        }
        let nums = if own {
            slots.sort();
            let mut nums: Vec<u16> = slots.iter().map(|s| p.zones[s.1 as usize][s.2].num).collect();
            nums.sort();
            rng.shuffle(&mut nums);
            nums
        } else {
            let mut seen: HashMap<u16, u8> = HashMap::new();
            for z in [Z_DECK, Z_LIFE, Z_HAND, Z_TRASH, Z_CHARACTERS, Z_STAGE, Z_RESOLVING] {
                for (i, c) in p.zones[z as usize].iter().enumerate() {
                    if !slots.contains(&(c.iid, z, i)) {
                        *seen.entry(c.num).or_insert(0) += 1;
                    }
                }
            }
            guess_hidden(p.leader().num, &seen, slots.len(), rng)
        };
        for (slot, num) in slots.iter().zip(nums.iter()) {
            p.zones[slot.1 as usize][slot.2].num = *num;
        }
    }
    out.seed = V::Int(rng.below(1 << 31) as i64);
    out.sealed = 0; // the search skips the questions with one answer, as ai.rs does
    out.rebuild_loc(); // which events any card of the game listens to: other cards now
    out.zones_changed();
    out.memo = Memo::default();
    out
}

/// The same game for seat with every card it cannot see made another one (the test that a player is blind).
pub fn disguise(st: &State, seat: i64, all: &[u16], rng: &mut Rng) -> State {
    let mut out = st.clone();
    let keep = shown(st, seat);
    for p in out.players.iter_mut() {
        let own = p.seat == seat;
        let zones: &[u8] = if own { &[Z_DECK, Z_LIFE] } else { &[Z_DECK, Z_LIFE, Z_HAND] };
        let hidden = |z: u8, c: &Card| !keep.contains(&c.iid) && !(z == Z_LIFE && c.face_up);
        let mut nums: Vec<u16> = Vec::new();
        for z in zones {
            nums.extend(p.zones[*z as usize].iter().filter(|c| hidden(*z, c)).map(|c| if own { c.num } else { all[rng.below(all.len())] }));
        }
        rng.shuffle(&mut nums);
        for z in zones {
            for c in p.zones[*z as usize].iter_mut().filter(|c| hidden(*z, c)) {
                c.num = nums.pop().unwrap();
            }
        }
    }
    out.seed = V::Int(rng.below(1 << 31) as i64);
    out.rebuild_loc();
    out.zones_changed();
    out.memo = Memo::default();
    out
}

// ---------- the player ----------

#[derive(Clone, Debug)]
pub struct Config {
    /// the weights file; a bare name is read from the engine folder
    pub net: String,
    /// a second file for the quick policy of the play-outs, when it is not the same
    pub pnet: String,
    /// deals the turn is searched on, and the search's width, depth and number of positions on each
    pub beams: usize,
    pub width: usize,
    pub depth: usize,
    pub children: usize,
    /// plans played out, on how many deals, and for how many turns after this one ends
    pub plans: usize,
    pub deals: usize,
    pub ahead: i64,
    /// answers looked at in a decision outside the Main Phase, and deals for those
    pub options: usize,
    pub sub_deals: usize,
    /// the policy's own favourites also played out, with the policy finishing the turn
    pub leads: usize,
    /// an answer whose score is this far under the favourite's is not played out
    pub reach: f32,
    /// how much a candidate's log chance under the policy counts beside its result
    pub prior: f64,
    /// deals (and sub_deals) come in batches until this many are spent or one answer is left
    pub most: usize,
    pub sub_most: usize,
    /// a candidate drops out once it trails by this many standard errors; 0 keeps all of them to the end
    pub sure: f64,
    /// the play-outs know the [Trigger] card the seat is asked about (else it is dealt again like the rest)
    pub trigger: bool,
    /// settle answers the search rates the same by what a person would expect (tidier). Off as shipped: measured level
    /// (300 of 600), and the independent exam (806 of 1,000 against full) was played without it
    pub tidy: bool,
    /// 0 full search, 1 the policy's first choice alone
    pub bare: bool,
}

impl Config {
    pub fn parse(text: &str) -> Config {
        let mut c = Config {
            net: "ai_strong.bin".into(),
            pnet: String::new(),
            beams: 0,
            width: 4,
            depth: 12,
            children: 400,
            plans: 6,
            deals: 8,
            ahead: 1,
            options: 24,
            sub_deals: 8,
            leads: 8,
            reach: 7.0,
            prior: 0.0,
            most: 0,
            sub_most: 0,
            sure: 2.0,
            trigger: false,
            tidy: false,
            bare: false,
        };
        for part in text.split(',').filter(|p| !p.is_empty()) {
            let (k, v) = part.split_once('=').unwrap_or_else(|| panic!("strong: bad option {part}"));
            let n = || v.parse::<usize>().unwrap_or_else(|_| panic!("strong: bad number in {part}"));
            match k {
                "net" => c.net = v.to_string(),
                "pnet" => c.pnet = v.to_string(),
                "beams" => c.beams = n(),
                "width" => c.width = n(),
                "depth" => c.depth = n(),
                "children" => c.children = n(),
                "plans" => c.plans = n(),
                "deals" => c.deals = n(),
                "ahead" => c.ahead = n() as i64,
                "options" => c.options = n(),
                "sub_deals" => c.sub_deals = n(),
                "leads" => c.leads = n(),
                "reach" => c.reach = v.parse().unwrap(),
                "prior" => c.prior = v.parse().unwrap(),
                "most" => c.most = n(),
                "sub_most" => c.sub_most = n(),
                "sure" => c.sure = v.parse().unwrap(),
                "tidy" => c.tidy = n() != 0,
                "trigger" => c.trigger = n() != 0,
                "bare" => c.bare = n() != 0,
                _ => panic!("strong: unknown option {k}"),
            }
        }
        for f in [&mut c.net, &mut c.pnet] {
            if !f.is_empty() && !f.contains('/') {
                *f = db().engine_dir.join("engine2").join(&f).to_string_lossy().into_owned();
            }
        }
        c
    }
}

/// The name of this player on the wire, and its settings there.
pub const LEVEL: &str = "admiral";
pub const SHIPPED: &str = "leads=8,options=8,deals=24,sub_deals=24,most=144,sub_most=144,sure=2.5";
/// The answer for this level, or a review, where the weights file is missing (serve.py gives the same code always).
pub const MISSING: &str = "rust_server_only";

/// Whether the shipped weights can be read: the server offers the level only then.
pub fn ready() -> bool {
    std::path::Path::new(&Config::parse(SHIPPED).net).is_file()
}
/// The settings the match review judges with: every candidate on every deal.
pub const REVIEW: &str = "leads=10,options=10,deals=128,sub_deals=128,sure=0";
pub const QUICK_REVIEW: &str = "leads=8,options=8,deals=40,sub_deals=40,sure=0";

struct Mind {
    value: &'static Net,
    quick: &'static Net,
}

fn turn_open(st: &State, seat: i64) -> bool {
    st.phase == "main" && !st.choice.t() && !st.battle.t() && st.active == seat
}

/// One decision by the quick policy.
fn quick_step(st: &mut State, mind: &Mind) {
    let seat = game::pending_seat(st);
    let act = net::best_of(mind.quick, st, seat);
    game::apply_unchecked(st, seat, &act);
}

/// The quick policy answers everything until the turn player has a free choice again or the turn is over.
fn settle(st: &mut State, seat: i64, mind: &Mind) {
    let turn = st.turn;
    for _ in 0..120 {
        if st.phase == "game_over" || st.turn != turn || turn_open(st, seat) {
            return;
        }
        quick_step(st, mind);
    }
}

/// The quick policy plays both seats until the given turn's first free choice (or the end of the game).
fn play_to(st: &mut State, turn: i64, mind: &Mind) {
    for _ in 0..600 {
        if st.phase == "game_over" || (st.turn >= turn && turn_open(st, st.active)) {
            return;
        }
        quick_step(st, mind);
    }
}

/// The chance that seat wins from here, a finished game counting a little more than any open one.
fn chance(st: &State, seat: i64, mind: &Mind) -> f64 {
    net::win_chance(mind.value, st, seat)
}

/// seat's chance were its turn to end now.
fn ended(st: &State, seat: i64, mind: &Mind) -> f64 {
    if st.phase == "game_over" || !turn_open(st, seat) {
        return chance(st, seat, mind);
    }
    let mut out = ai::copy_state(st);
    let turn = out.turn;
    game::apply_unchecked(&mut out, seat, &dict! {"kind" => "end_turn"});
    play_to(&mut out, turn + 1, mind);
    chance(&out, seat, mind)
}

type Plan = (f64, Vec<V>);

/// Beam over seat's own turn on one deal: every distinct plan reached, with seat's chance were the turn to end there.
fn beam(base: &State, seat: i64, cfg: &Config, mind: &Mind) -> Vec<Plan> {
    let lim = ai::no_rush(ai::LIMITS);
    let mut done: Vec<Plan> = vec![(ended(base, seat, mind), Vec::new())];
    let mut frontier: Vec<(Vec<V>, State)> = vec![(Vec::new(), ai::copy_state(base))];
    let mut seen: HashSet<Vec<u8>> = HashSet::new();
    seen.insert(ai::position_key(base));
    let mut tried = 0;
    for _ in 0..cfg.depth {
        let mut kids: Vec<(f64, Vec<V>, State)> = Vec::new();
        for (path, st) in frontier.iter_mut() {
            for act in ai::beam_actions(st, seat, &lim) {
                if tried >= cfg.children {
                    break;
                }
                if act.g("kind").s() == "end_turn" {
                    continue;
                }
                let mut child = ai::copy_state(st);
                let steps: Vec<V> = if act.has("steps") { act.g("steps").l().to_vec() } else { vec![act.clone()] };
                for step in steps.iter() {
                    if !turn_open(&child, seat) || !game::is_legal(&mut child, seat, step) {
                        break;
                    }
                    game::apply_unchecked(&mut child, seat, step);
                    settle(&mut child, seat, mind);
                }
                tried += 1;
                if !seen.insert(ai::position_key(&child)) {
                    continue;
                }
                let stop = ended(&child, seat, mind);
                let mut full = path.clone();
                full.extend(steps);
                done.push((stop, full.clone()));
                if turn_open(&child, seat) {
                    // worth going on from: the better of stopping here and what the network makes of the open turn
                    let open = chance(&child, seat, mind);
                    kids.push((stop.max(open), full, child));
                }
            }
        }
        kids.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap());
        kids.truncate(cfg.width);
        frontier = kids.into_iter().map(|k| (k.1, k.2)).collect();
        if frontier.is_empty() {
            break;
        }
    }
    done
}

/// The best plan of each first action, best first.
fn by_first(plans: Vec<Plan>) -> Vec<Plan> {
    let mut firsts: Vec<(String, Plan)> = Vec::new();
    for p in plans {
        let key = p.1.first().map_or(String::new(), dumps);
        match firsts.iter_mut().find(|f| f.0 == key) {
            Some(f) if p.0 > f.1 .0 => f.1 = p,
            Some(_) => {}
            None => firsts.push((key, p)),
        }
    }
    let mut out: Vec<Plan> = firsts.into_iter().map(|f| f.1).collect();
    out.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap());
    out
}

/// seat's chance after it plays the plan on this deal and the quick policy plays on for some turns. A plan that
/// stops being legal is finished by the quick policy.
fn play_out(sample: &State, seat: i64, plan: &[V], main: bool, ends: bool, cfg: &Config, mind: &Mind) -> f64 {
    let mut st = ai::copy_state(sample);
    let turn = st.turn;
    let mut whole = true;
    for act in plan {
        if (main && !turn_open(&st, seat)) || !game::is_legal(&mut st, seat, act) {
            whole = false;
            break;
        }
        game::apply_unchecked(&mut st, seat, act);
        if main {
            settle(&mut st, seat, mind);
        }
    }
    if ends && whole && turn_open(&st, seat) && st.turn == turn {
        game::apply_unchecked(&mut st, seat, &dict! {"kind" => "end_turn"});
    }
    // decisions taken in the opponent's turn look to the start of the seat's own at least
    play_to(&mut st, turn + 1 + cfg.ahead, mind);
    chance(&st, seat, mind)
}

/// What the search made of one candidate: the first action, seat's mean chance after it over the deals it was
/// played out on, and those chances one by one (every candidate met the same deals in the same order).
pub struct Judged {
    pub act: V,
    pub chances: Vec<f64>,
    bonus: f64,
}

impl Judged {
    pub fn mean(&self) -> f64 {
        self.chances.iter().sum::<f64>() / self.chances.len().max(1) as f64
    }
    fn rank(&self) -> f64 {
        self.mean() + self.bonus
    }
}

/// Whether the other candidate trails by more than `sure` standard errors of the gap over the deals both met.
fn behind(top: &Judged, other: &Judged, sure: f64) -> bool {
    let n = top.chances.len() as f64;
    let gaps = || top.chances.iter().zip(other.chances.iter()).map(|(a, b)| a - b);
    let mean = gaps().sum::<f64>() / n;
    let var = gaps().map(|g| (g - mean) * (g - mean)).sum::<f64>() / (n - 1.0).max(1.0);
    // a floor under the error: a few deals that happen to agree prove little
    mean + top.bonus - other.bonus > sure * ((var + 0.0004) / n).sqrt()
}

fn mind_of(cfg: &Config) -> Mind {
    let value = net::net(&cfg.net);
    Mind { value, quick: if cfg.pnet.is_empty() { value } else { net::net(&cfg.pnet) } }
}

/// The game as seat may know it, the rest dealt at random: whatever is worked out on it cannot depend on a card the
/// seat has not seen.
fn seen_by(st: &State, seat: i64) -> State {
    deal(st, seat, true, &mut Rng::new((st.batch as u64) << 8 ^ 0x5ee))
}

/// The candidates of an open decision with more than one answer, best first. `also` is an action to judge whatever
/// the policy thinks of it.
pub fn judge(st: &State, seat: i64, cfg: &Config, also: Option<&V>) -> Vec<Judged> {
    judge_seen(&mut seen_by(st, seat), seat, cfg, also)
}

fn judge_seen(st: &mut State, seat: i64, cfg: &Config, also: Option<&V>) -> Vec<Judged> {
    let acts = net::telling(st, seat);
    let kind = game::pending(st).g("kind").s();
    let mind = mind_of(cfg);
    let mut rng = Rng::new((st.turn as u64) << 32 ^ (st.batch as u64) << 8 ^ seat as u64);
    let main = kind == "main";
    let scores = net::scores(mind.quick, st, seat, &acts);
    let most = scores.iter().cloned().fold(f32::MIN, f32::max);
    let mass: f64 = scores.iter().map(|s| ((s - most) as f64).exp()).sum();
    let prior_of = |a: &V| -> f64 {
        let k = acts.iter().position(|x| x == a);
        k.map_or(-8.0, |k| ((scores[k] - most) as f64 - mass.ln()).max(-8.0))
    };
    let mut by_prior: Vec<usize> = (0..acts.len()).collect();
    by_prior.sort_by(|a, b| scores[*b].partial_cmp(&scores[*a]).unwrap());
    // (actions, whether the turn ends when they are done)
    let mut plans: Vec<(Vec<V>, bool)> = Vec::new();
    let leads = by_prior.iter().filter(|k| scores[**k] > most - cfg.reach);
    if main {
        plans.extend(leads.take(cfg.leads).map(|k| (vec![acts[*k].clone()], false)));
        let mut all: Vec<Plan> = Vec::new();
        for _ in 0..cfg.beams {
            let mut rows = by_first(beam(&deal(st, seat, cfg.trigger, &mut rng), seat, cfg, &mind));
            rows.truncate(cfg.plans);
            all.extend(rows);
        }
        let mut rows = if cfg.beams > 1 { by_first(all) } else { all };
        rows.truncate(cfg.plans);
        plans.extend(rows.into_iter().map(|p| (p.1, true)));
    } else {
        plans.extend(leads.take(cfg.options).map(|k| (vec![acts[*k].clone()], false)));
        if kind == "counter" {
            let lim = ai::no_rush(ai::LIMITS);
            plans.extend(ai::counter_branches(st, seat, &lim, "").into_iter().map(|b| (b.0, false)));
        }
    }
    let first = |p: &[V]| p.first().cloned().unwrap_or(dict! {"kind" => "end_turn"});
    if let Some(a) = also {
        if !plans.iter().any(|p| first(&p.0) == *a) {
            plans.push((vec![a.clone()], false));
        }
    }
    let mut out: Vec<Judged> =
        plans.iter().map(|p| Judged { act: first(&p.0), chances: Vec::new(), bonus: cfg.prior * prior_of(&first(&p.0)) }).collect();
    let deals = if main { cfg.deals } else { cfg.sub_deals };
    let mut alive: Vec<usize> = (0..plans.len()).collect();
    let most = if main { cfg.most } else { cfg.sub_most };
    let mut spent = 0;
    // every candidate still in meets the next deals together; one that is surely behind the leader drops out
    while spent < most.max(deals) && deals > 0 && !alive.iter().all(|k| out[*k].act == out[alive[0]].act) {
        for _ in 0..deals {
            let sample = deal(st, seat, cfg.trigger, &mut rng);
            for k in alive.iter() {
                out[*k].chances.push(play_out(&sample, seat, &plans[*k].0, main, plans[*k].1, cfg, &mind));
            }
        }
        spent += deals;
        if cfg.sure > 0.0 {
            let top = *alive.iter().max_by(|a, b| out[**a].rank().partial_cmp(&out[**b].rank()).unwrap().then(b.cmp(a))).unwrap();
            alive.retain(|k| *k == top || !behind(&out[top], &out[*k], cfg.sure));
        }
    }
    // those played out longest first, then by result
    let mut order: Vec<usize> = (0..out.len()).collect();
    order.sort_by(|a, b| {
        let (x, y) = (&out[*a], &out[*b]);
        y.chances.len().cmp(&x.chances.len()).then(y.rank().partial_cmp(&x.rank()).unwrap()).then(a.cmp(b))
    });
    let mut slots: Vec<Option<Judged>> = out.drain(..).map(Some).collect();
    order.into_iter().map(|k| slots[k].take().unwrap()).collect()
}

/// One legal action for seat, from what seat can see.
pub fn choose(st: &State, seat: i64, cfg: &Config) -> Result<V, String> {
    let st = &mut seen_by(st, seat);
    let mut acts = net::telling(st, seat);
    if acts.is_empty() {
        return Err(format!("seat {seat} has no decision"));
    }
    if acts.len() == 1 {
        return Ok(acts.swap_remove(0));
    }
    let kind = game::pending(st).g("kind").s();
    if kind == "first_player" {
        return ai::ai_choose(st, seat, &ai::LIMITS);
    }
    if cfg.bare || kind == "mulligan" {
        return Ok(net::best_of(mind_of(cfg).quick, st, seat));
    }
    let mut rows = judge_seen(st, seat, cfg, None);
    let pick = if cfg.tidy { tidier(st, seat, &rows) } else { 0 };
    Ok(rows.swap_remove(pick).act)
}

/// The quick policy's favourite of the answers the game itself lists.
pub fn fallback(st: &mut State, seat: i64, cfg: &Config) -> V {
    net::best_of(mind_of(cfg).quick, st, seat)
}

/// Two answers this close over the same deals are the same to the search.
const EVEN: f64 = 0.0005;

/// Between answers the search rates the same, the one a person would expect: a Blocker used against an attack that
/// ends the game, and no DON!! for a card that can do nothing with it this turn. The place of the answer to give.
fn tidier(st: &State, seat: i64, rows: &[Judged]) -> usize {
    let best = &rows[0];
    let even = |r: &Judged| r.chances.len() == best.chances.len() && (r.mean() - best.mean()).abs() <= EVEN;
    let last = || st.p(seat).z(Z_LIFE).is_empty() && *st.battle.g("target") == V::Int(st.p(seat).leader().iid);
    let idle = |r: &Judged| {
        r.act.g("kind").s() == "give_don" && {
            let to = r.act.g("target").i();
            let text = st.p(seat).field().find(|c| c.iid == to).map_or("", |c| info(c.num).record.g("effect").so());
            !text.contains("DON!! x") && !game::attackers(st, seat).iter().any(|a| a.0 == to)
        }
    };
    let better = match best.act.g("kind").s() {
        "no_block" if last() => rows.iter().position(|r| r.act.g("kind").s() == "block" && even(r)),
        "give_don" if idle(best) => rows.iter().position(|r| even(r) && !idle(r)),
        _ => None,
    };
    better.unwrap_or(0)
}
