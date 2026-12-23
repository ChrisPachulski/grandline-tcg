//! The strong player never uses a card its seat cannot see: with every hidden card of a game made another one, it
//! gives the same answers. The old search, which redeals the opponent's true deck, must fail the same test, or the
//! test would prove nothing.

use grandline_engine::{arena, data};

#[global_allocator]
static ALLOC: grandline_engine::alloc::Pool = grandline_engine::alloc::Pool;

#[test]
fn hidden_cards_do_not_change_the_answer() {
    data::load_default();
    let ids = arena::decks("ST-01,ST-02,ST-03,ST-04");
    let quick = arena::player("strong:leads=5,options=5,deals=3,sub_deals=3,most=6,sub_most=6");
    // no seat sealed, the computer's seat sealed as in a solo match, both sealed
    for sealed in [0, 2, 3] {
        let (asked, differ) = arena::blind(&quick, &ids, &[1, 2, 3, 4], sealed);
        assert!(asked > 200, "only {asked} decisions");
        assert_eq!(differ, 0, "{differ} of {asked} answers used hidden cards (sealed {sealed})");
    }
    let (_, differ) = arena::blind(&arena::player("full"), &ids, &[1, 2, 3, 4], 0);
    assert!(differ > 0, "the test cannot tell a player that reads hidden cards");
}
