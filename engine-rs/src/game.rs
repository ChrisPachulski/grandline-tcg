//! Game flow and the engine interface (game.py): new_game, pending, legal_actions, apply, and the driver
//! that runs effect frames, the trigger queue, battle steps and turn phases until a player must decide.

use crate::core::*;
use crate::data::*;
use crate::dict;
use crate::flow::*;
use crate::ops::{can_pay, window_ab};
use crate::pyrand::PyRandom;
use crate::state::*;
use crate::value::*;
use std::collections::HashMap;

const STEP_CAP: usize = 20000;
const FIRST_BATTLE_TURN: i64 = 2;
const LOOP_WATCH: usize = 300;
const LOOP_REPEATS: usize = 3;

// ---------- setup ----------

fn leader_rules(num: u16) -> Rules {
    let mut out = Rules { don_deck_size: 10, deck_out: "lose", custom: Vec::new() };
    for a in info(num).abil[K_RULE].iter() {
        for rule in rule_list(&a.v) {
            match rule.g("op").s() {
                "don_deck_size" => out.don_deck_size = rule.g("n").i(),
                "deck_out" => out.deck_out = rule.g("mode").s(),
                "custom" => out.custom.push(rule.g("fn").s()),
                _ => {}
            }
        }
    }
    out
}

/// The DON!! deck size a Leader's rules give.
pub fn leader_don(num: u16) -> i64 {
    leader_rules(num).don_deck_size
}

pub fn new_state(deck_a: &[Sym], deck_b: &[Sym], leader_a: &str, leader_b: &str, seed: V) -> Result<State, String> {
    let d = db();
    let mut players: Vec<Player> = Vec::new();
    let mut rules: Vec<Rules> = Vec::new();
    let mut iid = 1i64;
    for (seat, deck, leader) in [(1i64, deck_a, leader_a), (2i64, deck_b, leader_b)] {
        let lead = *d.by_num.get(leader).ok_or_else(|| format!("unknown card {leader}"))?;
        let mut nums: Vec<u16> = Vec::new();
        for n in deck {
            nums.push(*d.by_num.get(*n).ok_or_else(|| format!("unknown card {n}"))?);
        }
        if info(lead).category != "leader" || nums.iter().any(|n| matches!(info(*n).category, "leader" | "don")) {
            return Err(format!("bad deck for leader {leader}"));
        }
        let r = leader_rules(lead);
        let mut p = Player { seat, cards: deck.len() as i64, zones: Default::default() };
        p.zones[Z_LEADER as usize].push(Card::new(iid, lead));
        for (i, n) in nums.iter().enumerate() {
            p.zones[Z_DECK as usize].push(Card::new(iid + 1 + i as i64, *n));
        }
        for i in 0..r.don_deck_size {
            p.zones[Z_DON_DECK as usize].push(Card::don(iid + 1 + nums.len() as i64 + i));
        }
        iid += 1 + nums.len() as i64 + r.don_deck_size;
        rules.push(r);
        players.push(p);
    }
    let p2 = players.pop().unwrap();
    let p1 = players.pop().unwrap();
    let r2 = rules.pop().unwrap();
    let r1 = rules.pop().unwrap();
    let mut st = State {
        seed,
        shuffles: 0,
        turn: 0,
        first: 0,
        active: 0,
        phase: "setup",
        winner: 0,
        draw: false,
        reason: "",
        turns: [0, 0],
        rules: [r1, r2],
        effects: Vec::new(),
        next_eid: 1,
        queue: [Vec::new(), Vec::new()],
        next_qid: 1,
        batch: 0,
        frames: Vec::new(),
        choice: V::Null,
        battle: V::Null,
        lost: Vec::new(),
        deck_out_end: Vec::new(),
        mull_seat: 0,
        chooser: 0,
        extra_turns: [0, 0],
        picked: Vec::new(),
        players: [p1, p2],
        next_iid: iid,
        history: None,
        sealed: 0,
        want_events: true,
        sources: Default::default(),
        loc: Vec::new(),
        memo: Memo::default(),
        game_auto_mask: u32::MAX,
    };
    st.rebuild_loc();
    shuffle_deck(&mut st, 1);
    shuffle_deck(&mut st, 2);
    Ok(st)
}

/// Shuffled decks and DON!! decks; first None asks a rolled seat, else setup runs to the mulligan.
pub fn new_game(deck_a: &[Sym], deck_b: &[Sym], leader_a: &str, leader_b: &str, seed: impl Into<V>, first: Option<i64>, sealed: u8) -> Result<State, String> {
    let mut st = new_state(deck_a, deck_b, leader_a, leader_b, seed.into())?;
    st.sealed = sealed; // from the first question on: a start-of-game effect asks one
    match first {
        None => {
            st.phase = "first_player";
            st.chooser = [1, 2][PyRandom::from_str(&format!("{}:roll", st.seed.as_py_str())).randbelow(2)];
        }
        Some(seat) => {
            go_first(&mut st, seat, true);
            let mut ev = Vec::new();
            advance(&mut st, &mut ev);
        }
    }
    Ok(st)
}

fn go_first(st: &mut State, seat: i64, first: bool) {
    let starter = if first { seat } else { other(seat) };
    st.phase = "start_game";
    st.first = starter;
    st.active = starter;
    st.mull_seat = starter;
    st.chooser = seat;
}

fn step_start_game(st: &mut State, _ev: &mut Vec<V>) {
    st.phase = "deal";
    for seat in [other(st.chooser), st.chooser] {
        let lead = Obj::of(st.p(seat).leader());
        for a in info(lead.num).abil[K_RULE].iter() {
            for rule in rule_list(&a.v) {
                if rule.g("op").s() == "start_of_game" {
                    push_frame(st, seat, lead, None, Some((rule.g("steps").clone(), V::empty_list())), V::Null, false);
                }
            }
        }
    }
}

fn step_deal(st: &mut State, _ev: &mut Vec<V>) {
    for p in st.players.iter_mut() {
        let n = HAND_SIZE.min(p.zones[Z_DECK as usize].len());
        let dealt: Vec<Card> = p.zones[Z_DECK as usize].drain(..n).collect();
        p.zones[Z_HAND as usize].extend(dealt);
    }
    st.rebuild_loc();
    st.zones_changed();
    st.phase = "mulligan";
    st.mull_seat = st.first;
}

fn do_mulligan(st: &mut State, ev: &mut Vec<V>, seat: i64, redraw: bool) {
    if redraw {
        let hand: Vec<i64> = st.p(seat).z(Z_HAND).iter().map(|c| c.iid).collect();
        for iid in hand {
            mv(st, ev, iid, Z_DECK, "mulligan", false, false, false, NULL);
        }
        shuffle_deck(st, seat);
        draw(st, ev, seat, HAND_SIZE as i64, "deal", NULL);
    }
    if st.want_events {
ev.push(dict! {"type" => "mulligan", "seat" => seat, "redraw" => redraw});
}
    if seat == st.first {
        st.mull_seat = other(seat);
        return;
    }
    for q in [1i64, 2] {
        let life = info(st.p(q).leader().num).life.expect("a Leader has Life");
        for _ in 0..life {
            let top = st.p(q).z(Z_DECK)[0].iid;
            mv(st, ev, top, Z_LIFE, "life_setup", true, false, false, NULL);
        }
    }
    st.turn = 0;
    st.active = st.first;
    st.phase = "refresh";
}

// ---------- turn phases ----------

fn first_turn(st: &State, seat: i64) -> bool {
    seat == st.first && st.turns[(seat - 1) as usize] == 1
}

fn step_refresh(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    st.turn += 1;
    st.turns[(seat - 1) as usize] += 1;
    if st.want_events {
ev.push(dict! {"type" => "turn", "turn" => st.turn, "active" => seat});
}
    if st.want_events {
ev.push(dict! {"type" => "phase", "phase" => "refresh", "seat" => seat});
}
    st.phase = "refresh_b";
    expire(st, "refresh", seat, "");
    if wants(st, "start_of_turn") {
emit(st, ev, dict! {"type" => "start_of_turn", "seat" => seat});
}
}

fn step_set_active(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    let carriers: Vec<(i64, Vec<i64>)> = st.p(seat).field().map(|c| (c.iid, c.att.iter().map(|d| d.iid).collect())).collect();
    for (carrier, dons) in carriers {
        for don in dons {
            detach(st, ev, seat, carrier, don);
        }
    }
    let p = st.p(seat);
    let objs: Vec<i64> = p.field().chain(p.z(Z_STAGE).iter()).chain(p.z(Z_COST_AREA).iter()).map(|c| c.iid).collect();
    let rule = rule_cause();
    for iid in objs {
        set_active(st, ev, iid, &rule);
    }
    expire(st, "refreshed", seat, "");
    st.phase = "draw";
}

fn step_draw(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    if st.want_events {
ev.push(dict! {"type" => "phase", "phase" => "draw", "seat" => seat});
}
    st.phase = "don";
    if !first_turn(st, seat) {
        draw(st, ev, seat, 1, "draw", NULL);
    }
}

fn step_don(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    if st.want_events {
ev.push(dict! {"type" => "phase", "phase" => "don", "seat" => seat});
}
    st.phase = "main_start";
    let placed = add_don(st, ev, seat, if first_turn(st, seat) { 1 } else { 2 }, false, "don_phase");
    // the don_phase hook: a rule gives one DON!! placed now to the Leader
    if placed > 0 && has_custom_rule(st, seat, "don_phase_give_leader") {
        let area = st.p(seat).z(Z_COST_AREA);
        let first = area[area.len() - placed as usize].iid;
        let lead = st.p(seat).leader().iid;
        give_don(st, ev, first, lead);
    }
}

fn step_main_start(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    if st.want_events {
ev.push(dict! {"type" => "phase", "phase" => "main", "seat" => seat});
}
    st.phase = "main";
    if wants(st, "start_of_main") {
emit(st, ev, dict! {"type" => "start_of_main", "seat" => seat});
}
    fire_delayed(st, "start_of_main", seat);
}

fn step_end(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    if st.want_events {
ev.push(dict! {"type" => "phase", "phase" => "end", "seat" => seat});
}
    st.phase = "end_b";
    if wants(st, "end_phase") {
emit(st, ev, dict! {"type" => "end_phase", "seat" => seat, "part" => "your"});
}
}

fn step_end_b(st: &mut State, ev: &mut Vec<V>) {
    st.phase = "end_c";
    let seat = st.active;
    if wants(st, "end_phase") {
emit(st, ev, dict! {"type" => "end_phase", "seat" => seat, "part" => "opponent"});
}
}

fn step_end_c(st: &mut State, _ev: &mut Vec<V>) {
    st.phase = "end_d";
    let seat = st.active;
    fire_delayed(st, "end_of_turn", seat);
    expire(st, "end", seat, "end_phase");
}

fn step_end_d(st: &mut State, ev: &mut Vec<V>) {
    let seat = st.active;
    expire(st, "end", seat, "turn");
    let losers: Vec<i64> = st.deck_out_end.iter().filter(|e| e.1 == st.turn).map(|e| e.0).collect();
    if !losers.is_empty() {
        end_game(st, ev, if losers.len() == 2 { 0 } else { other(losers[0]) }, "deck_out");
        return;
    }
    let extra = st.extra_turns[(seat - 1) as usize];
    if extra != 0 {
        st.extra_turns[(seat - 1) as usize] = extra - 1;
        st.phase = "refresh";
        return;
    }
    st.active = other(seat);
    st.phase = "refresh";
}

fn turn_step(st: &mut State, ev: &mut Vec<V>) -> bool {
    match st.phase {
        "start_game" => step_start_game(st, ev),
        "deal" => step_deal(st, ev),
        "refresh" => step_refresh(st, ev),
        "refresh_b" => step_set_active(st, ev),
        "draw" => step_draw(st, ev),
        "don" => step_don(st, ev),
        "main_start" => step_main_start(st, ev),
        "end" => step_end(st, ev),
        "end_b" => step_end_b(st, ev),
        "end_c" => step_end_c(st, ev),
        "end_d" => step_end_d(st, ev),
        _ => return false,
    }
    true
}

// ---------- battle ----------

fn battle_moved(st: &State) -> bool {
    !["att", "tgt"].iter().all(|k| matches!(alive_v(st, st.battle.g(k)), Some(h) if h.1 == Z_LEADER || h.1 == Z_CHARACTERS))
}

fn attack_costs(st: &State, hit: Hit) -> Vec<V> {
    rows(st, "attack_cost").filter(|r| row_covers(st, r, hit.0, hit.1, hit.2, 0)).map(|r| r.g("steps").clone()).collect()
}

fn declare_attack(st: &mut State, ev: &mut Vec<V>, seat: i64, iid: i64, target: i64) {
    let tgt_oid = find(st, target).2.oid;
    find(st, iid);
    rest(st, ev, iid, NULL);
    let att = Obj::of(find(st, iid).2);
    st.battle = dict! {"seat" => seat, "attacker" => iid, "target" => target, "att" => vec![iid, att.oid],
    "tgt" => vec![target, tgt_oid], "step" => "attack", "blocker" => V::Null, "reached" => false};
    if wants(st, "attack") {
emit(st, ev, dict! {"type" => "attack", "seat" => seat, "iid" => iid, "attacker" => iid, "target" => target});
}
    if st.want_events {
ev.push(dict! {"type" => "step", "step" => "attack"});
}
    let costs = attack_costs(st, find(st, iid));
    for steps in costs {
        push_frame(st, seat, att, None, Some((V::empty_list(), steps)), V::Null, false);
    }
}

pub fn legal_blockers(st: &State) -> Vec<i64> {
    let battle = &st.battle;
    let seat = other(battle.g("seat").i());
    let att = find(st, battle.g("attacker").i());
    if !battle.g("blocker").is_null() || has_keyword(st, att.0, att.1, att.2, 0, "Unblockable") {
        return Vec::new();
    }
    let mut out = Vec::new();
    for card in st.p(seat).z(Z_CHARACTERS).iter() {
        if card.rested || card.iid == battle.g("target").i() || !has_keyword(st, seat, Z_CHARACTERS, card, 0, "Blocker") {
            continue;
        }
        if !["blocker", "block", "rest"].iter().any(|what| restricted(st, seat, Z_CHARACTERS, card, what, NULL, 0)) {
            out.push(card.iid);
        }
    }
    out
}

fn block(st: &mut State, ev: &mut Vec<V>, seat: i64, iid: i64) {
    find(st, iid);
    rest(st, ev, iid, NULL);
    let oid = find(st, iid).2.oid;
    let attacker = st.battle.g("attacker").clone();
    st.battle.set("target", iid);
    st.battle.set("tgt", vec![iid, oid]);
    st.battle.set("blocker", iid);
    st.battle.set("step", "counter");
    if wants(st, "block") {
emit(st, ev, dict! {"type" => "block", "seat" => seat, "iid" => iid, "blocker" => iid, "attacker" => attacker});
}
    if st.want_events {
ev.push(dict! {"type" => "step", "step" => "counter"});
}
}

fn pay_don(st: &mut State, ev: &mut Vec<V>, seat: i64, n: i64) {
    let dons: Vec<i64> = st.p(seat).z(Z_COST_AREA).iter().filter(|d| !d.rested).take(n.max(0) as usize).map(|d| d.iid).collect();
    for d in dons {
        rest(st, ev, d, NULL);
    }
}

fn cast_event(st: &mut State, ev: &mut Vec<V>, seat: i64, iid: i64, window: &'static str) {
    let price = {
        let h = find(st, iid);
        cost_at(st, seat, Z_HAND, h.2, 0)
    };
    pay_don(st, ev, seat, price);
    let new = mv(st, ev, iid, Z_TRASH, if window == "main" { "event" } else { "counter_event" }, false, false, false, NULL);
    if wants(st, "event_cast") {
emit(st, ev, dict! {"type" => "event_cast", "seat" => seat, "iid" => new.iid, "num" => info(new.num).number});
}
    push_frame(st, seat, new, Some(window_ab(new.num, window).expect("event window ability").id), None, V::Null, false);
}

/// An Event whose ability fits the window, whose cost and ability costs are payable. The card leaves the
/// hand while its costs are checked (cast_event trashes it first) and is put back where it was.
fn event_usable(st: &mut State, seat: i64, iid: i64, window: &str) -> bool {
    let (ab, price, spot) = {
        let hand = st.p(seat).z(Z_HAND);
        let spot = hand.iter().position(|c| c.iid == iid).unwrap();
        let card = &hand[spot];
        let ab = match window_ab(card.num, window) {
            Some(a) => a,
            None => return false,
        };
        if player_restricted(st, seat, "play", Some((seat, Z_HAND, card)), 0) {
            return false;
        }
        let price = cost_at(st, seat, Z_HAND, card, 0);
        if price > zone_count(st, seat, "don_active") {
            return false;
        }
        (ab, price, spot)
    };
    if ab.v.g("cost").l().is_empty() {
        // no ability cost: nothing to check with the card out of the hand
        let card = &st.p(seat).z(Z_HAND)[spot];
        return conds_ok(st, &Ctx::of(seat, card), ab.v.g("conditions"), 0);
    }
    let card = st.pm(seat).zm(Z_HAND).remove(spot);
    st.loc[iid as usize] = NOWHERE;
    st.zones_changed();
    st.memo.forget_pass();
    let payable = can_pay(st, &Ctx::of(seat, &card), ab.v.g("cost"), price);
    st.pm(seat).zm(Z_HAND).insert(spot, card);
    st.set_loc(iid, seat, Z_HAND);
    st.zones_changed();
    st.memo.forget_pass();
    let card = &st.p(seat).z(Z_HAND)[spot];
    payable && conds_ok(st, &Ctx::of(seat, card), ab.v.g("conditions"), 0)
}

pub fn counter_actions(st: &mut State) -> Vec<V> {
    let seat = other(st.battle.g("seat").i());
    let targets: Vec<i64> = st.p(seat).field().map(|c| c.iid).collect();
    let hand: Vec<i64> = st.p(seat).z(Z_HAND).iter().map(|c| c.iid).collect();
    let mut acts = Vec::new();
    for iid in hand {
        let is_event = category(find(st, iid).2) == "event";
        if is_event {
            if event_usable(st, seat, iid, "counter") {
                acts.push(dict! {"kind" => "counter", "iid" => iid});
            }
        } else if counter_at(st, seat, find(st, iid).2, 0) > 0 {
            for t in targets.iter() {
                acts.push(dict! {"kind" => "counter", "iid" => iid, "target" => *t});
            }
        }
    }
    acts
}

/// Whether counter_actions lists anything (it stops at the first).
fn can_counter(st: &mut State) -> bool {
    let seat = other(st.battle.g("seat").i());
    let hand: Vec<i64> = st.p(seat).z(Z_HAND).iter().map(|c| c.iid).collect();
    hand.into_iter().any(|iid| {
        if category(find(st, iid).2) == "event" {
            event_usable(st, seat, iid, "counter")
        } else {
            counter_at(st, seat, find(st, iid).2, 0) > 0
        }
    })
}

fn use_counter(st: &mut State, ev: &mut Vec<V>, seat: i64, action: &V) {
    let iid = action.g("iid").i();
    let is_event = category(find(st, iid).2) == "event";
    st.battle.set("countered", true);
    if is_event {
        cast_event(st, ev, seat, iid, "counter");
        let target = st.battle.g("target").clone();
        if st.want_events {
ev.push(dict! {"type" => "counter", "seat" => seat, "iid" => iid, "target" => target, "amount" => 0i64});
}
        return;
    }
    let amount = counter_at(st, seat, find(st, iid).2, 0);
    let new = mv(st, ev, iid, Z_TRASH, "counter", false, false, false, NULL);
    let target = Obj::of(find(st, action.g("target").i()).2);
    add_row(st, dict! {"kind" => "power", "amount" => amount, "targets" => vec![V::from(vec![target.iid, target.oid])],
    "source" => vec![new.iid, new.oid], "controller" => seat, "ctx" => ctx_v(seat, new.iid, new.oid), "until" => dict!{"at" => "battle"}});
    if st.want_events {
ev.push(dict! {"type" => "counter", "seat" => seat, "iid" => iid, "target" => target.iid, "amount" => amount});
}
}

fn begin_damage(st: &mut State, ev: &mut Vec<V>) {
    st.battle.set("step", "damage");
    st.battle.set("reached", true);
    if st.want_events {
ev.push(dict! {"type" => "step", "step" => "damage"});
}
    let (a_seat, att, d_seat, d_zone, tgt, a_power, t_power, double, banish) = {
        let (a_seat, a_zone, att) = find(st, st.battle.g("attacker").i());
        let (d_seat, d_zone, tgt) = find(st, st.battle.g("target").i());
        let a_power = power_at(st, a_seat, a_zone, att, 0);
        let t_power = power_at(st, d_seat, d_zone, tgt, 0);
        let lead = a_power >= t_power && d_zone == Z_LEADER;
        (
            a_seat,
            Obj::of(att),
            d_seat,
            d_zone,
            Obj::of(tgt),
            a_power,
            t_power,
            lead && has_keyword(st, a_seat, a_zone, att, 0, "Double Attack"),
            lead && has_keyword(st, a_seat, a_zone, att, 0, "Banish"),
        )
    };
    let win = a_power >= t_power;
    if st.want_events {
ev.push(dict! {"type" => "battle_result", "attacker" => att.iid, "target" => tgt.iid, "attacker_power" => a_power,
    "target_power" => t_power, "win" => win});
}
    if win && d_zone == Z_LEADER {
        let steps = vec![dict! {"op" => "_damage", "seat" => d_seat, "battle" => true, "n" => if double { 2i64 } else { 1i64 },
        "banish" => banish, "source" => att.iid}];
        push_frame(st, a_seat, att, None, Some((V::from(steps), V::empty_list())), V::Null, false);
    } else if win {
        let steps = vec![dict! {"op" => "_battle_ko", "iid" => tgt.iid, "source" => att.iid}];
        push_frame(st, a_seat, att, None, Some((V::from(steps), V::empty_list())), V::Null, false);
    }
}

pub fn op_battle_ko(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V) -> R {
    let iid = step.g("iid").i();
    let cause = dict! {"kind" => "battle", "source" => step.g("source"), "controller" => st.frames[fi].g("controller")};
    let hit = match locate(st, iid) {
        Some(h) if h.1 == Z_CHARACTERS => (h.0, h.1, iid),
        _ => return R::Next,
    };
    let got = replace_step(st, ev, fi, "ko", hit, &cause, "rep", &[]);
    if got == Rep::Go {
        ko(st, ev, iid, &cause);
    }
    if got == Rep::Wait {
        R::Wait
    } else {
        R::Next
    }
}

fn end_of_battle(st: &mut State, ev: &mut Vec<V>) {
    let (attacker, target) = (st.battle.g("attacker").i(), st.battle.g("target").i());
    if st.battle.g("reached").t() {
        for (one, two) in [(attacker, target), (target, attacker)] {
            let seat = locate(st, two).map(|h| h.0).unwrap_or(0);
            if wants(st, "battles") {
emit(st, ev, dict! {"type" => "battles", "battler" => one, "iid" => two, "seat" => seat});
}
        }
    }
    if wants(st, "battle_end") {
emit(st, ev, dict! {"type" => "battle_end", "attacker" => attacker, "target" => target});
}
    fire_delayed(st, "battle", 0);
    st.battle.set("step", "expire");
}

/// Advance the battle one step; false while the defender must decide (block or counter).
fn battle_step(st: &mut State, ev: &mut Vec<V>) -> bool {
    let step = st.battle.g("step").s();
    if matches!(step, "attack" | "block" | "counter" | "counter_done") && battle_moved(st) {
        st.battle.set("step", "end");
    } else if step == "attack" {
        st.battle.set("step", "block");
        if st.want_events {
ev.push(dict! {"type" => "step", "step" => "block"});
}
    } else if step == "block" {
        if !legal_blockers(st).is_empty() {
            return false;
        }
        st.battle.set("step", "counter");
        if st.want_events {
ev.push(dict! {"type" => "step", "step" => "counter"});
}
    } else if step == "counter" {
        // after a Counter the defender passes; a sealed defender holding cards is always asked
        let defender = other(st.battle.g("seat").i());
        let sealed_hand = st.is_sealed(defender) && !st.p(defender).z(Z_HAND).is_empty();
        if sealed_hand || st.battle.g("countered").t() || can_counter(st) {
            return false;
        }
        begin_damage(st, ev);
    } else if step == "counter_done" {
        begin_damage(st, ev);
    } else if step == "damage" {
        st.battle.set("step", "end");
    } else if step == "end" {
        end_of_battle(st, ev);
    } else {
        expire(st, "battle", 0, "");
        st.battle = V::Null;
    }
    true
}

// ---------- Main Phase actions ----------

pub fn op_play_hand(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V) -> R {
    let iid = step.g("iid").i();
    let seat = find(st, iid).0;
    if !st.frames[fi].g("answers").g("_paid").t() {
        pay_don(st, ev, seat, step.g("cost").i());
        st.frames[fi].gm("answers").set("_paid", true);
    }
    play_card(st, ev, fi, iid, false, false, "sixth")
}

/// Whether anything in play can restrict a card: a 'restrict' row, or a permanent effect with such a modifier.
fn may_restrict(st: &State) -> bool {
    st.srcs().perm_mask & mod_mask(&["restrict"]) != 0 || rows(st, "restrict").next().is_some()
}

pub fn attackers(st: &State, seat: i64) -> Vec<(i64, u8, bool)> {
    let mut out = Vec::new();
    if st.turns[(seat - 1) as usize] < FIRST_BATTLE_TURN {
        return out;
    }
    let p = st.p(seat);
    // with no restriction in play at all, from a row or a permanent effect, none needs asking about per card
    let any_restrict = may_restrict(st);
    for zone in [Z_LEADER, Z_CHARACTERS] {
        for obj in p.z(zone).iter() {
            let barred = any_restrict && (restricted(st, seat, zone, obj, "attack", NULL, 0) || restricted(st, seat, zone, obj, "rest", NULL, 0));
            if obj.rested || barred || !attack_costs(st, (seat, zone, obj)).iter().all(|steps| can_pay(st, &Ctx::of(seat, obj), steps, 0)) {
                continue;
            }
            if zone == Z_LEADER || obj.played != st.turn {
                out.push((obj.iid, zone, true));
                continue;
            }
            if has_keyword(st, seat, zone, obj, 0, "Rush") || permitted(st, seat, zone, obj, "attack_when_played", 0) {
                out.push((obj.iid, zone, true));
            } else if has_keyword(st, seat, zone, obj, 0, "Rush: Character") || permitted(st, seat, zone, obj, "attack_characters_when_played", 0) {
                out.push((obj.iid, zone, false));
            }
        }
    }
    out
}

pub fn attack_actions(st: &State, seat: i64) -> Vec<V> {
    let opp = st.p(other(seat));
    let mut acts = Vec::new();
    let any_restrict = may_restrict(st);
    for (iid, zone, leader_ok) in attackers(st, seat) {
        let obj = find(st, iid).2;
        let mut targets: Vec<i64> = Vec::new();
        if leader_ok
            && !(any_restrict && restricted(st, seat, zone, obj, "attack_leader", NULL, 0))
            && !player_restricted(st, seat, "attack_leader", None, 0)
        {
            targets.push(opp.leader().iid);
        }
        let active_ok = permitted(st, seat, zone, obj, "attack_active", 0);
        targets.extend(opp.z(Z_CHARACTERS).iter().filter(|c| c.rested || active_ok).map(|c| c.iid));
        // forced targets: 'cannot attack any card other than X' keeps only X
        for r in rows(st, "restrict") {
            if r.g("what").s() == "attack_other_than" && row_covers(st, r, seat, zone, obj, 0) {
                let allowed: Vec<i64> = matches(st, &Ctx::from_v(r.g("ctx")), r.g("except"), "field", 0).iter().map(|h| h.2.iid).collect();
                targets.retain(|t| allowed.contains(t));
            }
        }
        for (m, ctx) in mods(st, &["restrict"], seat, zone, obj, 0) {
            if m.g("what").s() == "attack_other_than" {
                let allowed: Vec<i64> = matches(st, &ctx, m.g("except"), "field", 0).iter().map(|h| h.2.iid).collect();
                targets.retain(|t| allowed.contains(t));
            }
        }
        for t in targets {
            acts.push(dict! {"kind" => "attack", "iid" => iid, "target" => t});
        }
    }
    acts
}

fn activations(st: &State, seat: i64) -> Vec<V> {
    let p = st.p(seat);
    let mut acts = Vec::new();
    let srcs = st.srcs();
    for (zone, idx) in srcs.act[(seat - 1) as usize].iter() {
        let (zone, obj) = (*zone, &p.z(*zone)[*idx as usize]);
        for ab in info(obj.num).abil[K_ACTIVATE].iter() {
            let ctx = Ctx::of(seat, obj);
            if zone_ok(ab, zone)
                && obj.opt_get(ab.id) != Some(st.turn)
                && !negated(st, seat, zone, obj, 0, &[])
                && conds_ok(st, &ctx, ab.v.g("conditions"), 0)
                && can_pay(st, &ctx, ab.v.g("cost"), 0)
            {
                acts.push(dict! {"kind" => "activate", "iid" => obj.iid, "effect" => ab.id});
            }
        }
    }
    acts
}

fn main_actions(st: &mut State, seat: i64) -> Vec<V> {
    let mut acts = Vec::new();
    let active = zone_count(st, seat, "don_active");
    let hand: Vec<i64> = st.p(seat).z(Z_HAND).iter().map(|c| c.iid).collect();
    for iid in hand {
        let kind = category(find(st, iid).2);
        let ok = if kind == "event" {
            event_usable(st, seat, iid, "main")
        } else {
            let card = find(st, iid).2;
            play_cost(st, seat, Z_HAND, card) <= active && !player_restricted(st, seat, "play", Some((seat, Z_HAND, card)), 0)
        };
        if ok && matches!(kind, "character" | "stage" | "event") {
            acts.push(dict! {"kind" => "play", "iid" => iid, "from_zone" => "hand"});
        }
    }
    if active != 0 {
        for c in st.p(seat).field() {
            acts.push(dict! {"kind" => "give_don", "target" => c.iid});
        }
    }
    acts.extend(activations(st, seat));
    acts.extend(attack_actions(st, seat));
    acts.push(dict! {"kind" => "end_turn"});
    acts
}

// ---------- engine interface ----------

pub fn pending(st: &State) -> V {
    if st.phase == "game_over" {
        return dict! {"seat" => 0i64, "kind" => "game_over", "winner" => st.winner, "reason" => st.reason, "draw" => st.draw};
    }
    if st.choice.t() {
        return st.choice.clone();
    }
    if st.phase == "first_player" {
        return dict! {"seat" => st.chooser, "kind" => "first_player"};
    }
    if st.phase == "mulligan" {
        return dict! {"seat" => st.mull_seat, "kind" => "mulligan"};
    }
    let battle = &st.battle;
    if battle.t() && matches!(battle.g("step").s(), "block" | "counter") {
        return dict! {"seat" => other(battle.g("seat").i()), "kind" => battle.g("step"), "attacker" => battle.g("attacker"),
        "target" => battle.g("target")};
    }
    dict! {"seat" => st.active, "kind" => "main"}
}

pub fn pending_seat(st: &State) -> i64 {
    if st.phase == "game_over" {
        return 0;
    }
    if st.choice.t() {
        return st.choice.g("seat").i();
    }
    match st.phase {
        "first_player" => return st.chooser,
        "mulligan" => return st.mull_seat,
        _ => {}
    }
    if st.battle.t() && matches!(st.battle.g("step").s(), "block" | "counter") {
        return other(st.battle.g("seat").i());
    }
    st.active
}

/// Every action seat may take now (a frame decision lists at most CHOICE_CAP); empty if not deciding.
/// The state is left exactly as it was (an Event leaves the hand while its costs are checked).
/// The legal actions of a seat, in the engine's order. Remembered until the next apply: asking again for the same
/// seat (as is_legal does for the action about to be applied) gets the same list without working it out again.
pub fn legal_actions(st: &mut State, seat: i64) -> Vec<V> {
    if !memo_on() {
        return legal_actions_fresh(st, seat);
    }
    if let Some((s, list)) = &st.memo.legal {
        if *s == seat {
            return list.clone();
        }
    }
    let out = legal_actions_fresh(st, seat);
    st.memo.legal = Some((seat, out.clone()));
    out
}

/// What is remembered against what is worked out again now: None when they agree (the comparison tool asks at
/// every step), else which one differs.
pub fn memo_differs(st: &mut State) -> Option<&'static str> {
    if let Some(p) = &st.memo.powers {
        if *p != powers(st) {
            return Some("powers");
        }
    }
    if let Some((seat, list)) = st.memo.legal.clone() {
        if list != legal_actions_fresh(st, seat) {
            return Some("legal list");
        }
    }
    None
}

pub fn legal_actions_fresh(st: &mut State, seat: i64) -> Vec<V> {
    // one pass over a state that stays as it is (event_usable, which lifts a card out and puts it back, starts
    // the pass afresh both times): each permanent ability is judged on or off once
    let outer = st.memo.live.get_mut().is_some();
    if !outer {
        *st.memo.live.get_mut() = Some(Pass::default());
    }
    let out = legal_actions_listed(st, seat);
    if !outer {
        *st.memo.live.get_mut() = None;
    }
    out
}

fn legal_actions_listed(st: &mut State, seat: i64) -> Vec<V> {
    if pending_seat(st) != seat {
        return Vec::new();
    }
    if st.choice.t() {
        return choice_actions(st);
    }
    if st.phase == "first_player" {
        return vec![dict! {"kind" => "go_first", "first" => true}, dict! {"kind" => "go_first", "first" => false}];
    }
    if st.phase == "mulligan" {
        return vec![dict! {"kind" => "keep"}, dict! {"kind" => "mulligan"}];
    }
    if st.battle.t() && st.battle.g("step").s() == "block" {
        let mut out: Vec<V> = legal_blockers(st).iter().map(|i| dict! {"kind" => "block", "iid" => *i}).collect();
        out.push(dict! {"kind" => "no_block"});
        return out;
    }
    if st.battle.t() && st.battle.g("step").s() == "counter" {
        let mut out = counter_actions(st);
        out.push(dict! {"kind" => "no_counter"});
        return out;
    }
    main_actions(st, seat)
}

pub fn is_legal(st: &mut State, seat: i64, action: &V) -> bool {
    if pending_seat(st) != seat {
        return false;
    }
    if st.choice.t() {
        return valid_answer(st, action);
    }
    if action.g("kind").so() == "give_don" && action.has("don") {
        let ok = st.p(seat).z(Z_COST_AREA).iter().any(|d| !d.rested && V::Int(d.iid) == *action.g("don"));
        return ok && listed(st, seat, &dict! {"kind" => "give_don", "target" => action.g("target")});
    }
    listed(st, seat, action)
}

/// Whether the action is in the seat's legal list.
fn listed(st: &mut State, seat: i64, action: &V) -> bool {
    if let Some((s, list)) = &st.memo.legal {
        if *s == seat && memo_on() {
            return list.contains(action);
        }
    }
    legal_actions(st, seat).contains(action)
}

fn loop_key(st: &State) -> String {
    let mut zones: Vec<V> = Vec::new();
    for p in st.players.iter() {
        for z in p.zones.iter() {
            zones.push(V::from(z.iter().map(|o| V::from(vec![V::Int(o.iid), V::Bool(o.rested), V::Int(o.att.len() as i64)])).collect::<Vec<V>>()));
        }
    }
    let mut kinds: Vec<String> = st
        .effects
        .iter()
        .map(|r| dumps(&V::from(vec![r.g("kind").clone(), V::Str(r.g("what").so()), V::Str(r.g("keyword").so()), r.g("source").l()[0].clone()])))
        .collect();
    kinds.sort();
    kinds.dedup();
    let queue: Vec<V> = st.queue.iter().flat_map(|q| q.iter()).map(|e| V::from(vec![e.g("ab").clone(), e.g("src").l()[0].clone()])).collect();
    let frames: Vec<V> = st
        .frames
        .iter()
        .map(|f| V::from(vec![f.g("ab").clone(), f.g("src").l()[0].clone(), f.g("phase").clone(), f.g("stack").clone()]))
        .collect();
    let battle = if st.battle.t() {
        V::from(vec![st.battle.g("attacker").clone(), st.battle.g("target").clone(), st.battle.g("step").clone()])
    } else {
        V::Null
    };
    let mut out = dumps(&V::from(vec![V::from(zones), V::from(queue), V::from(frames), battle, V::Str(st.phase), V::Int(st.turn)]));
    out.push_str(&kinds.join("|"));
    out
}

/// Run frames, then queued effects, then battle steps, then turn phases until a decision or game over.
pub fn advance(st: &mut State, ev: &mut Vec<V>) {
    let mut seen: HashMap<String, usize> = HashMap::new();
    for step in 0..STEP_CAP {
        if st.phase == "game_over" || st.choice.t() {
            return;
        }
        if step >= LOOP_WATCH {
            let n = seen.entry(loop_key(st)).or_insert(0);
            *n += 1;
            if *n >= LOOP_REPEATS {
                end_game(st, ev, 0, "loop");
                return;
            }
        }
        if !st.frames.is_empty() {
            run_frames(st, ev);
        } else if !st.queue[0].is_empty() || !st.queue[1].is_empty() {
            start_next(st, ev);
        } else if st.battle.t() {
            if !battle_step(st, ev) {
                return;
            }
        } else if !turn_step(st, ev) {
            return;
        }
    }
    panic!("advance did not settle in {STEP_CAP} steps");
}

pub fn powers(st: &State) -> Vec<(i64, i64)> {
    // nothing changes the state during this pass: each permanent ability is judged on or off once, not per card
    let outer = st.memo.live.borrow().is_some();
    if !outer {
        *st.memo.live.borrow_mut() = Some(Pass::default());
    }
    let out = powers_all(st);
    if !outer {
        *st.memo.live.borrow_mut() = None;
    }
    out
}

/// How far the batch counter is set back when the pending question is one only a sealed seat gets: by its answer
/// (1) and by the second run of the step that asked (1). The counter then runs as in a game that never asked.
fn sealed_only(st: &mut State) -> i64 {
    if st.choice.t() {
        let c = &st.choice;
        return match (c.g("unusable").t() || c.g("forced").t() || c.g("extra").t(), c.g("key").s()) {
            (false, _) => 0,
            (true, "use") => 1,
            (true, _) => 2,
        };
    }
    let asked = st.battle.t() && st.battle.g("step").s() == "counter" && !st.battle.g("countered").t();
    (asked && !can_counter(st)) as i64
}

/// Apply one action the caller knows is legal (legal_actions or is_legal), run everything automatic and
/// return the events (none unless st.want_events).
pub fn apply_unchecked(st: &mut State, seat: i64, action: &V) -> Vec<V> {
    // what was remembered about the state as it stood goes before anything changes it
    let (known, _) = (st.memo.powers.take(), st.memo.legal.take());
    let before = match (st.want_events, known) {
        (false, _) => Vec::new(),
        (true, Some(p)) => p,
        (true, None) => powers(st),
    };
    let mut ev: Vec<V> = Vec::new();
    let kind = action.g("kind").s();
    st.batch += 1 - sealed_only(st);
    st.picked = Vec::new();
    if st.choice.t() {
        answer(st, action);
    } else {
        match kind {
            "go_first" => go_first(st, seat, action.g("first").t()),
            "keep" | "mulligan" => do_mulligan(st, &mut ev, seat, kind == "mulligan"),
            "play" => {
                let iid = action.g("iid").i();
                let (obj, is_event, price) = {
                    let card = find(st, iid).2;
                    (Obj::of(card), category(card) == "event", play_cost(st, seat, Z_HAND, card))
                };
                if is_event {
                    cast_event(st, &mut ev, seat, iid, "main");
                } else {
                    let steps = vec![dict! {"op" => "_play_hand", "iid" => iid, "cost" => price}];
                    push_frame(st, seat, obj, None, Some((V::from(steps), V::empty_list())), V::Null, false);
                }
            }
            "give_don" => {
                let don = st
                    .p(seat)
                    .z(Z_COST_AREA)
                    .iter()
                    .find(|d| !d.rested && action.get("don").map_or(true, |x| *x == V::Int(d.iid)))
                    .expect("give_don: no active DON!!")
                    .iid;
                let target = action.g("target").i();
                find(st, target);
                give_don(st, &mut ev, don, target);
            }
            "activate" => {
                let obj = Obj::of(find(st, action.g("iid").i()).2);
                push_frame(st, seat, obj, Some(action.g("effect").s()), None, V::Null, false);
            }
            "attack" => declare_attack(st, &mut ev, seat, action.g("iid").i(), action.g("target").i()),
            "end_turn" => st.phase = "end",
            "block" => block(st, &mut ev, seat, action.g("iid").i()),
            "no_block" => {
                st.battle.set("step", "counter");
                if st.want_events {
ev.push(dict! {"type" => "step", "step" => "counter"});
}
            }
            "counter" => use_counter(st, &mut ev, seat, action),
            "no_counter" => st.battle.set("step", "counter_done"),
            _ => {}
        }
    }
    advance(st, &mut ev);
    if st.want_events {
        let after = powers(st);
        for (iid, v) in after.iter() {
            if before.iter().find(|b| b.0 == *iid).map(|b| b.1) != Some(*v) {
                ev.push(dict! {"type" => "power_change", "iid" => *iid, "power" => *v});
            }
        }
        if memo_on() {
            st.memo.powers = Some(after);
        }
        ev
    } else {
        Vec::new()
    }
}

pub fn apply(st: &mut State, seat: i64, action: &V) -> Result<Vec<V>, String> {
    if !is_legal(st, seat, action) {
        return Err(format!("illegal action for seat {seat}: {}", dumps(action)));
    }
    Ok(apply_unchecked(st, seat, action))
}
