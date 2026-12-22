//! The WebAssembly entry points, run natively: load the bundle through gl_load, then play a whole solo game
//! (seat 1 picks its first choice, the AI plays seat 2) through gl_request alone.

use grandline_engine::value::*;
use grandline_engine::web::*;

fn ask(line: &str) -> V {
    let bytes = line.as_bytes();
    let reply = unsafe {
        let ptr = gl_alloc(bytes.len());
        std::ptr::copy_nonoverlapping(bytes.as_ptr(), ptr, bytes.len());
        let out = gl_request(ptr, bytes.len());
        let text = std::str::from_utf8(std::slice::from_raw_parts(out, gl_reply_len())).unwrap().to_string();
        gl_free(ptr, bytes.len());
        text
    };
    let v = parse(&reply);
    assert!(v.g("ok").t(), "{line} -> {reply}");
    v.g("result").clone()
}

#[test]
fn solo_game_through_the_c_interface() {
    let dir = grandline_engine::data::find_engine_dir();
    let src = grandline_engine::data::read_sources(&dir);
    let specs: Vec<V> = src.specs.iter().map(|s| V::Str(intern(s))).collect();
    let doc = grandline_engine::dict! {"cards" => intern(&src.cards), "decks" => intern(&src.decks),
    "formats" => intern(&src.formats), "census" => intern(&src.census), "specs" => specs};
    let bundle = dumps_wire(&doc);
    assert_eq!(unsafe { gl_load(bundle.as_ptr(), bundle.len()) }, 1);
    assert!(ask(r#"{"id":1,"op":"hello"}"#).g("cards").i() > 3000);
    let game = ask(r#"{"id":2,"op":"start","decks":["ST-01","ST-02"],"seats":["human","ai"],"seed":7,"first":1}"#);
    let gid = game.g("game").s();
    let mut steps = 0;
    loop {
        let d = ask(&format!(r#"{{"id":3,"op":"decision","game":"{gid}","seat":1}}"#));
        match d.g("kind").s() {
            "game_over" => break,
            "waiting" => {
                ask(&format!(r#"{{"id":4,"op":"ai","game":"{gid}","level":"fast","repeat":true}}"#));
            }
            _ => {
                // end the turn when that is offered, so the game is short; else the first choice
                let n = d.g("choices").l().iter().position(|c| c.g("do").s() == "end_turn").unwrap_or(0);
                ask(&format!(r#"{{"id":5,"op":"act","game":"{gid}","seat":1,"choice":{n}}}"#));
            }
        }
        steps += 1;
        assert!(steps < 5000, "the game does not end");
    }
    let view = ask(&format!(r#"{{"id":6,"op":"view","game":"{gid}","seat":1}}"#));
    assert!(view.g("result").g("winner").i() == 2, "a seat that only passes loses to the AI");
}
