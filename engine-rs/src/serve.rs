//! The JSON-lines protocol of engine/serve.py (engine/PROTOCOL.md) on the Rust core: one reply line per
//! request line, the same ops, error codes, decision kinds and event kinds, the same hidden-information
//! masking and public card ids, the same key order in every reply.

use crate::ai;
use crate::core::*;
use crate::data::*;
use crate::dict;
use crate::game;
use crate::pyrand::PyRandom;
use crate::review;
use crate::state::*;
use crate::strong;
use crate::value::*;
use regex::Regex;
use std::collections::{HashMap, HashSet};

const ID_BASE: i64 = 101;
const ID_POOL: i64 = 899; // sealed games: the ids one seat's cards draw from
const DECK_SIZE: usize = 50;
const COPY_LIMIT: i64 = 4;
const ANY_NUMBER: &str = "you may have any number of this card in your deck";
const CARD_FIELDS: [&str; 14] =
    ["name", "category", "colors", "cost", "power", "counter", "life", "attributes", "types", "effect", "trigger", "keywords", "rarity", "set"];

type PErr = (&'static str, String);

fn fail<T>(code: &'static str, message: String) -> Result<T, PErr> {
    Err((code, message))
}

/// The ids the cards are known by. Every seat shares one id per card for the whole game (the first map alone),
/// except in a sealed game: there each seat has its own ids, a card gets one when the seat first sees it, and
/// loses it when it goes out of that seat's sight, so a card that comes back cannot be told from another copy.
pub struct Ids {
    sealed: bool,
    ids: [HashMap<i64, i64>; 2],
    iids: [HashMap<i64, i64>; 2],
    /// sealed games: the secret order in which a seat is handed its ids
    pool: [Vec<i64>; 2],
    /// sealed games: how many ids each seat has lost
    dropped: [i64; 2],
    known: [HashSet<i64>; 2],
    /// the cards revealed so far in the action whose events are being told
    fresh: HashSet<i64>,
    /// the cards of the open decision that its seat may not see, in listed order (blind_cards)
    blind: Vec<i64>,
}

impl Ids {
    fn of(&self, viewer: i64) -> usize {
        if self.sealed {
            (viewer - 1) as usize
        } else {
            0
        }
    }
}

pub struct Game {
    id: Sym,
    state: State,
    seats: [Sym; 2],
    seed: V,
    ids: Ids,
    events: Vec<(i64, V, V)>,
    seq: i64,
    step: i64,
    truth: bool,
    transcript: V,
}

#[derive(Default)]
pub struct Server {
    games: Vec<Game>,
    next: i64,
}

impl Server {
    /// The state digest of a game by id, "" when there is none.
    pub fn digest(&self, game: &str) -> String {
        self.games.iter().find(|g| g.id == game).map(|g| g.state.digest()).unwrap_or_default()
    }
}

fn zone_out(z: &str) -> Sym {
    match z {
        "leader" => "leader_area",
        "characters" => "character_area",
        "stage" => "stage_area",
        "attached" => "given_don",
        other => intern(other),
    }
}

fn public_zone(z: &str) -> bool {
    matches!(z, "trash" | "leader" | "characters" | "stage" | "cost_area" | "don_deck" | "resolving" | "attached")
}

fn phase_out(p: &str) -> Sym {
    match p {
        "setup" | "first_player" | "start_game" | "deal" => "setup",
        "refresh" | "refresh_b" => "refresh",
        "main_start" | "main" => "main",
        "end" | "end_b" | "end_c" | "end_d" => "end",
        other => intern(other),
    }
}

fn step_out(s: &str) -> Sym {
    if s == "counter_done" {
        "counter"
    } else {
        intern(s)
    }
}

fn decision_out(k: &str) -> Sym {
    match k {
        "choose" => "pick_cards",
        "top_bottom" => "top_or_bottom",
        "number" => "pick_number",
        "mode" => "pick_modes",
        other => intern(other),
    }
}

/// Python's repr() of a JSON value, for error messages.
fn py_repr(v: &V) -> String {
    match v {
        V::Null => "None".to_string(),
        V::Bool(true) => "True".to_string(),
        V::Bool(false) => "False".to_string(),
        V::Str(s) => {
            if s.contains('\'') && !s.contains('"') {
                format!("\"{}\"", s)
            } else {
                format!("'{}'", s.replace('\\', "\\\\").replace('\'', "\\'"))
            }
        }
        V::List(l) => format!("[{}]", l.iter().map(py_repr).collect::<Vec<String>>().join(", ")),
        V::Dict(d) => format!("{{{}}}", d.iter().map(|(k, x)| format!("{}: {}", py_repr(&V::Str(k)), py_repr(x))).collect::<Vec<String>>().join(", ")),
        other => dumps(other),
    }
}

/// Python's int() of a JSON value: None where it raises.
fn py_int(v: &V) -> Option<i64> {
    match v {
        V::Int(n) => Some(*n),
        V::Bool(b) => Some(*b as i64),
        V::Float(f) if f.is_finite() => Some(f.trunc() as i64),
        V::Str(s) => s.trim().replace('_', "").parse::<i64>().ok(),
        _ => None,
    }
}

fn str_list(items: &[Sym]) -> V {
    V::from(items.iter().map(|s| V::Str(s)).collect::<Vec<V>>())
}

fn public_ids(id_seed: &V, count: i64, sealed: bool) -> Ids {
    let mut out = Ids {
        sealed,
        ids: Default::default(),
        iids: Default::default(),
        pool: Default::default(),
        dropped: [0, 0],
        known: Default::default(),
        fresh: HashSet::new(),
        blind: Vec::new(),
    };
    let seed = id_seed.as_py_str();
    if sealed {
        for seat in 1..=2 {
            let mut ids: Vec<i64> = (ID_BASE..ID_BASE + ID_POOL).collect();
            PyRandom::from_str(&format!("{seed}:seat-ids:{seat}")).shuffle(&mut ids);
            out.pool[seat - 1] = ids;
        }
        return out;
    }
    let mut ids: Vec<i64> = (ID_BASE..ID_BASE + count).collect();
    PyRandom::from_str(&format!("{seed}:public-ids")).shuffle(&mut ids);
    for iid in 1..=count {
        out.ids[0].insert(iid, ids[(iid - 1) as usize]);
        out.iids[0].insert(ids[(iid - 1) as usize], iid);
    }
    out
}

/// The id viewer knows a card by; a card without one gets the next.
fn pid(ids: &mut Ids, viewer: i64, iid: i64) -> i64 {
    let k = ids.of(viewer);
    if let Some(p) = ids.ids[k].get(&iid) {
        return *p;
    }
    let n = ids.iids[k].len() as i64 + ids.dropped[k];
    let pool = &ids.pool[k];
    let p = if (n as usize) < pool.len() { pool[n as usize] } else { ID_BASE + n.max(ids.ids[k].len() as i64) + pool.len() as i64 };
    ids.ids[k].insert(iid, p);
    ids.iids[k].insert(p, iid);
    p
}

/// Sealed games: a card out of viewer's sight has no id for it any more; it returns under a new one.
fn forget_id(ids: &mut Ids, viewer: i64, iid: i64) {
    let k = ids.of(viewer);
    if ids.sealed {
        if let Some(p) = ids.ids[k].remove(&iid) {
            ids.iids[k].remove(&p);
            ids.dropped[k] += 1;
        }
    }
}

/// Sealed games: every card a seat can see has its id before anyone asks, so ids never depend on who asked first.
fn settle_ids(st: &State, ids: &mut Ids) {
    if !ids.sealed {
        return;
    }
    for viewer in 1..=2 {
        for p in st.players.iter() {
            for (zone, cards) in p.zones.iter().enumerate() {
                for obj in cards.iter() {
                    if visible(ids, viewer, p.seat, zone as u8, obj) {
                        pid(ids, viewer, obj.iid);
                    }
                    for don in obj.att.iter() {
                        pid(ids, viewer, don.iid);
                    }
                }
            }
        }
    }
}

/// settle_ids, and the ids of the cards the open decision lists: a search lists cards of the seat's own deck, which it
/// sees nowhere else, and a replay or a second engine asks nothing (serve.py, settle_ids).
fn settle(g: &mut Game) {
    settle_ids(&g.state, &mut g.ids);
    if g.ids.sealed && g.state.choice.t() {
        let seat = g.state.choice.g("seat").i();
        decision(g, seat);
    }
}

fn visible(ids: &Ids, viewer: i64, seat: i64, zone: u8, obj: &Card) -> bool {
    public_zone(zname(zone)) || (zone == Z_HAND && seat == viewer) || (zone == Z_LIFE && obj.face_up) || ids.known[(viewer - 1) as usize].contains(&obj.iid)
}

/// Sealed games: the cards of the open decision that its seat may not see. It lists them under one-time ids
/// (1, 2, ... in this order): a card's own id would let the seat follow that card.
fn blind_cards(st: &State, ids: &Ids) -> Vec<i64> {
    let c = &st.choice;
    let mut blind: Vec<i64> = Vec::new();
    if !c.t() || !ids.sealed {
        return blind;
    }
    let seat = c.g("seat").i();
    let effects = c.g("purpose").so() == "effects";
    let mut listed: Vec<&V> = c.g("options").l().iter().collect();
    if !effects {
        listed.extend(c.g("ids").l().iter());
    }
    listed.push(c.g("target"));
    listed.push(c.g("source"));
    if effects {
        listed.extend(st.queue.iter().flat_map(|q| q.iter()).map(|e| &e.g("src").l()[0]));
    }
    // searched_card: its own deck is looked at
    let searching = c.g("kind").s() == "choose" && !c.g("hidden").t();
    for x in listed {
        let V::Int(iid) = x else { continue };
        if let Some((s, zone, obj)) = locate(st, *iid) {
            if !blind.contains(iid) && !visible(ids, seat, s, zone, obj) && !(searching && s == seat && zone == Z_DECK) {
                blind.push(*iid);
            }
        }
    }
    blind
}

/// The id a decision lists a card under: its own, or its one-time id when the deciding seat may not see it.
fn asked_id(ids: &mut Ids, viewer: i64, iid: i64) -> i64 {
    match ids.blind.iter().position(|b| *b == iid) {
        Some(k) => k as i64 + 1,
        None => pid(ids, viewer, iid),
    }
}

fn option_card(st: &State, ids: &mut Ids, viewer: i64, iid: i64) -> V {
    match locate(st, iid) {
        None => dict! {"id" => pid(ids, viewer, iid), "number" => V::Null, "seat" => V::Null, "zone" => V::Null},
        Some((seat, zone, obj)) => {
            let number = if visible(ids, viewer, seat, zone, obj) { V::Str(obj.number()) } else { V::Null };
            dict! {"id" => asked_id(ids, viewer, iid), "number" => number, "seat" => seat, "zone" => zone_out(zname(zone))}
        }
    }
}

fn searched_card(st: &State, ids: &mut Ids, viewer: i64, iid: i64) -> V {
    let mut out = option_card(st, ids, viewer, iid);
    match locate(st, iid) {
        Some((seat, zone, obj)) if out.g("number").is_null() && seat == viewer && zone == Z_DECK => {
            out.set("id", pid(ids, viewer, iid));
            out.set("number", obj.number());
            out.set("searched", true);
            out
        }
        _ => out,
    }
}

/// The id of a card named by id alone; in a sealed game null once the card is out of viewer's sight.
fn table_id(st: &State, ids: &mut Ids, viewer: i64, iid: i64) -> V {
    if !ids.sealed || ids.ids[ids.of(viewer)].contains_key(&iid) {
        return V::Int(pid(ids, viewer, iid));
    }
    match locate(st, iid) {
        Some((seat, zone, obj)) if visible(ids, viewer, seat, zone, obj) => V::Int(pid(ids, viewer, iid)),
        _ => V::Null,
    }
}

fn printed_text(ab: &Ability) -> Sym {
    let number = ab.id.split('#').next().unwrap_or("");
    match db().by_num.get(number) {
        Some(n) => info(*n).record.g(if ab.v.g("source").so() == "trigger" { "trigger" } else { "effect" }).so(),
        None => "",
    }
}

/// The printed line an ability comes from ('' when the engine has no such ability).
fn ability_text(ab_id: &V) -> Sym {
    let ab = match ab_id {
        V::Str(id) if !id.is_empty() => match db().ability.get(id) {
            Some(a) => *a,
            None => return "",
        },
        _ => return "",
    };
    let text = printed_text(ab);
    let lines: Vec<&str> = text.split('\n').collect();
    match ab.v.g("line") {
        V::Int(k) if *k >= 0 && (*k as usize) < lines.len() => intern(lines[*k as usize]),
        _ => text,
    }
}

fn mode_steps(node: &V, out: &mut Vec<V>) {
    match node {
        V::Dict(d) => {
            if node.g("op").so() == "mode" {
                out.push(node.clone());
            }
            for (_, v) in d.iter() {
                mode_steps(v, out);
            }
        }
        V::List(l) => {
            for v in l.iter() {
                mode_steps(v, out);
            }
        }
        _ => {}
    }
}

fn option_steps(option: &V) -> V {
    let o = option.l();
    if o.len() == 1 && o[0].g("op").so() == "if" {
        o[0].g("then").clone()
    } else {
        option.clone()
    }
}

fn step_words(step: &V) -> Option<String> {
    let op = step.g("op").so();
    let empty = V::empty_dict();
    let to = if step.g("target").t() { step.g("target") } else { &empty };
    let n = step.g("n");
    if to.has("ref") || to.has("in") {
        let spot = step.g("pos");
        let face = if step.g("face_up").t() { " face-up" } else { "" };
        return match op {
            "ko" => Some("K.O. it.".to_string()),
            "rest" => Some("Rest it.".to_string()),
            "bounce" => Some("Return it to the owner's hand.".to_string()),
            "play" => Some("Play it.".to_string()),
            "to_deck" if spot.t() => Some(format!("Place it at the {} of the owner's deck.", spot.so())),
            "to_life" if spot.t() && (!step.has("side") || step.g("side").so() == "you") => {
                Some(format!("Add it to the {} of your Life cards{}.", spot.so(), face))
            }
            _ => None,
        };
    }
    let num_text = |v: &V| match v {
        V::Null => "None".to_string(),
        other => dumps(other),
    };
    if op == "discard" && step.g("side").so() == "you" {
        return Some(format!("Trash {} card{} from your hand.", num_text(n), if *n == V::Int(1) { "" } else { "s" }));
    }
    if op == "rest" && to.g("side").so() == "you" && *to.g("cat") == str_list(&["don"]) && to.g("n").t() {
        return Some(format!("Rest {} of your DON!! cards.", num_text(to.g("n"))));
    }
    let give = if step.g("to").t() { step.g("to") } else { &empty };
    let side = match give.g("side").so() {
        "you" => Some("your"),
        "opponent" => Some("your opponent's"),
        _ => None,
    };
    if let (true, Some(side)) = (op == "don_give", side) {
        if *give.g("cat") == str_list(&["leader", "character"]) && *give.g("n") == V::Int(1) {
            let source = if step.g("source_side").so() == "opponent" { "your opponent's" } else { "your" };
            return Some(format!(
                "Give {}{} of {} DON!! cards to {} Leader or 1 of {} Characters.",
                if step.g("up_to").t() { "up to " } else { "" },
                num_text(n),
                source,
                side,
                if side != "your" { "their" } else { side }
            ));
        }
    }
    None
}

fn inline_words(text: &str, options: &[V]) -> Option<Vec<String>> {
    if options.iter().any(|o| o.l().len() != 1) {
        return None;
    }
    let verbs: Vec<&str> = options
        .iter()
        .map(|o| match o.l()[0].g("op").so() {
            "ko" => "K.O.",
            "rest" => "Rest",
            _ => "",
        })
        .collect();
    if verbs.iter().all(|v| !v.is_empty()) {
        let pattern = format!("(?i){} (.+)$", verbs.iter().map(|v| regex::escape(v)).collect::<Vec<String>>().join(" or "));
        if let Some(hit) = Regex::new(&pattern).ok().and_then(|re| re.captures(text).map(|c| c[1].to_string())) {
            return Some(verbs.iter().map(|v| format!("{v} {hit}")).collect());
        }
    }
    let gains: Vec<String> = options
        .iter()
        .map(|o| match o.l()[0].g("keyword") {
            V::Str(k) => format!("[{k}]"),
            _ => "[None]".to_string(),
        })
        .collect();
    let re = Regex::new(r"([^:,.]+ gains) ((?:\[[^\]]+\](?:, | or )?)+)( [^.]+\.|\.)").unwrap();
    if let Some(hit) = re.captures(text) {
        let found: Vec<String> = Regex::new(r"\[[^\]]+\]").unwrap().find_iter(&hit[2]).map(|m| m.as_str().to_string()).collect();
        if found == gains {
            let who = hit[1].trim();
            let mut chars = who.chars();
            let head: String = chars.next().map(|c| c.to_uppercase().collect()).unwrap_or_default();
            let tail: String = chars.collect();
            return Some(gains.iter().map(|g| format!("{head}{tail} {g}{}", &hit[3])).collect());
        }
    }
    None
}

fn mode_texts(ab_id: &V, count: i64) -> V {
    let numbered = V::from((0..count).map(|i| V::Str(intern(&format!("Option {}", i + 1)))).collect::<Vec<V>>());
    let ab = match ab_id {
        V::Str(id) if !id.is_empty() => match db().ability.get(id) {
            Some(a) => *a,
            None => return numbered,
        },
        _ => return numbered,
    };
    let mut modes = Vec::new();
    mode_steps(&ab.v, &mut modes);
    if modes.len() != 1 || modes[0].g("options").l().len() as i64 != count {
        return numbered;
    }
    if let V::Int(line) = ab.v.g("line") {
        let all: Vec<&str> = printed_text(ab).split('\n').collect();
        let from = (((*line + 1).max(0)) as usize).min(all.len());
        let rest: Vec<&str> = if *line + 1 < 0 { all[(all.len() as i64 + *line + 1).max(0) as usize..].to_vec() } else { all[from..].to_vec() };
        let end = rest.iter().position(|row| !(row.starts_with('\u{2022}') || row.starts_with("- "))).unwrap_or(rest.len());
        if end as i64 == count {
            return V::from(
                rest[..end].iter().map(|row| V::Str(intern(row.trim_start_matches(|c| c == '\u{2022}' || c == '-' || c == ' ').trim()))).collect::<Vec<V>>(),
            );
        }
    }
    let options: Vec<V> = modes[0].g("options").l().iter().map(option_steps).collect();
    if let Some(inline) = inline_words(ability_text(ab_id), &options) {
        return V::from(inline.iter().map(|s| V::Str(intern(s))).collect::<Vec<V>>());
    }
    let words: Vec<Vec<Option<String>>> = options
        .iter()
        .map(|option| option.l().iter().filter(|s| !options.iter().all(|o| o.l().contains(s))).map(step_words).collect())
        .collect();
    let told: Vec<String> = words.iter().map(|row| row.iter().flatten().filter(|w| !w.is_empty()).cloned().collect::<Vec<String>>().join(" ")).collect();
    let distinct: HashSet<&String> = told.iter().collect();
    if words.iter().all(|row| !row.is_empty() && !row.contains(&None)) && distinct.len() as i64 == count {
        V::from(told.iter().map(|s| V::Str(intern(s))).collect::<Vec<V>>())
    } else {
        numbered
    }
}

fn card_fields(out: &mut V, rec: &V) {
    for k in CARD_FIELDS {
        out.set(k, rec.g(k).clone());
    }
}

fn card_info(num: u16) -> V {
    let ci = info(num);
    let mut out = dict! {"number" => ci.number};
    card_fields(&mut out, &ci.record);
    out.set(
        "abilities",
        ci.all.iter().map(|a| dict! {"id" => a.id, "kind" => a.kind, "text" => ability_text(&V::Str(a.id))}).collect::<Vec<V>>(),
    );
    out
}

// ---------- the view of the game for one seat ----------

fn field_card(st: &State, ids: &mut Ids, viewer: i64, seat: i64, zone: u8, obj: &Card) -> V {
    let mut out = dict! {"id" => pid(ids, viewer, obj.iid), "number" => obj.number(), "rested" => obj.rested};
    if zone == Z_LEADER || zone == Z_CHARACTERS {
        out.set("power", power_at(st, seat, zone, obj, 0));
        out.set("don", obj.att.iter().map(|d| pid(ids, viewer, d.iid)).collect::<Vec<i64>>());
        let mut kws = keywords_at(st, seat, zone, obj, 0);
        kws.sort();
        out.set("keywords", str_list(&kws));
    }
    if zone == Z_CHARACTERS || zone == Z_STAGE {
        out.set("cost", cost_at(st, seat, zone, obj, 0));
        out.set("played_turn", obj.played);
    }
    out
}

fn seat_view(st: &State, ids: &mut Ids, viewer: i64, seat: i64) -> V {
    let p = st.p(seat);
    let life: Vec<V> = p
        .z(Z_LIFE)
        .iter()
        .map(|c| if c.face_up { dict! {"face_up" => true, "id" => pid(ids, viewer, c.iid), "number" => c.number()} } else { dict! {"face_up" => false} })
        .collect();
    let leader = field_card(st, ids, viewer, seat, Z_LEADER, p.leader());
    let characters: Vec<V> = p.z(Z_CHARACTERS).iter().map(|c| field_card(st, ids, viewer, seat, Z_CHARACTERS, c)).collect();
    let stage: Vec<V> = p.z(Z_STAGE).iter().map(|c| field_card(st, ids, viewer, seat, Z_STAGE, c)).collect();
    let cost_area: Vec<V> = p.z(Z_COST_AREA).iter().map(|d| dict! {"id" => pid(ids, viewer, d.iid), "rested" => d.rested}).collect();
    let hand = if seat == viewer {
        V::from(
            p.z(Z_HAND)
                .iter()
                .map(|c| {
                    dict! {"id" => pid(ids, viewer, c.iid), "number" => c.number(), "category" => category(c),
                    "cost" => play_cost(st, seat, Z_HAND, c), "counter" => counter_at(st, seat, c, 0)}
                })
                .collect::<Vec<V>>(),
        )
    } else {
        V::Null
    };
    let trash: Vec<V> = p.z(Z_TRASH).iter().map(|c| dict! {"id" => pid(ids, viewer, c.iid), "number" => c.number()}).collect();
    let resolving: Vec<V> = p.z(Z_RESOLVING).iter().map(|c| dict! {"id" => pid(ids, viewer, c.iid), "number" => c.number()}).collect();
    dict! {"seat" => seat, "leader" => leader, "character_area" => characters, "stage_area" => stage, "cost_area" => cost_area,
    "don_active" => p.z(Z_COST_AREA).iter().filter(|d| !d.rested).count() as i64,
    "don_rested" => p.z(Z_COST_AREA).iter().filter(|d| d.rested).count() as i64,
    "don_deck_count" => p.z(Z_DON_DECK).len() as i64, "hand" => hand, "hand_count" => p.z(Z_HAND).len() as i64,
    "deck_count" => p.z(Z_DECK).len() as i64, "life" => life, "life_count" => p.z(Z_LIFE).len() as i64,
    "trash" => trash, "resolving" => resolving}
}

fn result_of(st: &State) -> V {
    dict! {"winner" => st.winner, "draw" => st.draw, "reason" => st.reason}
}

fn view(g: &mut Game, viewer: i64) -> V {
    let st = &g.state;
    let ids = &mut g.ids;
    let battle = if st.battle.t() {
        dict! {"attacker" => table_id(st, ids, viewer, st.battle.g("attacker").i()), "target" => table_id(st, ids, viewer, st.battle.g("target").i()),
        "step" => step_out(st.battle.g("step").s())}
    } else {
        st.battle.clone()
    };
    let over = st.phase == "game_over";
    let you = seat_view(st, ids, viewer, viewer);
    let opponent = seat_view(st, ids, viewer, other(viewer));
    dict! {"game" => g.id, "seat" => viewer, "seq" => g.seq, "decision" => g.step, "turn" => st.turn, "active_seat" => st.active,
    "first_seat" => st.first, "phase" => phase_out(st.phase), "battle" => battle,
    "result" => if over { result_of(st) } else { V::Null }, "you" => you, "opponent" => opponent}
}

// ---------- decisions ----------

fn choice_out(st: &State, ids: &mut Ids, seat: i64, act: &V) -> V {
    let kind = act.g("kind").s();
    let card = act.get("iid").map(|i| find(st, i.i()).2);
    match kind {
        "go_first" => dict! {"do" => if act.g("first").t() { "go_first" } else { "go_second" }},
        "keep" => dict! {"do" => "keep_hand"},
        "mulligan" => dict! {"do" => "redraw_hand"},
        "end_turn" => dict! {"do" => "end_turn"},
        "no_block" => dict! {"do" => "no_block"},
        "no_counter" => dict! {"do" => "no_counter"},
        "play" => {
            let c = card.unwrap();
            dict! {"do" => "play_card", "card" => pid(ids, seat, c.iid), "number" => c.number(), "category" => category(c),
            "cost" => play_cost(st, seat, Z_HAND, c)}
        }
        "give_don" => dict! {"do" => "give_don", "card" => pid(ids, seat, act.g("target").i())},
        "activate" => {
            let c = card.unwrap();
            dict! {"do" => "activate_effect", "card" => pid(ids, seat, c.iid), "number" => c.number(), "effect" => act.g("effect"),
            "text" => ability_text(act.g("effect"))}
        }
        "attack" => dict! {"do" => "attack", "card" => pid(ids, seat, act.g("iid").i()), "target" => pid(ids, seat, act.g("target").i())},
        "block" => dict! {"do" => "block", "card" => pid(ids, seat, act.g("iid").i())},
        "counter" => {
            let c = card.unwrap();
            let mut out = dict! {"do" => "counter", "card" => pid(ids, seat, c.iid), "number" => c.number(), "category" => category(c),
            "counter" => counter_at(st, seat, c, 0)};
            if act.has("target") {
                out.set("target", pid(ids, seat, act.g("target").i()));
            }
            out
        }
        "choose" => dict! {"do" => "pick_cards", "cards" => act.g("targets").l().iter().map(|i| asked_id(ids, seat, i.i())).collect::<Vec<i64>>()},
        "order" => {
            if st.choice.g("purpose").so() == "effects" {
                dict! {"do" => "order", "order" => act.g("ids")}
            } else {
                dict! {"do" => "order", "order" => act.g("ids").l().iter().map(|i| asked_id(ids, seat, i.i())).collect::<Vec<i64>>()}
            }
        }
        "top_bottom" => dict! {"do" => "top_or_bottom",
        "top" => act.g("top").l().iter().map(|i| asked_id(ids, seat, i.i())).collect::<Vec<i64>>(),
        "bottom" => act.g("bottom").l().iter().map(|i| asked_id(ids, seat, i.i())).collect::<Vec<i64>>()},
        "number" => dict! {"do" => "pick_number", "value" => act.g("value")},
        "mode" => dict! {"do" => "pick_modes", "modes" => act.g("picks")},
        "answer" => dict! {"do" => if act.g("yes").t() { "yes" } else { "no" }},
        _ => dict! {"do" => if act.g("use").t() { "use_trigger" } else { "skip_trigger" }},
    }
}

fn iid_of(ids: &Ids, seat: i64, public: &V) -> V {
    let back = &ids.iids[ids.of(seat)];
    match public {
        V::Int(p) => V::from(back.get(p).cloned()),
        V::Bool(b) => V::from(back.get(&(*b as i64)).cloned()),
        _ => V::Null,
    }
}

/// Ids of a decision's cards back to engine instance ids, one-time ids first.
fn ids_in(ids: &Ids, seat: i64, list: &V) -> V {
    let one = |i: &V| match i {
        V::Int(_) | V::Bool(_) if 1 <= i.i() && i.i() <= ids.blind.len() as i64 => V::Int(ids.blind[i.i() as usize - 1]),
        _ => iid_of(ids, seat, i),
    };
    match list {
        V::List(l) => V::from(l.iter().map(one).collect::<Vec<V>>()),
        _ => V::from(vec![V::Null]),
    }
}

/// A protocol answer as the engine action it names; None when it names nothing the engine knows.
fn engine_action(st: &State, ids: &Ids, seat: i64, answer: &V) -> Option<V> {
    let one = iid_of(ids, seat, answer.g("card"));
    Some(match answer.g("do").so() {
        "go_first" => dict! {"kind" => "go_first", "first" => true},
        "go_second" => dict! {"kind" => "go_first", "first" => false},
        "keep_hand" => dict! {"kind" => "keep"},
        "redraw_hand" => dict! {"kind" => "mulligan"},
        "end_turn" => dict! {"kind" => "end_turn"},
        "no_block" => dict! {"kind" => "no_block"},
        "no_counter" => dict! {"kind" => "no_counter"},
        "yes" => dict! {"kind" => "answer", "yes" => true},
        "no" => dict! {"kind" => "answer", "yes" => false},
        "use_trigger" => dict! {"kind" => "trigger", "use" => true},
        "skip_trigger" => dict! {"kind" => "trigger", "use" => false},
        "play_card" => dict! {"kind" => "play", "iid" => one, "from_zone" => "hand"},
        "give_don" => {
            let mut out = dict! {"kind" => "give_don", "target" => one};
            if answer.has("don") {
                out.set("don", iid_of(ids, seat, answer.g("don")));
            }
            out
        }
        "activate_effect" => dict! {"kind" => "activate", "iid" => one, "effect" => answer.g("effect")},
        "attack" => dict! {"kind" => "attack", "iid" => one, "target" => iid_of(ids, seat, answer.g("target"))},
        "block" => dict! {"kind" => "block", "iid" => one},
        "counter" => {
            let mut out = dict! {"kind" => "counter", "iid" => one};
            if answer.has("target") {
                out.set("target", iid_of(ids, seat, answer.g("target")));
            }
            out
        }
        "pick_cards" => dict! {"kind" => "choose", "targets" => ids_in(ids, seat, answer.g("cards"))},
        "order" => {
            if st.choice.g("purpose").so() == "effects" {
                dict! {"kind" => "order", "ids" => answer.g("order")}
            } else {
                dict! {"kind" => "order", "ids" => ids_in(ids, seat, answer.g("order"))}
            }
        }
        "top_or_bottom" => dict! {"kind" => "top_bottom", "top" => ids_in(ids, seat, answer.g("top")), "bottom" => ids_in(ids, seat, answer.g("bottom"))},
        "pick_number" => dict! {"kind" => "number", "value" => answer.g("value")},
        "pick_modes" => dict! {"kind" => "mode", "picks" => answer.g("modes")},
        _ => return None,
    })
}

fn frame_details(st: &State, ids: &mut Ids, viewer: i64, c: &V, out: &mut V) {
    let kind = c.g("kind").s();
    out.set("purpose", c.g("purpose").clone());
    out.set("ability", c.g("ability").clone());
    out.set("text", ability_text(c.g("ability")));
    let source = if c.g("source").t() { option_card(st, ids, viewer, c.g("source").i()) } else { V::Null };
    out.set("source", source);
    let frame = c.gi("frame", -1);
    match kind {
        "choose" => {
            let paying = 0 <= frame && (frame as usize) < st.frames.len() && st.frames[frame as usize].g("phase").s() == "cost";
            let hidden = c.g("hidden").t();
            let card = |ids: &mut Ids, i: i64| if hidden { option_card(st, ids, viewer, i) } else { searched_card(st, ids, viewer, i) };
            let options: Vec<V> = c.g("options").l().iter().map(|i| card(ids, i.i())).collect();
            out.set("options", options);
            out.set("min", c.g("min").clone());
            out.set("max", c.g("max").clone());
            out.set("paying_cost", paying);
            out.set("set_rule", c.g("rule").t());
            let source = if c.g("source").t() { card(ids, c.g("source").i()) } else { V::Null };
            out.set("source", source);
        }
        "order" if c.g("purpose").so() == "effects" => {
            let mut effects = Vec::new();
            for q in c.g("ids").l() {
                if let Some(e) = st.queue.iter().flat_map(|x| x.iter()).find(|e| e.g("qid") == q) {
                    effects.push(dict! {"effect" => q, "ability" => e.g("ab"), "text" => ability_text(e.g("ab")),
                    "card" => option_card(st, ids, viewer, e.g("src").l()[0].i())});
                }
            }
            out.set("effects", effects);
        }
        "order" | "top_bottom" => {
            let cards: Vec<V> = c.g("ids").l().iter().map(|i| option_card(st, ids, viewer, i.i())).collect();
            out.set("cards", cards);
            out.set("one_end_for_all", c.g("whole").t());
        }
        "number" => {
            out.set("min", c.g("min").clone());
            out.set("max", c.g("max").clone());
        }
        "mode" => {
            out.set("count", c.g("count").clone());
            out.set("pick", c.g("pick").clone());
            out.set("mode_texts", mode_texts(c.g("ability"), c.g("count").i()));
        }
        "yes_no" if c.g("target").t() => {
            out.set("target", option_card(st, ids, viewer, c.g("target").i()));
            out.set("process", c.g("process").clone());
        }
        "trigger" => {
            let card = dict! {"id" => pid(ids, viewer, c.g("iid").i()), "number" => c.g("num"), "seat" => viewer, "zone" => "life"};
            out.set("card", card.clone());
            out.set("source", card);
        }
        _ => {}
    }
}

fn decision(g: &mut Game, viewer: i64) -> V {
    let pend = game::pending(&g.state);
    let mut out = dict! {"game" => g.id, "decision" => g.step, "seq" => g.seq};
    let p_kind = pend.g("kind").s();
    if p_kind == "game_over" {
        out.set("kind", "game_over");
        out.set("deciding_seat", 0i64);
        out.set("yours", false);
        out.set("result", result_of(&g.state));
        return out;
    }
    let kind = decision_out(p_kind);
    if pend.g("seat").i() != viewer {
        out.set("kind", "waiting");
        out.set("deciding_seat", pend.g("seat").clone());
        out.set("yours", false);
        out.set("waiting_on", if matches!(p_kind, "first_player" | "mulligan" | "main" | "block" | "counter") { kind } else { "effect" });
        return out;
    }
    let acts = game::legal_actions(&mut g.state, viewer);
    let st = &g.state;
    let ids = &mut g.ids;
    ids.blind = blind_cards(st, ids);
    out.set("kind", kind);
    out.set("deciding_seat", viewer);
    out.set("yours", true);
    let choices: Vec<V> = acts
        .iter()
        .enumerate()
        .map(|(n, a)| {
            let mut c = dict! {"n" => n as i64};
            for (k, v) in choice_out(st, ids, viewer, a).d() {
                c.set(k, v.clone());
            }
            c
        })
        .collect();
    out.set("choices", choices);
    if p_kind == "block" || p_kind == "counter" {
        out.set("attacker", table_id(st, ids, viewer, pend.g("attacker").i()));
        out.set("target", table_id(st, ids, viewer, pend.g("target").i()));
    }
    if st.choice.t() {
        let c = st.choice.clone();
        frame_details(st, ids, viewer, &c, &mut out);
    }
    out
}

// ---------- events ----------

fn known_card(st: &State, ids: &mut Ids, viewer: i64, iid: i64) -> V {
    match locate(st, iid) {
        Some((seat, zone, obj)) if visible(ids, viewer, seat, zone, obj) => dict! {"id" => pid(ids, viewer, iid), "number" => obj.number()},
        _ => V::Null,
    }
}

fn shown(st: &State, ids: &mut Ids, viewer: i64, iids: &[i64]) -> Vec<V> {
    ids.known[(viewer - 1) as usize].extend(iids.iter().cloned());
    iids.iter().map(|i| dict! {"id" => pid(ids, viewer, *i), "number" => find(st, *i).2.number()}).collect()
}

/// Whether viewer sees the card's face where it lies, whatever it remembers.
fn in_sight(st: &State, viewer: i64, iid: i64) -> bool {
    match locate(st, iid) {
        Some((seat, zone, obj)) => public_zone(zname(zone)) || (zone == Z_HAND && seat == viewer) || (zone == Z_LIFE && obj.face_up),
        None => false,
    }
}

/// Sealed games: the other seat moved some of these cards about where viewer could not follow, so viewer no longer
/// knows which of them a card it once saw is. One that lies open is not lost.
fn lose_track(st: &State, ids: &mut Ids, viewer: i64, iids: &[i64]) {
    for iid in iids {
        if ids.sealed && !in_sight(st, viewer, *iid) {
            ids.known[(viewer - 1) as usize].remove(iid);
            forget_id(ids, viewer, *iid);
        }
    }
}

/// The cards of seat's deck or hand when the event being told happened; later: the events of the action after it. A card
/// that came later was not there yet, one that left later still was. A game with no sealed seat takes the zone as it is.
fn lay_then(st: &State, ids: &Ids, later: &[V], seat: i64, zone: u8) -> HashSet<i64> {
    let mut lay: HashSet<i64> = st.p(seat).z(zone).iter().map(|c| c.iid).collect();
    let name = zname(zone);
    for e in later.iter().rev().filter(|_| ids.sealed) {
        if e.g("type").s() == "zone_move" && e.g("seat").i() == seat {
            if e.g("from").s() == name {
                lay.insert(e.g("iid").i());
            } else if e.g("to").s() == name {
                lay.remove(&e.g("iid").i());
            }
        }
    }
    lay
}

/// One engine event as viewer may see it (later: the events of the action after it); None for a timing window that
/// changes nothing.
fn event_out(st: &State, ids: &mut Ids, viewer: i64, e: &V, later: &[V]) -> Option<V> {
    let t = e.g("type").s();
    let p = |ids: &mut Ids, key: &str| if e.g(key).t() { table_id(st, ids, viewer, e.g(key).i()) } else { V::Null };
    Some(match t {
        "start_of_turn" | "start_of_main" | "end_phase" | "battles" => return None,
        "zone_move" => {
            let (from, to, iid, seat) = (e.g("from").s(), e.g("to").s(), e.g("iid").i(), e.g("seat").i());
            if from == "hand" && seat != viewer && !public_zone(to) && !ids.fresh.contains(&iid) {
                // the other hand gave up a card face-down, not one it had just revealed: any card in it may be the one
                let mut hand = vec![iid];
                hand.extend(lay_then(st, ids, later, seat, Z_HAND));
                lose_track(st, ids, viewer, &hand);
            }
            let known = &ids.known[(viewer - 1) as usize];
            let seen = public_zone(from) || public_zone(to) || known.contains(&iid) || (seat == viewer && (from == "hand" || to == "hand"));
            let card = if seen { dict! {"id" => pid(ids, viewer, iid), "number" => e.g("num")} } else { V::Null };
            if !public_zone(to) && !(seat == viewer && to == "hand") {
                ids.known[(viewer - 1) as usize].remove(&iid);
                forget_id(ids, viewer, iid);
            }
            dict! {"kind" => "card_moved", "seat" => seat, "from" => zone_out(from), "to" => zone_out(to), "reason" => e.g("reason"), "card" => card}
        }
        "life_lost" => dict! {"kind" => "life_lost", "seat" => e.g("seat"), "life_count" => e.g("life"), "to" => zone_out(e.g("to").s())},
        "rest" | "activate" => dict! {"kind" => if t == "rest" { "card_rested" } else { "card_set_active" }, "seat" => e.g("seat"), "card" => p(ids, "iid")},
        "don_attach" | "don_detach" => {
            let carrier = if t == "don_attach" { p(ids, "target") } else { p(ids, "carrier") };
            let don = p(ids, "don");
            dict! {"kind" => if t == "don_attach" { "don_given" } else { "don_taken_back" }, "seat" => e.g("seat"), "don" => don, "card" => carrier}
        }
        "don_return" => dict! {"kind" => "don_returned", "seat" => e.g("seat"),
        "dons" => e.g("dons").l().iter().map(|i| pid(ids, viewer, i.i())).collect::<Vec<i64>>(), "count" => e.g("count")},
        "ko" | "play" | "event_cast" | "trigger_used" => {
            let name = match t {
                "ko" => "knocked_out",
                "play" => "card_played",
                "event_cast" => "event_activated",
                _ => "trigger_activated",
            };
            let mut out = dict! {"kind" => name, "seat" => e.g("seat"), "card" => dict!{"id" => pid(ids, viewer, e.g("iid").i()), "number" => e.g("num")}};
            if t == "play" {
                out.set("from", zone_out(e.g("from").s()));
                out.set("by_effect", e.g("by_effect").clone());
            }
            out
        }
        "attack" => {
            let attacker = p(ids, "attacker");
            dict! {"kind" => "attack_declared", "seat" => e.g("seat"), "attacker" => attacker, "target" => p(ids, "target")}
        }
        "block" => {
            let blocker = p(ids, "blocker");
            dict! {"kind" => "block_declared", "seat" => e.g("seat"), "blocker" => blocker, "attacker" => p(ids, "attacker")}
        }
        "counter" => {
            let card = known_card(st, ids, viewer, e.g("iid").i());
            dict! {"kind" => "counter_used", "seat" => e.g("seat"), "card" => card, "target" => p(ids, "target"), "power" => e.g("amount")}
        }
        "battle_result" => {
            let attacker = p(ids, "attacker");
            dict! {"kind" => "battle_result", "attacker" => attacker, "target" => p(ids, "target"),
            "attacker_power" => e.g("attacker_power"), "target_power" => e.g("target_power"), "attacker_won" => e.g("win")}
        }
        "battle_end" => {
            let attacker = p(ids, "attacker");
            dict! {"kind" => "battle_ended", "attacker" => attacker, "target" => p(ids, "target")}
        }
        "damage" => dict! {"kind" => "damage_dealt", "seat" => e.g("seat"), "attacker" => p(ids, "attacker")},
        "effect" => dict! {"kind" => if e.g("what").s() == "start" { "effect_started" } else { "effect_ended" },
        "card" => known_card(st, ids, viewer, e.g("iid").i()), "ability" => e.g("ability"), "text" => ability_text(e.g("ability"))},
        "reveal" => dict! {"kind" => "cards_revealed", "seat" => e.g("seat"), "cards" => shown(st, ids, viewer, &e.g("iids").ints())},
        "look" => {
            if e.g("seat").i() != viewer && e.g("iids").l().len() > 1 {
                // taken up together: they go back, or on, in an order only the other seat knows
                lose_track(st, ids, viewer, &e.g("iids").ints());
            }
            let cards = if e.g("seat").i() == viewer { V::from(shown(st, ids, viewer, &e.g("iids").ints())) } else { V::Null };
            dict! {"kind" => "cards_looked_at", "seat" => e.g("seat"), "owner" => e.g("owner"), "count" => e.g("iids").l().len() as i64, "cards" => cards}
        }
        "shuffle" => {
            for iid in lay_then(st, ids, later, e.g("seat").i(), Z_DECK) {
                ids.known[(viewer - 1) as usize].remove(&iid);
                forget_id(ids, viewer, iid);
            }
            dict! {"kind" => "deck_shuffled", "seat" => e.g("seat")}
        }
        "face" => {
            let iid = e.g("iid").i();
            let mut card = shown(st, ids, viewer, &[iid]).swap_remove(0); // turned face-down it stays known: it lay face-up until now
            if !e.g("face_up").t() {
                card.set("number", V::Null);
            }
            dict! {"kind" => "life_card_turned", "seat" => e.g("seat"), "face_up" => e.g("face_up"), "card" => card}
        }
        "replacement" => dict! {"kind" => "replacement_applied", "seat" => e.g("seat"), "card" => p(ids, "iid"), "process" => e.g("process")},
        "turn" => dict! {"kind" => "turn_started", "turn" => e.g("turn"), "seat" => e.g("active")},
        "phase" => dict! {"kind" => "phase_started", "phase" => phase_out(e.g("phase").s()), "seat" => e.g("seat")},
        "step" => dict! {"kind" => "battle_step", "step" => step_out(e.g("step").s())},
        "mulligan" => dict! {"kind" => "mulligan", "seat" => e.g("seat"), "redraw" => e.g("redraw")},
        "power_change" => dict! {"kind" => "power_changed", "card" => p(ids, "iid"), "power" => e.g("power")},
        "game_over" => dict! {"kind" => "game_over", "winner" => e.g("winner"), "loser" => e.g("loser"), "reason" => e.g("reason"),
        "draw" => if e.has("draw") { e.g("draw").clone() } else { V::Bool(e.g("winner").i() == 0) }},
        other => dict! {"kind" => "engine_note", "type" => intern(other)},
    })
}

/// What cards placed together have in common, when viewer may not know the order they are placed in: they go to a deck
/// (the owner orders them) or to Life (the effect's player does), and viewer is not that seat.
fn placed_unseen(e: &V, viewer: i64) -> Option<(i64, Sym, Sym)> {
    if e.g("type").s() != "zone_move" || !matches!(e.g("to").s(), "deck" | "life") {
        return None;
    }
    let orders = if e.g("to").s() == "deck" { e.g("seat") } else { e.g("cause").g("controller") };
    if orders.is_null() || orders.i() == viewer {
        return None;
    }
    Some((e.g("seat").i(), e.g("to").s(), e.g("reason").s()))
}

/// viewer's version of one action's events, the cards of each group placed together told in the order of their ids: the
/// order they were placed in is the other seat's to know. A card's given DON!! stays with it.
fn in_no_order(raw: &[V], outs: Vec<Option<V>>, viewer: i64) -> Vec<Option<V>> {
    let mut out = outs.clone();
    let mut at = 0;
    while at < raw.len() {
        let mut blocks: Vec<&[Option<V>]> = Vec::new();
        let (mut kind, mut start) = (None, at);
        loop {
            let mut end = start;
            while end < raw.len() && raw[end].g("type").s() == "don_detach" {
                end += 1;
            }
            let group = if end < raw.len() { placed_unseen(&raw[end], viewer) } else { None };
            if group.is_none() || (kind.is_some() && kind != group) || raw[start..end].iter().any(|d| d.g("carrier") != raw[end].g("iid")) {
                break;
            }
            blocks.push(&outs[start..end + 1]);
            (kind, start) = (group, end + 1);
        }
        if blocks.len() > 1 {
            blocks.sort_by_key(|b| {
                let e = b[b.len() - 1].as_ref().expect("a move is always told");
                let card = e.g("card");
                (card.is_null(), if card.is_null() { 0 } else { card.g("id").i() }, e.g("from").s())
            });
            for (k, x) in blocks.into_iter().flatten().enumerate() {
                out[at + k] = x.clone();
            }
        }
        at = start.max(at + 1);
    }
    out
}

fn record(g: &mut Game, raw: &[V]) {
    g.ids.fresh.clear();
    let mut outs: [Vec<Option<V>>; 2] = Default::default();
    for (n, e) in raw.iter().enumerate() {
        for seat in 1..=2 {
            let told = event_out(&g.state, &mut g.ids, seat, e, &raw[n + 1..]);
            outs[(seat - 1) as usize].push(told);
        }
        if e.g("type").s() == "reveal" {
            g.ids.fresh.extend(e.g("iids").ints());
        }
    }
    let [mut ones, mut twos] = outs;
    if g.ids.sealed {
        ones = in_no_order(raw, ones, 1);
        twos = in_no_order(raw, twos, 2);
    }
    for (one, two) in ones.into_iter().zip(twos) {
        if one.is_none() && two.is_none() {
            continue;
        }
        g.seq += 1;
        g.events.push((g.seq, V::from(one), V::from(two)));
    }
}

fn events_since(g: &Game, viewer: i64, since: i64) -> Vec<V> {
    let mut out = Vec::new();
    for (seq, one, two) in g.events.iter() {
        let mine = if viewer == 1 { one } else { two };
        if *seq > since && !mine.is_null() {
            let mut e = dict! {"seq" => *seq};
            for (k, v) in mine.d() {
                e.set(k, v.clone());
            }
            out.push(e);
        }
    }
    out
}

// ---------- requests ----------

fn deck_ids() -> Vec<Sym> {
    let mut ids: Vec<Sym> = db().decks.d().iter().map(|e| e.0).collect();
    ids.sort();
    ids
}

fn py_str(v: &V) -> String {
    match v {
        V::Str(s) => s.to_string(),
        other => py_repr(other),
    }
}

/// (card numbers, leader) from a deck id or {"leader", "cards": [number or [number, copies]]}.
fn deck_of(spec: &V, need_leader: bool) -> Result<(Vec<V>, V), PErr> {
    if let V::Str(id) = spec {
        return match local_deck(id) {
            Some((cards, leader)) => Ok((cards.iter().map(|c| V::Str(c)).collect(), V::Str(leader))),
            None => fail("bad_request", format!("unknown deck {}; known: {}", py_repr(spec), py_repr(&str_list(&deck_ids())))),
        };
    }
    if !spec.is_dict() || !spec.g("cards").is_list() {
        return fail("bad_request", "a deck is a deck id or {\"leader\": number, \"cards\": [...]}".to_string());
    }
    let mut cards: Vec<V> = Vec::new();
    for c in spec.g("cards").l() {
        match c {
            V::List(pair) => match pair.get(1).and_then(py_int) {
                Some(copies) if !pair[0].is_list() && !pair[0].is_dict() => {
                    for _ in 0..copies {
                        cards.push(pair[0].clone());
                    }
                }
                // as serve.py: a row it cannot read is an error inside the request, not a refused request
                _ => return fail("internal", "a deck row is [number, copies]".to_string()),
            },
            V::Dict(_) => return fail("internal", "a deck row is [number, copies]".to_string()),
            other => cards.push(other.clone()),
        }
    }
    let leader = spec.g("leader").clone();
    if leader.is_list() || leader.is_dict() {
        return fail("internal", "a leader is a card number".to_string());
    }
    let mut all = cards.clone();
    if leader.t() || need_leader {
        all.push(leader.clone());
    }
    let mut unknown: Vec<String> =
        all.iter().filter(|n| !matches!(n, V::Str(s) if db().by_num.contains_key(s))).map(py_str).collect::<HashSet<String>>().into_iter().collect();
    unknown.sort();
    if !unknown.is_empty() {
        let shown: Vec<V> = unknown.iter().take(10).map(|s| V::Str(intern(s))).collect();
        return fail("bad_request", format!("unknown card numbers {}", py_repr(&V::from(shown))));
    }
    Ok((cards, leader))
}

struct DeckRule {
    words: String,
    bad: Option<Box<dyn Fn(&CardInfo) -> bool>>,
}

fn leader_deck_rules(leader: u16) -> Vec<DeckRule> {
    let text = info(leader).record.g("effect").so();
    let mut out: Vec<DeckRule> = Vec::new();
    let cost = Regex::new(r"you cannot include (cards|Events) with a cost of (\d+) or more in your deck").unwrap();
    for m in cost.captures_iter(text) {
        let (only, least) = (m[1].to_string(), m[2].parse::<i64>().unwrap_or(0));
        out.push(DeckRule {
            words: m[0].to_string(),
            bad: Some(Box::new(move |r: &CardInfo| (only == "cards" || r.category == "event") && r.cost.unwrap_or(0) >= least)),
        });
    }
    let kind = Regex::new(r"you can only include \{([^}]+)\} type cards in your deck").unwrap();
    for m in kind.captures_iter(text) {
        let want = m[1].to_string();
        out.push(DeckRule { words: m[0].to_string(), bad: Some(Box::new(move |r: &CardInfo| !r.types.iter().any(|t| *t == want))) });
    }
    let any = Regex::new(r"you (?:cannot|can only) include [^.\n]*? in your deck").unwrap();
    let read: Vec<String> = out.iter().map(|r| r.words.clone()).collect();
    for m in any.find_iter(text) {
        if !read.iter().any(|w| w == m.as_str()) {
            out.push(DeckRule { words: m.as_str().to_string(), bad: None });
        }
    }
    out
}

/// Why a deck may not be played: the deck rules and the banned list. Empty for a legal deck.
fn deck_problems(leader: &V, cards: &[V]) -> Vec<V> {
    let d = db();
    let lead = match leader {
        V::Str(s) => d.by_num.get(s).cloned(),
        _ => None,
    };
    let is_leader = matches!(lead, Some(n) if info(n).category == "leader");
    let mut nums: Vec<Sym> = cards.iter().map(|c| c.s()).collect::<HashSet<Sym>>().into_iter().collect();
    nums.sort();
    let count = |n: Sym| cards.iter().filter(|c| c.s() == n).count() as i64;
    let rec = |n: Sym| info(d.by_num[n]);
    let rules = if is_leader { leader_deck_rules(lead.unwrap()) } else { Vec::new() };
    let off_colour: Vec<Sym> =
        nums.iter().filter(|n| is_leader && !rec(n).colors.iter().any(|c| info(lead.unwrap()).colors.contains(c))).cloned().collect();
    let mut banned: Vec<Sym> = nums.iter().filter(|n| rec(n).banned).cloned().collect();
    if let Some(n) = lead {
        if info(n).banned && !banned.contains(&info(n).number) {
            banned.push(info(n).number);
            banned.sort();
        }
    }
    let leader_words = if is_leader {
        String::new()
    } else if leader.t() {
        format!("{} is not a Leader card.", py_str(leader))
    } else {
        "Choose a Leader.".to_string()
    };
    let mut found: Vec<(&str, String, Vec<Sym>)> = vec![
        ("leader", leader_words, if leader.t() && !is_leader { vec![intern(&py_str(leader))] } else { Vec::new() }),
        ("size", if cards.len() == DECK_SIZE { String::new() } else { format!("The deck has {} cards. It needs exactly {}.", cards.len(), DECK_SIZE) }, Vec::new()),
        (
            "category",
            "Only Character, Event and Stage cards go in the deck.".to_string(),
            nums.iter().filter(|n| !matches!(rec(n).category, "character" | "event" | "stage")).cloned().collect(),
        ),
        ("color", if is_leader { format!("Not a colour of the Leader ({}).", info(lead.unwrap()).colors.join(", ")) } else { String::new() }, off_colour),
        (
            "copies",
            format!("More than {COPY_LIMIT} copies of one card number."),
            nums.iter().filter(|n| count(n) > COPY_LIMIT && !rec(n).record.g("effect").so().contains(ANY_NUMBER)).cloned().collect(),
        ),
        ("banned", "Banned cards may not be played.".to_string(), banned),
    ];
    for r in rules.iter() {
        if let Some(bad) = &r.bad {
            found.push(("leader_rule", format!("The Leader's rule: {}.", r.words), nums.iter().filter(|n| bad(rec(n))).cloned().collect()));
        }
    }
    for r in rules.iter() {
        if r.bad.is_none() {
            found.push(("unknown_rule", format!("The Leader has a deck rule this check cannot read: {}.", r.words), vec![intern(&py_str(leader))]));
        }
    }
    found
        .into_iter()
        .filter(|(code, words, nums)| !words.is_empty() && (!nums.is_empty() || *code == "leader" || *code == "size"))
        .map(|(code, words, nums)| dict! {"code" => intern(code), "message" => intern(&words), "cards" => str_list(&nums)})
        .collect()
}

fn check_deck(req: &V) -> Result<V, PErr> {
    let (cards, leader) = deck_of(req.g("deck"), false)?;
    let problems = deck_problems(&leader, &cards);
    let known = match &leader {
        V::Str(s) => db().by_num.get(s).map(|n| info(*n).category == "leader").unwrap_or(false),
        _ => false,
    };
    let don = if known { game::leader_don(num_of(leader.s())) } else { 10 };
    Ok(dict! {"legal" => problems.is_empty(), "leader" => leader, "size" => cards.len() as i64, "needs" => DECK_SIZE as i64,
    "don" => don, "problems" => problems})
}

fn seat_of(req: &V) -> Result<i64, PErr> {
    match req.g("seat") {
        V::Int(1) => Ok(1),
        V::Int(2) => Ok(2),
        _ => fail("bad_request", "seat must be 1 or 2".to_string()),
    }
}

fn save_transcript(g: &Game, tag: &str, directory: Option<std::path::PathBuf>) -> Option<std::path::PathBuf> {
    let target = directory.or_else(|| std::env::var("GRANDLINE_REPLAY_DIR").ok().filter(|s| !s.is_empty()).map(std::path::PathBuf::from))?;
    std::fs::create_dir_all(&target).ok()?;
    let path = target.join(format!("{tag}-{}-seed{}-step{}.json", g.id, g.seed.as_py_str(), g.step));
    std::fs::write(&path, dumps_wire(&g.transcript)).ok()?;
    Some(path)
}

/// Card and DON!! conservation, area limits, unique contiguous iids, game-over and choice coherence.
fn check_invariants_fast(st: &State) {
    let mut iids: Vec<i64> = Vec::new();
    for (k, p) in st.players.iter().enumerate() {
        let dons = p.z(Z_DON_DECK).len() + p.z(Z_COST_AREA).len() + p.attached().count();
        assert!(dons as i64 == st.rules[k].don_deck_size, "DON!! count seat {}", p.seat);
        assert!(p.z(Z_DON_DECK).iter().chain(p.z(Z_COST_AREA).iter()).chain(p.attached()).all(|d| d.kind == CK_DON), "a card among the DON!!");
        let cards: usize = CARD_ZONES.iter().map(|z| p.z(*z).len()).sum();
        assert!(cards as i64 == p.cards, "card count seat {}", p.seat);
        assert!(CARD_ZONES.iter().all(|z| p.z(*z).iter().all(|c| c.kind != CK_DON)), "DON!! in a card zone, seat {}", p.seat);
        assert!(CARD_ZONES.iter().filter(|z| **z != Z_CHARACTERS).all(|z| p.z(*z).iter().all(|c| c.att.is_empty())), "given DON!! off the field");
        assert!(p.z(Z_LEADER).len() == 1 && p.z(Z_CHARACTERS).len() <= MAX_CHARACTERS && p.z(Z_STAGE).len() <= 1, "area limits");
        for z in p.zones.iter() {
            iids.extend(z.iter().map(|o| o.iid));
        }
        iids.extend(p.attached().map(|d| d.iid));
    }
    iids.sort();
    assert!(iids == (1..st.next_iid).collect::<Vec<i64>>(), "iids not unique and contiguous");
    assert!((st.phase == "game_over") == (st.winner != 0 || st.draw), "game-over flags");
    assert!(st.choice.is_null() || st.choice.g("frame").i() < st.frames.len() as i64, "choice without its frame");
}

fn apply_and_check(g: &mut Game, seat: i64, action: &V) -> Result<(), PErr> {
    let raw = game::apply(&mut g.state, seat, action).map_err(|e| ("internal", e))?;
    check_invariants_fast(&g.state);
    g.transcript.gm("actions").push(dict! {"step" => g.step, "seat" => seat, "action" => action});
    record(g, &raw);
    settle(g);
    g.step += 1;
    if g.state.phase == "game_over" {
        save_transcript(g, "done", None);
    }
    Ok(())
}

/// 128 random bits, as serve.py draws them: a seed the caller did not choose is too large to find from the card ids
/// by trying every seed.
#[cfg(not(target_arch = "wasm32"))]
fn random_seed() -> V {
    use std::hash::{BuildHasher, Hasher};
    use std::io::Read;
    let mut bytes = [0u8; 16];
    let read = std::fs::File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut bytes));
    if read.is_err() {
        // no such device: the hash maps' own keys are drawn from the system's randomness
        for half in bytes.chunks_mut(8) {
            half.copy_from_slice(&std::collections::hash_map::RandomState::new().build_hasher().finish().to_le_bytes());
        }
    }
    parse(&u128::from_le_bytes(bytes).to_string())
}

/// WebAssembly without a host has no clock and no randomness: the page sends a seed with every start.
#[cfg(target_arch = "wasm32")]
fn random_seed() -> V {
    V::Int(1)
}

/// A seed a request names: an integer (Python takes a boolean for one too).
fn seed_in(v: &V) -> Option<V> {
    matches!(v, V::Int(_) | V::Big(_) | V::Bool(_)).then(|| v.clone())
}

fn start(server: &mut Server, req: &V) -> Result<V, PErr> {
    let default_decks = str_list(&["ST-01", "ST-02"]);
    let default_seats = str_list(&["human", "ai"]);
    let decks = req.get("decks").unwrap_or(&default_decks);
    let seats = req.get("seats").unwrap_or(&default_seats);
    let seat_ok = |s: &V| matches!(s, V::Str("human") | V::Str("ai"));
    if !(decks.is_list() && decks.l().len() == 2 && seats.is_list() && seats.l().len() == 2 && seats.l().iter().all(seat_ok)) {
        return fail("bad_request", "decks: two decks; seats: two of [\"human\", \"ai\"]".to_string());
    }
    let seed = match req.get("seed") {
        None => random_seed(),
        Some(v) => match seed_in(v) {
            Some(s) => s,
            None => return fail("bad_request", "seed is an integer; first is 1, 2 or null".to_string()),
        },
    };
    let first = match req.get("first") {
        None | Some(V::Int(1)) => Some(1),
        Some(V::Int(2)) => Some(2),
        Some(V::Null) => None,
        Some(_) => return fail("bad_request", "seed is an integer; first is 1, 2 or null".to_string()),
    };
    let (deck_a, lead_a) = deck_of(&decks.l()[0], true)?;
    let (deck_b, lead_b) = deck_of(&decks.l()[1], true)?;
    if lead_a.is_null() || lead_b.is_null() {
        return fail("illegal_deck", "both decks need a Leader".to_string());
    }
    if req.g("check_decks").t() {
        let mut broken: Vec<String> = Vec::new();
        for (i, (deck, lead)) in [(&deck_a, &lead_a), (&deck_b, &lead_b)].iter().enumerate() {
            for p in deck_problems(lead, deck) {
                let cards: Vec<&str> = p.g("cards").l().iter().take(6).map(|c| c.s()).collect();
                broken.push(format!("Deck {}: {}{}", i + 1, p.g("message").s(), if cards.is_empty() { String::new() } else { format!(" ({})", cards.join(", ")) }));
            }
        }
        if !broken.is_empty() {
            return fail("illegal_deck", broken.join(" "));
        }
    }
    let syms = |d: &[V]| -> Vec<Sym> { d.iter().map(|c| c.s()).collect() };
    // sealed seats: their hidden cards never decide who is asked. Both seats of a game between two people; a host
    // that plays the AI against a person seals the AI's seat with "sealed": [2].
    let two_people = V::from(vec![1i64, 2]);
    let seal = req.get("sealed").unwrap_or(if *seats == str_list(&["human", "human"]) { &two_people } else { NULL });
    let id_seed = seed_in(req.get("id_seed").unwrap_or(&seed));
    if seal.is_list() && seal.l().iter().any(|s| s.is_list() || s.is_dict()) {
        return fail("internal", "a sealed seat is a number".to_string()); // as serve.py: it cannot be read at all
    }
    let named = seal.is_list() && seal.l().iter().all(|s| matches!(s, V::Int(1 | 2)));
    let (true, Some(id_seed)) = (named || !req.has("sealed"), id_seed) else {
        return fail("bad_request", "sealed is a list of seats; id_seed is an integer".to_string());
    };
    let sealed = seal.l().iter().fold(0u8, |m, s| m | 1 << (s.i() - 1));
    let mut state = game::new_game(&syms(&deck_a), &syms(&deck_b), lead_a.s(), lead_b.s(), &seed, first, sealed).map_err(|e| ("bad_request", e))?;
    state.want_events = true;
    check_invariants_fast(&state);
    server.next += 1;
    let gid = intern(&format!("g{}", server.next));
    let ids = public_ids(&id_seed, state.next_iid - 1, state.sealed != 0);
    let transcript = dict! {"version" => 1i64, "seed" => &seed, "first" => V::from(first), "seats" => seats, "sealed" => state.sealed_seats(),
    "decks" => vec![dict!{"leader" => &lead_a, "cards" => deck_a}, dict!{"leader" => &lead_b, "cards" => deck_b}],
    "actions" => V::empty_list()};
    let first_seat = if state.first != 0 { V::Int(state.first) } else { V::Null };
    let began = dict! {"kind" => "game_started", "seats" => seats, "first_seat" => &first_seat};
    let mut g = Game {
        id: gid,
        state,
        seats: [seats.l()[0].s(), seats.l()[1].s()],
        seed: seed.clone(),
        ids,
        events: vec![(1, began.clone(), began)],
        seq: 1,
        step: 0,
        truth: req.g("allow_truth").t(),
        transcript,
    };
    settle(&mut g);
    server.games.push(g);
    Ok(dict! {"game" => gid, "seed" => seed, "seats" => seats, "first_seat" => first_seat, "seq" => 1i64})
}

/// The engine action a request picks: by choice number or by a full answer.
fn chosen(g: &mut Game, seat: i64, req: &V) -> Result<V, PErr> {
    if req.has("decision") && *req.g("decision") != V::Int(g.step) {
        return fail("stale_decision", format!("decision {} is gone; the current one is {}", py_str(req.g("decision")), g.step));
    }
    if let Some(n) = req.get("choice") {
        let mut acts = game::legal_actions(&mut g.state, seat);
        return match n {
            V::Int(k) if 0 <= *k && (*k as usize) < acts.len() => Ok(acts.swap_remove(*k as usize)),
            other => fail("bad_choice", format!("choice {} is not one of 0..{}", py_repr(other), acts.len() as i64 - 1)),
        };
    }
    if req.g("answer").is_dict() {
        g.ids.blind = blind_cards(&g.state, &g.ids);
        return match engine_action(&g.state, &g.ids, seat, req.g("answer")) {
            Some(act) => Ok(act),
            None => fail("illegal_choice", format!("no such answer {}", dumps_spaced(req.g("answer")))),
        };
    }
    fail("bad_request", "act needs choice (a number) or answer (an object)".to_string())
}

fn deciding(g: &Game, seat: i64) -> Result<(), PErr> {
    let pend = game::pending(&g.state);
    if pend.g("kind").s() == "game_over" {
        return fail("game_over", "the game is over".to_string());
    }
    if pend.g("seat").i() != seat {
        return fail("not_your_decision", format!("seat {} is deciding", pend.g("seat").i()));
    }
    Ok(())
}

/// is_legal for an action a client built: a malformed one is simply not legal.
fn legal_now(st: &mut State, seat: i64, action: &V) -> bool {
    let shaped = match action.g("kind").so() {
        "play" | "activate" | "block" => action.g("iid").is_int(),
        "attack" => action.g("iid").is_int() && action.g("target").is_int(),
        "give_don" => action.g("target").is_int(),
        _ => true,
    };
    shaped && game::is_legal(st, seat, action)
}

fn act(g: &mut Game, req: &V) -> Result<V, PErr> {
    let seat = seat_of(req)?;
    deciding(g, seat)?;
    let action = chosen(g, seat, req)?;
    let before = g.seq;
    if !legal_now(&mut g.state, seat, &action) {
        let what = if req.has("answer") { req.g("answer") } else { req.g("choice") };
        return fail("illegal_choice", format!("not a legal answer now: {}", dumps_spaced(what)));
    }
    apply_and_check(g, seat, &action)?;
    Ok(dict! {"decision" => g.step, "seq" => g.seq, "events" => events_since(g, seat, before)})
}

fn try_choice(g: &mut Game, req: &V) -> Result<V, PErr> {
    let seat = seat_of(req)?;
    deciding(g, seat)?;
    let action = chosen(g, seat, req)?;
    let mut copy = g.state.clone();
    let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        if !legal_now(&mut copy, seat, &action) {
            return false;
        }
        game::apply_unchecked(&mut copy, seat, &action);
        check_invariants_fast(&copy);
        true
    }));
    Ok(match outcome {
        Ok(true) => dict! {"accepted" => true, "error" => V::Null},
        Ok(false) => dict! {"accepted" => false, "error" => "illegal"},
        Err(_) => dict! {"accepted" => false, "error" => "the engine could not apply this choice"},
    })
}

fn ai_play(g: &mut Game, req: &V) -> Result<V, PErr> {
    let strong = matches!(req.g("level"), V::Str(name) if *name == strong::LEVEL);
    if strong && !strong::ready() {
        return fail(strong::MISSING, "the weights of the level admiral are missing (engine2/ai_strong.bin)".to_string());
    }
    let lim = match req.get("level") {
        Some(_) if strong => Some(ai::LIMITS),
        None => Some(ai::LIMITS),
        Some(V::Str(name)) => ai::level(name),
        Some(_) => None,
    };
    let lim = match lim {
        Some(l) => l,
        None => return fail("bad_request", format!("level is one of {}", py_repr(&str_list(&ai::LEVEL_NAMES)))),
    };
    let mind = if strong { Some(strong::Config::parse(strong::SHIPPED)) } else { None };
    let capture = matches!(req.g("capture"), V::Bool(true));
    let mut trace: Vec<V> = Vec::new();
    let (mut played, started) = (0i64, ai::now());
    let mut pend;
    loop {
        pend = game::pending(&g.state);
        let seat = pend.g("seat").i();
        if pend.g("kind").s() == "game_over" || g.seats[(seat - 1) as usize] != "ai" || (played != 0 && !req.g("repeat").t()) {
            break;
        }
        let action = match &mind {
            Some(c) => strong::choose(&g.state, seat, c),
            None => ai::ai_choose(&mut g.state, seat, &lim),
        }
        .map_err(|e| ("internal", e))?;
        // the learned player reasons on dealt cards: should an answer of its ever not hold in the real game, its quick
        // policy picks among the real ones
        let action = match &mind {
            Some(c) if !game::is_legal(&mut g.state, seat, &action) => strong::fallback(&mut g.state, seat, c),
            _ => action,
        };
        if !game::is_legal(&mut g.state, seat, &action) {
            return fail("internal", format!("the AI chose an illegal action {}", dumps(&action)));
        }
        if capture {
            g.ids.blind = blind_cards(&g.state, &g.ids);
            trace.push(dict! {"seat" => seat, "decision" => g.step, "answer" => choice_out(&g.state, &mut g.ids, seat, &action)});
        }
        apply_and_check(g, seat, &action)?;
        played += 1;
    }
    if played == 0 && pend.g("kind").s() != "game_over" {
        return fail("not_ai_seat", format!("seat {} is deciding and is not an AI seat", pend.g("seat").i()));
    }
    let seconds = ((ai::now() - started) * 1000.0).round() / 1000.0;
    let mut out = dict! {"played" => played, "decision" => g.step, "seq" => g.seq, "game_over" => pend.g("kind").s() == "game_over",
    "seconds" => V::Float(seconds)};
    if capture {
        out.set("trace", trace);
    }
    Ok(out)
}

fn review_game(g: &mut Game, req: &V) -> Result<V, PErr> {
    if !strong::ready() {
        return fail(strong::MISSING, "a match review needs the weights of the level admiral (engine2/ai_strong.bin)".to_string());
    }
    if game::pending(&g.state).g("kind").s() != "game_over" {
        return fail("bad_request", "a review needs a finished game".to_string());
    }
    let top = match req.get("top") {
        None => 3,
        Some(V::Int(n)) if (1..=10).contains(n) => *n,
        _ => return fail("bad_request", "top is an integer from 1 to 10".to_string()),
    };
    let spec = if matches!(req.g("quick"), V::Bool(true)) { strong::QUICK_REVIEW } else { strong::REVIEW };
    review::review(&g.transcript, seat_of(req)?, top as usize, &strong::Config::parse(spec)).map_err(|e| ("internal", e))
}

fn truth(g: &Game, seat: i64) -> Result<V, PErr> {
    if !g.truth {
        return fail("truth_not_allowed", "start the game with allow_truth to read hidden cards".to_string());
    }
    let mut out = Vec::new();
    let ids = &g.ids.ids[g.ids.of(seat)];
    let id = |iid: i64| V::from(ids.get(&iid).cloned());
    for p in g.state.players.iter() {
        let mut seat = dict! {"seat" => p.seat};
        for (k, name) in ZONE_NAMES[..10].iter().enumerate() {
            let cards: Vec<V> = p.zones[k]
                .iter()
                .map(|c| dict! {"id" => id(c.iid), "number" => c.number(), "face_up" => c.kind == CK_CARD && c.face_up})
                .collect();
            seat.set(zone_out(name), cards);
        }
        let given: Vec<V> = p.attached().map(|d| dict! {"id" => id(d.iid), "number" => d.number(), "face_up" => true}).collect();
        seat.set("given_don", given);
        out.push(seat);
    }
    Ok(dict! {"seats" => out})
}

/// Tests only (GRANDLINE_TEST_LOAD=1; not a request of the protocol): put a game of serve.py in this server exactly as
/// it stands there, or with `next` alone set the number the next game gets. engine/check_leaks.py moves the hidden
/// cards of a running game about, which no request can do.
fn load_game(server: &mut Server, req: &V) -> Result<V, PErr> {
    let g = req.g("put");
    if g.is_null() {
        server.next = req.g("next").i();
        let coming = format!("g{}", server.next + 1);
        server.games.retain(|x| x.id != coming);
        return Ok(V::Null);
    }
    let state = State::from_v(g.g("state"));
    let map = |k: usize| -> HashMap<i64, i64> { g.g("ids").l()[k].l().iter().map(|e| (e.l()[0].i(), e.l()[1].i())).collect() };
    let two = |key: &str, k: usize| g.g(key).l()[k].clone();
    let ids: [HashMap<i64, i64>; 2] = [map(0), map(1)];
    let game = Game {
        id: g.g("id").s(),
        seats: [two("seats", 0).s(), two("seats", 1).s()],
        seed: g.g("seed").clone(),
        ids: Ids {
            sealed: state.sealed != 0,
            iids: std::array::from_fn(|k| ids[k].iter().map(|(iid, id)| (*id, *iid)).collect()),
            ids,
            pool: std::array::from_fn(|k| two("pool", k).ints()),
            dropped: std::array::from_fn(|k| two("dropped", k).i()),
            known: std::array::from_fn(|k| two("known", k).ints().into_iter().collect()),
            fresh: HashSet::new(),
            blind: Vec::new(),
        },
        events: g.g("events").l().iter().map(|e| (e.l()[0].i(), e.l()[1].clone(), e.l()[2].clone())).collect(),
        seq: g.g("seq").i(),
        step: g.g("step").i(),
        truth: g.g("truth").t(),
        transcript: dict! {"actions" => V::empty_list()},
        state,
    };
    server.games.retain(|x| x.id != game.id);
    server.games.push(game);
    Ok(V::Null)
}

fn dispatch(server: &mut Server, req: &V) -> Result<V, PErr> {
    let d = db();
    let op = req.g("op").so();
    match op {
        "hello" => {
            let mut levels: Vec<Sym> = ai::LEVEL_NAMES.to_vec();
            if strong::ready() {
                levels.insert(0, strong::LEVEL);
            }
            return Ok(dict! {"protocol" => 1i64, "engine" => "engine2", "cards" => d.cards.len() as i64 - 1, "decks" => str_list(&deck_ids()),
            "ai_levels" => str_list(&levels), "seat_kinds" => str_list(&["human", "ai"])});
        }
        "decks" => {
            let decks: Vec<V> = deck_ids()
                .iter()
                .map(|id| {
                    let deck = d.decks.g(id);
                    dict! {"id" => *id, "leader" => deck.g("leader"), "cards" => deck.g("cards"), "don" => if deck.has("don") { deck.g("don").clone() } else { V::Int(10) }}
                })
                .collect();
            return Ok(dict! {"decks" => decks});
        }
        "cards" => {
            let known = |n: &V| matches!(n, V::Str(s) if d.by_num.contains_key(s));
            let nums: V = match req.g("deck") {
                V::Str(id) if d.decks.has(id) => {
                    let (cards, leader) = local_deck(id).unwrap();
                    let mut all: Vec<Sym> = cards.into_iter().chain(std::iter::once(leader)).collect::<HashSet<Sym>>().into_iter().collect();
                    all.sort();
                    str_list(&all)
                }
                _ => req.g("numbers").clone(),
            };
            if !nums.is_list() || !nums.l().iter().all(known) {
                return fail("bad_request", "cards needs numbers (known card numbers) or deck (a deck id)".to_string());
            }
            return Ok(dict! {"cards" => nums.l().iter().map(|n| card_info(num_of(n.s()))).collect::<Vec<V>>()});
        }
        "card_list" => {
            let mut order: Vec<&CardInfo> = d.cards.iter().filter(|c| c.number != "DON").collect();
            order.sort_by_key(|c| c.number);
            let cards: Vec<V> = order
                .iter()
                .map(|c| {
                    let mut out = dict! {"number" => c.number};
                    card_fields(&mut out, &c.record);
                    out.set("banned", c.banned);
                    out.set("copy_limit", if c.record.g("effect").so().contains(ANY_NUMBER) { V::Null } else { V::Int(COPY_LIMIT) });
                    out
                })
                .collect();
            return Ok(dict! {"cards" => cards});
        }
        "check_deck" => return check_deck(req),
        "start" => return start(server, req),
        "_load" if std::env::var("GRANDLINE_TEST_LOAD").is_ok_and(|v| v == "1") => return load_game(server, req),
        _ => {}
    }
    let known_op = matches!(op, "end" | "view" | "decision" | "act" | "try" | "ai" | "events" | "truth" | "review");
    if !known_op {
        return fail("unknown_op", format!("unknown op {}", py_repr(req.g("op"))));
    }
    let at = match req.g("game") {
        V::Str(id) => server.games.iter().position(|g| g.id == *id),
        _ => None,
    };
    let at = match at {
        Some(a) => a,
        None => return fail("no_game", format!("no game {}", py_repr(req.g("game")))),
    };
    if op == "end" {
        let ended = server.games.remove(at);
        save_transcript(&ended, "ended", None);
        return Ok(dict! {"ended" => req.g("game")});
    }
    let g = &mut server.games[at];
    match op {
        "view" => Ok(view(g, seat_of(req)?)),
        "decision" => Ok(decision(g, seat_of(req)?)),
        "act" => act(g, req),
        "try" => try_choice(g, req),
        "ai" => ai_play(g, req),
        "review" => review_game(g, req),
        "events" => {
            let since = match req.g("since") {
                V::Int(s) => *s,
                V::Bool(b) => *b as i64,
                _ => 0,
            };
            let seat = seat_of(req)?;
            Ok(dict! {"seq" => g.seq, "events" => events_since(g, seat, since)})
        }
        _ => truth(g, if *req.g("seat") == V::Int(2) { 2 } else { 1 }),
    }
}

/// The reply object for one request line.
pub fn reply(server: &mut Server, line: &str) -> V {
    let req = match std::panic::catch_unwind(|| try_parse(line)) {
        Ok(Some(v)) => v,
        _ => return dict! {"id" => V::Null, "ok" => false, "error" => dict!{"code" => "bad_json", "message" => "the line is not JSON"}},
    };
    if !req.is_dict() {
        return dict! {"id" => V::Null, "ok" => false, "error" => dict!{"code" => "bad_request", "message" => "a request is a JSON object"}};
    }
    let outcome = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| dispatch(server, &req)));
    match outcome {
        Ok(Ok(result)) => dict! {"id" => req.g("id"), "ok" => true, "result" => result},
        Ok(Err((code, message))) => dict! {"id" => req.g("id"), "ok" => false, "error" => dict!{"code" => code, "message" => intern(&message)}},
        Err(panic) => {
            let what = panic.downcast_ref::<String>().cloned().or_else(|| panic.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default();
            let game = match req.g("game") {
                V::Str(id) => server.games.iter().find(|g| g.id == *id),
                _ => None,
            };
            let dir = std::env::var("GRANDLINE_REPLAY_DIR").ok().filter(|s| !s.is_empty()).map(std::path::PathBuf::from).unwrap_or_else(std::env::temp_dir);
            let saved = game.and_then(|g| save_transcript(g, "crash", Some(dir.join("grandline-crashes"))));
            eprintln!(
                "serve: internal error on op={} game={}{}: {what}",
                py_repr(req.g("op")),
                py_repr(req.g("game")),
                saved.map(|p| format!(" replay={}", p.display())).unwrap_or_default()
            );
            dict! {"id" => req.g("id"), "ok" => false, "error" => dict!{"code" => "internal", "message" => intern(&what)}}
        }
    }
}

/// Answer every non-blank line with one reply line; returns how many were answered.
pub fn serve(input: impl std::io::BufRead, mut out: impl std::io::Write) -> usize {
    let mut server = Server::default();
    let mut count = 0;
    for line in input.lines() {
        let line = match line {
            Ok(l) => l,
            Err(_) => break,
        };
        if line.trim().is_empty() {
            continue;
        }
        let text = dumps_wire(&reply(&mut server, &line));
        if writeln!(out, "{text}").is_err() || out.flush().is_err() {
            break;
        }
        count += 1;
    }
    count
}

/// Offline CLI only, separate from the JSON-lines server. Rebuild the accepted moves on one short-lived table.
/// Return a position number and public answers for the Python host to match against the actual offered choices.
pub fn forecast(request: &V) -> Result<V, String> {
    if !strong::ready() {
        return Err("model unavailable".to_string());
    }
    let mut server = Server::default();
    let mut setup = request.g("setup").clone();
    setup.set("allow_truth", false);
    start(&mut server, &setup).map_err(|e| e.1)?;
    let g = &mut server.games[0];
    if g.seats != ["ai", "ai"] {
        return Err("expected a mirror".to_string());
    }
    for step in request.g("history").l() {
        act(g, step).map_err(|e| e.1)?;
    }
    deciding(g, 1).map_err(|e| e.1)?;
    if *request.g("decision") != V::Int(g.step) {
        return Err("moved".to_string());
    }
    let offered = decision(g, 1);
    let focus = match request.get("focus") {
        None | Some(V::Null) => None,
        Some(n) => Some(chosen(g, 1, &dict! {"choice"=>n}).map_err(|e| e.1)?),
    };
    let mut rows = Vec::new();
    for (answer, mut row) in strong::forecast::compare(&g.state, 1, focus.as_ref()) {
        let public = choice_out(&g.state, &mut g.ids, 1, &answer);
        if let Some(choice) = offered.g("choices").l().iter().find(|c| {
            let mut copy = (*c).clone();
            copy.remove("n");
            copy == public
        }) {
            row.set("answer", choice);
            rows.push(row);
        }
    }
    Ok(dict! {"decision"=>g.step,"samples"=>strong::forecast::SAMPLES as i64,"turns"=>2i64,"rows"=>rows})
}
