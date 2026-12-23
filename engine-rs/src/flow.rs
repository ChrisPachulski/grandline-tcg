//! Events and the trigger queue, the primitives that change the state, rule processing, effect frames,
//! decisions and damage processing (the second half of core.py).

use crate::core::*;
use crate::data::*;
use crate::dict;
use crate::state::*;
use crate::value::*;

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum R {
    Next,
    Child,
    Frame,
    Wait,
    Stop,
}

#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Rep {
    Go,
    Wait,
    Replaced,
}

#[derive(Clone, Copy, Debug)]
pub struct Obj {
    pub iid: i64,
    pub oid: i64,
    pub num: u16,
}

impl Obj {
    pub fn of(c: &Card) -> Obj {
        Obj { iid: c.iid, oid: c.oid, num: c.num }
    }
}

pub fn rule_cause() -> V {
    dict! {"kind" => "rule"}
}

// ---------- events and the trigger queue ----------

pub fn event_by(by: &str, seat: i64, e: &V) -> bool {
    if let Some(zone) = by.strip_prefix("from_") {
        return e.g("from").so() == zone;
    }
    let cause = e.g("cause");
    let effect = cause.g("kind").so() == "effect";
    let mine = matches!(cause.g("controller"), V::Int(c) if *c == seat);
    match by {
        "effect" | "an effect" => effect,
        "opponent_effect" | "your opponent's effect" => effect && !mine,
        "your_effect" | "your effect" | "you" => effect && mine,
        "character_effect" => by_character(cause),
        "opponent_character_effect" => by_character(cause) && !mine,
        "opponent_effect_or_ko" => (effect && !mine) || e.g("reason").so() == "ko",
        other => panic!("unknown event 'by' {other}"),
    }
}

pub fn event_ok(st: &State, ab: &V, seat: i64, obj: &Card, e: &V, flt: Option<&V>) -> bool {
    let empty = V::Null;
    let flt = match flt {
        Some(f) => f,
        None => ab.get("event").unwrap_or(&empty),
    };
    if let Some(parts) = flt.get("any_of") {
        let mut rest = flt.clone();
        if rest.is_dict() {
            rest.remove("any_of");
        }
        return parts.l().iter().any(|part| event_ok(st, ab, seat, obj, e, Some(&rest.merged(part))));
    }
    if flt.g("by_filter").t() && !cause_card_ok(st, &Ctx::of(seat, obj), flt.g("by_filter"), e.g("cause"), 0) {
        return false;
    }
    if flt.g("target").so() == "self" && !matches!(e.g("iid"), V::Int(i) if *i == obj.iid) {
        return false;
    }
    if let Some(want) = flt.get("attacker") {
        let ok = match e.get("attacker").and_then(|a| locate(st, a.i())) {
            Some(h) => want.is_str() && category(h.2) == want.s(),
            None => false,
        };
        if !ok {
            return false;
        }
    }
    let side = flt.g("side").so();
    let e_seat = matches!(e.g("seat"), V::Int(s) if *s == seat);
    if (side == "you" && !e_seat) || (side == "opponent" && e_seat) {
        return false;
    }
    if flt.has("filter") && e.has("iid") {
        let inner = flt.g("filter").g("side").so();
        match locate(st, e.g("iid").i()) {
            Some(h) if obj_ok(st, &Ctx::of(seat, obj), flt.g("filter"), h.0, h.1, h.2, 0) => {
                if (inner == "you" && h.0 != seat) || (inner == "opponent" && h.0 == seat) {
                    return false;
                }
            }
            _ => return false,
        }
    }
    if flt.g("by").t() && !event_by(flt.g("by").s(), seat, e) {
        return false;
    }
    matches!(ab.g("timing").so(), "life_count_reached" | "deck_reduced_to") || e.gi("count", 1) >= flt.gi("n", 1)
}

pub fn timing_match(name: &str, st: &State, ab: &V, seat: i64, obj: &Card, e: &V) -> bool {
    let ei = |k: &str| e.g(k).i();
    let es = |k: &str| e.g(k).so();
    match name {
        "on_play" | "on_block" | "on_ko" => ei("iid") == obj.iid,
        "played" | "attack_declared" | "blocker_activated" | "blocker_or_event" | "start_of_main" | "rested"
        | "don_returned" | "event_activated" | "trigger_activated" | "life_removed" | "given_don" => true,
        "when_attacking" => ei("attacker") == obj.iid,
        "on_opponent_attack" => ei("seat") != seat,
        "attacks_or_attacked" | "battle_end" => obj.iid == ei("attacker") || obj.iid == ei("target"),
        "ko" => info(num_of(es("num"))).category == "character" || ab.g("event").g("filter").has("cat"),
        "battle_ko" => e.g("cause").g("kind").so() == "battle" && matches!(e.g("by"), V::Int(i) if *i == obj.iid),
        "battles" => ei("battler") == obj.iid,
        "end_of_your_turn" => es("part") == "your" && ei("seat") == seat,
        "end_of_opponents_turn" => es("part") == "opponent" && ei("seat") != seat,
        "start_of_your_turn" | "damage_taken" => ei("seat") == seat,
        "life_to_hand" => es("to") == "hand",
        "attack_damages_life" => matches!(e.g("attacker"), V::Int(i) if *i == obj.iid) && e.g("cause").g("kind").so() == "battle",
        "hand_trashed" => es("from") == "hand" && es("to") == "trash",
        "removed" => {
            matches!(es("from"), "characters" | "stage")
                && !matches!(es("to"), "leader" | "characters" | "stage")
                && !(e.g("cause").d().len() == 1 && e.g("cause").g("kind").so() == "rule")
        }
        "drawn_outside_draw" => es("to") == "hand" && es("reason") == "draw_effect",
        "returned_to_hand" => matches!(es("from"), "characters" | "stage") && es("to") == "hand",
        "deck_reduced_to" => es("from") == "deck" && st.p(ei("seat")).z(Z_DECK).len() as i64 == ab.g("event").gi("n", 0),
        "life_count_reached" => ei("life") == ab.g("event").gi("n", 0),
        "deals_damage" => ei("seat") != seat && matches!(e.g("cause").g("controller"), V::Int(c) if *c == seat),
        "leader_attacks" => ei("attacker") == st.p(seat).leader().iid,
        other => panic!("KeyError: timing {other}"),
    }
}

fn fired_timings(st: &State, ab: &Ability, seat: i64, obj: &Card, e: &V, hit: &[Sym]) -> Vec<Sym> {
    let mut out: Vec<Sym> = hit.iter().filter(|t| timing_match(t, st, &ab.v, seat, obj, e)).cloned().collect();
    out.sort();
    for t in out.iter() {
        cover("timing", t);
    }
    out
}

fn auto_fires(st: &State, ab: &Ability, seat: i64, zone: u8, obj: &Card, e: &V, hit: &[Sym]) -> Option<Vec<Sym>> {
    if e.g("type").s() == "zone_move" && e.g("iid").i() == obj.iid && SECRET_ZONES.contains(&e.g("to").s()) {
        return None;
    }
    let fired = fired_timings(st, ab, seat, obj, e, hit);
    if fired.is_empty() || !event_ok(st, &ab.v, seat, obj, e, None) {
        return None;
    }
    if ab.once_per_turn && obj.opt_get(ab.id) == Some(st.turn) {
        return None;
    }
    if !negated(st, seat, zone, obj, 0, &fired) && conds_ok(st, &Ctx::of_event(seat, obj, e), ab.v.g("conditions"), 0) {
        Some(fired)
    } else {
        None
    }
}

fn queue_triggers(st: &mut State, e: &V) {
    let etype = e.g("type").s();
    let bit = etype_bit(etype);
    if bit == 0 {
        return;
    }
    if bit & st.game_auto_mask == 0 {
        return; // no card of this game listens to such an event, wherever it is
    }
    let mut found: Vec<(i64, V)> = Vec::new();
    {
        let s: &State = st;
        let srcs = s.srcs();
        if srcs.auto_mask & bit == 0 {
            return;
        }
        for seat in s.tp_first() {
            let p = s.p(seat);
            for (zone, idx) in srcs.auto[(seat - 1) as usize].iter() {
                let (zone, obj) = (*zone, &p.z(*zone)[*idx as usize]);
                let ci = info(obj.num);
                if ci.auto_tmask & bit == 0 {
                    continue;
                }
                for ab in ci.abil[K_AUTO].iter() {
                    let mut hit: Vec<Sym> = Vec::new();
                    if ab.tmask & bit != 0 {
                        hit.push(ab.timing);
                    }
                    if ab.tmask_also & bit != 0 && !hit.contains(&ab.timing_also) {
                        hit.push(ab.timing_also);
                    }
                    if hit.is_empty() || !zone_ok(ab, zone) {
                        continue;
                    }
                    if let Some(fired) = auto_fires(s, ab, seat, zone, obj, e, &hit) {
                        let moving = etype == "ko" && matches!(e.g("iid"), V::Int(i) if *i == obj.iid);
                        found.push((
                            seat,
                            dict! {"qid" => 0i64, "batch" => s.batch, "seat" => seat,
                            "src" => vec![obj.iid, obj.oid + moving as i64], "ab" => ab.id, "event" => e.clone(),
                            "timings" => fired.iter().map(|t| V::Str(t)).collect::<Vec<V>>()},
                        ));
                    }
                }
            }
        }
    }
    for (seat, mut entry) in found {
        entry.set("qid", st.next_qid);
        st.next_qid += 1;
        st.queue[(seat - 1) as usize].push(entry);
    }
}

/// True when an event of this type has a reader: the caller's event list, an auto effect now in play, or
/// the turn history. Events nobody reads are not built.
pub fn wants(st: &State, etype: &str) -> bool {
    if st.want_events {
        return true;
    }
    if NO_TRIGGER_PHASES.contains(&st.phase) {
        return false;
    }
    if etype == "start_of_turn" {
        return true;
    }
    let bit = etype_bit(etype);
    bit != 0 && (bit & db().history_mask != 0 || (bit & st.game_auto_mask != 0 && bit & st.srcs().auto_mask != 0))
}

pub fn emit(st: &mut State, ev: &mut Vec<V>, e: V) {
    if !NO_TRIGGER_PHASES.contains(&st.phase) {
        queue_triggers(st, &e);
        // the 'event' hook: this turn's events of the types a history condition reads
        let etype = e.g("type").s();
        if etype == "start_of_turn" {
            st.history = Some(Vec::new());
        } else if db().history_types.contains(&etype) {
            st.history.get_or_insert_with(Vec::new).push(e.clone());
        }
    }
    if st.want_events {
        ev.push(e);
    }
}

fn queue_seat(st: &State) -> i64 {
    let oldest = |s: usize| st.queue[s].iter().map(|e| e.g("batch").i()).min();
    match (oldest(0), oldest(1)) {
        (Some(_), None) => 1,
        (None, Some(_)) => 2,
        (Some(a), Some(b)) => {
            let ka = (a, 1 != st.active);
            let kb = (b, 2 != st.active);
            if kb < ka {
                2
            } else {
                1
            }
        }
        _ => panic!("queue_seat on empty queues"),
    }
}

fn same_effect(a: &V, b: &V) -> bool {
    a.g("ab") == b.g("ab") && a.g("steps") == b.g("steps")
}

pub fn start_next(st: &mut State, ev: &mut Vec<V>) {
    let seat = queue_seat(st);
    let entries = &st.queue[(seat - 1) as usize];
    let batch = entries.iter().map(|e| e.g("batch").i()).min().unwrap();
    let group: Vec<&V> = entries.iter().filter(|e| e.g("batch").i() == batch).collect();
    if group.len() > 1 && !group[0].g("ordered").t() && group.iter().any(|e| !same_effect(group[0], e)) {
        st.choice = dict! {"seat" => seat, "kind" => "order", "purpose" => "effects",
        "ids" => group.iter().map(|e| e.g("qid").clone()).collect::<Vec<V>>(), "frame" => -1i64, "key" => "order"};
        return;
    }
    let first = group[0].clone();
    let at = entries.iter().position(|e| *e == first).unwrap();
    st.queue[(seat - 1) as usize].remove(at);
    activate_entry(st, ev, &first);
}

fn activate_entry(st: &mut State, _ev: &mut Vec<V>, entry: &V) {
    let src = entry.g("src").l();
    let (iid, oid) = (src[0].i(), src[1].i());
    if !entry.g("steps").is_null() {
        let hit = alive(st, iid, oid).map(|h| Obj::of(h.2));
        let obj = hit.unwrap_or_else(|| Obj { iid, oid, num: find(st, iid).2.num });
        let seat = entry.g("seat").i();
        let fi = push_frame(st, seat, obj, None, Some((entry.g("steps").clone(), V::empty_list())), V::Null, false);
        let f = &mut st.frames[fi];
        f.set("vars", entry.g("vars").clone());
        f.set("last", entry.g("last").clone());
        f.set("gone", hit.is_none());
        return;
    }
    let (seat, obj, ab, payable) = {
        let (seat, zone, obj) = match alive(st, iid, oid) {
            Some(h) => h,
            None => return,
        };
        let ab = ability(entry.g("ab").s());
        let timings: Vec<Sym> = entry.g("timings").l().iter().map(|t| t.s()).collect();
        if (ab.once_per_turn && obj.opt_get(ab.id) == Some(st.turn)) || negated(st, seat, zone, obj, 0, &timings) {
            return;
        }
        let ctx = Ctx::of_event(seat, obj, entry.g("event"));
        let payable = crate::ops::can_pay(st, &ctx, ab.v.g("cost"), 0);
        if !payable && !sealed_ask(st, seat, &ctx, ab.v.g("cost")) {
            return;
        }
        (seat, Obj::of(obj), ab, payable)
    };
    let ask = ab.v.g("optional").t() || ab.v.g("cost").t();
    let fi = push_frame(st, seat, obj, Some(ab.id), None, entry.g("event").clone(), ask);
    if !payable {
        st.frames[fi].set("unpayable", true); // sealed: the question is still put, with "no" its only answer
    }
}

fn reorder(st: &mut State, ids: &V) {
    let first = ids.l()[0].i();
    let seat = if st.queue[0].iter().any(|e| e.g("qid").i() == first) { 0 } else { 1 };
    let entries = std::mem::take(&mut st.queue[seat]);
    let mut out: Vec<V> = Vec::new();
    for q in ids.l() {
        let mut e = entries.iter().find(|e| e.g("qid") == q).expect("reorder: unknown qid").clone();
        e.set("ordered", true);
        out.push(e);
    }
    out.extend(entries.into_iter().filter(|e| !ids.l().contains(e.g("qid"))));
    st.queue[seat] = out;
}

// ---------- primitives ----------

fn prevented(st: &State, process: &str, hit: Hit, cause: &V) -> bool {
    let (_, zone, obj) = hit;
    let zones: &[u8] = match process {
        "ko" | "remove" => &[Z_CHARACTERS, Z_STAGE],
        "life_to_hand" => &[Z_LIFE],
        "rest" => &[Z_LEADER, Z_CHARACTERS, Z_STAGE, Z_COST_AREA],
        "damage" => &[Z_LEADER],
        other => panic!("KeyError: process {other}"),
    };
    if !zones.contains(&zone) {
        return true;
    }
    let kind = cause.g("kind").so();
    if process == "remove" && !(kind == "effect" || kind == "battle") {
        return true;
    }
    if process == "rest" && (obj.rested || kind != "effect") {
        return true;
    }
    barred(st, process, hit, cause)
}

pub fn replacements(st: &State, process: &str, hit: Hit, cause: &V) -> Vec<V> {
    cover_str("process", process);
    if prevented(st, process, hit, cause) {
        return Vec::new();
    }
    let (seat, zone, obj) = hit;
    let events: &[&str] = match process {
        "ko" => &["ko", "remove"],
        "remove" => &["remove"],
        "life_to_hand" => &["life_to_hand"],
        "rest" => &["rest"],
        _ => &["damage"],
    };
    let order = st.tp_first();
    let mut out: Vec<V> = Vec::new();
    let last = dict! {"it" => vec![obj.iid]};
    let srcs = st.srcs();
    for s_seat in order {
        let p = st.p(s_seat);
        for (z, idx) in srcs.repl[(s_seat - 1) as usize].iter() {
            let (z, src) = (*z, &p.z(*z)[*idx as usize]);
            for ab in info(src.num).abil[K_REPLACEMENT].iter() {
                let rep = ab.v.g("replaces");
                let ctx = Ctx::of(s_seat, src).with_last(&last);
                if events.contains(&rep.g("event").s())
                    && zone_ok(ab, z)
                    && src.opt_get(ab.id) != Some(st.turn)
                    && !negated(st, s_seat, z, src, 0, &[])
                    && cause_ok(rep, s_seat, cause, process)
                    && covers(st, &ctx, rep.g("target"), seat, zone, obj, 0)
                    && conds_ok(st, &ctx, ab.v.g("conditions"), 0)
                {
                    let able = crate::ops::can_pay(st, &ctx, ab.v.g("steps"), 0);
                    if !able && !(ab.v.g("optional").t() && sealed_ask(st, s_seat, &ctx, ab.v.g("steps"))) {
                        continue;
                    }
                    let mut c = dict! {"key" => intern(&format!("{}@{}", ab.id, src.iid)), "seat" => s_seat,
                    "src" => vec![src.iid, src.oid], "ab" => ab.id, "optional" => ab.v.g("optional").t(),
                    "own" => src.iid == obj.iid};
                    if !able {
                        c.set("unusable", true);
                    }
                    out.push(c);
                }
            }
        }
    }
    drop(srcs);
    for r in rows(st, "replacement") {
        let rep = r.g("replaces");
        let base = Ctx::from_v(r.g("ctx"));
        let ctx = base.with_last(&last);
        let covered = match r.get("targets") {
            Some(t) => t.l().iter().any(|t| t.l()[0].i() == obj.iid && t.l()[1].i() == obj.oid),
            None => covers(st, &ctx, rep.g("target"), seat, zone, obj, 0),
        };
        if events.contains(&rep.g("event").s())
            && cause_ok(rep, r.g("controller").i(), cause, process)
            && covered
        {
            let able = crate::ops::can_pay(st, &ctx, r.g("steps"), 0);
            if !able && !(r.g("optional").t() && sealed_ask(st, r.g("controller").i(), &ctx, r.g("steps"))) {
                continue;
            }
            let mut c = dict! {"key" => intern(&format!("row{}", r.g("id").i())), "seat" => r.g("controller"),
            "src" => r.g("source"), "row" => r.g("id"), "ab" => V::Null, "optional" => r.g("optional"), "own" => false};
            if !able {
                c.set("unusable", true);
            }
            out.push(c);
        }
    }
    let rank = |c: &V| (!c.g("own").t(), order.iter().position(|s| *s == c.g("seat").i()).unwrap());
    out.sort_by_key(rank);
    out
}

/// can_pay as far as anyone can tell: false means that public facts alone rule the cost out.
pub fn could_pay(st: &State, ctx: &Ctx, cost: &V) -> bool {
    crate::ops::can_pay(st, &ctx.guessing(), cost, 0)
}

/// Whether a cost can be paid depends on the face of a card the other seat cannot see.
pub fn cost_reads_hidden(st: &State, ctx: &Ctx, cost: &V) -> bool {
    cost.l().iter().any(|s| {
        let op = s.g("op").s();
        let default = if matches!(op, "play" | "discard" | "reveal") { "hand" } else { "field" };
        s.g("target").is_dict() && reads_hidden(st, ctx, s.g("target"), default, op == "play")
    })
}

/// A sealed seat is still asked about something it cannot carry out (with "no" the only answer) when only cards the
/// other seat cannot see say that it cannot: not asking would tell it so.
pub fn sealed_ask(st: &State, seat: i64, ctx: &Ctx, cost: &V) -> bool {
    st.is_sealed(seat) && could_pay(st, ctx, cost)
}

fn apply_replacement(st: &mut State, ev: &mut Vec<V>, c: &V, process: &str, obj_iid: i64, also: &[i64]) {
    let c_seat = c.g("seat").i();
    let src_iid = c.g("src").l()[0].i();
    let src = match locate(st, src_iid) {
        Some(h) => Obj::of(h.2),
        None => Obj::of(st.p(c_seat).leader()),
    };
    let fi = if c.g("ab").t() {
        push_frame(st, c_seat, src, Some(c.g("ab").s()), None, V::Null, false)
    } else {
        let row = st.effects.iter().find(|r| r.g("id") == c.g("row")).expect("replacement row").clone();
        let fi = push_frame(st, c_seat, src, None, Some((row.g("steps").clone(), V::empty_list())), V::Null, false);
        let vars = row.g("ctx").g("vars");
        st.frames[fi].set("vars", if vars.is_null() { V::empty_dict() } else { vars.clone() });
        fi
    };
    let mut it = vec![obj_iid];
    it.extend_from_slice(also);
    st.frames[fi].gm("last").set("it", it);
    st.frames[fi].set("replacing", true);
    if wants(st, "replacement") {
emit(st, ev, dict! {"type" => "replacement", "seat" => c_seat, "iid" => obj_iid, "process" => intern(process),
    "source" => src_iid, "ability" => c.g("ab"), "also" => also.to_vec()});
}
}

#[allow(clippy::too_many_arguments)]
pub fn replace_step(st: &mut State, ev: &mut Vec<V>, fi: usize, process: &str, hit: (i64, u8, i64), cause: &V, key: &str, others: &[i64]) -> Rep {
    let cands = {
        let obj = find(st, hit.2).2;
        replacements(st, process, (hit.0, hit.1, obj), cause)
    };
    for c in cands {
        if c.g("optional").t() {
            let yes = asked(st, fi, &format!("{}:{}", key, c.g("key").s()), |_| {
                let mut q = dict! {"seat" => c.g("seat"), "kind" => "yes_no", "purpose" => "replacement", "source" => c.g("src").l()[0].clone(),
                "ability" => c.g("ab"), "target" => hit.2, "process" => intern(process)};
                if c.g("unusable").t() {
                    q.set("unusable", true);
                }
                q
            });
            match yes {
                None => return Rep::Wait,
                Some(y) if !y.t() => continue,
                _ => {}
            }
        }
        let also: Vec<i64> = others
            .iter()
            .filter(|i| match locate(st, **i) {
                Some(h) => replacements(st, process, h, cause).iter().any(|x| x.g("key") == c.g("key")),
                None => false,
            })
            .cloned()
            .collect();
        apply_replacement(st, ev, &c, process, hit.2, &also);
        return Rep::Replaced;
    }
    Rep::Go
}

/// A given DON!! (already taken off its carrier) returns to the cost area rested as a new object.
fn detach_to_cost(st: &mut State, ev: &mut Vec<V>, seat: i64, carrier_iid: i64, mut don: Card) {
    let don_iid = don.iid;
    don.oid += 1;
    don.rested = true;
    st.pm(seat).zm(Z_COST_AREA).push(don);
    st.set_loc(don_iid, seat, Z_COST_AREA);
    if wants(st, "don_detach") {
emit(st, ev, dict! {"type" => "don_detach", "seat" => seat, "don" => don_iid, "carrier" => carrier_iid});
}
}

pub fn detach(st: &mut State, ev: &mut Vec<V>, seat: i64, carrier_iid: i64, don_iid: i64) {
    let carrier = card_mut(st, carrier_iid).expect("detach: carrier");
    let at = carrier.att.iter().position(|d| d.iid == don_iid).expect("detach: don");
    let don = carrier.att.remove(at);
    detach_to_cost(st, ev, seat, carrier_iid, don);
}

#[allow(clippy::too_many_arguments)]
pub fn mv(st: &mut State, ev: &mut Vec<V>, iid: i64, dst: u8, reason: &'static str, top: bool, rested: bool, face_up: bool, cause: &V) -> Obj {
    let (seat, src) = {
        let h = find(st, iid);
        (h.0, h.1)
    };
    assert!(src != Z_LEADER, "a Leader never leaves the Leader area");
    let mut obj = {
        let p = st.pm(seat);
        if src == Z_ATTACHED {
            let mut found = None;
            for z in [Z_LEADER, Z_CHARACTERS] {
                for c in p.zm(z).iter_mut() {
                    if let Some(at) = c.att.iter().position(|d| d.iid == iid) {
                        found = Some(c.att.remove(at));
                        break;
                    }
                }
                if found.is_some() {
                    break;
                }
            }
            found.unwrap()
        } else {
            let zone = p.zm(src);
            let at = zone.iter().position(|o| o.iid == iid).unwrap();
            zone.remove(at)
        }
    };
    st.loc[iid as usize] = NOWHERE;
    st.zones_changed();
    for don in std::mem::take(&mut obj.att) {
        detach_to_cost(st, ev, seat, iid, don);
    }
    obj.oid += 1;
    obj.rested = rested;
    if obj.kind != CK_DON {
        obj.played = 0;
        obj.opt.clear();
        obj.face_up = face_up;
        obj.kept = None;
    }
    let out = Obj::of(&obj);
    let number = obj.number();
    if top {
        st.pm(seat).zm(dst).insert(0, obj);
    } else {
        st.pm(seat).zm(dst).push(obj);
    }
    st.set_loc(iid, seat, dst);
    st.zones_changed();
    if wants(st, "zone_move") {
emit(st, ev, dict! {"type" => "zone_move", "seat" => seat, "iid" => iid, "num" => number, "from" => zname(src),
    "to" => zname(dst), "reason" => reason, "cause" => cause});
}
    if src == Z_LIFE && dst != Z_LIFE {
        let life = st.p(seat).z(Z_LIFE).len() as i64;
        if wants(st, "life_lost") {
emit(st, ev, dict! {"type" => "life_lost", "seat" => seat, "iid" => iid, "life" => life, "to" => zname(dst)});
}
    }
    if src == Z_DECK {
        rule_check(st, ev);
    }
    out
}

pub fn draw(st: &mut State, ev: &mut Vec<V>, seat: i64, n: i64, reason: &'static str, cause: &V) -> i64 {
    let mut drawn = 0;
    while drawn < n && !st.p(seat).z(Z_DECK).is_empty() && st.phase != "game_over" {
        let top = st.p(seat).z(Z_DECK)[0].iid;
        mv(st, ev, top, Z_HAND, reason, false, false, false, cause);
        drawn += 1;
    }
    drawn
}

pub fn rest(st: &mut State, ev: &mut Vec<V>, iid: i64, cause: &V) -> bool {
    let seat = {
        let (seat, zone, obj) = find(st, iid);
        if obj.rested || (cause.g("kind").so() == "effect" && restricted(st, seat, zone, obj, "rest", cause, 0)) {
            return false;
        }
        seat
    };
    card_mut(st, iid).unwrap().rested = true;
    if wants(st, "rest") {
emit(st, ev, dict! {"type" => "rest", "seat" => seat, "iid" => iid, "cause" => cause});
}
    true
}

pub fn set_active(st: &mut State, ev: &mut Vec<V>, iid: i64, cause: &V) -> bool {
    let seat = {
        let (seat, zone, obj) = find(st, iid);
        if !obj.rested || restricted(st, seat, zone, obj, "become_active", cause, 0) {
            return false;
        }
        seat
    };
    card_mut(st, iid).unwrap().rested = false;
    if wants(st, "activate") {
emit(st, ev, dict! {"type" => "activate", "seat" => seat, "iid" => iid, "cause" => cause});
}
    true
}

pub fn give_don(st: &mut State, ev: &mut Vec<V>, don_iid: i64, carrier_iid: i64) {
    let (seat, zone) = {
        let h = find(st, don_iid);
        (h.0, h.1)
    };
    let mut don = {
        let p = st.pm(seat);
        if zone == Z_ATTACHED {
            let mut found = None;
            for z in [Z_LEADER, Z_CHARACTERS] {
                for c in p.zm(z).iter_mut() {
                    if let Some(at) = c.att.iter().position(|d| d.iid == don_iid) {
                        found = Some(c.att.remove(at));
                        break;
                    }
                }
                if found.is_some() {
                    break;
                }
            }
            found.unwrap()
        } else {
            let area = p.zm(Z_COST_AREA);
            let at = area.iter().position(|d| d.iid == don_iid).unwrap();
            area.remove(at)
        }
    };
    don.oid += 1;
    card_mut(st, carrier_iid).expect("give_don: carrier").att.push(don);
    st.set_loc(don_iid, seat, Z_ATTACHED);
    if wants(st, "don_attach") {
emit(st, ev, dict! {"type" => "don_attach", "seat" => seat, "don" => don_iid, "target" => carrier_iid, "iid" => carrier_iid});
}
}

pub fn add_don(st: &mut State, ev: &mut Vec<V>, seat: i64, n: i64, rested: bool, reason: &'static str) -> i64 {
    let mut placed = 0;
    while placed < n && !st.p(seat).z(Z_DON_DECK).is_empty() {
        let top = st.p(seat).z(Z_DON_DECK)[0].iid;
        mv(st, ev, top, Z_COST_AREA, reason, false, rested, false, NULL);
        placed += 1;
    }
    placed
}

pub fn return_dons(st: &mut State, ev: &mut Vec<V>, seat: i64, dons: &[i64], cause: &V) {
    for d in dons {
        mv(st, ev, *d, Z_DON_DECK, "don_return", false, false, false, cause);
    }
    if !dons.is_empty() {
        if wants(st, "don_return") {
emit(st, ev, dict! {"type" => "don_return", "seat" => seat, "dons" => dons.to_vec(), "count" => dons.len() as i64, "cause" => cause});
}
    }
}

pub fn ko(st: &mut State, ev: &mut Vec<V>, iid: i64, cause: &V) -> bool {
    let (seat, oid, number) = {
        let hit = find(st, iid);
        if !(hit.1 == Z_CHARACTERS || hit.1 == Z_STAGE) || barred(st, "ko", hit, cause) {
            return false;
        }
        (hit.0, hit.2.oid, hit.2.number())
    };
    if wants(st, "ko") {
emit(st, ev, dict! {"type" => "ko", "seat" => seat, "iid" => iid, "oid" => oid, "num" => number,
    "by" => cause.gi("source", 0), "cause" => cause});
}
    mv(st, ev, iid, Z_TRASH, "ko", false, false, false, cause);
    true
}

#[allow(clippy::too_many_arguments)]
pub fn remove(st: &mut State, ev: &mut Vec<V>, iid: i64, dst: u8, reason: &'static str, cause: &V, top: bool, face_up: bool) -> Option<Obj> {
    {
        let (seat, zone, obj) = find(st, iid);
        if zone == Z_LEADER {
            return None;
        }
        if is_field(zone) && cause.g("kind").so() == "effect" && restricted(st, seat, zone, obj, "remove", cause, 0) {
            return None;
        }
    }
    Some(mv(st, ev, iid, dst, reason, top, false, face_up, cause))
}

fn has_rule(st: &State, seat: i64, name: &str) -> bool {
    let lead = st.p(seat).leader();
    let ab = info(lead.num).abil[K_RULE].iter().find(|a| rule_list(&a.v).iter().any(|r| r.g("fn").so() == name));
    st.rules[(seat - 1) as usize].custom.iter().any(|c| *c == name)
        && match ab {
            Some(a) => conds_ok(st, &Ctx::of(seat, lead), a.v.g("conditions"), 0),
            None => false,
        }
}

pub fn has_custom_rule(st: &State, seat: i64, name: &str) -> bool {
    has_rule(st, seat, name)
}

pub fn play_card(st: &mut State, ev: &mut Vec<V>, fi: usize, iid: i64, rested: bool, by_effect: bool, key: &str) -> R {
    let (seat, src, kind) = {
        let h = find(st, iid);
        (h.0, h.1, category(h.2))
    };
    if kind == "character" && st.p(seat).z(Z_CHARACTERS).len() >= MAX_CHARACTERS {
        if st.want_events && st.is_sealed(seat) && matches!(src, Z_DECK | Z_HAND | Z_LIFE) && !st.frames[fi].g("answers").has(key) {
            // sealed: the card being played is shown before the question; the other seat then knows what is entering
            // while its owner chooses which Character to trash
            ev.push(dict! {"type" => "reveal", "seat" => seat, "iids" => vec![iid]});
        }
        let picked = asked(st, fi, key, |s| {
            dict! {"seat" => seat, "kind" => "choose", "purpose" => "trash_for_sixth", "source" => iid,
            "ability" => s.frames[fi].g("ab"), "min" => 1i64, "max" => 1i64,
            "options" => s.p(seat).z(Z_CHARACTERS).iter().map(|c| c.iid).collect::<Vec<i64>>(), "zone" => "characters"}
        });
        match picked {
            None => return R::Wait,
            Some(p) => {
                mv(st, ev, p.l()[0].i(), Z_TRASH, "rule_trash", false, false, false, &rule_cause());
            }
        }
    }
    if kind == "stage" && !st.p(seat).z(Z_STAGE).is_empty() {
        let old = st.p(seat).z(Z_STAGE)[0].iid;
        mv(st, ev, old, Z_TRASH, "replaced", false, false, false, &rule_cause());
    }
    // the 'play' hooks: a play from hand uses its price cuts; a rule may play Characters rested
    if !by_effect {
        if let Some(h) = locate(st, iid) {
            if h.1 == Z_HAND {
                let used: Vec<V> = rows(st, "next_play_cost")
                    .filter(|r| r.g("controller").i() == seat && row_covers(st, r, h.0, h.1, h.2, 0))
                    .map(|r| r.g("id").clone())
                    .collect();
                if !used.is_empty() {
                    st.effects.retain(|r| !used.contains(r.g("id")));
                }
            }
        }
    }
    let rested = rested || (kind == "character" && has_rule(st, seat, "play_characters_rested"));
    // read before the move: a play of the deck's last card ends the game and clears the frames
    let cause = if by_effect { cause_of(&st.frames[fi]) } else { V::Null };
    let new = mv(st, ev, iid, if kind == "stage" { Z_STAGE } else { Z_CHARACTERS }, "play", false, rested, false, NULL);
    card_mut(st, iid).unwrap().played = st.turn;
    if wants(st, "play") {
emit(st, ev, dict! {"type" => "play", "seat" => seat, "iid" => iid, "num" => info(new.num).number, "from" => zname(src),
    "by_effect" => by_effect, "cause" => cause});
}
    R::Next
}

// ---------- rule processing ----------

pub fn end_game(st: &mut State, ev: &mut Vec<V>, winner: i64, reason: &'static str) {
    st.winner = winner;
    st.draw = winner == 0;
    st.reason = reason;
    st.phase = "game_over";
    st.battle = V::Null;
    st.choice = V::Null;
    st.frames = Vec::new();
    st.queue = [Vec::new(), Vec::new()];
    if st.want_events {
ev.push(dict! {"type" => "game_over", "winner" => winner, "loser" => if winner != 0 { other(winner) } else { 0 },
    "reason" => reason, "draw" => winner == 0});
}
}

pub fn rule_check(st: &mut State, ev: &mut Vec<V>) {
    if NO_TRIGGER_PHASES.contains(&st.phase) {
        return;
    }
    let mut lost = st.lost.clone();
    let mut won: Vec<i64> = Vec::new();
    for k in 0..2 {
        let seat = st.players[k].seat;
        if !st.players[k].z(Z_DECK).is_empty() {
            continue;
        }
        match st.rules[k].deck_out {
            "lose" => {
                if !lost.iter().any(|e| e.0 == seat) {
                    lost.push((seat, "deck_out"));
                }
            }
            "win" => won.push(seat),
            _ => {
                if !st.deck_out_end.iter().any(|e| e.0 == seat) {
                    st.deck_out_end.push((seat, st.turn));
                }
            }
        }
    }
    if !won.is_empty() {
        end_game(st, ev, if won.len() == 1 { won[0] } else { 0 }, "deck_out_win");
    } else if lost.len() == 2 {
        end_game(st, ev, 0, "draw");
    } else if let Some((seat, reason)) = lost.first() {
        end_game(st, ev, other(*seat), reason);
    }
}

// ---------- effect frames, costs and decisions ----------

pub fn push_frame(st: &mut State, seat: i64, src: Obj, ab: Option<Sym>, inline: Option<(V, V)>, event: V, ask: bool) -> usize {
    let inline_v = match inline {
        Some((steps, cost)) => dict! {"cost" => cost, "steps" => steps},
        None => V::Null,
    };
    if let Some(id) = ab {
        cover("ability", id);
    }
    let f = dict! {"src" => vec![src.iid, src.oid], "num" => info(src.num).number, "ab" => V::from(ab), "controller" => seat,
    "phase" => "start", "inline" => inline_v, "stack" => V::empty_list(), "vars" => V::empty_dict(),
    "last" => dict!{"it" => V::empty_list(), "revealed" => V::empty_list(), "paid" => V::empty_list()},
    "looked" => V::empty_list(), "answers" => V::empty_dict(), "did" => V::Null, "acted" => 0i64, "event" => event,
    "ask" => ask, "failed" => false};
    st.frames.push(f);
    st.frames.len() - 1
}

/// The record a cursor walks: the cursor's or the frame's ability, or the frame's inline steps.
fn root(f: &V, cur: &V) -> V {
    let ab = if cur.g("ab").t() { cur.g("ab") } else { f.g("ab") };
    if ab.t() {
        ability(ab.s()).v.clone()
    } else {
        f.g("inline").clone()
    }
}

fn steps_at(f: &V, cur: &V) -> V {
    let mut node = root(f, cur);
    for key in cur.g("at").l() {
        node = match key {
            V::Str(k) => node.get(k).unwrap_or_else(|| panic!("KeyError: step path {k}")).clone(),
            V::Int(i) => node.l()[*i as usize].clone(),
            other => panic!("bad step path {:?}", other),
        };
    }
    node
}

/// Advance the current cursor and run a nested step list next.
pub fn child(f: &mut V, steps_path: Vec<V>, ab: Option<V>) {
    let stack = f.gm("stack").lm();
    let cur = stack.last_mut().unwrap();
    let i = cur.g("i").i();
    cur.set("i", i + 1);
    let cur_ab = cur.g("ab").clone();
    let ab = match ab {
        Some(a) if a.t() => a,
        _ => cur_ab,
    };
    stack.push(dict! {"ab" => ab, "at" => steps_path, "i" => 0i64});
}

/// Path of the step the current cursor points at.
pub fn here(f: &V) -> Vec<V> {
    let cur = f.g("stack").l().last().unwrap();
    let mut out = cur.g("at").l().to_vec();
    out.push(cur.g("i").clone());
    out
}

pub fn bump_cursor(f: &mut V) {
    let cur = f.gm("stack").lm().last_mut().unwrap();
    let i = cur.g("i").i();
    cur.set("i", i + 1);
}

fn end_frame(st: &mut State, ev: &mut Vec<V>, fi: usize) {
    let f = st.frames.remove(fi);
    let src = f.g("src").l()[0].i();
    if let Some(h) = locate(st, src) {
        if h.1 == Z_RESOLVING {
            mv(st, ev, src, Z_TRASH, "trigger", false, false, false, NULL);
        }
    }
    if f.g("ab").t() {
        if st.want_events {
ev.push(dict! {"type" => "effect", "iid" => src, "num" => f.g("num"), "ability" => f.g("ab"), "what" => "end", "target" => V::Null});
}
    }
}

fn next_part(st: &mut State, ev: &mut Vec<V>, fi: usize) {
    let (rec, phase, ask, src, ab, controller) = {
        let f = &st.frames[fi];
        (root(f, NULL), f.g("phase").s(), f.g("ask").t(), f.g("src").l()[0].i(), f.g("ab").clone(), f.g("controller").i())
    };
    if phase == "start" {
        if ask {
            let purpose = if rec.g("cost").t() { "optional_cost" } else { "optional_effect" };
            let (unpayable, extra) = (st.frames[fi].g("unpayable").t(), st.frames[fi].g("extra").t());
            let yes = asked(st, fi, "use", |_| {
                let mut q = dict! {"seat" => controller, "kind" => "yes_no", "purpose" => purpose, "source" => src, "ability" => &ab};
                if unpayable {
                    q.set("unusable", true);
                }
                if extra {
                    q.set("extra", true);
                }
                q
            });
            match yes {
                None => return,
                Some(y) if !y.t() => {
                    end_frame(st, ev, fi);
                    return;
                }
                _ => {}
            }
            st.frames[fi].set("did", true);
        }
        st.frames[fi].set("answers", V::empty_dict());
        let hit = locate(st, src).map(|h| (h.0, h.1));
        if ab.t() && rec.g("once_per_turn").t() && hit.is_some() {
            let turn = st.turn;
            card_mut(st, src).unwrap().opt_set(ab.s(), turn);
        }
        if ab.t() {
            let number = st.frames[fi].g("num").clone();
            if st.want_events {
ev.push(dict! {"type" => "effect", "iid" => src, "num" => number, "ability" => &ab, "what" => "start", "target" => V::Null});
}
        }
        if let (true, Some((h_seat, Z_HAND))) = (ab.t(), hit) {
            if wants(st, "reveal") {
emit(st, ev, dict! {"type" => "reveal", "seat" => h_seat, "iids" => vec![src]});
}
        }
        let f = &mut st.frames[fi];
        f.set("phase", "cost");
        if rec.g("cost").t() {
            f.set("stack", vec![dict! {"at" => vec![V::Str("cost")], "i" => 0i64}]);
        }
        return;
    }
    let f = &mut st.frames[fi];
    if phase == "cost" && !f.g("failed").t() && !f.g("short").t() {
        f.set("phase", "steps");
        f.set("stack", vec![dict! {"at" => vec![V::Str("steps")], "i" => 0i64}]);
        return;
    }
    end_frame(st, ev, fi);
}

pub fn run_frames(st: &mut State, ev: &mut Vec<V>) {
    while !st.frames.is_empty() && !st.choice.t() && st.phase != "game_over" {
        let fi = st.frames.len() - 1;
        let depth = st.frames[fi].g("stack").l().len();
        if depth == 0 {
            next_part(st, ev, fi);
            continue;
        }
        let ci = depth - 1;
        let (steps, i, bind) = {
            let f = &st.frames[fi];
            let cur = &f.g("stack").l()[ci];
            (steps_at(f, cur), cur.g("i").i(), cur.get("bind").cloned())
        };
        if i as usize >= steps.l().len() {
            st.frames[fi].gm("stack").lm().pop();
            continue;
        }
        if let (0, Some(b)) = (i, bind) {
            let f = &mut st.frames[fi];
            for (k, v) in b.g("vars").d() {
                f.gm("vars").set(k, v.clone());
            }
            f.gm("last").set("it", b.g("it").clone());
        }
        st.batch += 1;
        let step = steps.l()[i as usize].clone();
        let result = crate::ops::run_op(st, ev, fi, &step);
        if fi >= st.frames.len() {
            continue; // the game ended inside the step: its frame is gone
        }
        let f = &mut st.frames[fi];
        if result == R::Next {
            let cur = &mut f.gm("stack").lm()[ci];
            let i = cur.g("i").i();
            cur.set("i", i + 1);
        }
        if result == R::Next || result == R::Child {
            f.set("answers", V::empty_dict());
        } else if result == R::Stop {
            let failed = f.g("failed").t() || f.g("phase").s() == "cost";
            f.set("failed", failed);
            f.set("stack", V::empty_list());
        }
    }
}

/// The stored answer to key, or None after opening the decision; the step re-runs once it is answered.
pub fn asked(st: &mut State, fi: usize, key: &str, choice: impl FnOnce(&State) -> V) -> Option<V> {
    if let Some(a) = st.frames[fi].g("answers").get(key) {
        return Some(a.clone());
    }
    let mut c = choice(st);
    c.set("frame", st.frames.len() as i64 - 1);
    c.set("key", key_sym(key));
    st.choice = c;
    None
}

/// The shared copy of an answer key; the everyday keys skip the intern table.
pub fn key_sym(key: &str) -> Sym {
    match key {
        "t" => "t",
        "use" => "use",
        "may" => "may",
        "n" => "n",
        "to" => "to",
        "sixth" => "sixth",
        "rep" => "rep",
        "rep0" => "rep0",
        "dmg0" => "dmg0",
        "hit0" => "hit0",
        "trigger0" => "trigger0",
        _ => intern(key),
    }
}

pub fn set_short(st: &mut State, fi: usize, x: bool) {
    let f = &mut st.frames[fi];
    let v = f.g("short").t() || x;
    f.set("short", v);
}

pub type Fit<'f> = &'f dyn Fn(&State, &Hit) -> bool;

#[allow(clippy::too_many_arguments)]
pub fn pick(st: &mut State, fi: usize, sel: &V, key: &str, default: &str, purpose: &'static str, chooser: i64, fit: Option<Fit>) -> Option<Vec<i64>> {
    pick_masked(st, fi, sel, key, default, purpose, chooser, fit, false)
}

/// pick; masked: fit reads the face of a card (its category, a rule on it), not only where it is.
#[allow(clippy::too_many_arguments)]
pub fn pick_masked(st: &mut State, fi: usize, sel: &V, key: &str, default: &str, purpose: &'static str, chooser: i64, fit: Option<Fit>, masked: bool) -> Option<Vec<i64>> {
    if let Some(a) = st.frames[fi].g("answers").get(key) {
        return Some(a.ints());
    }
    if sel.has("all_of") {
        let mut out: Vec<i64> = Vec::new();
        let whole = masked || sel.d().iter().any(|(k, _)| !UNCONDITIONED.contains(k) && *k != "all_of");
        for (k, part) in sel.g("all_of").l().iter().enumerate() {
            let taken = out.clone();
            let inner = |s: &State, h: &Hit| -> bool {
                !taken.contains(&h.2.iid)
                    && fit.map_or(true, |f| f(s, h))
                    && obj_ok(s, &Ctx::from_v(&s.frames[fi]), sel, h.0, h.1, h.2, 0)
            };
            let got = pick_masked(st, fi, &inherit(sel, part), &format!("{key}.{k}"), default, purpose, chooser, Some(&inner), whole)?;
            out.extend(got);
        }
        return Some(out);
    }
    let zone_name = if sel.g("zone").t() { sel.g("zone").s() } else { intern(default) };
    let (ids, rule, want, phase, replacing, controller, src, ab) = {
        let f = &st.frames[fi];
        let ctx = Ctx::from_v(f);
        let found: Vec<Hit> = matches(st, &ctx, sel, default, 0).into_iter().filter(|h| fit.map_or(true, |f| f(st, h))).collect();
        let asker = if chooser != 0 { chooser } else { f.g("controller").i() };
        let blind = !sel.has("ref") && found.iter().any(|h| h.1 == Z_HAND && h.0 != asker && st.is_sealed(h.0));
        let mut ids: Vec<i64> = found.iter().map(|h| h.2.iid).collect();
        if blind {
            ids = dealt_blind(st, &ids); // picked blind from a sealed hand
        }
        let want = if sel.has("ref") { ref_ids(st, &ctx, sel.g("ref").s()).len() as i64 } else { sel.gi("n", 0) };
        (ids, set_rule(st, &ctx, sel), want, f.g("phase").s(), f.g("replacing").t(), f.g("controller").i(), f.g("src").l()[0].i(), f.g("ab").clone())
    };
    let secret = !sel.has("ref") && SECRET_ZONES.contains(&zone_name) && sel.d().iter().any(|(k, _)| !UNCONDITIONED.contains(k));
    let n = ids.len() as i64;
    let span = quantity(sel, n, secret);
    let (mut low, high) = match span {
        Some(s) if !sel.has("ref") => s,
        _ => (n, n),
    };
    if replacing && sel.has("n") {
        low = high;
    }
    if phase == "cost" {
        low = high;
        set_short(st, fi, high < want);
    }
    let head: Vec<i64> = ids[..(high.max(0) as usize).min(ids.len())].to_vec();
    let forced = (high == 0 || low >= n || (low == high && fungible(st, &ids))) && set_ok(st, &rule, &head);
    // sealed: when only cards the other seat cannot see made the pick forced, it is asked all the same. Not a pick that
    // is forced whatever they are: every match, or none at all
    let asks = if chooser != 0 { chooser } else { controller };
    let limit = sel.get("up_to").or(sel.get("up_to_total")).or(sel.get("n"));
    let open_forced = forced
        && st.is_sealed(asks)
        && !sel.has("ref")
        && (span.is_some() || rule.t())
        && limit.is_none_or(|l| l.i() != 0)
        && reads_hidden(st, &Ctx::from_v(&st.frames[fi]), sel, default, masked);
    if forced && !open_forced {
        st.frames[fi].gm("answers").set(key_sym(key), head.clone());
        if span.is_some() && !sel.has("ref") && !head.is_empty() {
            st.picked.push(V::from(head.clone()));
        }
        return Some(head);
    }
    let mut high = high;
    if open_forced {
        low = head.len() as i64;
        high = low;
    } else if rule.t() && span.is_none() {
        low = 0;
    }
    let got = asked(st, fi, key, |_| {
        let mut c = dict! {"seat" => asks, "kind" => "choose", "purpose" => purpose,
        "source" => src, "ability" => ab, "options" => ids, "min" => low, "max" => high, "zone" => zone_name};
        if rule.t() {
            c.set("rule", rule);
        }
        if open_forced {
            c.set("forced", true);
        }
        c
    });
    match got {
        Some(g) if g.is_list() => Some(g.ints()),
        _ => None,
    }
}

fn fungible(st: &State, ids: &[i64]) -> bool {
    if ids.is_empty() {
        return false;
    }
    let mut first: Option<(i64, u8, bool, i64)> = None;
    for i in ids {
        let (seat, zone, obj) = find(st, *i);
        if obj.kind != CK_DON {
            return false;
        }
        let holder = if zone == Z_ATTACHED { carrier_of(st.p(seat), *i).iid } else { 0 };
        let place = (seat, zone, obj.rested, holder);
        match first {
            None => first = Some(place),
            Some(p) if p != place => return false,
            _ => {}
        }
    }
    true
}

/// Bind a step's cards: it, its 'as' name, paid during costs; moved cards leave the looked set.
pub fn bind(st: &mut State, fi: usize, step: &V, ids: &[i64], moved: bool) {
    let f = &mut st.frames[fi];
    f.gm("last").set("it", ids.to_vec());
    if step.g("as").t() {
        f.gm("vars").set(step.g("as").s(), ids.to_vec());
    }
    if f.g("phase").s() == "cost" {
        let mut paid = f.g("last").g("paid").ints();
        paid.extend_from_slice(ids);
        f.gm("last").set("paid", paid);
    }
    let acted = f.g("acted").i() + ids.len() as i64;
    f.set("acted", acted);
    if moved {
        let looked: Vec<V> = f.g("looked").l().iter().filter(|i| !ids.contains(&i.i())).cloned().collect();
        f.set("looked", looked);
    }
}

pub fn cause_of(f: &V) -> V {
    let trigger = f.g("ab").t() && ability(f.g("ab").s()).kind == "trigger";
    let mut c = dict! {"kind" => "effect", "source" => f.g("src").l()[0].clone(), "controller" => f.g("controller"), "num" => f.g("num")};
    if trigger {
        c.set("trigger", true);
    }
    c
}

pub fn answer(st: &mut State, action: &V) {
    let c = std::mem::replace(&mut st.choice, V::Null);
    let value = match action.g("kind").s() {
        "choose" => action.g("targets").clone(),
        "order" => action.g("ids").clone(),
        "top_bottom" => dict! {"top" => action.g("top"), "bottom" => action.g("bottom")},
        "answer" => action.g("yes").clone(),
        "number" => action.g("value").clone(),
        "mode" => action.g("picks").clone(),
        "trigger" => action.g("use").clone(),
        other => panic!("KeyError: answer kind {other}"),
    };
    if c.g("frame").i() == -1 {
        reorder(st, &value);
        return;
    }
    st.frames[c.g("frame").i() as usize].gm("answers").set(c.g("key").s(), value);
}

fn all_ints(v: &V) -> bool {
    v.is_list() && v.l().iter().all(|x| matches!(x, V::Int(_)))
}

fn distinct(v: &[i64]) -> bool {
    (0..v.len()).all(|a| !v[..a].contains(&v[a]))
}

fn sorted(mut v: Vec<i64>) -> Vec<i64> {
    v.sort();
    v
}

pub fn valid_answer(st: &State, action: &V) -> bool {
    let c = &st.choice;
    let kind = c.g("kind").s();
    let want = match kind {
        "yes_no" => "answer",
        other => other,
    };
    if action.g("kind").so() != want {
        return false;
    }
    match kind {
        "choose" => {
            let t = action.g("targets");
            if !all_ints(t) {
                return false;
            }
            let t = t.ints();
            distinct(&t)
                && t.iter().all(|i| c.g("options").has_int(*i))
                && c.g("min").i() <= t.len() as i64
                && t.len() as i64 <= c.g("max").i()
                && set_ok(st, c.g("rule"), &t)
        }
        "order" => all_ints(action.g("ids")) && sorted(action.g("ids").ints()) == sorted(c.g("ids").ints()),
        "top_bottom" => {
            let (top, bottom) = (action.g("top"), action.g("bottom"));
            if !(top.is_null() || all_ints(top)) || !(bottom.is_null() || all_ints(bottom)) {
                return false;
            }
            let one_end = !(c.g("whole").t() && top.t() && bottom.t());
            let mut all = top.ints();
            all.extend(bottom.ints());
            one_end && sorted(all) == sorted(c.g("ids").ints())
        }
        "number" => matches!(action.g("value"), V::Int(v) if c.g("min").i() <= *v && *v <= c.g("max").i()),
        "mode" => {
            let p = action.g("picks");
            if !(p.is_null() || all_ints(p)) {
                return false;
            }
            let p = p.ints();
            distinct(&p) && p.len() as i64 == c.g("pick").i() && p.iter().all(|x| 0 <= *x && *x < c.g("count").i())
        }
        "yes_no" | "trigger" if c.g("unusable").t() => matches!(action.g(if kind == "yes_no" { "yes" } else { "use" }), V::Bool(false)),
        "yes_no" => matches!(action.g("yes"), V::Bool(_)),
        _ => matches!(action.g("use"), V::Bool(_)),
    }
}

/// itertools.combinations(0..n, k) in order; f returns false to stop.
pub fn combinations(n: usize, k: usize, f: &mut dyn FnMut(&[usize]) -> bool) -> bool {
    if k > n {
        return true;
    }
    let mut idx: Vec<usize> = (0..k).collect();
    loop {
        if !f(&idx) {
            return false;
        }
        let mut i = k;
        loop {
            if i == 0 {
                return true;
            }
            i -= 1;
            if idx[i] != i + n - k {
                break;
            }
            if i == 0 {
                return true;
            }
        }
        idx[i] += 1;
        for j in i + 1..k {
            idx[j] = idx[j - 1] + 1;
        }
    }
}

fn permutations(items: &[V], cap: usize) -> Vec<Vec<V>> {
    let n = items.len();
    let mut out = Vec::new();
    let mut idx: Vec<usize> = (0..n).collect();
    loop {
        out.push(idx.iter().map(|i| items[*i].clone()).collect());
        if out.len() >= cap {
            return out;
        }
        // next lexicographic permutation of positions
        let mut i = n;
        loop {
            if i < 2 {
                return out;
            }
            i -= 1;
            if idx[i - 1] < idx[i] {
                break;
            }
        }
        let mut j = n - 1;
        while idx[j] < idx[i - 1] {
            j -= 1;
        }
        idx.swap(i - 1, j);
        idx[i..].reverse();
    }
}

/// Answers to the open decision, at most CHOICE_CAP of them (apply accepts any valid answer).
pub fn choice_actions(st: &State) -> Vec<V> {
    let c = &st.choice;
    let mut out: Vec<V> = Vec::new();
    match c.g("kind").s() {
        "choose" => {
            let options = c.g("options").ints();
            let rule = c.g("rule");
            let (low, high) = (c.g("min").i(), c.g("max").i());
            let mut k = high;
            while k >= low && k >= 0 && out.len() < CHOICE_CAP {
                combinations(options.len(), k as usize, &mut |idx| {
                    let t: Vec<i64> = idx.iter().map(|i| options[*i]).collect();
                    if set_ok(st, rule, &t) {
                        out.push(dict! {"kind" => "choose", "targets" => t});
                    }
                    out.len() < CHOICE_CAP
                });
                k -= 1;
            }
        }
        "order" => {
            for p in permutations(c.g("ids").l(), 24) {
                out.push(dict! {"kind" => "order", "ids" => p});
            }
        }
        "top_bottom" => {
            let ids = c.g("ids").ints();
            if c.g("whole").t() {
                out.push(dict! {"kind" => "top_bottom", "top" => ids.clone(), "bottom" => Vec::<i64>::new()});
                out.push(dict! {"kind" => "top_bottom", "top" => Vec::<i64>::new(), "bottom" => ids});
            } else {
                let mut k = ids.len() as i64;
                while k >= 0 && out.len() < CHOICE_CAP {
                    combinations(ids.len(), k as usize, &mut |idx| {
                        let top: Vec<i64> = idx.iter().map(|i| ids[*i]).collect();
                        let bottom: Vec<i64> = ids.iter().filter(|i| !top.contains(i)).cloned().collect();
                        out.push(dict! {"kind" => "top_bottom", "top" => top, "bottom" => bottom});
                        out.len() < CHOICE_CAP
                    });
                    k -= 1;
                }
            }
        }
        "number" => {
            let mut v = c.g("max").i();
            while v >= c.g("min").i() {
                out.push(dict! {"kind" => "number", "value" => v});
                v -= 1;
            }
        }
        "mode" => {
            combinations(c.g("count").i() as usize, c.g("pick").i() as usize, &mut |idx| {
                out.push(dict! {"kind" => "mode", "picks" => idx.iter().map(|i| *i as i64).collect::<Vec<i64>>()});
                true
            });
        }
        "yes_no" => {
            if !c.g("unusable").t() {
                out.push(dict! {"kind" => "answer", "yes" => true});
            }
            out.push(dict! {"kind" => "answer", "yes" => false});
        }
        _ => {
            if !c.g("unusable").t() {
                out.push(dict! {"kind" => "trigger", "use" => true});
            }
            out.push(dict! {"kind" => "trigger", "use" => false});
        }
    }
    out
}

/// Damage: 0 Life loses; each point takes the top Life card, a [Trigger] may suspend, [Banish] trashes.
pub fn run_damage(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V) -> R {
    let seat = step.g("seat").i();
    if !st.frames[fi].g("answers").has("_done") {
        st.frames[fi].gm("answers").set("_done", 0i64);
        if st.p(seat).z(Z_LIFE).is_empty() {
            if let Some(e) = st.lost.iter_mut().find(|e| e.0 == seat) {
                e.1 = "life";
            } else {
                st.lost.push((seat, "life"));
            }
            rule_check(st, ev);
            return R::Stop;
        }
    }
    let banish = step.g("banish").t();
    let source = step.gi("source", 0);
    let cause = dict! {"kind" => if step.g("battle").t() { "battle" } else { "effect" }, "source" => source,
    "controller" => st.frames[fi].g("controller"), "num" => st.frames[fi].g("num")};
    loop {
        let k = st.frames[fi].g("answers").g("_done").i();
        if !(k < step.g("n").i() && !st.p(seat).z(Z_LIFE).is_empty()) {
            break;
        }
        let top = Obj::of(&st.p(seat).z(Z_LIFE)[0]);
        let hit_key = if k == 0 { "hit0" } else { intern(&format!("hit{k}")) };
        if !st.frames[fi].g("answers").g(hit_key).t() {
            let lead = st.p(seat).leader().iid;
            let got = replace_step(st, ev, fi, "damage", (seat, Z_LEADER, lead), &cause, &format!("dmg{k}"), &[]);
            if got != Rep::Go {
                st.frames[fi].gm("answers").set("_done", k + (got == Rep::Replaced) as i64);
                return if got == Rep::Wait { R::Wait } else { R::Frame };
            }
            st.frames[fi].gm("answers").set(hit_key, true);
            if wants(st, "damage") {
emit(st, ev, dict! {"type" => "damage", "seat" => seat, "attacker" => source, "cause" => &cause});
}
        }
        let trig = info(top.num).abil[K_TRIGGER].first().cloned();
        let usable = match trig {
            Some(t) if !banish => {
                !t.v.g("cost").t() || {
                    let h = find(st, top.iid);
                    crate::ops::can_pay(st, &Ctx::of(seat, h.2), t.v.g("cost"), 0)
                }
            }
            _ => false,
        };
        // only cards the other seat cannot see say that this [Trigger] is unusable
        let guess_usable = trig.is_some_and(|t| could_pay(st, &Ctx::of(seat, find(st, top.iid).2), t.v.g("cost")));
        let top_card_up = find(st, top.iid).2.face_up;
        if !banish {
            let got = replace_step(st, ev, fi, "life_to_hand", (seat, Z_LIFE, top.iid), &cause, &format!("rep{k}"), &[]);
            if got == Rep::Wait {
                return R::Wait;
            }
            if got == Rep::Replaced {
                st.frames[fi].gm("answers").set("_done", k + 1);
                return R::Frame;
            }
        }
        if banish {
            mv(st, ev, top.iid, Z_TRASH, "banish", false, false, false, NULL);
        } else if usable || (st.is_sealed(seat) && (!top_card_up || guess_usable)) {
            // sealed: the owner is asked about every Life card, usable or not; about a face-up one only when cards the
            // other seat cannot see are what make its [Trigger] unusable
            let use_it = asked(st, fi, &format!("trigger{k}"), |_| {
                let mut q = dict! {"seat" => seat, "kind" => "trigger", "iid" => top.iid, "num" => info(top.num).number, "source" => top.iid,
                "ability" => if usable { V::Str(trig.unwrap().id) } else { V::Null }};
                if !usable {
                    q.set("unusable", true);
                }
                q
            });
            match use_it {
                None => return R::Wait,
                Some(u) if u.t() && usable => {
                    st.frames[fi].gm("answers").set("_done", k + 1);
                    let card = mv(st, ev, top.iid, Z_RESOLVING, "trigger", false, false, false, NULL);
                    if wants(st, "trigger_used") {
emit(st, ev, dict! {"type" => "trigger_used", "seat" => seat, "iid" => card.iid, "num" => info(card.num).number});
}
                    push_frame(st, seat, card, Some(trig.unwrap().id), None, V::Null, false);
                    return R::Frame;
                }
                _ => {
                    mv(st, ev, top.iid, Z_HAND, "life", false, false, false, NULL);
                }
            }
        } else {
            mv(st, ev, top.iid, Z_HAND, "life", false, false, false, NULL);
        }
        st.frames[fi].gm("answers").set("_done", k + 1);
    }
    R::Next
}
