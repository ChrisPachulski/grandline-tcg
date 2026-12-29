//! A small, paired comparison for the practice coach. Detached from the move search used by real opponents.
//! Every candidate faces the SAME fictional deals. No hand, deck order or sampled continuation is returned.
use super::*;

pub const SAMPLES: usize = 40;
const LEADS: usize = 8;

struct Line {
    action: V,
    value: Vec<f64>,
    totals: [usize; 6],
    follow: Vec<i64>,
    searches: i64,
    blocks: i64,
    counters: i64,
    hits: i64,
    wins: i64,
    losses: i64,
}

impl Line {
    fn add(&mut self, state: &State, seat: i64, mind: &Mind) {
        self.value.push(chance(state, seat, mind));
        self.wins += i64::from(state.winner == seat);
        self.losses += i64::from(state.winner == 3 - seat);
        for (i, id) in [seat, 3 - seat].into_iter().enumerate() {
            for (j, zone) in [Z_HAND, Z_CHARACTERS, Z_LIFE].into_iter().enumerate() {
                self.totals[3 * i + j] += state.p(id).z(zone).len();
            }
        }
    }
    // Resolve only this decision's immediate chain with the same quick policy as play_to. Count
    // the outcomes, not the cards seen in a simulated search, draw, block, counter or Life loss.
    fn follow_play(&mut self, st: &mut State, seat: i64, mind: &Mind, offered: &[V]) {
        let attacking = self.action.g("kind").s() == "attack";
        let defending = st.battle.t() && st.active != seat;
        let recipient = if attacking { 3 - seat } else { seat };
        let life = st.p(recipient).z(Z_LIFE).len();
        let turn = st.turn;
        let mut blocked = self.action.g("kind").s() == "block";
        let mut countered = self.action.g("kind").s() == "counter";
        let mut search = false;
        game::apply_unchecked(st, seat, &self.action);
        if turn == 0 {
            return;
        }
        for _ in 0..120 {
            if st.turn != turn || st.phase == "game_over" {
                break;
            }
            let player = game::pending_seat(st);
            if turn_open(st, player) {
                if seat == player {
                    // A follow-up is named only if the exact same action was public and legal at the
                    // ORIGINAL decision. Never send a newly drawn card or a newly revealed target.
                    let next = net::best_of(mind.quick, st, player);
                    if let Some(k) = offered.iter().position(|a| *a == next) {
                        self.follow[k] += 1;
                    }
                }
                break;
            }
            if player == seat && st.choice.g("kind").so() == "choose" && !st.choice.g("hidden").t() {
                let deck = &st.p(seat).z(Z_DECK).iter().map(|c| c.iid).collect::<Vec<_>>();
                search |= game::legal_actions(st, player)
                    .iter()
                    .any(|act| act.g("targets").l().iter().any(|card| card.is_int() && deck.contains(&card.i())));
            }
            let next = net::best_of(mind.quick, st, player);
            blocked |= next.g("kind").s() == "block";
            countered |= next.g("kind").s() == "counter";
            game::apply_unchecked(st, player, &next);
        }
        self.searches += i64::from(search);
        self.blocks += i64::from(blocked);
        self.counters += i64::from(countered);
        self.hits += i64::from((attacking || defending) && st.p(recipient).z(Z_LIFE).len() < life);
    }
    fn mean(&self) -> f64 {
        self.value.iter().sum::<f64>() / self.value.len().max(1) as f64
    }
    fn report(&self, first: &Self) -> V {
        // Compare the paired differences, including their noise. A narrow numerical lead is not advice
        // to spend a finite resource, and a sampled win rate is never a guaranteed outcome.
        let n = self.value.len() as f64;
        let gap = first.mean() - self.mean();
        let residual = first.value.iter().zip(&self.value).map(|(x, y)| (x - y - gap).powi(2)).sum::<f64>();
        let close = gap <= 0.03_f64.max(2.0 * (residual / (n * (n - 1.0))).sqrt());
        let avg = |k: usize| V::Float(self.totals[k] as f64 / n);
        let next = self.follow.iter().enumerate().max_by_key(|(_, n)| **n).filter(|(_, n)| **n > 0);
        let outcomes = dict! {"next"=>next.map(|(k,_)|k as i64),"frequency"=>next.map(|(_,n)|*n).unwrap_or_default(),
        "searches"=>self.searches,"blocks"=>self.blocks,"counters"=>self.counters,
        "lifeHits"=>self.hits,"wins"=>self.wins,"losses"=>self.losses};
        dict! {"chance"=>V::Float(self.mean()), "close"=>close, "outcomes"=>outcomes,
        "hand"=>avg(0), "board"=>avg(1), "life"=>avg(2),
        "rivalHand"=>avg(3), "rivalBoard"=>avg(4), "rivalLife"=>avg(5)}
    }
}

// The real table is used only to identify the decision. All play, including candidate selection, happens
// after unseen cards are replaced. A requested option must already have been offered by that seat's engine.
pub fn compare(state: &State, seat: i64, focus: Option<&V>) -> Vec<(V, V)> {
    let mut visible = seen_by(state, seat);
    let offered = game::legal_actions(&mut visible, seat);
    let choices = net::telling(&mut visible, seat);
    if choices.is_empty() {
        return vec![];
    }
    let mind = mind_of(&Config::parse(SHIPPED));
    let scores = net::scores(mind.quick, &visible, seat, &choices);
    let mut order: Vec<_> = (0..choices.len()).collect();
    order.sort_by(|&a, &b| scores[b].total_cmp(&scores[a]));
    let mut plans: Vec<_> = order.iter().take(LEADS).map(|&k| choices[k].clone()).collect();
    let pass = choices.iter().find(|a| matches!(a.g("kind").s(), "end_turn" | "no_block" | "no_counter"));
    for a in [pass, focus].into_iter().flatten() {
        if !plans.contains(a) && game::is_legal(&mut visible, seat, a) {
            plans.push(a.clone());
        }
    }
    let mut rows: Vec<_> = plans
        .into_iter()
        .map(|action| Line {
            action,
            value: Vec::with_capacity(SAMPLES),
            totals: [0; 6],
            follow: vec![0; offered.len()],
            searches: 0,
            blocks: 0,
            counters: 0,
            hits: 0,
            wins: 0,
            losses: 0,
        })
        .collect();
    let mut rng = Rng::new((visible.turn as u64) << 32 ^ (visible.batch as u64) << 8 ^ seat as u64);
    let horizon = visible.turn.max(1) + 2;
    for _ in 0..SAMPLES {
        let sample = deal(&visible, seat, true, &mut rng);
        for row in &mut rows {
            let mut st = ai::copy_state(&sample);
            if !game::is_legal(&mut st, seat, &row.action) {
                continue;
            }
            row.follow_play(&mut st, seat, &mind, &offered);
            play_to(&mut st, horizon, &mind);
            if st.phase == "game_over" || (st.turn >= horizon && turn_open(&st, st.active)) {
                row.add(&st, seat, &mind);
            }
        }
    }
    rows.retain(|r| r.value.len() == SAMPLES);
    rows.sort_by(|a, b| b.mean().total_cmp(&a.mean()));
    rows.iter().map(|r| (r.action.clone(), r.report(&rows[0]))).collect()
}
