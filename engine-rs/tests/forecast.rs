//! Compare every estimate and resource projection after all the opponent's hidden cards have changed.
//! A different actual shuffle of the player's deck and face-down Life must make no difference either.
use grandline_engine::{data, game, strong, value};

#[global_allocator]
static ALLOC: grandline_engine::alloc::Pool = grandline_engine::alloc::Pool;

#[test]
fn live_forecasts_use_the_visible_position() {
    data::load_default();
    let numbers: Vec<u16> = (0..data::db().cards.len() as u16)
        .filter(|n| matches!(data::info(*n).category, "character" | "event" | "stage"))
        .collect();
    let ids = grandline_engine::arena::decks("ST-01,ST-02");
    let ((a, la), (b, lb)) = (data::deck_list(ids[0]).unwrap(), data::deck_list(ids[1]).unwrap());
    let mut rng = strong::Rng::new(9);
    let cfg = strong::Config::parse("bare=1");
    let mut checked = 0;
    for seed in [1_i64, 5, 16] {
        let mut st = game::new_game(&a, &b, la, lb, seed, Some(1), 2).unwrap();
        for _ in 0..36 {
            if st.phase == "game_over" {
                break;
            }
            let seat = game::pending_seat(&st);
            let legal = game::legal_actions(&mut st, seat);
            if seat == 1 && legal.len() > 1 {
                let twin = strong::disguise(&st, seat, &numbers, &mut rng);
                let probe = legal.last();
                let actual = strong::forecast::compare(&st, seat, probe);
                assert!(!actual.is_empty());
                assert!(actual.iter().all(|(action, _)| legal.contains(action)));
                assert!(actual.iter().any(|(action, _)| Some(action) == probe));
                assert_eq!(actual, strong::forecast::compare(&twin, seat, probe), "seed {seed} turn {}", st.turn);
                assert!(actual
                    .iter()
                    .all(|(_, metrics)| matches!(metrics.g("chance"),value::V::Float(x) if (0.0..=1.0).contains(x))));
                checked += 1;
            }
            let act = strong::choose(&st, seat, &cfg).unwrap();
            game::apply(&mut st, seat, &act).unwrap();
        }
    }
    println!("Matched full forecasts for {checked} different decisions, including requested alternatives");
    assert!(checked > 15);
}
