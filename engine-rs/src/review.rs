//! The match review with the strong player: replay a finished game, judge each of one seat's decisions from what the
//! seat could see, and mark the turns that gave away the most winning chance. The reply has the shape of
//! engine/review.py's. `grandline-engine review TRANSCRIPT.json SEAT [top=3] [player=SETTINGS] [out=FILE]`.

use crate::ai;
use crate::core::{find, locate};
use crate::data::*;
use crate::dict;
use crate::game;
use crate::net;
use crate::state::*;
use crate::strong::{self, Config};
use crate::value::*;

/// A turn is marked only when it gave away at least this much.
const MARK: f64 = 0.03;
/// A gap between two answers counts when it is this many standard errors wide over the deals both were played on.
const SURE: f64 = 2.0;

fn name_of(st: &State, iid: i64) -> String {
    locate(st, iid).map_or("a card".to_string(), |h| info(h.2.num).name.to_string())
}

fn describe(st: &State, a: &V) -> String {
    let card = |k: &str| name_of(st, a.g(k).i());
    match a.g("kind").s() {
        "end_turn" => "End the turn".into(),
        "no_block" => "Do not block".into(),
        "no_counter" => "Do not counter".into(),
        "keep" => "Keep the hand".into(),
        "mulligan" => "Take a mulligan".into(),
        "play" => format!("Play {}", card("iid")),
        "attack" => format!("Attack {} with {}", card("target"), card("iid")),
        "give_don" => format!("Give a DON!! to {}", card("target")),
        "activate" => format!("Use the effect of {}", card("iid")),
        "block" => format!("Block with {}", card("iid")),
        "counter" => format!("Counter with {}", card("iid")),
        "choose" => {
            let names: Vec<String> = a.g("targets").ints().iter().map(|i| name_of(st, *i)).collect();
            if names.is_empty() {
                "Choose nothing".into()
            } else {
                format!("Choose {}", names.join(", "))
            }
        }
        "answer" | "trigger" => (if a.g("yes").t() || a.g("use").t() { "Use the effect" } else { "Do not use the effect" }).into(),
        other => format!("Answer: {other}"),
    }
}

fn mean_and_error(x: &[f64]) -> (f64, f64) {
    let n = x.len().max(1) as f64;
    let m = x.iter().sum::<f64>() / n;
    let var = x.iter().map(|v| (v - m) * (v - m)).sum::<f64>() / (n - 1.0).max(1.0);
    (m, (var / n).sqrt())
}

struct Turn {
    turn: i64,
    own: bool,
    lost: f64,
    /// the best chance the seat had in the turn: it cannot have given away more
    high: f64,
    decisions: i64,
    worst: Option<(f64, V)>,
}

pub fn review(doc: &V, seat: i64, top: usize, cfg: &Config) -> Result<V, String> {
    let decks = doc.g("decks").l();
    let cards = |d: &V| -> Vec<Sym> { d.g("cards").l().iter().map(|c| c.s()).collect() };
    let first = match doc.g("first") {
        V::Int(i) => Some(*i),
        _ => None,
    };
    let mut st = game::new_game(&cards(&decks[0]), &cards(&decks[1]), decks[0].g("leader").s(), decks[1].g("leader").s(), doc.g("seed").i(), first)?;
    st.want_events = false;
    st.sealed = doc.g("sealed").l().iter().fold(0, |m, s| m | 1 << (s.i() - 1));
    let mind = net::net(&cfg.net);
    let mut turns: Vec<Turn> = Vec::new();
    let mut curve: Vec<V> = Vec::new();
    for entry in doc.g("actions").l() {
        let (who, action) = (entry.g("seat").i(), entry.g("action").clone());
        let kind = game::pending(&st).g("kind").s();
        let several = who == seat && !matches!(kind, "mulligan" | "first_player") && game::legal_actions(&mut st, seat).len() > 1;
        if several {
            // a DON!! named by its own id is the same answer as any other
            let mut plain = action.clone();
            if plain.g("kind").s() == "give_don" {
                plain.remove("don");
            }
            let rows = strong::judge(&st, seat, cfg, Some(&plain));
            // the better answer is picked on the even deals and its lead measured on the odd ones: measured where it
            // was picked, the best of many answers would always look better than it is
            let half = |r: &strong::Judged, odd: usize| -> Vec<f64> { r.chances.iter().skip(odd).step_by(2).cloned().collect() };
            let lead = |r: &strong::Judged| mean_and_error(&half(r, 0)).0;
            let best = rows.iter().max_by(|a, b| lead(a).partial_cmp(&lead(b)).unwrap()).unwrap();
            let played = rows.iter().find(|r| r.act == plain).unwrap();
            let gaps: Vec<f64> = half(best, 1).iter().zip(half(played, 1).iter()).map(|(a, b)| a - b).collect();
            let (gap, err) = mean_and_error(&gaps);
            let lost = if best.act != plain && gap > SURE * err { gap } else { 0.0 };
            let own = st.active == seat;
            if turns.last().map_or(true, |t| t.turn != st.turn) {
                turns.push(Turn { turn: st.turn, own, lost: 0.0, high: 0.0, decisions: 0, worst: None });
            }
            let t = turns.last_mut().unwrap();
            t.high = t.high.max(mean_and_error(&half(best, 1)).0);
            t.lost = (t.lost + lost).min(t.high.max(t.lost));
            t.decisions += 1;
            if lost > t.worst.as_ref().map_or(0.0, |w| w.0) {
                let row = dict! {"step" => entry.g("step"), "kind" => kind, "played" => intern(&describe(&st, &plain)),
                "better" => intern(&describe(&st, &best.act)), "chance_best" => V::Float(mean_and_error(&half(best, 1)).0),
                "chance_played" => V::Float(mean_and_error(&half(played, 1)).0), "lost" => V::Float(lost)};
                t.worst = Some((lost, row));
            }
        }
        if action.g("kind").s() == "end_turn" {
            curve.push(dict! {"turn" => st.turn, "chance" => V::Float(net::win_chance(mind, &st, seat))});
        }
        if action.g("kind").s() == "give_don" {
            find(&st, action.g("target").i());
        }
        game::apply(&mut st, who, &action)?;
    }
    let mut marked: Vec<&Turn> = turns.iter().filter(|t| t.lost >= MARK).collect();
    marked.sort_by(|a, b| b.lost.partial_cmp(&a.lost).unwrap());
    marked.truncate(top);
    let winner = if st.phase == "game_over" && !st.draw { st.winner } else { 0 };
    let marks: Vec<i64> = marked.iter().map(|t| t.turn).collect();
    let total: f64 = turns.iter().map(|t| t.lost).sum();
    let rows: Vec<V> = turns
        .into_iter()
        .map(|t| {
            dict! {"turn" => t.turn, "own_turn" => t.own, "lost" => V::Float(t.lost), "decisions" => t.decisions,
            "worst" => t.worst.map_or(V::Null, |w| w.1)}
        })
        .collect();
    Ok(dict! {"seat" => seat, "winner" => winner, "won" => winner == seat, "turns" => rows, "marked" => marks,
    "total_lost" => V::Float(total), "chance" => curve})
}

fn f(v: &V) -> f64 {
    match v {
        V::Float(x) => *x,
        V::Int(i) => *i as f64,
        _ => 0.0,
    }
}

pub fn cmd_review(args: &[String]) {
    let opt = |name: &str, default: &str| -> String {
        args.iter().find_map(|a| a.strip_prefix(name).and_then(|r| r.strip_prefix('='))).unwrap_or(default).to_string()
    };
    let doc = parse(&std::fs::read_to_string(&args[0]).expect("transcript"));
    let seat: i64 = args[1].parse().expect("seat 1 or 2");
    let spec = opt("player", strong::REVIEW);
    let started = ai::now();
    let out = review(&doc, seat, opt("top", "3").parse().unwrap(), &Config::parse(&spec)).expect("a game that replays");
    if !opt("out", "").is_empty() {
        std::fs::write(opt("out", ""), dumps_wire(&out)).unwrap();
    }
    println!(
        "review: seat {seat} {}; {:.2} winning chance lost over {} turns; marked turns {}; {:.1}s",
        if out.g("won").t() { "won" } else { "did not win" },
        f(out.g("total_lost")),
        out.g("turns").l().len(),
        dumps(out.g("marked")),
        ai::now() - started
    );
    for t in out.g("turns").l().iter().filter(|t| out.g("marked").has_int(t.g("turn").i()) && t.g("worst").t()) {
        let w = t.g("worst");
        println!(
            "  turn {} ({} turn): lost {:.2}; worst at step {}: played \"{}\" ({:.2}), better \"{}\" ({:.2})",
            t.g("turn").i(),
            if t.g("own_turn").t() { "own" } else { "their" },
            f(t.g("lost")),
            w.g("step").i(),
            w.g("played").s(),
            f(w.g("chance_played")),
            w.g("better").s(),
            f(w.g("chance_best"))
        );
    }
}
