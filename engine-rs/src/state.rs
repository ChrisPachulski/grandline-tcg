//! The game state: typed players, zones and card objects; effect rows, queue entries, frames, the open
//! decision and the battle stay JSON-shaped values. to_v() gives the exact JSON shape of the Python state.

use crate::data::{db, info};
use crate::dict;
use crate::value::{dumps, Sym, V};
use sha2::{Digest, Sha256};
use std::cell::{Ref, RefCell};

pub const Z_DECK: u8 = 0;
pub const Z_HAND: u8 = 1;
pub const Z_TRASH: u8 = 2;
pub const Z_LEADER: u8 = 3;
pub const Z_CHARACTERS: u8 = 4;
pub const Z_STAGE: u8 = 5;
pub const Z_DON_DECK: u8 = 6;
pub const Z_COST_AREA: u8 = 7;
pub const Z_LIFE: u8 = 8;
pub const Z_RESOLVING: u8 = 9;
pub const Z_ATTACHED: u8 = 10;
pub const Z_GONE: u8 = 11;
pub const ZONE_NAMES: [&str; 12] =
    ["deck", "hand", "trash", "leader", "characters", "stage", "don_deck", "cost_area", "life", "resolving", "attached", "gone"];
pub const FIELD_ZONES: [u8; 3] = [Z_LEADER, Z_CHARACTERS, Z_STAGE];
pub const AWAY_ZONES: [u8; 3] = [Z_HAND, Z_TRASH, Z_LIFE];
pub const CARD_ZONES: [u8; 7] = [Z_DECK, Z_HAND, Z_TRASH, Z_CHARACTERS, Z_STAGE, Z_LIFE, Z_RESOLVING];

pub fn zone_id(name: &str) -> u8 {
    ZONE_NAMES.iter().position(|z| *z == name).unwrap_or_else(|| panic!("unknown zone {name}")) as u8
}

pub fn zname(z: u8) -> Sym {
    ZONE_NAMES[z as usize]
}

pub fn is_field(z: u8) -> bool {
    z == Z_LEADER || z == Z_CHARACTERS || z == Z_STAGE
}

pub const CK_CARD: u8 = 0;
pub const CK_DON: u8 = 1;
pub const CK_STUB: u8 = 2; // a stand-in for a card that left (iid, oid, num only)

#[derive(Clone, Debug)]
pub struct Card {
    pub iid: i64,
    pub oid: i64,
    pub num: u16,
    pub kind: u8,
    pub rested: bool,
    pub face_up: bool,
    pub played: i64,
    pub att: Vec<Card>,
    pub opt: Vec<(Sym, i64)>,
    pub kept: Option<V>,
}

impl Card {
    pub fn new(iid: i64, num: u16) -> Card {
        Card { iid, oid: 0, num, kind: CK_CARD, rested: false, face_up: false, played: 0, att: Vec::new(), opt: Vec::new(), kept: None }
    }
    pub fn don(iid: i64) -> Card {
        Card { iid, oid: 0, num: db().don, kind: CK_DON, rested: false, face_up: false, played: 0, att: Vec::new(), opt: Vec::new(), kept: None }
    }
    pub fn stub(iid: i64, oid: i64, num: u16) -> Card {
        Card { iid, oid, num, kind: CK_STUB, rested: false, face_up: false, played: 0, att: Vec::new(), opt: Vec::new(), kept: None }
    }
    pub fn opt_get(&self, ab: &str) -> Option<i64> {
        self.opt.iter().find(|e| e.0 == ab).map(|e| e.1)
    }
    pub fn opt_set(&mut self, ab: Sym, turn: i64) {
        if let Some(e) = self.opt.iter_mut().find(|e| e.0 == ab) {
            e.1 = turn;
        } else {
            self.opt.push((ab, turn));
        }
    }
    pub fn number(&self) -> Sym {
        info(self.num).number
    }
    /// The card or DON!! to_v wrote.
    pub fn from_v(v: &V) -> Card {
        let iid = v.g("iid").i();
        let mut c = if v.g("num").s() == "DON" { Card::don(iid) } else { Card::new(iid, db().by_num[v.g("num").s()]) };
        c.oid = v.g("oid").i();
        c.rested = v.g("rested").t();
        if c.kind != CK_DON {
            c.att = v.g("attached_don").l().iter().map(Card::from_v).collect();
            c.played = v.g("played").i();
            c.opt = v.g("opt").d().iter().map(|(k, t)| (*k, t.i())).collect();
            c.face_up = v.g("face_up").t();
            c.kept = v.get("kept").cloned();
        }
        c
    }
    pub fn to_v(&self) -> V {
        if self.kind == CK_DON {
            return dict! {"iid" => self.iid, "num" => "DON", "oid" => self.oid, "rested" => self.rested};
        }
        let mut v = dict! {
            "iid" => self.iid, "num" => self.number(), "oid" => self.oid, "rested" => self.rested,
            "attached_don" => self.att.iter().map(|d| d.to_v()).collect::<Vec<V>>(),
            "played" => self.played,
            "opt" => V::from(self.opt.iter().map(|(k, t)| (*k, V::Int(*t))).collect::<Vec<(Sym, V)>>()),
            "face_up" => self.face_up,
        };
        if let Some(k) = &self.kept {
            v.set("kept", k.clone());
        }
        v
    }
}

#[derive(Clone, Debug)]
pub struct Player {
    pub seat: i64,
    pub cards: i64,
    pub zones: [Vec<Card>; 10],
}

impl Player {
    pub fn z(&self, zone: u8) -> &Vec<Card> {
        &self.zones[zone as usize]
    }
    pub fn zm(&mut self, zone: u8) -> &mut Vec<Card> {
        &mut self.zones[zone as usize]
    }
    pub fn leader(&self) -> &Card {
        &self.zones[Z_LEADER as usize][0]
    }
    /// Leader then Characters.
    pub fn field(&self) -> impl Iterator<Item = &Card> {
        self.zones[Z_LEADER as usize].iter().chain(self.zones[Z_CHARACTERS as usize].iter())
    }
    pub fn attached(&self) -> impl Iterator<Item = &Card> {
        self.field().flat_map(|c| c.att.iter())
    }
}

#[derive(Clone, Debug)]
pub struct Rules {
    pub don_deck_size: i64,
    pub deck_out: Sym,
    pub custom: Vec<Sym>,
}

/// Cards whose abilities the engine scans for all the time (permanent, auto, replacement, activate), by seat:
/// (zone, index in the zone). Rebuilt lazily after any card changes zone.
#[derive(Clone, Debug, Default)]
pub struct Sources {
    pub valid: bool,
    pub perm: [Vec<(u8, u16)>; 2],
    pub auto: [Vec<(u8, u16)>; 2],
    pub repl: [Vec<(u8, u16)>; 2],
    pub act: [Vec<(u8, u16)>; 2],
    pub auto_mask: u32,
    pub perm_mask: u16,
}

pub const NOWHERE: u8 = 0xff;

#[derive(Clone, Debug)]
pub struct State {
    /// an integer of any size (serve.py draws 128 random bits), or the boolean a request sent
    pub seed: V,
    pub shuffles: i64,
    pub turn: i64,
    pub first: i64,
    pub active: i64,
    pub phase: Sym,
    pub winner: i64,
    pub draw: bool,
    pub reason: Sym,
    pub turns: [i64; 2],
    pub rules: [Rules; 2],
    pub effects: Vec<V>,
    pub next_eid: i64,
    pub queue: [Vec<V>; 2],
    pub next_qid: i64,
    pub batch: i64,
    pub frames: Vec<V>,
    pub choice: V,
    pub battle: V,
    pub lost: Vec<(i64, Sym)>,
    pub deck_out_end: Vec<(i64, i64)>,
    pub mull_seat: i64,
    pub chooser: i64,
    pub extra_turns: [i64; 2],
    pub picked: Vec<V>,
    pub players: [Player; 2],
    pub next_iid: i64,
    pub history: Option<Vec<V>>,
    /// the sealed seats (bit 0 is seat 1, bit 1 is seat 2): seats whose hidden cards never decide whether they are
    /// asked a question. In the JSON a sorted list of seats, absent when no seat is sealed.
    pub sealed: u8,
    /// events are built and returned by apply only when asked for (the digest does not need them)
    pub want_events: bool,
    /// derived, never serialised: the scan lists above and where each iid is (seat << 4 | zone)
    pub sources: RefCell<Sources>,
    pub loc: Vec<u8>,
    /// derived, never serialised: answers remembered while the state they were worked out on is unchanged
    pub memo: Memo,
    /// derived, never serialised: the event types any card of this game listens to, wherever the card is now.
    /// The cards of a game never change, so neither does this; all bits set when it has not been worked out.
    pub game_auto_mask: u32,
}

/// What the engine remembers between one apply and the next. Only apply changes a state (legal_actions puts back
/// what it moves), so each entry holds until the next apply, which takes them all away before it changes anything.
#[derive(Clone, Debug, Default)]
pub struct Memo {
    /// every Leader's and Character's power as the last apply left it: the next apply's "before"
    pub powers: Option<Vec<(i64, i64)>>,
    /// the legal list of the seat last asked: the list apply checks the action against
    pub legal: Option<(i64, Vec<V>)>,
    /// inside one pass over a state nobody is changing (None outside one)
    pub live: RefCell<Option<Pass>>,
}

/// What one pass over an unchanged state has worked out so far.
#[derive(Clone, Debug, Default)]
pub struct Pass {
    /// is this permanent ability of this card on (its conditions hold, it is not negated): ability, card, depth
    pub abilities: Vec<(usize, i64, i64, bool)>,
    /// the modifiers that are on, whatever they cover, for a set of ops (as a mask) at a nesting depth
    pub on: Vec<(u16, i64, OnList)>,
}

pub type OnList = std::rc::Rc<Vec<(&'static V, crate::core::Ctx<'static>)>>;

impl Memo {
    /// The state changed inside a pass: what the pass had judged so far no longer holds.
    pub fn forget_pass(&mut self) {
        if let Some(m) = self.live.get_mut() {
            m.abilities.clear();
            m.on.clear();
        }
    }
}

/// Off: nothing is remembered between calls and every answer is worked out again (GRANDLINE_NO_MEMO=1, --no-memo).
pub static MEMO_ON: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(true);

pub fn memo_on() -> bool {
    MEMO_ON.load(std::sync::atomic::Ordering::Relaxed)
}

fn seat_key(seat: i64) -> Sym {
    if seat == 1 {
        "1"
    } else {
        "2"
    }
}

impl State {
    pub fn p(&self, seat: i64) -> &Player {
        &self.players[(seat - 1) as usize]
    }
    pub fn pm(&mut self, seat: i64) -> &mut Player {
        &mut self.players[(seat - 1) as usize]
    }
    /// True when seat's hidden cards are sealed: they never decide whether seat is asked a question.
    pub fn is_sealed(&self, seat: i64) -> bool {
        self.sealed & (1 << (seat - 1)) != 0
    }
    pub fn sealed_seats(&self) -> Vec<i64> {
        [1i64, 2].into_iter().filter(|s| self.is_sealed(*s)).collect()
    }
    pub fn zones_changed(&mut self) {
        self.sources.get_mut().valid = false;
    }
    pub fn set_loc(&mut self, iid: i64, seat: i64, zone: u8) {
        self.loc[iid as usize] = ((seat as u8) << 4) | zone;
    }
    pub fn rebuild_loc(&mut self) {
        let mut loc = vec![NOWHERE; self.next_iid as usize + 1];
        for p in self.players.iter() {
            for (z, zone) in p.zones.iter().enumerate() {
                for c in zone.iter() {
                    loc[c.iid as usize] = ((p.seat as u8) << 4) | z as u8;
                    for d in c.att.iter() {
                        loc[d.iid as usize] = ((p.seat as u8) << 4) | Z_ATTACHED;
                    }
                }
            }
        }
        self.loc = loc;
        // the other thing derived from every card of the game: set wherever a state is built
        self.game_auto_mask = self.players.iter().flat_map(|p| p.zones.iter()).flatten().fold(0, |m, c| m | info(c.num).auto_tmask);
    }
    pub fn srcs(&self) -> Ref<'_, Sources> {
        if !self.sources.borrow().valid {
            let mut s = self.sources.borrow_mut();
            s.auto_mask = 0;
            s.perm_mask = 0;
            let scan = &db().scan;
            for k in 0..2 {
                s.perm[k].clear();
                s.auto[k].clear();
                s.repl[k].clear();
                s.act[k].clear();
                let p = &self.players[k];
                for z in [Z_LEADER, Z_CHARACTERS, Z_STAGE, Z_HAND, Z_TRASH, Z_LIFE] {
                    let shift = if z == Z_HAND || z == Z_TRASH || z == Z_LIFE { 1 } else { 0 };
                    for (i, c) in p.zones[z as usize].iter().enumerate() {
                        let flags = scan[c.num as usize];
                        if flags == 0 {
                            continue;
                        }
                        let at = (z, i as u16);
                        if flags & (1 << shift) != 0 {
                            s.perm[k].push(at);
                            s.perm_mask |= info(c.num).perm_mmask;
                        }
                        if flags & (4 << shift) != 0 {
                            s.auto[k].push(at);
                            s.auto_mask |= info(c.num).auto_tmask;
                        }
                        if flags & (16 << shift) != 0 {
                            s.repl[k].push(at);
                        }
                        if flags & 64 != 0 {
                            s.act[k].push(at);
                        }
                    }
                }
            }
            s.valid = true;
        }
        self.sources.borrow()
    }
    pub fn tp_first(&self) -> [i64; 2] {
        let tp = if self.active != 0 { self.active } else { 1 };
        [tp, 3 - tp]
    }
    pub fn to_v(&self) -> V {
        let players: Vec<V> = self
            .players
            .iter()
            .map(|p| {
                let mut v = dict! {"seat" => p.seat, "cards" => p.cards};
                for (k, name) in ZONE_NAMES[..10].iter().enumerate() {
                    v.set(name, p.zones[k].iter().map(|c| c.to_v()).collect::<Vec<V>>());
                }
                v
            })
            .collect();
        let rules = |r: &Rules| dict! {"don_deck_size" => r.don_deck_size, "deck_out" => r.deck_out, "custom" => r.custom.iter().map(|s| V::Str(s)).collect::<Vec<V>>()};
        let mut v = dict! {
            "seed" => &self.seed, "shuffles" => self.shuffles, "turn" => self.turn, "first" => self.first,
            "active" => self.active, "phase" => self.phase, "winner" => self.winner, "draw" => self.draw,
            "reason" => self.reason, "turns" => dict!{"1" => self.turns[0], "2" => self.turns[1]},
            "rules" => dict!{"1" => rules(&self.rules[0]), "2" => rules(&self.rules[1])},
            "effects" => self.effects.clone(), "next_eid" => self.next_eid,
            "queue" => dict!{"1" => self.queue[0].clone(), "2" => self.queue[1].clone()},
            "next_qid" => self.next_qid, "batch" => self.batch, "frames" => self.frames.clone(),
            "choice" => self.choice.clone(), "battle" => self.battle.clone(), "process" => 0i64,
            "loop" => V::empty_dict(),
            "lost" => V::from(self.lost.iter().map(|(s, r)| (seat_key(*s), V::Str(r))).collect::<Vec<(Sym, V)>>()),
            "deck_out_end" => V::from(self.deck_out_end.iter().map(|(s, t)| (seat_key(*s), V::Int(*t))).collect::<Vec<(Sym, V)>>()),
            "mull_seat" => self.mull_seat, "chooser" => self.chooser,
            "extra_turns" => dict!{"1" => self.extra_turns[0], "2" => self.extra_turns[1]},
            "picked" => self.picked.clone(), "players" => players, "next_iid" => self.next_iid,
        };
        if let Some(h) = &self.history {
            v.set("history", h.clone());
        }
        if self.sealed != 0 {
            v.set("sealed", self.sealed_seats());
        }
        v
    }
    /// The state a JSON state describes (what to_v writes): a recorded board to play on from.
    pub fn from_v(v: &V) -> State {
        let two = |k: &str| [v.g(k).g("1").i(), v.g(k).g("2").i()];
        let rules = |s: &str| {
            let r = v.g("rules").g(s);
            Rules { don_deck_size: r.g("don_deck_size").i(), deck_out: r.g("deck_out").s(), custom: r.g("custom").l().iter().map(|x| x.s()).collect() }
        };
        let player = |k: usize| {
            let p = &v.g("players").l()[k];
            let zones = std::array::from_fn(|z| p.g(ZONE_NAMES[z]).l().iter().map(Card::from_v).collect());
            Player { seat: p.g("seat").i(), cards: p.g("cards").i(), zones }
        };
        let seat_of = |k: Sym| if k == "1" { 1 } else { 2 };
        let list = |x: &V| x.l().to_vec();
        let mut st = State {
            seed: v.g("seed").clone(),
            shuffles: v.g("shuffles").i(),
            turn: v.g("turn").i(),
            first: v.g("first").i(),
            active: v.g("active").i(),
            phase: v.g("phase").s(),
            winner: v.g("winner").i(),
            draw: v.g("draw").t(),
            reason: v.g("reason").s(),
            turns: two("turns"),
            rules: [rules("1"), rules("2")],
            effects: list(v.g("effects")),
            next_eid: v.g("next_eid").i(),
            queue: [list(v.g("queue").g("1")), list(v.g("queue").g("2"))],
            next_qid: v.g("next_qid").i(),
            batch: v.g("batch").i(),
            frames: list(v.g("frames")),
            choice: v.g("choice").clone(),
            battle: v.g("battle").clone(),
            lost: v.g("lost").d().iter().map(|(k, r)| (seat_of(k), r.s())).collect(),
            deck_out_end: v.g("deck_out_end").d().iter().map(|(k, t)| (seat_of(k), t.i())).collect(),
            mull_seat: v.g("mull_seat").i(),
            chooser: v.g("chooser").i(),
            extra_turns: two("extra_turns"),
            picked: list(v.g("picked")),
            players: [player(0), player(1)],
            next_iid: v.g("next_iid").i(),
            history: v.get("history").map(list),
            sealed: v.g("sealed").l().iter().fold(0, |m, s| m | 1 << (s.i() - 1)),
            want_events: true,
            sources: Default::default(),
            loc: Vec::new(),
            memo: Memo::default(),
            game_auto_mask: u32::MAX,
        };
        st.rebuild_loc();
        st
    }
    pub fn json(&self) -> String {
        dumps(&self.to_v())
    }
    /// replay.py state_digest: the first 16 hex digits of SHA-256 over the canonical JSON.
    pub fn digest(&self) -> String {
        let hash = Sha256::digest(self.json().as_bytes());
        let mut out = String::with_capacity(16);
        for b in hash.iter().take(8) {
            out.push_str(&format!("{:02x}", b));
        }
        out
    }
}
