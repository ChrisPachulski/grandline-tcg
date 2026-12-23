//! One handler per effect step op (ops.py, ext_vocab.py, ext_custom.py) and the cost checks an ability
//! must pass before it may start. Each handler returns Next, Child, Frame, Wait or Stop.

use crate::core::*;
use crate::data::*;
use crate::dict;
use crate::flow::*;
use crate::state::*;
use crate::value::*;

const QUANTITY: [&str; 5] = ["up_to", "n", "all", "up_to_total", "any_number"];
type HitId = (i64, u8, i64);

fn fc(st: &State, fi: usize) -> Ctx<'_> {
    Ctx::from_v(&st.frames[fi])
}

fn controller(st: &State, fi: usize) -> i64 {
    st.frames[fi].g("controller").i()
}

fn src0(st: &State, fi: usize) -> i64 {
    st.frames[fi].g("src").l()[0].i()
}

fn phase(st: &State, fi: usize) -> Sym {
    st.frames[fi].g("phase").s()
}

fn fab(st: &State, fi: usize) -> V {
    st.frames[fi].g("ab").clone()
}

fn side_seat(me: i64, side: &V) -> i64 {
    if side.so() == "opponent" {
        other(me)
    } else {
        me
    }
}

fn chooser_of(me: i64, step: &V, default: i64) -> i64 {
    match step.g("chooser").so() {
        "opponent" => other(me),
        "you" => me,
        _ => {
            if default != 0 {
                default
            } else {
                me
            }
        }
    }
}

fn hits(st: &State, ids: &[i64]) -> Vec<HitId> {
    ids.iter().filter_map(|i| locate(st, *i)).map(|h| (h.0, h.1, h.2.iid)).collect()
}

fn frame_ctx(f: &V) -> V {
    dict! {"controller" => f.g("controller"), "src" => f.g("src"), "vars" => f.g("vars"), "last" => V::empty_dict(),
    "looked" => V::empty_list(), "event" => V::Null, "did" => V::Null}
}

fn new_rows(st: &mut State, fi: usize, kind: Sym, ids: &[i64], until: &V, fields: Vec<(Sym, V)>) {
    let targets: Vec<V> = ids.iter().filter_map(|i| locate(st, *i)).map(|h| V::from(vec![h.2.iid, h.2.oid])).collect();
    if targets.is_empty() {
        return;
    }
    let f = &st.frames[fi];
    let me = f.g("controller").i();
    let mut row = dict! {"kind" => kind, "targets" => targets, "source" => f.g("src"), "controller" => me,
    "ctx" => frame_ctx(f), "until" => until_of(st, until.so(), me)};
    for (k, v) in fields {
        row.set(k, v);
    }
    add_row(st, row);
}

fn live_row(st: &mut State, fi: usize, kind: Sym, sel: &V, until: &V, fields: Vec<(Sym, V)>) {
    let f = &st.frames[fi];
    let me = f.g("controller").i();
    let mut row = dict! {"kind" => kind, "filter" => sel, "source" => f.g("src"), "controller" => me,
    "ctx" => frame_ctx(f), "until" => until_of(st, until.so(), me)};
    for (k, v) in fields {
        row.set(k, v);
    }
    add_row(st, row);
}

fn is_live(sel: &V) -> bool {
    !sel.has("ref") && !["up_to", "n", "up_to_total", "any_number"].iter().any(|k| sel.has(k))
}

fn ask_number(st: &mut State, fi: usize, key: &str, seat: i64, low: i64, high: i64, purpose: &'static str) -> Option<i64> {
    if low >= high {
        return Some(high);
    }
    let got = asked(st, fi, key, |s| {
        dict! {"seat" => seat, "kind" => "number", "purpose" => purpose, "min" => low, "max" => high,
        "source" => src0(s, fi), "ability" => fab(s, fi)}
    });
    match got {
        Some(V::Int(i)) => Some(i),
        Some(V::Bool(b)) => Some(b as i64),
        _ => None,
    }
}

/// (where, DON!! iid) on a player's field: cost area rested or active, or the card it is given to.
fn field_dons(p: &Player) -> Vec<((u8, i64), i64)> {
    let mut out: Vec<((u8, i64), i64)> = p.z(Z_COST_AREA).iter().map(|d| ((0u8, d.rested as i64), d.iid)).collect();
    for c in p.field() {
        for d in c.att.iter() {
            out.push(((1u8, c.iid), d.iid));
        }
    }
    out
}

fn kinds_of(dons: &[((u8, i64), i64)]) -> usize {
    let mut seen: Vec<(u8, i64)> = Vec::new();
    for (w, _) in dons {
        if !seen.contains(w) {
            seen.push(*w);
        }
    }
    seen.len()
}

fn pick_dons(st: &mut State, fi: usize, seat: i64, n: i64, key: &str, purpose: &'static str, chooser: i64) -> Option<Vec<i64>> {
    let dons = field_dons(st.p(seat));
    if kinds_of(&dons) <= 1 || dons.len() as i64 <= n {
        return Some(dons.iter().take(n.max(0) as usize).map(|d| d.1).collect());
    }
    let got = asked(st, fi, key, |s| {
        dict! {"seat" => chooser, "kind" => "choose", "purpose" => purpose, "min" => n, "max" => n,
        "options" => dons.iter().map(|d| d.1).collect::<Vec<i64>>(), "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "don_field"}
    });
    match got {
        Some(g) if g.is_list() => Some(g.ints()),
        _ => None,
    }
}

/// The owner (or the given seat, when it is not 0) orders two or more distinct cards placed together.
fn ordered(st: &mut State, fi: usize, ids: &[i64], purpose: &'static str, seat: i64) -> Option<Vec<i64>> {
    let found: Vec<(i64, u16)> = ids.iter().filter_map(|i| locate(st, *i)).map(|h| (h.0, h.2.num)).collect();
    let mut nums: Vec<u16> = found.iter().map(|f| f.1).collect();
    nums.sort();
    nums.dedup();
    let asker = if seat != 0 { seat } else { found.first().map_or(0, |h| h.0) };
    // sealed: whether cards the other seat cannot see differ is hidden from it, so two or more are always ordered
    let alike = nums.len() < 2;
    let hidden = |s: &State| ids.iter().filter_map(|i| locate(s, *i)).any(|h| unseen(s.frames[fi].g("last"), h.1, h.2));
    if alike && !(found.len() > 1 && st.is_sealed(asker) && hidden(st)) {
        return Some(ids.to_vec());
    }
    let got = asked(st, fi, &format!("order_{purpose}"), |s| {
        let mut q = dict! {"seat" => asker, "kind" => "order", "purpose" => purpose, "ids" => ids.to_vec(),
        "source" => src0(s, fi), "ability" => fab(s, fi)};
        if alike {
            q.set("forced", true);
        }
        q
    });
    match got {
        Some(g) if g.is_list() => Some(g.ints()),
        _ => None,
    }
}

/// A hand as the other seat is shown it: a sealed hand in an order that does not say which card came last.
fn shown_hand(st: &State, seat: i64, viewer: i64) -> Vec<i64> {
    let ids: Vec<i64> = st.p(seat).z(Z_HAND).iter().map(|c| c.iid).collect();
    if st.is_sealed(seat) && viewer != seat {
        dealt_blind(st, &ids)
    } else {
        ids
    }
}

fn life_target(st: &mut State, fi: usize, seat: i64, pos: &str, key: &str) -> Option<i64> {
    let (first, last, n) = {
        let life = st.p(seat).z(Z_LIFE);
        (life[0].iid, life[life.len() - 1].iid, life.len())
    };
    if pos != "choose" || n < 2 {
        return Some(if pos == "bottom" { last } else { first });
    }
    let got = asked(st, fi, key, |s| {
        dict! {"seat" => controller(s, fi), "kind" => "choose", "purpose" => "life_top_or_bottom", "min" => 1i64, "max" => 1i64,
        "options" => vec![first, last], "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "life"}
    });
    match got {
        Some(g) if g.t() => Some(g.l()[0].i()),
        _ => None,
    }
}

type Mover<'m> = &'m mut dyn FnMut(&mut State, &mut Vec<V>, HitId) -> bool;

fn move_each(st: &mut State, ev: &mut Vec<V>, ids: &[i64], mover: Mover) -> Vec<i64> {
    let found = hits(st, ids);
    let mut out = Vec::new();
    for h in found {
        if mover(st, ev, h) {
            out.push(h.2);
        }
    }
    out
}

fn removable(st: &State, h: &Hit, cause: &V) -> bool {
    h.1 != Z_COST_AREA && (!is_field(h.1) || !restricted(st, h.0, h.1, h.2, "remove", cause, 0))
}

/// What a targeted op may act on; its handler and its cost check share it.
fn fits(op: &str, st: &State, cause: &V, h: &Hit) -> bool {
    let rest_zone = is_field(h.1) || h.1 == Z_COST_AREA;
    match op {
        "ko" => (h.1 == Z_CHARACTERS || h.1 == Z_STAGE) && !barred(st, "ko", *h, cause),
        "trash" => h.1 != Z_LEADER && h.1 != Z_TRASH && removable(st, h, cause),
        "rest" => rest_zone && !h.2.rested && !restricted(st, h.0, h.1, h.2, "rest", cause, 0),
        "set_active" => rest_zone && h.2.rested && !restricted(st, h.0, h.1, h.2, "become_active", cause, 0),
        "bounce" => (h.1 == Z_CHARACTERS || h.1 == Z_STAGE) && removable(st, h, cause),
        "to_deck" | "to_life" => h.1 != Z_LEADER && removable(st, h, cause),
        "to_hand" => h.1 != Z_LEADER && h.1 != Z_HAND && removable(st, h, cause),
        "power" => is_field(h.1),
        "play" => {
            matches!(category(h.2), "character" | "stage")
                && !is_field(h.1)
                && !restricted(st, h.0, h.1, h.2, "play_by_effect", NULL, 0)
                && !player_restricted(st, h.0, "play", Some(*h), 0)
        }
        other => panic!("KeyError: FITS {other}"),
    }
}

fn each_get(st: &State, fi: usize, k: &str) -> V {
    st.frames[fi].g("answers").g("_each").g(k).clone()
}

fn each_set(st: &mut State, fi: usize, k: Sym, v: V) {
    st.frames[fi].gm("answers").gm("_each").set(k, v);
}

/// The card where it lies, unless a replacement covered it or, settled first, it has become a new object since.
fn still(st: &State, fi: usize, settle: bool, iid: i64) -> Option<(i64, u8, i64)> {
    if each_get(st, fi, "covered").has_int(iid) {
        return None;
    }
    let hit = locate(st, iid)?;
    if settle && !each_get(st, fi, "lying").l().iter().any(|x| x.l()[0].i() == iid && x.l()[1].i() == hit.2.oid) {
        return None;
    }
    Some((hit.0, hit.1, iid))
}

/// Process one card that no replacement took.
fn act_on(st: &mut State, ev: &mut Vec<V>, fi: usize, hit: (i64, u8, i64), mover: Mover, paying: bool) {
    if mover(st, ev, hit) {
        if fi < st.frames.len() && st.frames[fi].g("answers").has("_each") {
            let mut acted = each_get(st, fi, "acted").ints();
            acted.push(hit.2);
            each_set(st, fi, "acted", V::from(acted));
        }
    } else {
        set_short(st, fi, paying);
    }
}

/// move_each one card at a time; a replacement of the process may pause it. placed: the ids are in an order one seat
/// chose. In a sealed game every replacement is then settled before the first card moves, over the cards as they lie: one
/// settled between two moves would tell the other seat which card went first.
#[allow(clippy::too_many_arguments)]
fn each(st: &mut State, ev: &mut Vec<V>, fi: usize, ids: &[i64], mover: Mover, process: &str, cause: &V, placed: bool) -> Result<Vec<i64>, R> {
    if !st.frames[fi].g("answers").has("_each") {
        st.frames[fi].gm("answers").set("_each", dict! {"i" => 0i64, "acted" => V::empty_list(), "covered" => V::empty_list()});
    }
    let paying = phase(st, fi) == "cost";
    let settle = placed && ids.len() > 1 && st.sealed != 0;
    if settle && !st.frames[fi].g("answers").g("_each").has("lying") {
        let lying: Vec<V> = (1..=2)
            .flat_map(|seat| (Z_DECK..=Z_RESOLVING).map(move |zone| (seat, zone)))
            .flat_map(|(seat, zone)| st.p(seat).z(zone).iter())
            .filter(|c| ids.contains(&c.iid))
            .map(|c| V::from(vec![c.iid, c.oid]))
            .collect();
        each_set(st, fi, "lying", V::from(lying));
    }
    let line: Vec<i64> = if settle { each_get(st, fi, "lying").l().iter().map(|x| x.l()[0].i()).collect() } else { ids.to_vec() };
    let start = each_get(st, fi, "i").i() as usize;
    for k in start..line.len() {
        if let Some(h) = still(st, fi, settle, line[k]) {
            let covered = each_get(st, fi, "covered").ints();
            let rest: Vec<i64> = line[k + 1..].iter().filter(|i| !covered.contains(i)).cloned().collect();
            let others: Vec<i64> = hits(st, &rest).iter().map(|x| x.2).collect();
            let got = replace_step(st, ev, fi, process, h, cause, &format!("rep{k}"), &others);
            if got != Rep::Go {
                each_set(st, fi, "i", V::Int((k + (got == Rep::Replaced) as usize) as i64));
                set_short(st, fi, paying && got == Rep::Replaced);
                if got == Rep::Replaced {
                    let mut cov = covered.clone();
                    cov.extend(st.frames.last().unwrap().g("last").g("it").ints());
                    each_set(st, fi, "covered", V::from(cov));
                }
                return Err(if got == Rep::Wait { R::Wait } else { R::Frame });
            }
            if !settle {
                act_on(st, ev, fi, h, mover, paying);
            }
        }
        if fi >= st.frames.len() {
            return Err(R::Stop); // the game ended inside the move
        }
        each_set(st, fi, "i", V::Int(k as i64 + 1));
    }
    for iid in if settle { ids } else { &[] } {
        if let Some(h) = still(st, fi, settle, *iid) {
            act_on(st, ev, fi, h, mover, paying);
            if fi >= st.frames.len() {
                return Err(R::Stop);
            }
        }
    }
    Ok(each_get(st, fi, "acted").ints())
}

fn from_zone(step: &V, default: &'static str) -> &'static str {
    match step.g("from").so() {
        "hand" => "hand",
        "trash" => "trash",
        "deck" => "deck",
        "looked" => "looked",
        "revealed" => "revealed",
        "life" => "life",
        _ => default,
    }
}

fn window_ability(num: u16, window: &str) -> Option<&'static Ability> {
    let ci = info(num);
    ci.abil[K_MAIN].iter().chain(ci.abil[K_COUNTER].iter()).find(|a| a.kind == window || a.v.g("also").so() == window).cloned()
}

pub fn window_ab(num: u16, window: &str) -> Option<&'static Ability> {
    window_ability(num, window)
}

macro_rules! wait {
    ($e:expr) => {
        match $e {
            Some(x) => x,
            None => return R::Wait,
        }
    };
}

macro_rules! got {
    ($e:expr) => {
        match $e {
            Ok(x) => x,
            Err(r) => return r,
        }
    };
}

fn targeted(st: &mut State, fi: usize, step: &V, op: &'static str, purpose: &'static str, cause: &V) -> Option<Vec<i64>> {
    let chooser = chooser_of(controller(st, fi), step, 0);
    pick(st, fi, step.g("target"), "t", "field", purpose, chooser, Some(&|s: &State, h: &Hit| fits(op, s, cause, h)))
}

fn play_selector(step: &V) -> V {
    let sel = step.g("target");
    if step.g("from").so() != "hand_or_trash" || sel.has("zone") {
        return sel.clone();
    }
    let mut out = V::empty_dict();
    let mut filters = V::empty_dict();
    for (k, v) in sel.d() {
        if QUANTITY.contains(k) {
            out.set(k, v.clone());
        } else {
            filters.set(k, v.clone());
        }
    }
    let part = |z: &'static str| {
        let mut p = filters.clone();
        p.set("zone", z);
        p
    };
    out.set("any_of", vec![part("hand"), part("trash")]);
    out
}

fn life_away(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V, dst: u8) -> R {
    let me = controller(st, fi);
    let seat = side_seat(me, step.g("side"));
    let life_n = st.p(seat).z(Z_LIFE).len() as i64;
    let mut n = if step.has("until_count") { (life_n - step.g("until_count").i()).max(0) } else { step.gi("n", 1) };
    if dst == Z_HAND && seat == me && player_restricted(st, seat, "life_to_hand_by_own_effect", None, 0) {
        let paying = phase(st, fi) == "cost";
        set_short(st, fi, paying); // no Life card moves: a cost is not paid
        return R::Next;
    }
    if step.g("up_to").t() {
        n = wait!(ask_number(st, fi, "n", chooser_of(me, step, 0), 0, n.min(life_n), "life"));
    }
    loop {
        let k = st.frames[fi].g("answers").gi("_done", 0);
        if !(k < n && !st.p(seat).z(Z_LIFE).is_empty()) {
            break;
        }
        let iid = wait!(life_target(st, fi, seat, step.g("pos").s(), &format!("pos{k}")));
        if dst == Z_HAND {
            let h = {
                let h = find(st, iid);
                (h.0, h.1, iid)
            };
            let cause = cause_of(&st.frames[fi]);
            let got = replace_step(st, ev, fi, "life_to_hand", h, &cause, &format!("rep{k}"), &[]);
            if got == Rep::Wait {
                return R::Wait;
            }
            st.frames[fi].gm("answers").set("_done", k + (got == Rep::Replaced) as i64);
            if got == Rep::Replaced {
                let paying = phase(st, fi) == "cost";
                set_short(st, fi, paying);
                return R::Frame;
            }
        }
        mv(st, ev, iid, dst, "life_effect", false, false, false, NULL);
        if fi >= st.frames.len() {
            return R::Stop;
        }
        let f = &mut st.frames[fi];
        f.gm("answers").set("_done", k + 1);
        let acted = f.g("acted").i() + 1;
        f.set("acted", acted);
    }
    R::Next
}

/// The Life cards a life_face step names: (seat, iid, face_up).
fn life_top(st: &State, ctx: &Ctx, step: &V) -> Vec<(i64, i64, bool)> {
    let mut sel = step.g("target").clone();
    sel.set("zone", "life");
    let mut found: Vec<(i64, i64, bool)> = matches(st, ctx, &sel, "life", 0).iter().map(|h| (h.0, h.2.iid, h.2.face_up)).collect();
    let pos = if step.has("pos") { step.g("pos").so() } else { "top" };
    if pos == "choose" {
        let mut ends: Vec<i64> = Vec::new();
        if let Some(f) = found.first() {
            ends.push(f.1);
        }
        if let Some(l) = found.last() {
            ends.push(l.1);
        }
        let want = step.g("face_up").t();
        return found.into_iter().filter(|h| ends.contains(&h.1) && h.2 != want).collect();
    }
    if pos == "bottom" {
        found.reverse();
    }
    match quantity(&sel, found.len() as i64, false) {
        Some(span) => found.into_iter().take(span.1.max(0) as usize).collect(),
        None => found,
    }
}

fn give_pool(p: &Player, step: &V, carrier: i64) -> Vec<i64> {
    if step.g("given").t() {
        return p.field().filter(|c| c.iid != carrier).flat_map(|c| c.att.iter().map(|d| d.iid)).collect();
    }
    p.z(Z_COST_AREA).iter().filter(|d| !step.has("rested") || matches!(step.g("rested"), V::Bool(b) if *b == d.rested)).map(|d| d.iid).collect()
}

fn pick_given(st: &mut State, fi: usize, pool: &[i64], count: i64, key: &str) -> Option<Vec<i64>> {
    if count <= 0 || pool.len() as i64 <= count {
        return Some(pool[..(count.max(0) as usize).min(pool.len())].to_vec());
    }
    let seat = find(st, pool[0]).0;
    let dons = field_dons(st.p(seat));
    let mut seen: Vec<(u8, i64)> = Vec::new();
    for d in pool {
        let w = dons.iter().find(|x| x.1 == *d).expect("KeyError: pool DON!! not on the field").0;
        if !seen.contains(&w) {
            seen.push(w);
        }
    }
    if seen.len() <= 1 {
        return Some(pool[..count as usize].to_vec());
    }
    let got = asked(st, fi, key, |s| {
        dict! {"seat" => controller(s, fi), "kind" => "choose", "purpose" => "don_give", "min" => count, "max" => count,
        "options" => pool.to_vec(), "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "don_field"}
    })?;
    Some(pool.iter().filter(|d| got.has_int(**d)).cloned().collect())
}

fn given_to_cost_area(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V, seat: i64) -> R {
    let n = step.gi("n", 1);
    let given: Vec<((u8, i64), i64)> = st.p(seat).field().flat_map(|c| c.att.iter().map(move |d| ((1u8, c.iid), d.iid))).collect();
    let ids: Vec<i64> = if kinds_of(&given) <= 1 || given.len() as i64 <= n {
        given.iter().take(n.max(0) as usize).map(|g| g.1).collect()
    } else {
        let got = asked(st, fi, "dons", |s| {
            dict! {"seat" => seat, "kind" => "choose", "purpose" => "don_return", "min" => n, "max" => n,
            "options" => given.iter().map(|g| g.1).collect::<Vec<i64>>(), "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "don_given"}
        });
        match got {
            Some(g) if g.is_list() => g.ints(),
            _ => return R::Wait,
        }
    };
    for iid in ids.iter() {
        let carrier = carrier_of(st.p(seat), *iid).iid;
        detach(st, ev, seat, carrier, *iid);
    }
    bind(st, fi, step, &ids, false);
    if ids.len() as i64 >= n || phase(st, fi) != "cost" {
        R::Next
    } else {
        R::Stop
    }
}

fn usable_trigger(st: &State, seat: i64, h: Hit) -> Option<&'static Ability> {
    let ab = info(h.2.num).abil[K_TRIGGER].first().cloned()?;
    if negated(st, h.0, h.1, h.2, 0, &[]) {
        return None;
    }
    let ctx = Ctx::of(seat, h.2);
    if conds_ok(st, &ctx, ab.v.g("conditions"), 0) && can_pay(st, &ctx, ab.v.g("cost"), 0) {
        Some(ab)
    } else {
        None
    }
}

pub fn run_op(st: &mut State, ev: &mut Vec<V>, fi: usize, step: &V) -> R {
    let op = step.g("op").s();
    let me = controller(st, fi);
    cover("op", op);
    match op {
        "choose" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", chooser_of(me, step, 0), None));
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "ko" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(targeted(st, fi, step, "ko", "ko", &cause));
            let c2 = cause.clone();
            let done = got!(each(st, ev, fi, &ids, &mut |s, e, h| ko(s, e, h.2, &c2), "ko", &cause, false));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "trash" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(targeted(st, fi, step, "trash", "target", &cause));
            let c2 = cause.clone();
            let done = got!(each(
                st,
                ev,
                fi,
                &ids,
                &mut |s, e, h| remove(s, e, h.2, Z_TRASH, if h.1 == Z_HAND { "discard" } else { "trash" }, &c2, false, false).is_some(),
                "remove",
                &cause,
                false
            ));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "rest" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(targeted(st, fi, step, "rest", "target", &cause));
            let c2 = cause.clone();
            let done = got!(each(st, ev, fi, &ids, &mut |s, e, h| rest(s, e, h.2, &c2), "rest", &cause, false));
            bind(st, fi, step, &done, false);
            R::Next
        }
        "set_active" => {
            let cause = cause_of(&st.frames[fi]);
            let chooser = chooser_of(me, step, 0);
            let src = src0(st, fi);
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", chooser, Some(&|s: &State, h: &Hit| {
                let lock = h.1 == Z_COST_AREA
                    && matches!(locate(s, src), Some(x) if category(x.2) == "character")
                    && player_restricted(s, h.0, "set_don_active_by_character_effect", None, 0);
                fits("set_active", s, &cause, h) && !lock
            })));
            let done = move_each(st, ev, &ids, &mut |s, e, h| set_active(s, e, h.2, &cause));
            bind(st, fi, step, &done, false);
            R::Next
        }
        "bounce" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(targeted(st, fi, step, "bounce", "target", &cause));
            let c2 = cause.clone();
            let done = got!(each(st, ev, fi, &ids, &mut |s, e, h| remove(s, e, h.2, Z_HAND, "bounce", &c2, false, false).is_some(), "remove", &cause, false));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "to_deck" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(targeted(st, fi, step, "to_deck", "target", &cause));
            let pos = step.g("pos").s();
            let (top, bottom): (Vec<i64>, Vec<i64>) = if (pos == "choose" || pos == "top_or_bottom") && !ids.is_empty() {
                let split = wait!(asked(st, fi, "split", |s| {
                    let mut c = dict! {"seat" => me, "kind" => "top_bottom", "purpose" => "deck", "ids" => ids.clone(),
                    "source" => src0(s, fi), "ability" => fab(s, fi)};
                    if pos == "top_or_bottom" {
                        c.set("whole", true);
                    }
                    c
                }));
                (split.g("top").ints(), split.g("bottom").ints())
            } else {
                let order = if pos == "top" || pos == "bottom" { wait!(ordered(st, fi, &ids, if pos == "top" { "top" } else { "bottom" }, 0)) } else { ids.clone() };
                if pos == "top" {
                    (order, Vec::new())
                } else {
                    (Vec::new(), order)
                }
            };
            let mut seq: Vec<i64> = top.iter().rev().cloned().collect();
            seq.extend(bottom.iter());
            let c2 = cause.clone();
            let done = got!(each(
                st,
                ev,
                fi,
                &seq,
                &mut |s, e, h| {
                    let on_top = top.contains(&h.2);
                    remove(s, e, h.2, Z_DECK, if on_top { "deck_top" } else { "deck_bottom" }, &c2, on_top, false).is_some()
                },
                "remove",
                &cause,
                true
            ));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "to_hand" => {
            let cause = cause_of(&st.frames[fi]);
            let ids = wait!(pick(st, fi, step.g("target"), "t", from_zone(step, "field"), "target", 0, Some(&|s: &State, h: &Hit| fits("to_hand", s, &cause, h))));
            let secret = hits(st, &ids).iter().any(|h| h.1 == Z_DECK || h.1 == Z_LIFE);
            if (secret || (step.g("reveal").t() && !ids.is_empty())) && !st.frames[fi].g("answers").has("_each") {
                if wants(st, "reveal") {
emit(st, ev, dict! {"type" => "reveal", "seat" => me, "iids" => ids.clone()});
}
            }
            let c2 = cause.clone();
            let done = got!(each(
                st,
                ev,
                fi,
                &ids,
                &mut |s, e, h| remove(s, e, h.2, Z_HAND, if h.1 == Z_DECK { "search" } else { "to_hand" }, &c2, false, false).is_some(),
                "remove",
                &cause,
                false
            ));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "play" => {
            let cause = cause_of(&st.frames[fi]);
            let sel = play_selector(step);
            let ids = wait!(pick_masked(st, fi, &sel, "t", from_zone(step, "hand"), "target", 0, Some(&|s: &State, h: &Hit| fits("play", s, &cause, h)), true));
            for (k, iid) in ids.iter().enumerate() {
                let off_field = matches!(locate(st, *iid), Some(h) if !is_field(h.1));
                if k as i64 >= st.frames[fi].g("answers").gi("_done", 0)
                    && off_field
                    && play_card(st, ev, fi, *iid, step.g("rested").t(), true, &format!("sixth{k}")) == R::Wait
                {
                    return R::Wait;
                }
                if fi >= st.frames.len() {
                    return R::Stop; // the play ended the game: nothing of this effect is left to run
                }
                st.frames[fi].gm("answers").set("_done", k as i64 + 1);
            }
            bind(st, fi, step, &ids, true);
            R::Next
        }
        "play_event" => {
            let ids = wait!(pick_masked(st, fi, step.g("target"), "t", from_zone(step, "hand"), "target", 0, Some(&|_s: &State, h: &Hit| {
                category(h.2) == "event" && window_ability(h.2.num, "main").is_some()
            }), true));
            bump_cursor(&mut st.frames[fi]);
            let found = hits(st, &ids);
            for (seat, zone, iid) in found.into_iter().rev() {
                let card = if zone == Z_TRASH { Obj::of(find(st, iid).2) } else { mv(st, ev, iid, Z_TRASH, "event", false, false, false, NULL) };
                if zone == Z_HAND {
                    if wants(st, "event_cast") {
emit(st, ev, dict! {"type" => "event_cast", "seat" => seat, "iid" => card.iid, "num" => info(card.num).number});
}
                }
                push_frame(st, seat, card, Some(window_ability(card.num, "main").unwrap().id), None, V::Null, false);
            }
            R::Child
        }
        "draw" => {
            let seat = side_seat(me, step.g("side"));
            let hand = st.p(seat).z(Z_HAND).len() as i64;
            let mut n = if step.has("until_count") {
                (step.g("until_count").i() - hand).max(0)
            } else {
                let one = V::Int(1);
                num(st, &fc(st, fi), step.get("n").unwrap_or(&one), 0)
            };
            if seat == me && player_restricted(st, seat, "draw_by_own_effect", None, 0) {
                return R::Next;
            }
            if step.g("up_to").t() {
                n = wait!(ask_number(st, fi, "n", seat, 0, n, "draw"));
            }
            let cause = cause_of(&st.frames[fi]);
            let drawn = draw(st, ev, seat, n, "draw_effect", &cause);
            if fi < st.frames.len() {
                let acted = st.frames[fi].g("acted").i() + drawn;
                st.frames[fi].set("acted", acted);
            }
            R::Next
        }
        "discard" => {
            let seat = side_seat(me, step.g("side"));
            let hand = st.p(seat).z(Z_HAND).len() as i64;
            let n = if step.has("until_count") {
                (hand - step.g("until_count").i()).max(0)
            } else {
                let one = V::Int(1);
                num(st, &fc(st, fi), step.get("n").unwrap_or(&one), 0)
            };
            let mut sel = if step.g("target").is_dict() { step.g("target").clone() } else { V::empty_dict() };
            sel.set("side", if seat == me { "you" } else { "opponent" });
            sel.set("zone", "hand");
            sel.set(if step.g("up_to").t() { "up_to" } else { "n" }, n);
            let ids = wait!(pick(st, fi, &sel, "t", "hand", "discard", chooser_of(me, step, seat), None));
            let cause = cause_of(&st.frames[fi]);
            let done = move_each(st, ev, &ids, &mut |s, e, h| {
                h.1 == Z_HAND && {
                    mv(s, e, h.2, Z_TRASH, "discard", false, false, false, &cause);
                    true
                }
            });
            bind(st, fi, step, &done, true);
            R::Next
        }
        "mill" => {
            let seat = side_seat(me, step.g("side"));
            let mut n = num(st, &fc(st, fi), step.g("n"), 0);
            if step.g("up_to").t() {
                n = wait!(ask_number(st, fi, "n", seat, 0, n, "mill"));
            }
            let mut done: Vec<i64> = Vec::new();
            while (done.len() as i64) < n && !st.p(seat).z(Z_DECK).is_empty() && st.phase != "game_over" {
                let top = st.p(seat).z(Z_DECK)[0].iid;
                done.push(top);
                let cause = cause_of(&st.frames[fi]);
                mv(st, ev, top, Z_TRASH, "mill", false, false, false, &cause);
            }
            if fi < st.frames.len() {
                bind(st, fi, step, &done, true);
            }
            R::Next
        }
        "to_life" => {
            let seat = side_seat(me, step.g("side"));
            let cause = cause_of(&st.frames[fi]);
            let ids: Vec<i64> = if step.has("target") {
                wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, Some(&|s: &State, h: &Hit| fits("to_life", s, &cause, h))))
            } else if step.g("source").s() == "deck_top" {
                let mut n = step.gi("n", 1).min(st.p(seat).z(Z_DECK).len() as i64);
                if step.g("up_to").t() {
                    n = wait!(ask_number(st, fi, "n", me, 0, n, "to_life"));
                }
                st.p(seat).z(Z_DECK).iter().take(n.max(0) as usize).map(|c| c.iid).collect()
            } else {
                wait!(pick(st, fi, &dict! {"side" => "you", "zone" => "hand", "n" => step.gi("n", 1)}, "t", "hand", "target", 0, None))
            };
            let pos = step.g("pos").s();
            let (top, bottom): (Vec<i64>, Vec<i64>) = if pos == "choose" && !ids.is_empty() {
                let split = wait!(asked(st, fi, "split", |s| {
                    dict! {"seat" => me, "kind" => "top_bottom", "purpose" => "life", "ids" => ids.clone(), "source" => src0(s, fi), "ability" => fab(s, fi)}
                }));
                (split.g("top").ints(), split.g("bottom").ints())
            } else {
                let order = if step.g("order").t() { wait!(ordered(st, fi, &ids, "life", me)) } else { ids.clone() };
                if pos == "top" {
                    (order, Vec::new())
                } else {
                    (Vec::new(), order)
                }
            };
            let mut seq: Vec<i64> = top.iter().rev().cloned().collect();
            seq.extend(bottom.iter());
            let c2 = cause.clone();
            let done = got!(each(
                st,
                ev,
                fi,
                &seq,
                &mut |s, e, h| {
                    let face = if step.has("face_up") { step.g("face_up").t() } else { h.1 == Z_LIFE && find(s, h.2).2.face_up };
                    remove(s, e, h.2, Z_LIFE, "to_life", &c2, top.contains(&h.2), face).is_some()
                },
                "remove",
                &cause,
                true
            ));
            bind(st, fi, step, &done, true);
            R::Next
        }
        "life_to_hand" => life_away(st, ev, fi, step, Z_HAND),
        "life_trash" => life_away(st, ev, fi, step, Z_TRASH),
        "life_face" => {
            let want = step.g("face_up").t();
            let mut top = life_top(st, &fc(st, fi), step);
            if step.g("pos").so() == "choose" && top.len() > 1 {
                let options: Vec<i64> = top.iter().map(|h| h.1).collect();
                let got = wait!(asked(st, fi, "end", |s| {
                    dict! {"seat" => me, "kind" => "choose", "purpose" => "life_top_or_bottom", "min" => 1i64, "max" => 1i64,
                    "options" => options, "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "life"}
                }));
                top.retain(|h| got.has_int(h.1));
            }
            let chosen: Vec<(i64, i64, bool)> = top.iter().filter(|h| h.2 != want).cloned().collect();
            let short = phase(st, fi) == "cost" && (chosen.len() as i64) < (top.len() as i64).max(step.g("target").gi("n", 0));
            set_short(st, fi, short);
            for (seat, iid, _) in chosen.iter() {
                card_mut(st, *iid).unwrap().face_up = want;
                if wants(st, "face") {
emit(st, ev, dict! {"type" => "face", "seat" => *seat, "iid" => *iid, "face_up" => want});
}
            }
            bind(st, fi, step, &chosen.iter().map(|h| h.1).collect::<Vec<i64>>(), false);
            R::Next
        }
        "look" => {
            let area = |zone: &str| match zone {
                "deck_top" => Z_DECK,
                "life" | "life_top" => Z_LIFE,
                "hand" => Z_HAND,
                other => panic!("KeyError: look zone {other}"),
            };
            let zone = step.g("zone").s();
            let seat = if step.g("side").so() == "either" {
                let mut seats: Vec<i64> = [me, other(me)].into_iter().filter(|s| !st.p(*s).z(area(zone)).is_empty()).collect();
                if seats.is_empty() {
                    seats.push(me);
                }
                if seats.len() == 1 {
                    seats[0]
                } else {
                    let leads: Vec<i64> = seats.iter().map(|s| st.p(*s).leader().iid).collect();
                    let got = wait!(asked(st, fi, "whose", |s| {
                        dict! {"seat" => me, "kind" => "choose", "purpose" => "whose_cards", "min" => 1i64, "max" => 1i64,
                        "options" => leads, "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => "leader"}
                    }));
                    find(st, got.l()[0].i()).0
                }
            } else {
                side_seat(me, step.g("side"))
            };
            let mut n = step.gi("n", 1);
            if step.g("up_to").t() {
                n = wait!(ask_number(st, fi, "n", me, 0, n.min(st.p(seat).z(area(zone)).len() as i64), "look"));
            }
            let p = st.p(seat);
            let take = |z: u8, k: i64| -> Vec<i64> { p.z(z).iter().take(k.max(0) as usize).map(|c| c.iid).collect() };
            let all = |z: u8| -> Vec<i64> { p.z(z).iter().map(|c| c.iid).collect() };
            let looked: Vec<i64> = match zone {
                "deck_top" => take(Z_DECK, n),
                "life" => {
                    if step.g("all").t() || !step.has("n") {
                        all(Z_LIFE)
                    } else {
                        take(Z_LIFE, n)
                    }
                }
                "life_top" => take(Z_LIFE, n),
                _ => shown_hand(st, seat, me),
            };
            st.frames[fi].set("looked", looked.clone());
            bind(st, fi, step, &looked, false);
            if wants(st, "look") {
emit(st, ev, dict! {"type" => "look", "seat" => me, "owner" => seat, "iids" => looked});
}
            R::Next
        }
        "reveal" => {
            let seat = side_seat(me, step.g("side"));
            let ids: Vec<i64> = if step.g("zone").s() == "hand" {
                let sel = dict! {"zone" => "hand"}.merged(step.g("target"));
                wait!(pick(st, fi, &sel, "t", "hand", "target", 0, None))
            } else {
                let z = if step.g("zone").s() == "deck_top" { Z_DECK } else { Z_LIFE };
                let mut n = step.gi("n", 1).min(st.p(seat).z(z).len() as i64);
                if step.g("up_to").t() {
                    n = wait!(ask_number(st, fi, "n", me, 0, n, "reveal"));
                }
                let ids: Vec<i64> = st.p(seat).z(z).iter().take(n.max(0) as usize).map(|c| c.iid).collect();
                st.frames[fi].set("looked", ids.clone());
                ids
            };
            st.frames[fi].gm("last").set("revealed", ids.clone());
            bind(st, fi, step, &ids, false);
            if wants(st, "reveal") {
emit(st, ev, dict! {"type" => "reveal", "seat" => me, "iids" => ids});
}
            R::Next
        }
        "choose_hidden" => {
            let seat = side_seat(me, step.g("side"));
            let zone_name = if step.has("zone") { step.g("zone").s() } else { "hand" };
            let ids: Vec<i64> = if zone_name == "hand" { shown_hand(st, seat, me) } else { st.p(seat).z(zone_id(zone_name)).iter().map(|c| c.iid).collect() };
            let n = step.g("n").i();
            if !ids.is_empty() && ids.len() as i64 <= n && !st.frames[fi].g("answers").has("hidden") {
                st.frames[fi].gm("answers").set("hidden", ids.clone());
                st.picked.push(V::from(ids.clone()));
            }
            let picked: Vec<i64> = if ids.len() as i64 <= n {
                ids
            } else {
                let got = asked(st, fi, "hidden", |s| {
                    dict! {"seat" => me, "kind" => "choose", "purpose" => "hidden_pick", "min" => n, "max" => n, "options" => ids.clone(),
                    "source" => src0(s, fi), "ability" => fab(s, fi), "zone" => zone_name, "hidden" => true}
                });
                match got {
                    Some(g) if g.is_list() => g.ints(),
                    _ => return R::Wait,
                }
            };
            if step.g("reveal").t() {
                st.frames[fi].gm("last").set("revealed", picked.clone());
                if wants(st, "reveal") {
emit(st, ev, dict! {"type" => "reveal", "seat" => seat, "iids" => picked.clone()});
}
            }
            bind(st, fi, step, &picked, false);
            R::Next
        }
        "shuffle" => {
            let seat = side_seat(me, step.g("side"));
            shuffle_deck(st, seat);
            if wants(st, "shuffle") {
emit(st, ev, dict! {"type" => "shuffle", "seat" => seat});
}
            R::Next
        }
        "rest_don" => {
            let n = step.g("n").i();
            let active: Vec<i64> = st.p(me).z(Z_COST_AREA).iter().filter(|d| !d.rested).map(|d| d.iid).collect();
            let used: Vec<i64> = active.iter().take(n.max(0) as usize).cloned().collect();
            for d in used.iter() {
                rest(st, ev, *d, NULL);
            }
            bind(st, fi, step, &used, false);
            if active.len() as i64 >= n {
                R::Next
            } else {
                R::Stop
            }
        }
        "don_minus" => {
            let n = step.g("n").i();
            let ids = wait!(pick_dons(st, fi, me, n, "dons", "don_minus", me));
            let cause = cause_of(&st.frames[fi]);
            let found: Vec<i64> = hits(st, &ids).iter().map(|h| h.2).collect();
            return_dons(st, ev, me, &found, &cause);
            bind(st, fi, step, &ids, false);
            if ids.len() as i64 >= n {
                R::Next
            } else {
                R::Stop
            }
        }
        "don_return" => {
            let seat = side_seat(me, step.g("side"));
            if step.g("rested_to_cost_area").t() {
                return given_to_cost_area(st, ev, fi, step, seat);
            }
            let total = field_dons(st.p(seat)).len() as i64;
            let mut n = step.gi("n", 1);
            if step.has("until_count") {
                n = (total - num(st, &fc(st, fi), step.g("until_count"), 0)).max(0);
            }
            if step.g("or_more").t() {
                n = wait!(ask_number(st, fi, "n", seat, n, total, "don_return"));
            }
            let ids: Vec<i64> = if step.g("active").t() {
                st.p(seat).z(Z_COST_AREA).iter().filter(|d| !d.rested).map(|d| d.iid).take(n.max(0) as usize).collect()
            } else {
                wait!(pick_dons(st, fi, seat, n.min(total), "dons", "don_return", chooser_of(me, step, seat)))
            };
            let cause = cause_of(&st.frames[fi]);
            let found: Vec<i64> = hits(st, &ids).iter().map(|h| h.2).collect();
            return_dons(st, ev, seat, &found, &cause);
            bind(st, fi, step, &ids, false);
            if ids.len() as i64 >= n || phase(st, fi) != "cost" {
                R::Next
            } else {
                R::Stop
            }
        }
        "don_add" => {
            let seat = side_seat(me, step.g("side"));
            let mut n = step.g("n").i().min(st.p(seat).z(Z_DON_DECK).len() as i64);
            if step.g("up_to").t() {
                n = wait!(ask_number(st, fi, "n", chooser_of(me, step, seat), 0, n, "don_add"));
            }
            let placed = add_don(st, ev, seat, n, step.g("rested").t(), "don_add");
            let acted = st.frames[fi].g("acted").i() + placed;
            st.frames[fi].set("acted", acted);
            R::Next
        }
        "don_give" => {
            let p_seat = side_seat(me, step.g("source_side"));
            let paying = phase(st, fi) == "cost" && !step.g("up_to").t();
            if give_pool(st.p(p_seat), step, 0).is_empty() {
                set_short(st, fi, paying);
                return R::Next;
            }
            let mut sel = step.g("to").clone();
            let forced = sel.has("ref") || !QUANTITY.iter().any(|k| sel.has(k));
            if step.g("up_to").t() && sel.has("n") {
                let n = sel.g("n").clone();
                sel.remove("n");
                sel.set("up_to", n);
            }
            let carriers = wait!(pick(st, fi, &sel, "to", "field", "don_give", 0, Some(&|_s: &State, h: &Hit| {
                (h.1 == Z_LEADER || h.1 == Z_CHARACTERS) && h.0 == p_seat
            })));
            let targets: Vec<i64> = if step.g("each").t() { carriers.clone() } else { carriers.iter().take(1).cloned().collect() };
            let found = hits(st, &targets);
            let want = step.g("n").i();
            for (k, carrier) in found.iter().enumerate() {
                if (k as i64) < st.frames[fi].g("answers").gi("_given", 0) {
                    continue;
                }
                let pool = give_pool(st.p(p_seat), step, carrier.2);
                let mut count = want.min(pool.len() as i64);
                set_short(st, fi, paying && count < want);
                if step.g("up_to").t() {
                    count = wait!(ask_number(st, fi, &format!("n{k}"), me, if forced { 0 } else { count.min(1) }, count, "don_give"));
                }
                let dons = wait!(pick_given(st, fi, &pool, count, &format!("dons{k}")));
                for d in dons {
                    give_don(st, ev, d, carrier.2);
                }
                st.frames[fi].gm("answers").set("_given", k as i64 + 1);
            }
            bind(st, fi, step, &carriers, false);
            R::Next
        }
        "power" | "cost" | "counter" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, Some(&|_s: &State, h: &Hit| op != "power" || is_field(h.1))));
            let amount = num(st, &fc(st, fi), step.g("amount"), 0);
            new_rows(st, fi, op, &ids, step.g("until"), vec![("amount", V::Int(amount))]);
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "base_power" | "base_cost" | "set_cost" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, None));
            let n = num(st, &fc(st, fi), step.g("n"), 0);
            new_rows(st, fi, if op == "base_power" { "base_power" } else { "base_cost" }, &ids, step.g("until"), vec![("n", V::Int(n))]);
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "set_power_zero" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, Some(&|_s: &State, h: &Hit| is_field(h.1))));
            for (seat, zone, iid) in hits(st, &ids) {
                let now = match locate(st, iid) {
                    Some(h) => power_at(st, seat, zone, h.2, 0),
                    None => 0,
                };
                if now > 0 {
                    new_rows(st, fi, "power", &[iid], step.g("until"), vec![("amount", V::Int(-now))]);
                }
            }
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "keyword" | "negate" => {
            let fields: Vec<(Sym, V)> = if op == "keyword" {
                vec![("keyword", step.g("keyword").clone())]
            } else if step.has("timing") {
                vec![("timing", step.g("timing").clone())]
            } else {
                Vec::new()
            };
            if op != "keyword" && step.has("timing") && is_live(step.g("target")) {
                live_row(st, fi, "negate", step.g("target"), step.g("until"), fields);
                return R::Next;
            }
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, None));
            new_rows(st, fi, op, &ids, step.g("until"), fields);
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "restrict" | "permit" => {
            let mut extra: Vec<(Sym, V)> = Vec::new();
            for k in ["what", "by", "by_filter", "except"] {
                if let Some(v) = step.get(k) {
                    extra.push((k, v.clone()));
                }
            }
            if step.g("while_attacking").t() {
                let ids: Vec<i64> = matches(st, &fc(st, fi), step.g("while_attacking"), "field", 0).iter().map(|h| h.2.iid).collect();
                extra.push(("attackers", V::from(ids)));
            }
            let sel = step.g("target");
            if is_live(sel) && (!sel.g("all").t() || sel.d().iter().all(|(k, _)| *k == "side" || *k == "all")) {
                live_row(st, fi, op, sel, step.g("until"), extra);
                return R::Next;
            }
            let ids = wait!(pick(st, fi, sel, "t", "field", "target", 0, None));
            new_rows(st, fi, op, &ids, step.g("until"), extra);
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "restrict_player" => {
            let f = &st.frames[fi];
            let row = dict! {"kind" => "restrict_player", "what" => step.g("what"), "seat" => side_seat(me, step.g("side")),
            "filter" => step.g("target"), "source" => f.g("src"), "controller" => me, "ctx" => frame_ctx(f),
            "until" => until_of(st, step.g("until").so(), me)};
            add_row(st, row);
            R::Next
        }
        "swap_base_power" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, None));
            let pair = hits(st, &ids);
            if pair.len() == 2 {
                let values: Vec<i64> = pair.iter().map(|h| base_power(st, h.0, h.1, find(st, h.2).2, 0)).collect();
                for (k, h) in pair.iter().enumerate() {
                    new_rows(st, fi, "base_power", &[h.2], step.g("until"), vec![("n", V::Int(values[1 - k]))]);
                }
            }
            R::Next
        }
        "add_replacement" => {
            let sel = step.g("replaces").g("target");
            let fixed = sel.g("all").t() && !sel.d().iter().all(|(k, _)| *k == "side" || *k == "all");
            let f = &st.frames[fi];
            let mut row = dict! {"kind" => "replacement", "replaces" => step.g("replaces"), "steps" => step.g("steps"),
            "optional" => step.g("optional").t(), "source" => f.g("src"), "controller" => me, "ctx" => frame_ctx(f),
            "until" => until_of(st, step.g("until").so(), me)};
            if fixed {
                let targets: Vec<V> = matches(st, &fc(st, fi), sel, "field", 0).iter().map(|h| V::from(vec![h.2.iid, h.2.oid])).collect();
                row.set("targets", targets);
            }
            add_row(st, row);
            R::Next
        }
        "next_play_cost" => {
            let amount = num(st, &fc(st, fi), step.g("amount"), 0);
            live_row(st, fi, "next_play_cost", step.g("target"), step.g("until"), vec![("amount", V::Int(amount))]);
            R::Next
        }
        "remember" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, None));
            let src = st.frames[fi].g("src").l().to_vec();
            if alive(st, src[0].i(), src[1].i()).is_some() {
                let kept: Vec<V> = ids.iter().filter_map(|i| locate(st, *i)).map(|h| V::from(vec![h.2.iid, h.2.oid])).collect();
                let card = card_mut(st, src[0].i()).unwrap();
                let mut k = card.kept.take().unwrap_or_else(V::empty_dict);
                k.set(step.g("as").s(), kept);
                card.kept = Some(k);
            }
            R::Next
        }
        "attribute" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, None));
            new_rows(st, fi, "attribute", &ids, step.g("until"), vec![("attribute", step.g("attribute").clone())]);
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "redirect_attack" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "field", "target", 0, Some(&|_s: &State, h: &Hit| h.1 == Z_LEADER || h.1 == Z_CHARACTERS)));
            if st.battle.t() && !ids.is_empty() {
                let oid = find(st, ids[0]).2.oid;
                st.battle.set("target", ids[0]);
                st.battle.set("tgt", vec![ids[0], oid]);
            }
            bind(st, fi, step, &ids, false);
            R::Next
        }
        "damage" => {
            let src = src0(st, fi);
            let seat = side_seat(me, step.g("side"));
            let obj = match locate(st, src) {
                Some(h) => Obj::of(h.2),
                None => Obj::of(st.p(me).leader()),
            };
            bump_cursor(&mut st.frames[fi]);
            let steps = vec![dict! {"op" => "_damage", "seat" => seat, "n" => step.g("n"), "source" => src}];
            push_frame(st, me, obj, None, Some((V::from(steps), V::empty_list())), V::Null, false);
            R::Child
        }
        "win" | "lose" => {
            let seat = side_seat(me, step.g("side"));
            end_game(st, ev, if op == "win" { seat } else { other(seat) }, "effect");
            R::Stop
        }
        "custom" => match { cover("custom", step.g("fn").s()); step.g("fn").s() } {
            "extra_turn" => {
                st.extra_turns[(me - 1) as usize] += 1;
                R::Next
            }
            "attack_tax" => {
                let args = step.g("args");
                let f = &st.frames[fi];
                let targets: Vec<V> = f.g("vars").g(args.g("targets").s()).l().iter().filter_map(|i| locate(st, i.i())).map(|h| V::from(vec![h.2.iid, h.2.oid])).collect();
                if !targets.is_empty() {
                    let row = dict! {"kind" => "attack_cost", "targets" => targets,
                    "steps" => vec![dict!{"op" => "discard", "side" => "you", "n" => args.g("discard")}],
                    "source" => f.g("src"), "controller" => me, "until" => until_of(st, args.g("until").so(), me)};
                    add_row(st, row);
                }
                R::Next
            }
            other => panic!("custom hook {other} is not registered"),
        },
        "if" => {
            let ok = conds_ok(st, &fc(st, fi), step.g("cond"), 0);
            let f = &mut st.frames[fi];
            let mut path = here(f);
            if ok {
                path.push(V::Str("then"));
            } else if step.g("else").t() {
                path.push(V::Str("else"));
            } else {
                return R::Next;
            }
            child(f, path, None);
            R::Child
        }
        "may" => {
            let able = can_pay(st, &fc(st, fi), step.g("steps"), 0);
            if !able && !sealed_ask(st, chooser_of(me, step, 0), &fc(st, fi), step.g("steps")) {
                st.frames[fi].set("did", false);
                return R::Next;
            }
            // sealed: when only hidden cards say that it is impossible, it is asked with "no" its only answer
            let yes = wait!(asked(st, fi, "may", |s| {
                let mut q = dict! {"seat" => chooser_of(me, step, 0), "kind" => "yes_no", "purpose" => "optional_effect", "source" => src0(s, fi), "ability" => fab(s, fi)};
                if !able {
                    q.set("unusable", true);
                }
                q
            }));
            let f = &mut st.frames[fi];
            f.set("did", yes.clone());
            if !yes.t() {
                return R::Next;
            }
            let mut path = here(f);
            path.push(V::Str("steps"));
            child(f, path, None);
            R::Child
        }
        "number" => {
            let value = wait!(ask_number(st, fi, "n", me, step.g("min").i(), step.g("max").i(), step.g("what").s()));
            st.frames[fi].gm("vars").set(step.g("as").s(), value);
            R::Next
        }
        "mode" => {
            let count = step.g("options").l().len() as i64;
            let k = step.g("pick").i();
            let picks: Vec<i64> = if count <= k {
                (0..count).collect()
            } else {
                let got = asked(st, fi, "mode", |s| {
                    dict! {"seat" => chooser_of(me, step, 0), "kind" => "mode", "purpose" => "mode", "count" => count, "pick" => k,
                    "options" => (0..count).collect::<Vec<i64>>(), "source" => src0(s, fi), "ability" => fab(s, fi)}
                });
                match got {
                    Some(g) if g.is_list() => g.ints(),
                    _ => return R::Wait,
                }
            };
            let f = &mut st.frames[fi];
            let base = here(f);
            bump_cursor(f);
            let cur_ab = f.g("stack").l().last().unwrap().g("ab").clone();
            for p in picks.iter().rev() {
                let mut at = base.clone();
                at.push(V::Str("options"));
                at.push(V::Int(*p));
                f.gm("stack").push(dict! {"ab" => &cur_ab, "at" => at, "i" => 0i64});
            }
            R::Child
        }
        "delayed" => {
            let at = step.g("at").s();
            let (seat, point) = match at {
                "end_of_this_turn" => (st.active, "end_of_turn"),
                "end_of_this_battle" => (0, "battle"),
                "start_of_opponents_main" => (other(me), "start_of_main"),
                "end_of_opponents_turn" => (other(me), "end_of_turn"),
                other => panic!("KeyError: delayed {other}"),
            };
            let f = &st.frames[fi];
            let mut oids = V::empty_dict();
            for (_, v) in f.g("vars").d().iter().chain(f.g("last").d().iter()) {
                if let V::List(l) = v {
                    for i in l.iter() {
                        if let Some(h) = locate(st, i.i()) {
                            oids.set(intern(&h.2.iid.to_string()), h.2.oid);
                        }
                    }
                }
            }
            let row = dict! {"kind" => "delayed", "point" => point, "seat" => seat, "steps" => step.g("steps"), "source" => f.g("src"),
            "controller" => me, "ab" => f.g("ab"), "until" => dict!{"at" => "delayed"}, "vars" => f.g("vars"), "last" => f.g("last"), "oids" => oids};
            add_row(st, row);
            R::Next
        }
        "activate_self" => {
            let which = step.g("which").s();
            let f = &st.frames[fi];
            let ci = info(num_of(f.g("num").s()));
            let ab = ci.abil.iter().flat_map(|l| l.iter()).find(|a| a.kind == which || a.timing == which || a.timing_also == which || a.v.g("also").so() == which).cloned();
            let src = src0(st, fi);
            let (ab, h) = match (ab, locate(st, src)) {
                (Some(ab), Some(h)) => (ab, h),
                _ => return R::Next,
            };
            let timings: Vec<Sym> = [ab.timing, ab.timing_also].into_iter().filter(|t| *t == which).collect();
            if negated(st, me, h.1, h.2, 0, &timings) {
                return R::Next;
            }
            let (ctx, cost, obj) = (Ctx::of(me, h.2), ab.v.g("cost"), Obj::of(h.2));
            let payable = can_pay(st, &ctx, cost, 0);
            if !payable && !sealed_ask(st, me, &ctx, cost) {
                return R::Next;
            }
            let ask = (ab.kind == "auto" || ab.kind == "trigger") && (ab.v.g("optional").t() || cost.t());
            // sealed: a cost that hidden cards may rule out is always asked about, else the other seat learns that they did
            let extra = !ask && st.is_sealed(me) && cost_reads_hidden(st, &ctx, cost);
            let event = st.frames[fi].g("event").clone();
            bump_cursor(&mut st.frames[fi]);
            let gi = push_frame(st, me, obj, Some(ab.id), None, event, ask || extra);
            if !payable {
                st.frames[gi].set("unpayable", true);
            }
            if extra {
                st.frames[gi].set("extra", true);
            }
            R::Child
        }
        "for_each" => {
            let ids = wait!(pick(st, fi, step.g("over"), "t", "field", "target", chooser_of(me, step, 0), None));
            let f = &mut st.frames[fi];
            let mut base = here(f);
            base.push(V::Str("steps"));
            bump_cursor(f);
            let cur_ab = f.g("stack").l().last().unwrap().g("ab").clone();
            for iid in ids.iter().rev() {
                let vars = if step.g("as").t() { dict! {step.g("as").s() => vec![*iid]} } else { V::empty_dict() };
                f.gm("stack").push(dict! {"ab" => &cur_ab, "at" => base.clone(), "i" => 0i64, "bind" => dict!{"vars" => vars, "it" => vec![*iid]}});
            }
            R::Child
        }
        "reveal_hand" => {
            let seat = side_seat(me, step.g("side"));
            let ids = shown_hand(st, seat, 0);
            st.frames[fi].gm("last").set("revealed", ids.clone());
            if wants(st, "reveal") {
emit(st, ev, dict! {"type" => "reveal", "seat" => seat, "iids" => ids});
}
            R::Next
        }
        "activate_trigger" => {
            let ids = wait!(pick(st, fi, step.g("target"), "t", "hand", "target", 0, None));
            let found: Vec<(Obj, &'static Ability)> = ids
                .iter()
                .filter_map(|i| locate(st, *i))
                .filter_map(|h| usable_trigger(st, me, h).map(|ab| (Obj::of(h.2), ab)))
                .collect();
            if found.is_empty() {
                return R::Next;
            }
            bump_cursor(&mut st.frames[fi]);
            for (obj, _) in found.iter() {
                if wants(st, "trigger_used") {
emit(st, ev, dict! {"type" => "trigger_used", "seat" => me, "iid" => obj.iid, "num" => info(obj.num).number});
}
            }
            let event = st.frames[fi].g("event").clone();
            for (obj, ab) in found.iter().rev() {
                let ask = ab.v.g("optional").t() || ab.v.g("cost").t();
                push_frame(st, me, *obj, Some(ab.id), None, event.clone(), ask);
            }
            R::Child
        }
        "_noop" => R::Next,
        "_damage" => run_damage(st, ev, fi, step),
        "_battle_ko" => crate::game::op_battle_ko(st, ev, fi, step),
        "_play_hand" => crate::game::op_play_hand(st, ev, fi, step),
        other => panic!("KeyError: op {other}"),
    }
}

// ---------- cost checks ----------

fn enough(st: &State, ctx: &Ctx, step: &V, default: &str, op: &str) -> bool {
    let empty = V::empty_dict();
    let sel = if step.g("target").t() { step.g("target") } else { &empty };
    let src = locate(st, ctx.src_iid());
    let cause = dict! {"kind" => "effect", "source" => ctx.src_iid(), "controller" => ctx.controller,
    "num" => V::from(src.map(|h| h.2.number()))};
    let mut taken: Vec<i64> = Vec::new();
    let parts: Vec<V> = if sel.g("all_of").t() { sel.g("all_of").l().to_vec() } else { vec![sel.clone()] };
    for part in parts.iter() {
        let mut whole = V::empty_dict();
        if let Some(z) = sel.get("zone") {
            whole.set("zone", z.clone());
        }
        let whole = whole.merged(part);
        let found: Vec<i64> = matches(st, ctx, &whole, default, 0).iter().filter(|h| ((ctx.guess && unseen(ctx.last, h.1, h.2)) || fits(op, st, &cause, h)) && !taken.contains(&h.2.iid)).map(|h| h.2.iid).collect();
        let need = (if part.has("ref") { ref_ids(st, ctx, part.g("ref").s()).len() as i64 } else { part.gi("n", 1) }).max(1);
        if (found.len() as i64) < need {
            return false;
        }
        for i in found.iter().take(need as usize) {
            if !taken.contains(i) {
                taken.push(*i);
            }
        }
    }
    true
}

fn payable(st: &State, ctx: &Ctx, step: &V, spare: i64) -> bool {
    let op = step.g("op").s();
    let me = ctx.controller;
    cover("cost", op);
    match op {
        "rest" | "set_active" | "trash" | "bounce" | "to_deck" | "to_hand" | "ko" | "power" | "to_life" => enough(st, ctx, step, "field", op),
        "play" => enough(st, ctx, step, "hand", op),
        "life_to_hand" => {
            // enough Life cards, and nothing stops the player adding their own Life cards to the hand by an effect
            let seat = side_seat(me, step.g("side"));
            let barred = seat == me && player_restricted(st, seat, "life_to_hand_by_own_effect", None, 0);
            !barred && zone_count(st, seat, "life") >= step.gi("n", 1)
        }
        "life_trash" => zone_count(st, side_seat(me, step.g("side")), "life") >= step.gi("n", 1),
        "mill" => zone_count(st, side_seat(me, step.g("side")), "deck") >= (if let V::Int(n) = step.g("n") { *n } else { 1 }),
        "don_minus" => zone_count(st, side_seat(me, step.g("side")), "don_field") >= step.g("n").i(),
        "discard" => {
            let seat = side_seat(me, step.g("side"));
            let mut sel = if step.g("target").is_dict() { step.g("target").clone() } else { V::empty_dict() };
            sel.set("side", if seat == me { "you" } else { "opponent" });
            sel.set("zone", "hand");
            let one = V::Int(1);
            matches(st, ctx, &sel, "hand", 0).len() as i64 >= num(st, ctx, step.get("n").unwrap_or(&one), 0)
        }
        "rest_don" => zone_count(st, me, "don_active") - spare >= step.g("n").i(),
        "reveal" => {
            let sel = dict! {"zone" => "hand"}.merged(step.g("target"));
            let one = V::Int(1);
            step.g("zone").s() != "hand" || matches(st, ctx, &sel, "hand", 0).len() as i64 >= num(st, ctx, sel.get("n").unwrap_or(&one), 0)
        }
        "life_face" => {
            let top = life_top(st, ctx, step);
            if step.g("pos").so() == "choose" {
                return !top.is_empty();
            }
            match step.g("target").get("n") {
                None | Some(V::Null) => true,
                Some(n) => top.len() as i64 >= n.i() && top.iter().all(|h| h.2 != step.g("face_up").t()),
            }
        }
        "don_return" => {
            let zone = if step.g("rested_to_cost_area").t() {
                "don_given"
            } else if step.g("active").t() {
                "don_active"
            } else {
                "don_field"
            };
            zone_count(st, side_seat(me, step.g("side")), zone) >= step.gi("n", 1)
        }
        "don_give" => {
            let p = st.p(side_seat(me, step.g("source_side")));
            let need = if step.g("up_to").t() { 1 } else { num(st, ctx, step.g("n"), 0) };
            let held = if matches!(step.g("rested"), V::Bool(false)) && !step.g("given").t() && p.seat == me { spare } else { 0 };
            give_pool(p, step, 0).len() as i64 - held >= need
                && matches(st, ctx, step.g("to"), "field", 0).iter().any(|h| h.0 == p.seat && (h.1 == Z_LEADER || h.1 == Z_CHARACTERS))
        }
        _ => true,
    }
}

/// Every cost step payable in full; spare = active DON!! already committed elsewhere.
pub fn can_pay(st: &State, ctx: &Ctx, cost: &V, spare: i64) -> bool {
    cost.l().iter().all(|s| payable(st, ctx, s, spare))
}
