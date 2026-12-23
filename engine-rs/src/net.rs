//! What a seat sees as numbers, and the small networks that read them: a value (the chance to win) and a policy
//! (which legal action to take). Cards enter by what they are (cost, power, keywords, what their abilities do),
//! never by their number, so a card no training game held is still read. Nothing here looks at the numbers of
//! cards the viewer cannot see. Weights come from engine-rs/train/fit.py; the layout below is the file format.

use crate::ai;
use crate::core::*;
use crate::data::*;
use crate::game;
use crate::state::*;
use crate::value::*;
use std::cell::RefCell;

/// A whole number, or the given one where the value is anything else (an expression, or missing).
trait IntOr {
    fn int_or(&self, other: i64) -> i64;
}

impl IntOr for V {
    fn int_or(&self, other: i64) -> i64 {
        match self {
            V::Int(i) => *i,
            _ => other,
        }
    }
}

pub const N_DYN: usize = 8;
pub const N_SLOT: usize = 7; // pooled slots; slot 7 holds cards only an action points at
pub const N_KIND: usize = 20;
pub const N_ACT: usize = 18;
pub const N_SCALAR: usize = 64;

const OPS: [&str; 34] = [
    "power", "draw", "play", "rest", "to_deck", "discard", "ko", "look", "to_hand", "keyword", "trash", "don_minus", "restrict", "don_add",
    "set_active", "cost", "rest_don", "to_life", "don_give", "bounce", "life_to_hand", "activate_self", "reveal", "mill", "life_trash",
    "life_face", "base_power", "don_return", "choose", "permit", "negate", "delayed", "restrict_player", "play_event",
];
const KEYWORDS: [&str; 6] = ["Blocker", "Rush", "Double Attack", "Banish", "Unblockable", "Rush: Character"];
const GROUPS: usize = 5; // on play or main, activate, other automatic, counter or trigger, costs
pub const N_STATIC: usize = 24 + GROUPS * OPS.len();

fn steps_into(out: &mut [f32], group: usize, steps: &V) {
    let mut all = Vec::new();
    walk_steps(steps, &mut all);
    for step in all {
        if let Some(k) = OPS.iter().position(|o| *o == step.g("op").so()) {
            let size = match OPS[k] {
                "power" => step.g("amount").int_or(1000) as f32 / 2000.0,
                "draw" | "discard" | "mill" | "don_minus" | "don_add" | "rest_don" => step.g("n").int_or(1) as f32 / 2.0,
                _ => 1.0,
            };
            let at = 24 + group * OPS.len() + k;
            out[at] = (out[at] + size).clamp(-3.0, 3.0);
        }
    }
}

/// What a card is, whatever game it is in.
pub fn card_static(num: u16) -> Vec<f32> {
    let c = info(num);
    let mut out = vec![0.0f32; N_STATIC];
    let cat = ["character", "event", "stage", "leader"].iter().position(|x| *x == c.category);
    if let Some(k) = cat {
        out[k] = 1.0;
    }
    out[4] = c.cost.unwrap_or(0) as f32 / 5.0;
    out[5] = c.power.unwrap_or(0) as f32 / 5000.0;
    out[6] = c.counter.unwrap_or(0) as f32 / 1000.0;
    out[7] = c.life.unwrap_or(0) as f32 / 5.0;
    for (k, w) in KEYWORDS.iter().enumerate() {
        out[8 + k] = c.keywords.contains(w) as i32 as f32;
    }
    out[14] = !c.abil[K_TRIGGER].is_empty() as i32 as f32;
    for (k, kind) in [K_AUTO, K_ACTIVATE, K_MAIN, K_COUNTER, K_PERMANENT, K_REPLACEMENT].iter().enumerate() {
        out[15 + k] = !c.abil[*kind].is_empty() as i32 as f32;
    }
    let timed = |t: &str| c.abil[K_AUTO].iter().any(|a| a.timing == t) as i32 as f32;
    out[21] = timed("on_play");
    out[22] = timed("when_attacking");
    out[23] = timed("on_ko");
    for a in c.all.iter() {
        let group = match a.kind {
            "main" => 0,
            "auto" if a.timing == "on_play" => 0,
            "activate" => 1,
            "counter" | "trigger" => 3,
            _ => 2,
        };
        steps_into(&mut out, group, a.v.g("steps"));
        steps_into(&mut out, 2, a.v.g("mods"));
        steps_into(&mut out, 4, a.v.g("cost"));
    }
    out
}

#[derive(Clone, Debug)]
pub struct Seen {
    pub slot: u8,
    pub num: u16, // the DON!! card's number stands for any card the viewer cannot read
    pub iid: i64,
    pub dy: [f32; N_DYN],
}

#[derive(Clone, Debug)]
pub struct Act {
    pub kind: u8,
    pub f: [f32; N_ACT],
    pub src: u8,
    pub tgt: [u8; 3],
}

pub const NONE: u8 = 255;

#[derive(Clone, Debug, Default)]
pub struct Enc {
    pub scalars: Vec<f32>,
    pub cards: Vec<Seen>,
    pub acts: Vec<Act>,
    /// (iid, power) of every Leader and Character
    pub powers: Vec<(i64, i64)>,
}

impl Enc {
    fn at(&self, iid: i64) -> u8 {
        self.cards.iter().position(|c| c.iid == iid).map_or(NONE, |k| k as u8)
    }
    fn power(&self, iid: i64) -> i64 {
        self.powers.iter().find(|p| p.0 == iid).map_or(0, |p| p.1)
    }
}

/// The position as viewer sees it.
pub fn encode(st: &State, viewer: i64) -> Enc {
    let outer = st.memo.live.borrow().is_some();
    if !outer {
        *st.memo.live.borrow_mut() = Some(Pass::default());
    }
    let out = encode_inner(st, viewer);
    if !outer {
        *st.memo.live.borrow_mut() = None;
    }
    out
}

fn encode_inner(st: &State, viewer: i64) -> Enc {
    let powers = powers_all(st);
    let mut cards: Vec<Seen> = Vec::with_capacity(24);
    let mut sc: Vec<f32> = Vec::with_capacity(N_SCALAR);
    let foe = other(viewer);
    let power_of = |iid: i64| powers.iter().find(|p| p.0 == iid).map_or(0, |p| p.1);
    let kw_rows = rows(st, "keyword").next().is_some();
    let kw_mods = !mods_on(st, &["keyword", "negate"], 0).is_empty() || rows(st, "negate").next().is_some();
    for (side, seat) in [(0usize, viewer), (1usize, foe)] {
        let p = st.p(seat);
        let rival = power_of(st.p(other(seat)).leader().iid);
        let mine = st.active == seat;
        let (mut blockers, mut walls, mut threats, mut ready, mut total) = (0, 0, 0, 0, 0i64);
        for (zone, slot) in [(Z_LEADER, 3 + side), (Z_CHARACTERS, side)] {
            for c in p.z(zone).iter() {
                let pw = power_of(c.iid);
                let kws: Vec<Sym> = if kw_rows || kw_mods { keywords_at(st, seat, zone, c, 0) } else { info(c.num).keywords.clone() };
                let blocker = kws.contains(&"Blocker") && zone == Z_CHARACTERS;
                let fresh = zone == Z_CHARACTERS && c.played == st.turn && mine;
                let can = !c.rested && (!fresh || kws.contains(&"Rush")) && st.turns[(seat - 1) as usize] >= if mine { 2 } else { 1 };
                if zone == Z_CHARACTERS {
                    blockers += blocker as i32;
                    walls += (blocker && !c.rested) as i32;
                    threats += (pw >= rival) as i32;
                    total += pw;
                }
                ready += (can && pw >= rival) as i32;
                cards.push(Seen {
                    slot: slot as u8,
                    num: c.num,
                    iid: c.iid,
                    dy: [
                        c.rested as i32 as f32,
                        pw as f32 / 5000.0,
                        c.att.len() as f32 / 3.0,
                        can as i32 as f32,
                        (blocker && !c.rested) as i32 as f32,
                        kws.contains(&"Double Attack") as i32 as f32,
                        ((pw - rival) as f32 / 3000.0).clamp(-2.0, 2.0),
                        fresh as i32 as f32,
                    ],
                });
            }
        }
        for c in p.z(Z_STAGE).iter() {
            cards.push(Seen { slot: 5 + side as u8, num: c.num, iid: c.iid, dy: [c.rested as i32 as f32, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0] });
        }
        let life = p.z(Z_LIFE).len();
        for k in 0..6 {
            sc.push((life == k || (k == 5 && life > 5)) as i32 as f32);
        }
        let lead = p.leader();
        let area = p.z(Z_COST_AREA);
        let active = area.iter().filter(|d| !d.rested).count();
        let given: usize = p.field().map(|c| c.att.len()).sum();
        sc.extend_from_slice(&[
            life as f32 / 5.0,
            p.z(Z_LIFE).iter().filter(|c| c.face_up).count() as f32 / 3.0,
            p.z(Z_HAND).len() as f32 / 6.0,
            (area.len() + given) as f32 / 10.0,
            active as f32 / 10.0,
            p.z(Z_DECK).len() as f32 / 40.0,
            (5.0 - p.z(Z_DECK).len() as f32).max(0.0) / 5.0,
            p.z(Z_CHARACTERS).len() as f32 / 5.0,
            power_of(lead.iid) as f32 / 5000.0,
            lead.rested as i32 as f32,
            blockers as f32 / 2.0,
            walls as f32 / 2.0,
            threats as f32 / 3.0,
            ready as f32 / 3.0,
            total as f32 / 20000.0,
            p.z(Z_TRASH).len() as f32 / 20.0,
        ]);
    }
    let me = st.p(viewer);
    let active = me.z(Z_COST_AREA).iter().filter(|d| !d.rested).count() as i64;
    let (mut counters, mut n_counter, mut events) = (0, 0, 0);
    for c in me.z(Z_HAND).iter() {
        let i = info(c.num);
        let v = i.counter.unwrap_or(0);
        counters += v;
        n_counter += (v > 0) as i32;
        events += !i.abil[K_COUNTER].is_empty() as i32;
        let cost = i.cost.unwrap_or(0);
        cards.push(Seen {
            slot: 2,
            num: c.num,
            iid: c.iid,
            dy: [(cost <= active) as i32 as f32, 0.0, 0.0, 0.0, 0.0, 0.0, (cost <= active + 2) as i32 as f32, 0.0],
        });
    }
    sc.extend_from_slice(&[counters as f32 / 5000.0, n_counter as f32 / 5.0, events as f32 / 3.0]);
    let mine = st.active == viewer;
    sc.extend_from_slice(&[
        st.turn as f32 / 12.0,
        mine as i32 as f32,
        (st.first == viewer) as i32 as f32,
        (st.turn <= 2) as i32 as f32,
        (st.phase == "main") as i32 as f32,
        st.choice.t() as i32 as f32,
    ]);
    let b = &st.battle;
    if b.t() && st.phase != "game_over" {
        let (a, t) = (b.g("attacker").i(), b.g("target").i());
        let gap = power_of(a) - power_of(t);
        let dbl = cards.iter().any(|c| c.iid == a && c.dy[5] > 0.0);
        sc.extend_from_slice(&[
            1.0,
            (b.g("seat").i() == viewer) as i32 as f32,
            (b.g("step").s() == "block") as i32 as f32,
            (b.g("step").s() == "counter") as i32 as f32,
            (gap as f32 / 3000.0).clamp(-3.0, 3.0),
            (gap >= 0) as i32 as f32,
            (t == st.p(viewer).leader().iid || t == st.p(foe).leader().iid) as i32 as f32,
            dbl as i32 as f32,
            (gap.max(-1) + 1000).max(0) as f32 / 3000.0,
        ]);
    } else {
        sc.extend_from_slice(&[0.0; 9]);
    }
    sc.push((st.effects.len() as f32 / 5.0).min(2.0));
    debug_assert!(sc.len() <= N_SCALAR);
    sc.resize(N_SCALAR, 0.0);
    Enc { scalars: sc, cards, acts: Vec::new(), powers }
}

fn point(st: &State, enc: &mut Enc, viewer: i64, iid: i64, open: bool) -> u8 {
    let k = enc.at(iid);
    if k != NONE || enc.cards.len() >= 250 {
        return k;
    }
    let Some(h) = locate(st, iid) else { return NONE };
    // a card outside the pooled slots: from the trash or looked at by an effect, or one the viewer may only point at
    let known = open && h.2.kind == CK_CARD && (h.1 != Z_HAND || h.0 == viewer);
    enc.cards.push(Seen {
        slot: 7,
        num: if known { h.2.num } else { db().don },
        iid,
        dy: [h.2.rested as i32 as f32, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, (h.0 == viewer) as i32 as f32],
    });
    (enc.cards.len() - 1) as u8
}

/// The legal actions of viewer's open decision, beside the position they are taken in.
pub fn encode_acts(st: &State, viewer: i64, enc: &mut Enc, legal: &[V]) {
    let foe = other(viewer);
    let rival = st.p(foe).leader().iid;
    let own_lead = st.p(viewer).leader().iid;
    let active = st.p(viewer).z(Z_COST_AREA).iter().filter(|d| !d.rested).count() as i64;
    let b = &st.battle;
    let (b_att, b_tgt) = if b.t() { (b.g("attacker").i(), b.g("target").i()) } else { (0, 0) };
    let deficit = enc.power(b_att) - enc.power(b_tgt) + 1000 - (enc.power(b_att) - enc.power(b_tgt)).rem_euclid(1000);
    let hand_total: i64 = st.p(viewer).z(Z_HAND).iter().map(|c| info(c.num).counter.unwrap_or(0)).sum();
    let choice = &st.choice;
    let c_src = choice.g("source").int_or(0);
    let hidden = choice.g("hidden").t() || (choice.t() && choice.g("zone").so() == "life" && choice.g("purpose").so() != "target");
    let purpose = choice.g("purpose").so();
    for (idx, a) in legal.iter().enumerate() {
        let mut f = [0.0f32; N_ACT];
        let (mut src, mut tgt) = (NONE, [NONE; 3]);
        let iid = a.g("iid").int_or(0);
        let to = a.g("target").int_or(0);
        f[12] = (idx as f32 / 10.0).min(3.0);
        f[2] = active as f32 / 10.0;
        let mut spend = 0;
        let kind = match a.g("kind").s() {
            "attack" => {
                src = enc.at(iid);
                tgt[0] = enc.at(to);
                let gap = enc.power(iid) - enc.power(to);
                f[0] = (gap as f32 / 3000.0).clamp(-3.0, 3.0);
                f[1] = (gap >= 0) as i32 as f32;
                f[13] = (gap + 1000 * active >= 0) as i32 as f32;
                (to != rival) as u8
            }
            "give_don" => {
                src = enc.at(to);
                let gap = enc.power(to) - enc.power(rival);
                f[0] = (gap as f32 / 3000.0).clamp(-3.0, 3.0);
                f[1] = (gap >= 0) as i32 as f32;
                f[13] = (gap + 1000 * active >= 0) as i32 as f32;
                spend = 1;
                2 + (to != own_lead) as u8
            }
            "play" => {
                src = enc.at(iid);
                let c = locate(st, iid).unwrap().2;
                spend = play_cost(st, viewer, Z_HAND, c);
                match info(c.num).category {
                    "character" => 4,
                    "event" => 5,
                    _ => 6,
                }
            }
            "activate" => {
                src = enc.at(iid);
                for s in ability(a.g("effect").s()).v.g("cost").l() {
                    if s.g("op").so() == "rest_don" {
                        spend += s.g("n").int_or(1);
                    }
                }
                7
            }
            "end_turn" => 8,
            "block" => {
                src = enc.at(iid);
                let gap = enc.power(iid) - enc.power(b_att);
                f[0] = (gap as f32 / 3000.0).clamp(-3.0, 3.0);
                f[1] = (gap > 0) as i32 as f32;
                9
            }
            "no_block" => 10,
            "counter" => {
                src = enc.at(iid);
                let c = locate(st, iid).unwrap().2;
                if to != 0 {
                    let left = deficit - info(c.num).counter.unwrap_or(0);
                    f[7] = (left as f32 / 3000.0).clamp(-2.0, 3.0);
                    f[8] = (left <= 0) as i32 as f32;
                    f[9] = (hand_total >= deficit) as i32 as f32;
                    f[1] = (to == b_tgt) as i32 as f32;
                    tgt[0] = enc.at(to);
                    11
                } else {
                    spend = info(c.num).cost.unwrap_or(0);
                    12
                }
            }
            "no_counter" => {
                f[7] = (deficit as f32 / 3000.0).clamp(-2.0, 3.0);
                f[8] = (deficit <= 0) as i32 as f32;
                f[9] = (hand_total >= deficit) as i32 as f32;
                13
            }
            "choose" => {
                src = point(st, enc, viewer, c_src, true);
                let list = a.g("targets").ints();
                f[4] = list.len() as f32 / 3.0;
                for (k, t) in list.iter().enumerate() {
                    if k < 3 {
                        tgt[k] = point(st, enc, viewer, *t, !hidden);
                    }
                    if let Some(h) = locate(st, *t) {
                        f[if h.0 == viewer { 10 } else { 11 }] += 1.0 / list.len() as f32;
                    }
                }
                14
            }
            "order" => 15,
            "top_bottom" => {
                src = point(st, enc, viewer, c_src, true);
                let top = a.g("top").ints();
                f[4] = top.len() as f32 / 3.0;
                for (k, t) in top.iter().take(3).enumerate() {
                    tgt[k] = point(st, enc, viewer, *t, !hidden);
                }
                16
            }
            "number" => {
                src = point(st, enc, viewer, c_src, true);
                f[6] = a.g("value").int_or(0) as f32 / 5.0;
                17
            }
            "mode" => {
                src = point(st, enc, viewer, c_src, true);
                f[6] = a.g("picks").ints().first().cloned().unwrap_or(0) as f32;
                18
            }
            other => {
                src = point(st, enc, viewer, c_src, true);
                f[5] = (a.g("yes").t() || a.g("use").t()) as i32 as f32;
                f[6] = (other == "trigger") as i32 as f32;
                19
            }
        };
        f[2] = (active - spend) as f32 / 10.0;
        f[3] = spend as f32 / 5.0;
        if choice.t() {
            f[14] = (purpose == "target") as i32 as f32;
            f[15] = (purpose == "discard") as i32 as f32;
            f[16] = purpose.starts_with("don") as i32 as f32;
            f[17] = (choice.g("zone").so() == "deck" || choice.g("zone").so() == "looked") as i32 as f32;
        }
        enc.acts.push(Act { kind, f, src, tgt });
    }
}

// ---------- the networks ----------

struct Dense {
    n_in: usize,
    w: Vec<f32>, // by input: w[i * outputs + j]
    b: Vec<f32>,
}

/// out += the rows of w that x picks out, four at a time
#[inline(always)]
fn mix(out: &mut [f32], w: &[f32], x: &[f32]) {
    let n = out.len();
    let mut at = [0usize; 4];
    let mut k = 0;
    for (i, v) in x.iter().enumerate() {
        if *v != 0.0 {
            at[k] = i;
            k += 1;
            if k == 4 {
                let (a, b, c, d) = (x[at[0]], x[at[1]], x[at[2]], x[at[3]]);
                let (p, q, r, s) = (&w[at[0] * n..][..n], &w[at[1] * n..][..n], &w[at[2] * n..][..n], &w[at[3] * n..][..n]);
                for j in 0..n {
                    out[j] += a * p[j] + b * q[j] + c * r[j] + d * s[j];
                }
                k = 0;
            }
        }
    }
    for i in at.iter().take(k) {
        let (a, p) = (x[*i], &w[*i * n..][..n]);
        for j in 0..n {
            out[j] += a * p[j];
        }
    }
}

#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2,fma")]
unsafe fn mix_wide(out: &mut [f32], w: &[f32], x: &[f32]) {
    mix(out, w, x);
}

#[inline]
fn add(out: &mut [f32], w: &[f32], x: &[f32]) {
    #[cfg(target_arch = "x86_64")]
    if std::arch::is_x86_feature_detected!("avx2") && std::arch::is_x86_feature_detected!("fma") {
        unsafe { mix_wide(out, w, x) };
        return;
    }
    mix(out, w, x);
}

fn plus(out: &mut [f32], x: &[f32]) {
    for (o, v) in out.iter_mut().zip(x.iter()) {
        *o += v;
    }
}

fn relu(x: &mut [f32]) {
    x.iter_mut().for_each(|v| *v = v.max(0.0));
}

impl Dense {
    fn read(at: &mut &[f32], n_in: usize, n_out: usize) -> Dense {
        let (w, rest) = at.split_at(n_in * n_out);
        let (b, rest) = rest.split_at(n_out);
        *at = rest;
        Dense { n_in, w: w.to_vec(), b: b.to_vec() }
    }
    fn run(&self, x: &[f32], cut: bool) -> Vec<f32> {
        debug_assert!(x.len() == self.n_in);
        let mut out = self.b.clone();
        add(&mut out, &self.w, x);
        if cut {
            relu(&mut out);
        }
        out
    }
}

pub struct Net {
    inst: usize,
    hid: usize,
    /// a card's part of its slot's layer (offsets included), worked out once: [slot][card * INST]
    slot_card: Vec<Vec<f32>>,
    slot_dy: Vec<Vec<f32>>,
    t1: Dense,
    t2: Dense,
    value: Dense,
    /// the action layer in its parts: kind (offsets included), features, source and target cards and their state
    act_kind: Vec<f32>,
    act_f: Vec<f32>,
    act_card: [Vec<f32>; 2],
    act_dy: [Vec<f32>; 2],
    ctx: Dense,
    pick: Dense,
}

/// The layer sizes of a file that does not name its own: card numbers, card in a slot, the two trunk layers, the
/// action layer, the layer that reads a card. A file that names them starts with MARK and these six.
const SIZES: [usize; 6] = [24, 32, 256, 64, 64, 64];
const MARK: f32 = 7777.0;
const MAX_INST: usize = 96;
const MAX_HID: usize = 128;

impl Net {
    pub fn load(path: &str) -> Net {
        let bytes = std::fs::read(path).unwrap_or_else(|e| panic!("cannot read {path}: {e}"));
        let all: Vec<f32> = bytes.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect();
        let mut at = &all[..];
        let mut sizes = SIZES;
        if at[0] == MARK {
            sizes.iter_mut().zip(at[1..7].iter()).for_each(|(s, x)| *s = *x as usize);
            at = &at[7..];
        }
        let [emb, inst, t1n, t2n, hid, card_hid] = sizes;
        assert!(inst <= MAX_INST && hid <= MAX_HID, "{path}: layers too wide");
        let act_in = N_KIND + N_ACT + 2 * (emb + N_DYN);
        let c1 = Dense::read(&mut at, N_STATIC, card_hid);
        let c2 = Dense::read(&mut at, card_hid, emb);
        let slots: Vec<Dense> = (0..N_SLOT).map(|_| Dense::read(&mut at, emb + N_DYN, inst)).collect();
        let t1 = Dense::read(&mut at, N_SLOT * inst + N_SCALAR, t1n);
        let t2 = Dense::read(&mut at, t1n, t2n);
        let value = Dense::read(&mut at, t2n, 1);
        let act = Dense::read(&mut at, act_in, hid);
        let ctx = Dense::read(&mut at, t2n, hid);
        let pick = Dense::read(&mut at, hid, 1);
        assert!(at.is_empty(), "{path}: {} numbers too many", at.len());
        let embed: Vec<Vec<f32>> = (0..db().cards.len())
            .map(|k| if k as u16 == db().don { vec![0.0; emb] } else { c2.run(&c1.run(&card_static(k as u16), true), false) })
            .collect();
        let through = |w: &[f32], n: usize, base: &[f32]| -> Vec<f32> {
            let mut out = Vec::with_capacity(embed.len() * n);
            for e in embed.iter() {
                let mut row = base.to_vec();
                add(&mut row, w, e);
                out.extend_from_slice(&row);
            }
            out
        };
        let zero = vec![0.0f32; hid];
        let part = |a: usize, b: usize| act.w[a * hid..b * hid].to_vec();
        let f0 = N_KIND + N_ACT;
        let (s0, t0) = (f0, f0 + emb + N_DYN);
        let act_kind = (0..N_KIND).flat_map(|k| (0..hid).map(|j| act.w[k * hid + j] + act.b[j]).collect::<Vec<f32>>()).collect();
        Net {
            inst,
            hid,
            slot_card: slots.iter().map(|d| through(&d.w[..emb * inst], inst, &d.b)).collect(),
            slot_dy: slots.iter().map(|d| d.w[emb * inst..].to_vec()).collect(),
            t1,
            t2,
            value,
            act_kind,
            act_f: part(N_KIND, f0),
            act_card: [through(&part(s0, s0 + emb), hid, &zero), through(&part(t0, t0 + emb), hid, &zero)],
            act_dy: [part(s0 + emb, t0), part(t0 + emb, act_in)],
            ctx,
            pick,
        }
    }

    pub fn trunk(&self, enc: &Enc) -> Vec<f32> {
        let inst = self.inst;
        let mut room = [0.0f32; N_SLOT * MAX_INST + N_SCALAR];
        let x = &mut room[..N_SLOT * inst + N_SCALAR];
        for c in enc.cards.iter().filter(|c| (c.slot as usize) < N_SLOT) {
            let s = c.slot as usize;
            let mut room = [0.0f32; MAX_INST];
            let h = &mut room[..inst];
            h.copy_from_slice(&self.slot_card[s][c.num as usize * inst..][..inst]);
            add(h, &self.slot_dy[s], &c.dy);
            relu(h);
            plus(&mut x[s * inst..(s + 1) * inst], h);
        }
        x[N_SLOT * inst..].copy_from_slice(&enc.scalars);
        self.t2.run(&self.t1.run(x, true), true)
    }

    /// log-odds that the viewer wins
    pub fn value(&self, trunk: &[f32]) -> f32 {
        self.value.run(trunk, false)[0]
    }

    pub fn logits(&self, trunk: &[f32], enc: &Enc) -> Vec<f32> {
        let hid = self.hid;
        let base = self.ctx.run(trunk, false);
        let mut out = Vec::with_capacity(enc.acts.len());
        for a in enc.acts.iter() {
            let mut room = [0.0f32; MAX_HID];
            let h = &mut room[..hid];
            h.copy_from_slice(&base);
            plus(h, &self.act_kind[a.kind as usize * hid..][..hid]);
            add(h, &self.act_f, &a.f);
            if a.src != NONE {
                let c = &enc.cards[a.src as usize];
                plus(h, &self.act_card[0][c.num as usize * hid..][..hid]);
                add(h, &self.act_dy[0], &c.dy);
            }
            let n = a.tgt.iter().filter(|t| **t != NONE).count();
            if n > 0 {
                let mut room = [0.0f32; MAX_HID];
                let t = &mut room[..hid];
                for k in a.tgt.iter().filter(|k| **k != NONE) {
                    let c = &enc.cards[*k as usize];
                    plus(t, &self.act_card[1][c.num as usize * hid..][..hid]);
                    add(t, &self.act_dy[1], &c.dy);
                }
                h.iter_mut().zip(t.iter()).for_each(|(o, v)| *o += v / n as f32);
            }
            relu(h);
            out.push(self.pick.b[0] + h.iter().zip(self.pick.w.iter()).map(|(a, b)| a * b).sum::<f32>());
        }
        out
    }
}

thread_local! {
    static NETS: RefCell<Vec<(String, &'static Net)>> = const { RefCell::new(Vec::new()) };
}

/// The network in a weights file, read once per thread and kept.
pub fn net(path: &str) -> &'static Net {
    NETS.with(|n| {
        let mut n = n.borrow_mut();
        if let Some(e) = n.iter().find(|e| e.0 == path) {
            return e.1;
        }
        let made: &'static Net = Box::leak(Box::new(Net::load(path)));
        n.push((path.to_string(), made));
        made
    })
}

/// The chance, 0 to 1, that viewer wins.
pub fn win_chance(net: &Net, st: &State, viewer: i64) -> f64 {
    if st.phase == "game_over" {
        return if st.draw { 0.5 } else { (st.winner == viewer) as i32 as f64 };
    }
    let z = net.value(&net.trunk(&encode(st, viewer))) as f64;
    1.0 / (1.0 + (-z).exp())
}

/// The policy's scores for a legal list of the deciding seat.
pub fn scores(net: &Net, st: &State, seat: i64, legal: &[V]) -> Vec<f32> {
    let mut enc = encode(st, seat);
    encode_acts(st, seat, &mut enc, legal);
    net.logits(&net.trunk(&enc), &enc)
}

/// Whether an ability, used now, would leave everything as it is.
fn idle(st: &State, seat: i64, act: &V) -> bool {
    let mut after = ai::copy_state(st);
    game::apply_unchecked(&mut after, seat, act);
    !after.choice.t() && after.phase == st.phase && after.turn == st.turn && ai::position_key_of(st, true) == ai::position_key_of(&after, true)
}

/// The legal answers worth telling apart: one for each copy-for-copy equal card of a hand or another pile, and
/// Counter cards for the attacked card alone, and no ability that would change nothing now (some may be used without
/// end). At least one is always left; what is left out has an equal that is not,
/// or does nothing for the battle.
pub fn telling(st: &mut State, seat: i64) -> Vec<V> {
    let legal = game::legal_actions(st, seat);
    if legal.len() < 2 || (legal.len() == 2 && legal[0].g("kind").s() != "activate") {
        return legal;
    }
    let target = st.battle.g("target").clone();
    let mut seen: Vec<(&str, u16, u8, i64)> = Vec::new();
    let mut out: Vec<V> = Vec::with_capacity(legal.len());
    for a in legal {
        let kind = a.g("kind").s();
        if kind == "activate" && idle(st, seat, &a) {
            continue;
        }
        let iid = match kind {
            "counter" if a.has("target") && *a.g("target") != target => continue,
            "counter" | "play" => a.g("iid").int_or(0),
            "choose" if a.g("targets").l().len() == 1 && !st.choice.g("hidden").t() => a.g("targets").l()[0].int_or(0),
            _ => 0,
        };
        if iid != 0 {
            if let Some(h) = locate(st, iid) {
                if h.2.kind == CK_CARD && matches!(h.1, Z_HAND | Z_DECK | Z_TRASH) && (h.1 != Z_HAND || h.0 == seat) {
                    let key = (kind, h.2.num, h.1, h.0);
                    if seen.contains(&key) {
                        continue;
                    }
                    seen.push(key);
                }
            }
        }
        out.push(a);
    }
    out
}

pub fn best_of(net: &Net, st: &mut State, seat: i64) -> V {
    let mut legal = telling(st, seat);
    if legal.len() == 1 {
        return legal.swap_remove(0);
    }
    let s = scores(net, st, seat, &legal);
    let mut k = 0;
    for i in 1..s.len() {
        if s[i] > s[k] {
            k = i;
        }
    }
    legal.swap_remove(k)
}

/// The place of one draw from the policy's own chances, and the log of the chance it had.
pub fn draw_of(scores: &[f32], heat: f32, roll: f64) -> (usize, f32) {
    let top = scores.iter().cloned().fold(f32::MIN, f32::max);
    let p: Vec<f64> = scores.iter().map(|s| (((s - top) / heat) as f64).exp()).collect();
    let total: f64 = p.iter().sum();
    let mut left = roll * total;
    let mut k = 0;
    while k + 1 < p.len() && left >= p[k] {
        left -= p[k];
        k += 1;
    }
    (k, (p[k] / total).ln() as f32)
}

// ---------- training records ----------

fn put(out: &mut Vec<u8>, x: f32) {
    out.extend_from_slice(&((x * 1000.0).round().clamp(-32000.0, 32000.0) as i16).to_le_bytes());
}

/// One position for fit.py: head (game, viewer, turn, chosen action, counts, result and search value to be filled
/// in), scalars, cards, actions. Returns where the result goes.
pub fn record(out: &mut Vec<u8>, enc: &Enc, game: u32, viewer: i64, turn: i64, chosen: usize, q: f32) -> usize {
    out.extend_from_slice(&game.to_le_bytes());
    out.extend_from_slice(&[viewer as u8, turn.min(255) as u8, enc.cards.len() as u8, enc.acts.len().min(255) as u8, chosen.min(255) as u8, 0]);
    let at = out.len();
    put(out, 0.0);
    put(out, q);
    for x in enc.scalars.iter() {
        put(out, *x);
    }
    for c in enc.cards.iter() {
        out.push(c.slot);
        out.extend_from_slice(&c.num.to_le_bytes());
        for x in c.dy.iter() {
            put(out, *x);
        }
    }
    for a in enc.acts.iter().take(255) {
        out.push(a.kind);
        out.push(a.src);
        out.extend_from_slice(&a.tgt);
        for x in a.f.iter() {
            put(out, *x);
        }
    }
    at
}

pub fn patch(out: &mut [u8], at: usize, x: f32) {
    out[at..at + 2].copy_from_slice(&((x * 1000.0).round() as i16).to_le_bytes());
}

/// card_static of every card as a flat f32 file, for fit.py
pub fn write_statics(path: &str) {
    let mut out: Vec<u8> = Vec::new();
    for k in 0..db().cards.len() {
        for x in card_static(k as u16) {
            out.extend_from_slice(&x.to_le_bytes());
        }
    }
    std::fs::write(path, out).unwrap();
    println!("{} cards of {} numbers, DON!! is {}", db().cards.len(), N_STATIC, db().don);
}
