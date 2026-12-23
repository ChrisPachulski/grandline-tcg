//! The query layer of core.py: lookups, continuous effects, power/cost/keywords, restrictions, selectors,
//! filters, conditions and numbers. Read-only over the state; behaviour follows the Python line by line.

use crate::data::*;
use crate::dict;
use crate::pyrand::PyRandom;
use crate::state::*;
use crate::value::*;

pub const PERM_DEPTH: i64 = 3;
pub const CHOICE_CAP: usize = 256;
pub const HAND_SIZE: usize = 5;
pub const MAX_CHARACTERS: usize = 5;
pub const NO_TRIGGER_PHASES: [&str; 6] = ["setup", "first_player", "start_game", "deal", "mulligan", "game_over"];
pub const NOT_FILTERS: [&str; 12] =
    ["ref", "side", "zone", "up_to", "n", "all", "any_of", "all_of", "up_to_total", "any_number", "distinct_names", "total"];
pub const DON_FILTERS: [&str; 4] = ["rested", "exclude", "other_than_self", "in"];
pub const UNCONDITIONED: [&str; 7] = ["up_to", "n", "all", "up_to_total", "any_number", "side", "zone"];
pub const SECRET_ZONES: [&str; 4] = ["deck", "hand", "life", "looked"];
pub const ANY_SIDE_ZONES: [&str; 9] =
    ["field", "characters", "leader", "stage", "don", "don_field", "don_rested", "don_active", "don_given"];

pub type Hit<'a> = (i64, u8, &'a Card);

pub fn other(seat: i64) -> i64 {
    3 - seat
}

/// The evaluation context of an ability: a frame, a row's stored context, or a card's own (ctx_of).
#[derive(Clone, Debug)]
pub struct Ctx<'a> {
    pub controller: i64,
    pub src: Option<(i64, i64)>,
    pub gone: bool,
    pub vars: &'a V,
    pub last: &'a V,
    pub looked: &'a V,
    pub event: &'a V,
    pub did: &'a V,
    /// could_pay asks: every unseen card may be one that fits
    pub guess: bool,
}

impl<'a> Ctx<'a> {
    pub fn of(seat: i64, obj: &Card) -> Ctx<'static> {
        Ctx { controller: seat, src: Some((obj.iid, obj.oid)), gone: false, vars: NULL, last: NULL, looked: NULL, event: NULL, did: NULL, guess: false }
    }
    pub fn of_event(seat: i64, obj: &Card, event: &'a V) -> Ctx<'a> {
        Ctx { controller: seat, src: Some((obj.iid, obj.oid)), gone: false, vars: NULL, last: NULL, looked: NULL, event, did: NULL, guess: false }
    }
    pub fn from_v(v: &'a V) -> Ctx<'a> {
        let src = v.g("src");
        Ctx {
            controller: v.g("controller").i(),
            src: if src.t() { Some((src.l()[0].i(), src.l()[1].i())) } else { None },
            gone: v.g("gone").t(),
            vars: v.g("vars"),
            last: v.g("last"),
            looked: v.g("looked"),
            event: v.g("event"),
            did: v.g("did"),
            guess: false,
        }
    }
    pub fn with_last(&self, last: &'a V) -> Ctx<'a> {
        let mut c = self.clone();
        c.last = last;
        c
    }
    pub fn guessing(&self) -> Ctx<'a> {
        let mut c = self.clone();
        c.guess = true;
        c
    }
    /// The context's source card, 0 when a delayed effect's source left its area since.
    pub fn src_iid(&self) -> i64 {
        match self.src {
            Some((iid, _)) if !self.gone => iid,
            _ => 0,
        }
    }
}

pub fn ctx_v(seat: i64, iid: i64, oid: i64) -> V {
    dict! {"controller" => seat, "src" => vec![iid, oid], "vars" => V::empty_dict(), "last" => V::empty_dict(),
    "looked" => V::empty_list(), "event" => V::Null, "did" => V::Null}
}

// ---------- lookups ----------

pub fn locate(st: &State, iid: i64) -> Option<Hit<'_>> {
    if iid <= 0 || iid as usize >= st.loc.len() {
        return None;
    }
    let code = st.loc[iid as usize];
    if code == NOWHERE {
        return None;
    }
    let (seat, zone) = ((code >> 4) as i64, code & 15);
    let p = st.p(seat);
    if zone == Z_ATTACHED {
        for carrier in p.field() {
            for don in carrier.att.iter() {
                if don.iid == iid {
                    return Some((seat, Z_ATTACHED, don));
                }
            }
        }
    } else {
        for obj in p.z(zone).iter() {
            if obj.iid == iid {
                return Some((seat, zone, obj));
            }
        }
    }
    panic!("location index out of step for iid {iid}")
}

pub fn find(st: &State, iid: i64) -> Hit<'_> {
    locate(st, iid).unwrap_or_else(|| panic!("KeyError: iid {iid}"))
}

pub fn card_mut(st: &mut State, iid: i64) -> Option<&mut Card> {
    if iid <= 0 || iid as usize >= st.loc.len() {
        return None;
    }
    let code = st.loc[iid as usize];
    if code == NOWHERE {
        return None;
    }
    let (seat, zone) = ((code >> 4) as i64, code & 15);
    let p = st.pm(seat);
    if zone == Z_ATTACHED {
        let (lead, rest) = p.zones.split_at_mut(Z_CHARACTERS as usize);
        return lead[Z_LEADER as usize]
            .iter_mut()
            .chain(rest[0].iter_mut())
            .flat_map(|c| c.att.iter_mut())
            .find(|d| d.iid == iid);
    }
    p.zm(zone).iter_mut().find(|o| o.iid == iid)
}

pub fn alive(st: &State, iid: i64, oid: i64) -> Option<Hit<'_>> {
    locate(st, iid).filter(|h| h.2.oid == oid)
}

pub fn alive_v<'a>(st: &'a State, r: &V) -> Option<Hit<'a>> {
    alive(st, r.l()[0].i(), r.l()[1].i())
}

pub fn category(obj: &Card) -> Sym {
    info(obj.num).category
}

pub fn carrier_of(p: &Player, iid: i64) -> &Card {
    p.field().find(|c| c.att.iter().any(|d| d.iid == iid)).expect("carrier_of: no carrier")
}

pub fn shuffle_deck(st: &mut State, seat: i64) {
    let mut rng = PyRandom::from_str(&format!("{}:{}", st.seed.as_py_str(), st.shuffles));
    rng.shuffle(st.pm(seat).zm(Z_DECK));
    st.shuffles += 1;
}

// ---------- continuous effects and durations ----------

pub fn until_of(st: &State, duration: &str, controller: i64) -> V {
    let (opp, tp) = (other(controller), st.active);
    let me_next = st.turns[(controller - 1) as usize] + 1;
    let opp_next = st.turns[(opp - 1) as usize] + 1;
    match duration {
        "this_battle" => dict! {"at" => "battle"},
        "while_source_on_field" => dict! {"at" => "source"},
        "start_of_your_next_turn" => dict! {"at" => "refresh", "seat" => controller, "n" => me_next},
        "your_next_refresh" => dict! {"at" => "refreshed", "seat" => controller, "n" => me_next},
        "start_of_opponents_next_turn" => dict! {"at" => "refresh", "seat" => opp, "n" => opp_next},
        "opponents_next_refresh" => dict! {"at" => "refreshed", "seat" => opp, "n" => opp_next},
        "end_of_your_next_turn" => dict! {"at" => "end", "stage" => "turn", "seat" => controller, "n" => me_next},
        "end_of_opponents_next_turn" => dict! {"at" => "end", "stage" => "turn", "seat" => opp, "n" => opp_next},
        "end_of_opponents_next_end_phase" => dict! {"at" => "end", "stage" => "end_phase", "seat" => opp, "n" => opp_next},
        // KeyError in Python when tp is 0: the turns table has no seat 0
        _ => dict! {"at" => "end", "stage" => "turn", "seat" => tp, "n" => st.turns[(tp - 1) as usize]},
    }
}

pub fn add_row(st: &mut State, row: V) {
    let mut out = dict! {"id" => st.next_eid};
    for (k, v) in row.d() {
        out.set(k, v.clone());
    }
    st.next_eid += 1;
    st.effects.push(out);
}

pub fn source_on_field(st: &State, r: &V) -> bool {
    matches!(alive_v(st, r), Some(h) if is_field(h.1))
}

pub fn row_live(st: &State, r: &V, kind: &str) -> bool {
    r.g("kind").s() == kind && (r.g("until").g("at").s() != "source" || source_on_field(st, r.g("source")))
}

pub fn rows<'a>(st: &'a State, kind: &'a str) -> impl Iterator<Item = &'a V> + 'a {
    st.effects.iter().filter(move |r| row_live(st, r, kind))
}

fn in_targets(targets: &V, obj: &Card) -> bool {
    targets.l().iter().any(|t| {
        let t = t.l();
        t[0].i() == obj.iid && t[1].i() == obj.oid
    })
}

pub fn row_covers(st: &State, row: &V, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    if let Some(targets) = row.get("targets") {
        return in_targets(targets, obj);
    }
    covers(st, &Ctx::from_v(row.g("ctx")), row.g("filter"), seat, zone, obj, depth)
}

pub fn expire(st: &mut State, at: &str, seat: i64, stage: &str) {
    let mut keep = Vec::with_capacity(st.effects.len());
    for row in st.effects.iter() {
        let u = row.g("until");
        let due = u.g("at").s() == at
            && (at == "battle"
                || (u.g("seat").i() == seat
                    && u.g("n").i() <= st.turns[(seat - 1) as usize]
                    && u.get("stage").map(|s| s.s()).unwrap_or(stage) == stage));
        let gone = row.has("targets") && !row.g("targets").l().iter().any(|t| alive_v(st, t).is_some());
        let dead = u.g("at").s() == "source" && !source_on_field(st, row.g("source"));
        if !(due || gone || dead) {
            keep.push(row.clone());
        }
    }
    st.effects = keep;
}

pub fn fire_delayed(st: &mut State, point: &str, seat: i64) {
    let is_due = |r: &V| r.g("kind").s() == "delayed" && r.g("point").s() == point && (seat == 0 || r.g("seat").i() == seat);
    let due: Vec<V> = st.effects.iter().filter(|r| is_due(r)).cloned().collect();
    if due.is_empty() {
        return;
    }
    // Python drops every row equal to a due one; a due row is equal to itself only (ids differ)
    st.effects.retain(|r| !is_due(r));
    for row in due {
        let oids = row.g("oids").clone();
        let same = |st: &State, v: &V| -> V {
            match v {
                V::List(l) => V::from(
                    l.iter()
                        .filter(|i| match oids.get(&i.i().to_string()) {
                            None => true,
                            Some(oid) => alive(st, i.i(), oid.i()).is_some(),
                        })
                        .cloned()
                        .collect::<Vec<V>>(),
                ),
                other => other.clone(),
            }
        };
        let vars: Vec<(Sym, V)> = row.g("vars").d().iter().map(|(k, v)| (*k, same(st, v))).collect();
        let last: Vec<(Sym, V)> = row.g("last").d().iter().map(|(k, v)| (*k, same(st, v))).collect();
        let controller = row.g("controller").i();
        let qid = st.next_qid;
        st.next_qid += 1;
        let entry = dict! {"qid" => qid, "batch" => st.batch, "seat" => controller, "src" => row.g("source"),
        "ab" => row.g("ab"), "steps" => row.g("steps"), "event" => V::Null, "vars" => vars, "last" => last};
        st.queue[(controller - 1) as usize].push(entry);
    }
}

// ---------- query layer: power, cost, keywords, restrictions ----------

pub fn zone_ok(ab: &Ability, zone: u8) -> bool {
    ab.zone == "any" || ab.zone == zname(zone) || (ab.zone == "field" && is_field(zone))
}

fn live_mods(st: &State, ctx: &Ctx, steps: &'static V, ops: &[&str], depth: i64, out: &mut Vec<&'static V>) {
    for m in steps.l() {
        let op = m.g("op").s();
        if op == "if" {
            let branch = if conds_ok(st, ctx, m.g("cond"), depth) { m.g("then") } else { m.g("else") };
            live_mods(st, ctx, branch, ops, depth, out);
        } else if ops.contains(&op) {
            out.push(m);
        }
    }
}

/// Whether a permanent ability of a card is on: its conditions hold and it is not negated. It does not depend on
/// the card asked about, so inside one pass over an unchanged state the answer is worked out once.
fn ability_on(st: &State, ab: &'static Ability, ctx: &Ctx, s_seat: i64, s_zone: u8, src: &Card, depth: i64) -> bool {
    let key = (ab as *const Ability as usize, src.iid, depth);
    let known = st.memo.live.borrow().as_ref().and_then(|m| m.abilities.iter().find(|e| (e.0, e.1, e.2) == key).map(|e| e.3));
    match known {
        Some(on) => on,
        None => {
            let on = conds_ok(st, ctx, ab.v.g("conditions"), depth + 1) && !negated(st, s_seat, s_zone, src, depth + 1, &[]);
            if let Some(m) = st.memo.live.borrow_mut().as_mut() {
                m.abilities.push((key.0, key.1, key.2, on));
            }
            on
        }
    }
}

/// Whether a modifier that is on reaches obj.
#[inline]
fn mod_covers(st: &State, m: &V, ctx: &Ctx, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    let sd = if m.g("op").s() == "base_power" { PERM_DEPTH - 1 } else { 0 };
    covers(st, ctx, m.g("target"), seat, zone, obj, std::cmp::max(depth + 1, sd))
}

/// (modifier, context) of every valid permanent effect of the given ops: those that cover obj, or with no obj
/// every one that is on, whatever it covers.
fn mods_of(st: &State, ops: &[&str], target: Option<(i64, u8, &Card)>, depth: i64) -> Vec<(&'static V, Ctx<'static>)> {
    let mut out = Vec::new();
    if depth >= PERM_DEPTH {
        return out;
    }
    let srcs = st.srcs();
    let want = mod_mask(ops);
    if srcs.perm_mask & want == 0 {
        return out;
    }
    let in_pass = st.memo.live.borrow().is_some();
    if let (Some((seat, zone, obj)), true) = (target, in_pass) {
        // inside a pass: the modifiers that are on are listed once, each card asked about only sifts that list
        drop(srcs);
        let known = st.memo.live.borrow().as_ref().and_then(|m| m.on.iter().find(|e| e.0 == want && e.1 == depth).map(|e| e.2.clone()));
        let list = match known {
            Some(list) => list,
            None => {
                let list: OnList = std::rc::Rc::new(mods_of(st, ops, None, depth));
                if let Some(m) = st.memo.live.borrow_mut().as_mut() {
                    m.on.push((want, depth, list.clone()));
                }
                list
            }
        };
        for (m, ctx) in list.iter() {
            if mod_covers(st, m, ctx, seat, zone, obj, depth) {
                out.push((*m, ctx.clone()));
            }
        }
        return out;
    }
    let mut found: Vec<&'static V> = Vec::new();
    for s_seat in st.tp_first() {
        let p = st.p(s_seat);
        for (s_zone, idx) in srcs.perm[(s_seat - 1) as usize].iter() {
            let (s_zone, src) = (*s_zone, &p.z(*s_zone)[*idx as usize]);
            for ab in info(src.num).abil[K_PERMANENT].iter() {
                if ab.mmask & want == 0 || !zone_ok(ab, s_zone) {
                    continue;
                }
                let ctx = Ctx::of(s_seat, src);
                if !ability_on(st, ab, &ctx, s_seat, s_zone, src, depth) {
                    continue;
                }
                found.clear();
                cover("ability", ab.id);
                live_mods(st, &ctx, ab.v.g("modifiers"), ops, depth + 1, &mut found);
                for m in found.iter() {
                    if target.is_none_or(|(seat, zone, obj)| mod_covers(st, m, &ctx, seat, zone, obj, depth)) {
                        out.push((*m, ctx.clone()));
                    }
                }
            }
        }
    }
    out
}

pub fn mods(st: &State, ops: &[&str], seat: i64, zone: u8, obj: &Card, depth: i64) -> Vec<(&'static V, Ctx<'static>)> {
    mods_of(st, ops, Some((seat, zone, obj)), depth)
}

pub fn mods_on(st: &State, ops: &[&str], depth: i64) -> Vec<(&'static V, Ctx<'static>)> {
    mods_of(st, ops, None, depth)
}

pub fn negated(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64, timings: &[&str]) -> bool {
    let hits = |neg: &V| !neg.g("timing").t() || timings.contains(&neg.g("timing").s());
    rows(st, "negate").any(|r| hits(r) && row_covers(st, r, seat, zone, obj, depth))
        || mods(st, &["negate"], seat, zone, obj, depth).iter().any(|(m, _)| hits(m))
}

pub fn base_power(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64) -> i64 {
    let mut best: Option<i64> = None;
    for r in rows(st, "base_power") {
        if row_covers(st, r, seat, zone, obj, depth) {
            best = Some(best.map_or(r.g("n").i(), |b| b.max(r.g("n").i())));
        }
    }
    for (m, ctx) in mods(st, &["base_power"], seat, zone, obj, depth) {
        let n = num(st, &ctx, m.g("n"), depth + 1);
        best = Some(best.map_or(n, |b| b.max(n)));
    }
    best.unwrap_or_else(|| info(obj.num).power.unwrap_or(0))
}

pub fn power_at(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64) -> i64 {
    let mut total = base_power(st, seat, zone, obj, depth);
    for r in rows(st, "power") {
        if row_covers(st, r, seat, zone, obj, depth) {
            total += r.g("amount").i();
        }
    }
    for (m, ctx) in mods(st, &["power"], seat, zone, obj, depth) {
        total += num(st, &ctx, m.g("amount"), depth + 1);
    }
    if (zone == Z_LEADER || zone == Z_CHARACTERS) && st.active == seat {
        total += 1000 * obj.att.len() as i64;
    }
    total
}

/// power_at of every Leader and Character in play, in seat order, Leader first: the rows and the permanent effects
/// that are on are gathered once, then each card is asked only whether they reach it.
pub fn powers_all(st: &State) -> Vec<(i64, i64)> {
    let on = mods_on(st, &["power", "base_power"], 0);
    let rows_base: Vec<&V> = rows(st, "base_power").collect();
    let rows_power: Vec<&V> = rows(st, "power").collect();
    let mut out = Vec::new();
    for p in st.players.iter() {
        let seat = p.seat;
        for zone in [Z_LEADER, Z_CHARACTERS] {
            for obj in p.z(zone).iter() {
                let mut best: Option<i64> = None;
                for r in rows_base.iter() {
                    if row_covers(st, r, seat, zone, obj, 0) {
                        best = Some(best.map_or(r.g("n").i(), |b| b.max(r.g("n").i())));
                    }
                }
                for (m, ctx) in on.iter() {
                    if m.g("op").s() == "base_power" && mod_covers(st, m, ctx, seat, zone, obj, 0) {
                        let n = num(st, ctx, m.g("n"), 1);
                        best = Some(best.map_or(n, |b| b.max(n)));
                    }
                }
                let mut total = best.unwrap_or_else(|| info(obj.num).power.unwrap_or(0));
                for r in rows_power.iter() {
                    if row_covers(st, r, seat, zone, obj, 0) {
                        total += r.g("amount").i();
                    }
                }
                for (m, ctx) in on.iter() {
                    if m.g("op").s() == "power" && mod_covers(st, m, ctx, seat, zone, obj, 0) {
                        total += num(st, ctx, m.g("amount"), 1);
                    }
                }
                if st.active == seat {
                    total += 1000 * obj.att.len() as i64;
                }
                out.push((obj.iid, total));
            }
        }
    }
    out
}

pub fn power(st: &State, iid: i64) -> i64 {
    let h = find(st, iid);
    power_at(st, h.0, h.1, h.2, 0)
}

pub fn cost_at(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64) -> i64 {
    let mut best: Option<i64> = None;
    for r in rows(st, "base_cost") {
        if row_covers(st, r, seat, zone, obj, depth) {
            best = Some(best.map_or(r.g("n").i(), |b| b.max(r.g("n").i())));
        }
    }
    for (m, ctx) in mods(st, &["base_cost", "set_cost"], seat, zone, obj, depth) {
        let n = num(st, &ctx, m.g("n"), depth + 1);
        best = Some(best.map_or(n, |b| b.max(n)));
    }
    let mut total = best.unwrap_or_else(|| info(obj.num).cost.unwrap_or(0));
    for r in rows(st, "cost") {
        if row_covers(st, r, seat, zone, obj, depth) {
            total += r.g("amount").i();
        }
    }
    for (m, ctx) in mods(st, &["cost"], seat, zone, obj, depth) {
        total += num(st, &ctx, m.g("amount"), depth + 1);
    }
    total.max(0)
}

pub fn play_cost(st: &State, seat: i64, zone: u8, obj: &Card) -> i64 {
    let mut cuts = 0;
    for r in rows(st, "next_play_cost") {
        if r.g("controller").i() == seat && row_covers(st, r, seat, zone, obj, 0) {
            cuts += r.g("amount").i();
        }
    }
    (cost_at(st, seat, zone, obj, 0) + cuts).max(0)
}

pub fn counter_at(st: &State, seat: i64, obj: &Card, depth: i64) -> i64 {
    let rec = info(obj.num);
    let zone = locate(st, obj.iid).map(|h| h.1).unwrap_or(Z_HAND);
    let mut best = rec.counter.unwrap_or(0);
    for r in rows(st, "counter") {
        if row_covers(st, r, seat, zone, obj, depth) {
            best = best.max(r.g("amount").i());
        }
    }
    for (m, ctx) in mods(st, &["counter"], seat, zone, obj, depth) {
        best = best.max(num(st, &ctx, m.g("amount"), depth + 1));
    }
    if rec.counter.unwrap_or(0) != 0 || rec.category != "character" {
        return best;
    }
    for a in info(st.p(seat).leader().num).abil[K_RULE].iter() {
        for rule in rule_list(&a.v) {
            if rule.g("op").s() == "counter_grant" && rule.g("types").l().iter().any(|t| rec.types.contains(&t.s())) {
                best = best.max(rule.g("amount").i());
            }
        }
    }
    best
}

pub fn has_keyword(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64, kw: &str) -> bool {
    if info(obj.num).keywords.iter().any(|k| *k == kw) && !negated(st, seat, zone, obj, depth, &[]) {
        return true;
    }
    if rows(st, "keyword").any(|r| r.g("keyword").s() == kw && row_covers(st, r, seat, zone, obj, depth)) {
        return true;
    }
    mods(st, &["keyword"], seat, zone, obj, depth).iter().any(|(m, _)| m.g("keyword").s() == kw)
}

/// Current keywords: printed unless negated, plus granted ones.
pub fn keywords_at(st: &State, seat: i64, zone: u8, obj: &Card, depth: i64) -> Vec<Sym> {
    let mut out: Vec<Sym> = Vec::new();
    let printed = &info(obj.num).keywords;
    if !printed.is_empty() && !negated(st, seat, zone, obj, depth, &[]) {
        for k in printed.iter() {
            if !out.contains(k) {
                out.push(k);
            }
        }
    }
    for r in rows(st, "keyword") {
        if row_covers(st, r, seat, zone, obj, depth) && !out.contains(&r.g("keyword").s()) {
            out.push(r.g("keyword").s());
        }
    }
    for (m, _) in mods(st, &["keyword"], seat, zone, obj, depth) {
        if !out.contains(&m.g("keyword").s()) {
            out.push(m.g("keyword").s());
        }
    }
    out
}

pub fn by_character(cause: &V) -> bool {
    cause.g("kind").so() == "effect"
        && (if cause.g("num").t() { info(num_of(cause.g("num").s())).category } else { "don" }) == "character"
        && !cause.g("trigger").t()
}

pub fn cause_ok(spec: &V, seat: i64, cause: &V, process: &str) -> bool {
    let by = spec.g("by");
    if !by.t() {
        return true;
    }
    let kind = cause.g("kind").so();
    let mine = matches!(cause.g("controller"), V::Int(c) if *c == seat);
    let effect = kind == "effect";
    match by.s() {
        "battle" => kind == "battle",
        "effect" => effect,
        "opponent_effect" => effect && !mine,
        "your_effect" => effect && mine,
        "opponent_character_effect" => cause.t() && by_character(cause) && !mine,
        "refresh" => kind == "rule",
        "ko_or_opponent_effect" => process == "ko" || (effect && !mine),
        other => panic!("unknown restriction/replacement 'by' {other}"),
    }
}

#[allow(clippy::too_many_arguments)]
fn limit_ok(st: &State, spec: &V, ctx: &Ctx, seat: i64, zone: u8, obj: &Card, cause: &V, depth: i64) -> bool {
    if !cause_ok(spec, seat, cause, "") {
        return false;
    }
    if spec.g("by_filter").t() && !cause_card_ok(st, ctx, spec.g("by_filter"), cause, depth) {
        return false;
    }
    let battle = &st.battle;
    if spec.has("attackers") && !(battle.t() && spec.g("attackers").has_int(battle.g("attacker").i())) {
        return false;
    }
    if spec.g("while_attacking").t() && !spec.has("attackers") {
        let hit = if battle.t() { locate(st, battle.g("attacker").i()) } else { None };
        match hit {
            Some(h) if covers(st, ctx, spec.g("while_attacking"), h.0, h.1, h.2, depth) => {}
            _ => return false,
        }
    }
    !(spec.g("except").t() && covers(st, ctx, spec.g("except"), seat, zone, obj, depth))
}

pub fn restricted(st: &State, seat: i64, zone: u8, obj: &Card, what: &str, cause: &V, depth: i64) -> bool {
    for r in rows(st, "restrict") {
        if r.g("what").s() == what
            && row_covers(st, r, seat, zone, obj, depth)
            && limit_ok(st, r, &Ctx::from_v(r.g("ctx")), seat, zone, obj, cause, depth)
        {
            return true;
        }
    }
    mods(st, &["restrict"], seat, zone, obj, depth)
        .iter()
        .any(|(m, ctx)| m.g("what").s() == what && limit_ok(st, m, ctx, seat, zone, obj, cause, depth))
}

pub fn barred(st: &State, process: &str, hit: Hit, cause: &V) -> bool {
    let whats: &[&str] = match process {
        "ko" => &["ko", "remove"],
        "remove" => &["remove"],
        "rest" => &["rest"],
        _ => &[],
    };
    whats.iter().any(|what| restricted(st, hit.0, hit.1, hit.2, what, cause, 0))
}

pub fn permitted(st: &State, seat: i64, zone: u8, obj: &Card, what: &str, depth: i64) -> bool {
    if rows(st, "permit").any(|r| r.g("what").s() == what && row_covers(st, r, seat, zone, obj, depth)) {
        return true;
    }
    mods(st, &["permit"], seat, zone, obj, depth).iter().any(|(m, _)| m.g("what").s() == what)
}

pub fn player_restricted(st: &State, seat: i64, what: &str, hit: Option<Hit>, depth: i64) -> bool {
    for r in rows(st, "restrict_player") {
        if r.g("what").s() != what || r.g("seat").i() != seat {
            continue;
        }
        let sel = r.g("filter");
        if !sel.t() {
            return true;
        }
        if let Some(h) = hit {
            if (!sel.has("zone") || area_names(sel.g("zone").s(), sel).contains(&h.1))
                && obj_ok(st, &Ctx::from_v(r.g("ctx")), sel, h.0, h.1, h.2, depth)
            {
                return true;
            }
        }
    }
    false
}

// ---------- selectors ----------

pub fn compare(value: i64, cmp: &str, target: i64, high: i64) -> bool {
    match cmp {
        "<=" => value <= target,
        ">=" => value >= target,
        "==" => value == target,
        "<" => value < target,
        ">" => value > target,
        "between" => target <= value && value <= high,
        other => panic!("unknown comparison {other}"),
    }
}

fn in_range(st: &State, ctx: &Ctx, rng: &V, value: i64, depth: i64) -> bool {
    let r = rng.l();
    compare(value, r[0].s(), num(st, ctx, &r[1], depth), if r.len() > 2 { r[2].i() } else { 0 })
}

pub fn side_seats(st: &State, ctx: &Ctx, side: &V, zone: &str) -> [i64; 2] {
    let me = ctx.controller;
    match side {
        V::Str("you") => [me, 0],
        V::Str("opponent") => [other(me), 0],
        _ => {
            if side.t() || ANY_SIDE_ZONES.contains(&zone) {
                st.tp_first()
            } else {
                [me, 0]
            }
        }
    }
}

#[derive(Clone, Copy)]
pub struct Zl {
    n: usize,
    z: [u8; 11],
}

impl Zl {
    fn of(zs: &[u8]) -> Zl {
        let mut out = Zl { n: zs.len(), z: [0; 11] };
        out.z[..zs.len()].copy_from_slice(zs);
        out
    }
    pub fn contains(&self, z: &u8) -> bool {
        self.z[..self.n].contains(z)
    }
    pub fn iter(&self) -> impl Iterator<Item = u8> + '_ {
        self.z[..self.n].iter().cloned()
    }
}

pub fn area_names(zone: &str, sel: &V) -> Zl {
    match zone {
        "field" => {}
        "characters" => return Zl::of(&[Z_CHARACTERS]),
        "leader" => return Zl::of(&[Z_LEADER]),
        "stage" => return Zl::of(&[Z_STAGE]),
        "hand" => return Zl::of(&[Z_HAND]),
        "trash" => return Zl::of(&[Z_TRASH]),
        "deck" | "deck_top" => return Zl::of(&[Z_DECK]),
        "life" => return Zl::of(&[Z_LIFE]),
        "don" | "don_field" => return Zl::of(&[Z_COST_AREA, Z_ATTACHED]),
        "don_rested" | "don_active" => return Zl::of(&[Z_COST_AREA]),
        "don_given" => return Zl::of(&[Z_ATTACHED]),
        "don_deck" => return Zl::of(&[Z_DON_DECK]),
        "any" => return Zl::of(&[0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]),
        other => panic!("KeyError: zone {other}"),
    }
    if sel.g("cat").t() {
        let mut out = Zl { n: 0, z: [0; 11] };
        for c in sel.g("cat").l() {
            let z = match c.s() {
                "leader" => Z_LEADER,
                "character" => Z_CHARACTERS,
                "stage" => Z_STAGE,
                "don" => Z_COST_AREA,
                "event" => continue,
                other => panic!("KeyError: category {other}"),
            };
            out.z[out.n] = z;
            out.n += 1;
        }
        return out;
    }
    if sel.d().iter().all(|(k, _)| NOT_FILTERS.contains(k) || DON_FILTERS.contains(k)) {
        Zl::of(&[Z_LEADER, Z_CHARACTERS, Z_STAGE, Z_COST_AREA])
    } else {
        Zl::of(&[Z_LEADER, Z_CHARACTERS, Z_STAGE])
    }
}

fn implied_ok(zone: &str, obj: &Card) -> bool {
    match zone {
        "don_rested" => obj.kind != CK_STUB && obj.rested,
        "don_active" => obj.kind != CK_STUB && !obj.rested,
        _ => true,
    }
}

pub fn obj_ok(st: &State, ctx: &Ctx, sel: &V, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    for (key, want) in sel.d() {
        if NOT_FILTERS.contains(key) {
            continue;
        }
        if !filter_ok(key, st, ctx, want, seat, zone, obj, depth) {
            return false;
        }
    }
    true
}

pub fn battle_ids(st: &State) -> (i64, i64) {
    let battle = &st.battle;
    if !battle.t() {
        return (0, 0);
    }
    let att = if alive_v(st, battle.g("att")).is_some() { battle.g("att").l()[0].i() } else { 0 };
    let tgt = if alive_v(st, battle.g("tgt")).is_some() { battle.g("tgt").l()[0].i() } else { 0 };
    (att, tgt)
}

pub fn ref_ids(st: &State, ctx: &Ctx, r: &str) -> Vec<i64> {
    let me = ctx.controller;
    let src = ctx.src_iid();
    cover_str("ref", r);
    let out: Vec<i64> = match r {
        "self" => vec![src],
        "it" => ctx.last.g("it").ints(),
        "rest" => ctx.looked.ints(),
        "revealed" => ctx.last.g("revealed").ints(),
        "paid" => ctx.last.g("paid").ints(),
        "your_leader" | "owner_leader" => vec![st.p(me).leader().iid],
        "opp_leader" => vec![st.p(other(me)).leader().iid],
        "self_and_leader" => vec![src, st.p(me).leader().iid],
        "you_all" => st.p(me).field().map(|c| c.iid).collect(),
        "opp_all" => st.p(other(me)).field().map(|c| c.iid).collect(),
        "battled" | "attacker" | "attack_target" => {
            let (att, tgt) = battle_ids(st);
            match r {
                "attacker" => vec![att],
                "attack_target" => vec![tgt],
                _ => vec![if src != 0 && (src == att || src == tgt) { if src == att { tgt } else { att } } else { 0 }],
            }
        }
        "played" => match ctx.event.get("iid") {
            Some(i) => vec![i.i()],
            None => vec![],
        },
        "chosen" => ctx.vars.g("chosen").ints(),
        other => panic!("KeyError: ref {other}"),
    };
    out.into_iter().filter(|i| *i != 0).collect()
}

/// A card whose face is hidden from the other seat: in a hand, a deck or face-down Life, and not revealed by the
/// effect under way (last: its "last" record).
pub fn unseen(last: &V, zone: u8, obj: &Card) -> bool {
    matches!(zone, Z_DECK | Z_HAND | Z_LIFE) && !obj.face_up && !last.g("revealed").has_int(obj.iid)
}

/// obj_ok for a selector's candidates; under a guess (could_pay) any unseen card may be one that fits.
fn passes(st: &State, ctx: &Ctx, sel: &V, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    (ctx.guess && unseen(ctx.last, zone, obj)) || obj_ok(st, ctx, sel, seat, zone, obj, depth)
}

/// Whether what a selector finds depends on the face of an unseen card, so how many it finds must not show.
/// masked: a filter outside the selector (an op's own, an enclosing union's) reads the card too.
pub fn reads_hidden(st: &State, ctx: &Ctx, sel: &V, default: &str, masked: bool) -> bool {
    if sel.has("ref") {
        return false;
    }
    let parts = parts_of(sel);
    let masked = masked || sel.d().iter().any(|(k, _)| !UNCONDITIONED.contains(k) && *k != "any_of" && *k != "all_of");
    if parts.t() {
        return parts.l().iter().any(|p| reads_hidden(st, ctx, &inherit(sel, p), default, masked));
    }
    let zone = if sel.g("zone").t() { sel.g("zone").s() } else { default };
    if !masked || !SECRET_ZONES.contains(&zone) {
        return false;
    }
    let plain = inherit(sel, NULL);
    candidates(st, ctx, &plain, zone, 0).iter().any(|h| unseen(ctx.last, h.1, h.2))
}

/// Cards of a sealed hand in an order that says nothing about them: a seeded order of the set of cards, whatever
/// order they came to the hand in.
pub fn dealt_blind(st: &State, ids: &[i64]) -> Vec<i64> {
    let mut out = ids.to_vec();
    out.sort();
    PyRandom::from_str(&format!("{}:blind:{}", st.seed.as_py_str(), st.batch)).shuffle(&mut out);
    out
}

fn candidates<'a>(st: &'a State, ctx: &Ctx, sel: &V, default: &str, depth: i64) -> Vec<Hit<'a>> {
    let zone = if sel.g("zone").t() { sel.g("zone").s() } else { default };
    if zone == "looked" || zone == "revealed" {
        let ids = if zone == "looked" { ctx.looked.ints() } else { ctx.last.g("revealed").ints() };
        return ids.iter().filter_map(|i| locate(st, *i)).filter(|h| passes(st, ctx, sel, h.0, h.1, h.2, depth)).collect();
    }
    let mut out = Vec::new();
    let areas = area_names(zone, sel);
    for seat in side_seats(st, ctx, sel.g("side"), zone) {
        if seat == 0 {
            continue;
        }
        let p = st.p(seat);
        for name in areas.iter() {
            if name == Z_ATTACHED {
                for o in p.attached() {
                    if implied_ok(zone, o) && obj_ok(st, ctx, sel, seat, name, o, depth) {
                        out.push((seat, name, o));
                    }
                }
            } else {
                for o in p.z(name).iter() {
                    if implied_ok(zone, o) && passes(st, ctx, sel, seat, name, o, depth) {
                        out.push((seat, name, o));
                    }
                }
            }
        }
    }
    out
}

/// A union part with the outer selector's zone and side unless it names its own.
pub fn inherit(sel: &V, part: &V) -> V {
    let mut out = V::empty_dict();
    for (k, v) in sel.d() {
        if *k == "zone" || *k == "side" {
            out.set(k, v.clone());
        }
    }
    for (k, v) in part.d() {
        out.set(k, v.clone());
    }
    out
}

fn parts_of(sel: &V) -> &V {
    if sel.g("any_of").t() {
        sel.g("any_of")
    } else {
        sel.g("all_of")
    }
}

pub fn matches<'a>(st: &'a State, ctx: &Ctx, sel: &V, default: &str, depth: i64) -> Vec<Hit<'a>> {
    if let Some(r) = sel.get("ref") {
        let seats = if sel.has("side") { side_seats(st, ctx, sel.g("side"), "field") } else { [1, 2] };
        return ref_ids(st, ctx, r.s())
            .iter()
            .filter_map(|i| locate(st, *i))
            .filter(|h| seats.contains(&h.0) && obj_ok(st, ctx, sel, h.0, h.1, h.2, depth))
            .collect();
    }
    let parts = parts_of(sel);
    if parts.t() {
        let mut out: Vec<Hit<'a>> = Vec::new();
        for part in parts.l() {
            for hit in matches(st, ctx, &inherit(sel, part), default, depth) {
                if !out.iter().any(|h| h.2.iid == hit.2.iid) && passes(st, ctx, sel, hit.0, hit.1, hit.2, depth) {
                    out.push(hit);
                }
            }
        }
        return out;
    }
    candidates(st, ctx, sel, default, depth)
}

pub fn covers(st: &State, ctx: &Ctx, sel: &V, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    if let Some(r) = sel.get("ref") {
        let sided = !sel.has("side") || side_seats(st, ctx, sel.g("side"), "field").contains(&seat);
        return sided && ref_ids(st, ctx, r.s()).contains(&obj.iid) && obj_ok(st, ctx, sel, seat, zone, obj, depth);
    }
    let parts = parts_of(sel);
    if parts.t() {
        return parts.l().iter().any(|p| covers(st, ctx, &inherit(sel, p), seat, zone, obj, depth))
            && obj_ok(st, ctx, sel, seat, zone, obj, depth);
    }
    let place = if sel.g("zone").t() { sel.g("zone").s() } else { "field" };
    if place == "looked" || place == "revealed" {
        let ids = if place == "looked" { ctx.looked } else { ctx.last.g("revealed") };
        return ids.has_int(obj.iid) && obj_ok(st, ctx, sel, seat, zone, obj, depth);
    }
    side_seats(st, ctx, sel.g("side"), place).contains(&seat)
        && area_names(place, sel).contains(&zone)
        && implied_ok(place, obj)
        && obj_ok(st, ctx, sel, seat, zone, obj, depth)
}

pub fn quantity(sel: &V, count: i64, secret: bool) -> Option<(i64, i64)> {
    if sel.has("up_to") || sel.has("up_to_total") {
        let n = match sel.get("up_to") {
            Some(v) => v.i(),
            None => sel.gi("up_to_total", 0),
        };
        return Some((0, n.min(count)));
    }
    if sel.g("any_number").t() {
        return Some((0, count));
    }
    if let Some(n) = sel.get("n") {
        let n = n.i().min(count);
        return Some((if secret { 0 } else { n }, n));
    }
    None
}

pub fn set_rule(st: &State, ctx: &Ctx, sel: &V) -> V {
    let total = sel.g("total");
    if !(sel.g("distinct_names").t() || total.t()) {
        return V::Null;
    }
    let total_v = if total.t() {
        let mut t = total.clone();
        t.set("value", num(st, ctx, total.g("value"), 0));
        t
    } else {
        V::Null
    };
    dict! {"distinct" => sel.g("distinct_names").t(), "total" => total_v}
}

pub fn set_ok(st: &State, rule: &V, ids: &[i64]) -> bool {
    if !rule.t() {
        return true;
    }
    let hits: Vec<Hit> = ids.iter().map(|i| find(st, *i)).collect();
    if rule.g("distinct").t() {
        let mut names: Vec<Sym> = Vec::new();
        for h in hits.iter() {
            let n = info(h.2.num).name;
            if !names.contains(&n) {
                names.push(n);
            }
        }
        if names.len() < hits.len() {
            return false;
        }
    }
    let total = rule.g("total");
    if !total.t() {
        return true;
    }
    let cost = total.g("of").s() == "cost";
    let sum: i64 = hits.iter().map(|h| if cost { cost_at(st, h.0, h.1, h.2, 0) } else { power_at(st, h.0, h.1, h.2, 0) }).sum();
    compare(sum, total.g("cmp").s(), total.g("value").i(), 0)
}

pub fn distinct_count(hits: &[Hit], sel: &V) -> i64 {
    if sel.g("distinct_names").t() {
        let mut names: Vec<Sym> = Vec::new();
        for h in hits.iter() {
            let n = info(h.2.num).name;
            if !names.contains(&n) {
                names.push(n);
            }
        }
        names.len() as i64
    } else {
        hits.len() as i64
    }
}

fn is_b(v: &V, x: bool) -> bool {
    matches!(v, V::Bool(b) if *b == x)
}

fn bound_cards<'a>(st: &'a State, ctx: &Ctx, r: &str) -> Vec<&'a Card> {
    ref_ids(st, ctx, r).iter().filter_map(|i| locate(st, *i)).map(|h| h.2).collect()
}

#[allow(clippy::too_many_arguments)]
fn filter_ok(key: &str, st: &State, ctx: &Ctx, want: &V, seat: i64, zone: u8, obj: &Card, depth: i64) -> bool {
    let ci = info(obj.num);
    cover_str("filter", key);
    match key {
        "cat" => want.has_str(ci.category),
        "names" => ci.names.iter().any(|n| want.has_str(n)),
        "not_names" => !ci.names.iter().any(|n| want.has_str(n)),
        "name_contains" => ci.names.iter().any(|n| want.l().iter().any(|w| n.contains(w.s()))),
        "types" => ci.types.iter().any(|t| want.has_str(t)),
        "type_contains" => ci.types.iter().any(|t| want.l().iter().any(|w| t.contains(w.s()))),
        "not_type_contains" => !ci.types.iter().any(|t| want.l().iter().any(|w| t.contains(w.s()))),
        "attribute" | "not_attribute" => {
            let had = ci.attributes.iter().any(|a| want.has_str(a))
                || rows(st, "attribute").any(|r| row_covers(st, r, seat, zone, obj, depth + 1) && want.has_str(r.g("attribute").s()));
            had == (key == "attribute")
        }
        "colors" => ci.colors.iter().any(|c| want.has_str(c)),
        "multicolor" => is_b(want, ci.colors.len() > 1),
        "rested" => obj.kind != CK_STUB && is_b(want, obj.rested),
        "face_up" => is_b(want, obj.kind == CK_CARD && obj.face_up),
        "has_trigger" => is_b(want, !ci.abil[K_TRIGGER].is_empty() || ci.trigger_text),
        "has_counter" => is_b(want, counter_at(st, seat, obj, depth + 1) > 0),
        "vanilla" => is_b(want, !ci.has_text),
        "given" => is_b(want, zone == Z_ATTACHED || !obj.att.is_empty()),
        "other_than_self" => is_b(want, obj.iid != ctx.src_iid()),
        "keyword" => has_keyword(st, seat, zone, obj, depth + 1, want.s()),
        "not_keyword" => !has_keyword(st, seat, zone, obj, depth + 1, want.s()),
        "cost" => in_range(st, ctx, want, cost_at(st, seat, zone, obj, depth + 1), depth),
        "base_cost" => in_range(st, ctx, want, ci.cost.unwrap_or(0), depth),
        "power" => in_range(st, ctx, want, power_at(st, seat, zone, obj, depth + 1), depth),
        "base_power" => in_range(st, ctx, want, base_power(st, seat, zone, obj, depth + 1), depth),
        "counter" => in_range(st, ctx, want, counter_at(st, seat, obj, depth + 1), depth),
        "don_given" => in_range(st, ctx, want, obj.att.len() as i64, depth),
        "in" => ctx.vars.g(want.s()).has_int(obj.iid),
        "exclude" => !ctx.vars.g(want.s()).has_int(obj.iid),
        "without_effect" => !ci.abil[K_AUTO].iter().any(|a| a.timing == want.s() || a.timing_also == want.s()),
        "kept" => match locate(st, ctx.src_iid()) {
            Some(src) => match &src.2.kept {
                Some(k) => in_targets(k.g(want.s()), obj),
                None => false,
            },
            None => false,
        },
        "of" => {
            if zone != Z_ATTACHED {
                return false;
            }
            let carrier = carrier_of(st.p(seat), obj.iid);
            match locate(st, carrier.iid) {
                Some(c) => {
                    let sel = if want.is_str() { dict! {"ref" => want} } else { want.clone() };
                    covers(st, ctx, &sel, c.0, c.1, c.2, depth)
                }
                None => false,
            }
        }
        "same_name_as" => {
            bound_cards(st, ctx, want.s()).iter().any(|c| info(c.num).names.iter().any(|n| ci.names.contains(n)))
        }
        "different_color_from" => {
            let cards = bound_cards(st, ctx, want.s());
            let any = cards.iter().any(|c| !info(c.num).colors.is_empty());
            any && !cards.iter().any(|c| info(c.num).colors.iter().any(|x| ci.colors.contains(x)))
        }
        other => panic!("KeyError: filter {other}"),
    }
}

// ---------- conditions and numbers ----------

pub fn conds_ok(st: &State, ctx: &Ctx, conds: &V, depth: i64) -> bool {
    conds.l().iter().all(|c| cond_ok(st, ctx, c, depth))
}

pub fn num(st: &State, ctx: &Ctx, expr: &V, depth: i64) -> i64 {
    match expr {
        V::Int(i) => return *i,
        V::Bool(b) => return *b as i64,
        _ => {}
    }
    if let Some(var) = expr.get("var") {
        return match ctx.vars.get(var.s()) {
            Some(V::List(l)) => l.len() as i64,
            Some(v) => v.i(),
            None => 0,
        };
    }
    if let Some(mul) = expr.get("mul") {
        let count = expr.g("count");
        let inner = if count.has("var") { num(st, ctx, count, depth) } else { num(st, ctx, &dict! {"count" => count}, depth) };
        return mul.i() * inner.div_euclid(expr.g("per").i());
    }
    if let Some(count) = expr.get("count") {
        return distinct_count(&matches(st, ctx, count, "field", depth), count);
    }
    if let Some(sel) = expr.get("power_of") {
        let hits = matches(st, ctx, sel, "field", depth);
        return match hits.first() {
            Some(h) => {
                if expr.g("base").t() {
                    base_power(st, h.0, h.1, h.2, depth + 1)
                } else {
                    power_at(st, h.0, h.1, h.2, depth + 1)
                }
            }
            None => 0,
        };
    }
    expr.g("sum").l().iter().map(|e| num(st, ctx, e, depth)).sum()
}

pub fn zone_count(st: &State, seat: i64, zone: &str) -> i64 {
    let p = st.p(seat);
    let n = |z: u8| p.z(z).len();
    (match zone {
        "don_rested" => p.z(Z_COST_AREA).iter().filter(|d| d.rested).count(),
        "don_active" => p.z(Z_COST_AREA).iter().filter(|d| !d.rested).count(),
        "deck" => n(Z_DECK),
        "hand" => n(Z_HAND),
        "trash" => n(Z_TRASH),
        "life" => n(Z_LIFE),
        "life+hand" => n(Z_LIFE) + n(Z_HAND),
        "don_field" => n(Z_COST_AREA) + p.attached().count(),
        "don_given" => p.attached().count(),
        "characters" => n(Z_CHARACTERS),
        "field" => n(Z_LEADER) + n(Z_CHARACTERS) + n(Z_STAGE),
        other => panic!("KeyError: count zone {other}"),
    }) as i64
}

fn without(c: &V, keys: &[&str]) -> V {
    V::from(c.d().iter().filter(|(k, _)| !keys.contains(k)).cloned().collect::<Vec<(Sym, V)>>())
}

fn cond_ok(st: &State, ctx: &Ctx, c: &V, depth: i64) -> bool {
    cover("condition", c.g("op").s());
    match c.g("op").s() {
        "leader" => {
            let seat = if c.g("side").so() == "opponent" { other(ctx.controller) } else { ctx.controller };
            obj_ok(st, ctx, &without(c, &["op", "side"]), seat, Z_LEADER, st.p(seat).leader(), depth)
        }
        "count" => {
            let total: i64 = side_seats(st, ctx, c.g("side"), "hand").iter().filter(|s| **s != 0).map(|s| zone_count(st, *s, c.g("zone").s())).sum();
            compare(total, c.g("cmp").s(), c.g("n").i(), 0)
        }
        "exists" => {
            let filter = c.g("filter");
            let mut sel = filter.clone();
            sel.set("side", c.g("side").clone());
            let zone = if c.g("zone").t() {
                c.g("zone").clone()
            } else if filter.g("zone").t() {
                filter.g("zone").clone()
            } else {
                V::Str("field")
            };
            sel.set("zone", zone);
            let hits = matches(st, ctx, &sel, "field", depth);
            let total = if sel.has("total") { set_rule(st, ctx, &dict! {"total" => sel.g("total")}) } else { V::Null };
            compare(distinct_count(&hits, &sel), c.g("cmp").s(), c.g("n").i(), 0)
                && set_ok(st, &total, &hits.iter().map(|h| h.2.iid).collect::<Vec<i64>>())
        }
        "compare" => compare(num(st, ctx, c.g("left"), depth), c.g("cmp").s(), num(st, ctx, c.g("right"), depth), 0),
        "don_attached" => matches!(locate(st, ctx.src_iid()), Some(h) if h.2.att.len() as i64 >= c.g("n").i()),
        "turn_at_least" => st.turns[(ctx.controller - 1) as usize] >= c.g("n").i(),
        "your_turn" => st.active == ctx.controller,
        "opponent_turn" => st.active == other(ctx.controller),
        "self" => {
            let (seat, zone, obj) = match locate(st, ctx.src_iid()) {
                Some(h) => h,
                None => return false,
            };
            (c.g("rested").is_null() || is_b(c.g("rested"), obj.rested))
                && (c.g("played_this_turn").is_null() || is_b(c.g("played_this_turn"), obj.kind == CK_CARD && obj.played == st.turn))
                && (!c.has("power") || in_range(st, ctx, c.g("power"), power_at(st, seat, zone, obj, depth + 1), depth))
                && (!c.has("don_given") || in_range(st, ctx, c.g("don_given"), obj.att.len() as i64, depth))
        }
        "did" => match c.get("value") {
            Some(v) => is_b(v, ctx.did.t()),
            None => ctx.did.t(),
        },
        "matches" => {
            let ids = ref_ids(st, ctx, c.g("ref").s());
            !ids.is_empty()
                && ids.iter().all(|i| matches!(locate(st, *i), Some(h) if obj_ok(st, ctx, c.g("filter"), h.0, h.1, h.2, depth)))
        }
        "only" => {
            let hits = matches(st, ctx, &dict! {"side" => c.g("side"), "cat" => vec![V::Str("character")]}, "field", depth);
            !hits.is_empty() && hits.iter().all(|h| obj_ok(st, ctx, c.g("filter"), h.0, h.1, h.2, depth))
        }
        "battling" => {
            let ids = ref_ids(st, ctx, "battled");
            match ids.first().and_then(|i| locate(st, *i)) {
                Some(h) => obj_ok(st, ctx, c.g("filter"), h.0, h.1, h.2, depth),
                None => false,
            }
        }
        "any" => c.g("of").l().iter().any(|x| cond_ok(st, ctx, x, depth)),
        "not" => !cond_ok(st, ctx, c.g("cond"), depth),
        "history" => {
            let types = timing_types(c.g("event").s());
            let (me, src) = (ctx.controller, ctx.src_iid());
            let stub_card = Card::stub(src, 0, db().don);
            let obj = locate(st, src).map(|h| h.2).unwrap_or(&stub_card);
            let mut event = V::empty_dict();
            for k in ["side", "filter", "by"] {
                if let Some(v) = c.get(k) {
                    event.set(k, v.clone());
                }
            }
            let stub = dict! {"event" => event};
            let mut count = 0;
            if let Some(history) = &st.history {
                for e in history.iter() {
                    if types.contains(&e.g("type").s())
                        && crate::flow::timing_match(c.g("event").s(), st, &stub, me, obj, e)
                        && crate::flow::event_ok(st, &stub, me, obj, e, None)
                        && (!c.g("by_this_card").t() || matches!(e.g("cause").g("source"), V::Int(s) if *s == src))
                    {
                        count += 1;
                    }
                }
            }
            compare(count, if c.has("cmp") { c.g("cmp").s() } else { ">=" }, c.gi("n", 1), 0)
        }
        "once_per_turn_used" => {
            if ctx.src_iid() == 0 {
                return false;
            }
            let (iid, oid) = ctx.src.unwrap();
            match alive(st, iid, oid) {
                Some(h) => h.2.kind == CK_CARD && h.2.opt_get(&format!("{}#{}", h.2.number(), c.g("ability").i())) == Some(st.turn),
                None => false,
            }
        }
        other => panic!("KeyError: condition {other}"),
    }
}

pub fn cause_card_ok(st: &State, ctx: &Ctx, sel: &V, cause: &V, depth: i64) -> bool {
    if !cause.t() || !matches!(cause.g("kind").so(), "effect" | "battle") {
        return false;
    }
    let source = cause.gi("source", 0);
    let stub;
    let hit = match locate(st, source) {
        Some(h) => h,
        None => {
            let n = if cause.g("num").t() { num_of(cause.g("num").s()) } else { db().don };
            stub = Card::stub(source, -1, n);
            (cause.gi("controller", 0), Z_GONE, &stub)
        }
    };
    let sided = !sel.has("side") || side_seats(st, ctx, sel.g("side"), "field").contains(&hit.0);
    sided && obj_ok(st, ctx, sel, hit.0, hit.1, hit.2, depth)
}
