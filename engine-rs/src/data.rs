//! Card rows and effect specs, loaded from the same files the Python engine reads (engine/data/corpus/cards.json,
//! engine/cards/effects/*.json with census.json deciding which record is fresh), indexed the way core.py indexes them.

use crate::dict;
use crate::value::{intern, parse, Sym, V};
use std::collections::HashMap;
use std::path::{Path, PathBuf};

pub const KINDS: [&str; 9] = ["keyword", "auto", "activate", "main", "counter", "trigger", "permanent", "replacement", "rule"];
pub const K_KEYWORD: usize = 0;
pub const K_AUTO: usize = 1;
pub const K_ACTIVATE: usize = 2;
pub const K_MAIN: usize = 3;
pub const K_COUNTER: usize = 4;
pub const K_TRIGGER: usize = 5;
pub const K_PERMANENT: usize = 6;
pub const K_REPLACEMENT: usize = 7;
pub const K_RULE: usize = 8;

pub const TIMINGS: [(&str, &[&str]); 35] = [
    ("on_play", &["play"]),
    ("played", &["play"]),
    ("when_attacking", &["attack"]),
    ("on_opponent_attack", &["attack"]),
    ("attack_declared", &["attack"]),
    ("attacks_or_attacked", &["attack"]),
    ("on_block", &["block"]),
    ("blocker_activated", &["block"]),
    ("blocker_or_event", &["block", "event_cast"]),
    ("on_ko", &["ko"]),
    ("ko", &["ko"]),
    ("battle_ko", &["ko"]),
    ("battles", &["battles"]),
    ("end_of_your_turn", &["end_phase"]),
    ("end_of_opponents_turn", &["end_phase"]),
    ("start_of_your_turn", &["start_of_turn"]),
    ("start_of_main", &["start_of_main"]),
    ("rested", &["rest"]),
    ("don_returned", &["don_return"]),
    ("event_activated", &["event_cast"]),
    ("trigger_activated", &["trigger_used"]),
    ("life_removed", &["life_lost"]),
    ("life_to_hand", &["life_lost"]),
    ("attack_damages_life", &["damage"]),
    ("hand_trashed", &["zone_move"]),
    ("removed", &["zone_move"]),
    ("drawn_outside_draw", &["zone_move"]),
    ("returned_to_hand", &["zone_move"]),
    ("deck_reduced_to", &["zone_move"]),
    ("life_count_reached", &["life_lost"]),
    ("damage_taken", &["damage"]),
    ("deals_damage", &["damage"]),
    ("leader_attacks", &["attack"]),
    ("given_don", &["don_attach"]),
    ("battle_end", &["battle_end"]),
];

pub const EVENT_TYPES: [&str; 17] = [
    "play", "attack", "block", "event_cast", "ko", "battles", "end_phase", "start_of_turn", "start_of_main", "rest",
    "don_return", "trigger_used", "life_lost", "damage", "zone_move", "don_attach", "battle_end",
];

/// The bit of an event type that some timing listens to, 0 for the others.
pub fn etype_bit(etype: &str) -> u32 {
    match EVENT_TYPES.iter().position(|t| *t == etype) {
        Some(k) => 1 << k,
        None => 0,
    }
}

fn timing_mask(name: &str) -> u32 {
    if name.is_empty() {
        return 0;
    }
    timing_types(name).iter().map(|t| etype_bit(t)).fold(0, |a, b| a | b)
}

pub const MOD_OPS: [&str; 10] = ["power", "cost", "base_power", "base_cost", "set_cost", "keyword", "negate", "restrict", "permit", "counter"];

#[inline]
pub fn mod_mask(ops: &[&str]) -> u16 {
    let mut m = 0;
    for o in ops {
        // told apart by length and first letter; one comparison then confirms the name
        let (bit, name) = match (o.len(), o.as_bytes().first()) {
            (5, _) => (1, "power"),
            (4, _) => (2, "cost"),
            (10, _) => (4, "base_power"),
            (9, _) => (8, "base_cost"),
            (8, Some(b's')) => (16, "set_cost"),
            (7, Some(b'k')) => (32, "keyword"),
            (6, Some(b'n')) => (64, "negate"),
            (8, _) => (128, "restrict"),
            (6, _) => (256, "permit"),
            (7, _) => (512, "counter"),
            _ => (1 << 15, ""),
        };
        m |= if *o == name { bit } else { 1 << 15 };
    }
    m
}

pub fn timing_types(name: &str) -> &'static [&'static str] {
    for (n, types) in TIMINGS.iter() {
        if *n == name {
            return types;
        }
    }
    panic!("unknown timing {name}")
}

pub struct Ability {
    pub v: V,
    pub id: Sym,
    pub kind: Sym,
    pub zone: Sym,
    pub mod_ops: Vec<Sym>,
    pub timing: Sym,
    pub timing_also: Sym,
    pub once_per_turn: bool,
    pub tmask: u32,
    pub tmask_also: u32,
    pub mmask: u16,
}

pub struct CardInfo {
    pub number: Sym,
    pub name: Sym,
    pub category: Sym,
    pub colors: Vec<Sym>,
    pub cost: Option<i64>,
    pub life: Option<i64>,
    pub power: Option<i64>,
    pub counter: Option<i64>,
    pub types: Vec<Sym>,
    pub attributes: Vec<Sym>,
    pub data_keywords: Vec<Sym>,
    pub has_text: bool,
    pub trigger_text: bool,
    pub record: V,
    pub has_spec: bool,
    pub abil: [Vec<&'static Ability>; 9],
    pub keywords: Vec<Sym>,
    pub names: Vec<Sym>,
    pub perm: bool,
    pub perm_away: bool,
    pub auto_away: bool,
    pub repl: bool,
    pub repl_away: bool,
    pub auto_tmask: u32,
    pub has_activate: bool,
    pub perm_mmask: u16,
    pub banned: bool,
    /// every ability of the card's record, in the record's order
    pub all: Vec<&'static Ability>,
    /// what the scan lists need of this card: 1 permanent on the field, 2 permanent away, 4 auto on the field,
    /// 8 auto away, 16 replacement on the field, 32 replacement away, 64 activate
    pub scan: u8,
}

pub struct Db {
    pub cards: Vec<CardInfo>,
    pub by_num: HashMap<Sym, u16>,
    pub ability: HashMap<Sym, &'static Ability>,
    pub don: u16,
    pub history_types: Vec<Sym>,
    pub history_mask: u32,
    pub scan: Vec<u8>,
    pub decks: V,
    pub formats: V,
    pub engine_dir: PathBuf,
}

static mut DB_PTR: *const Db = std::ptr::null();

pub fn db() -> &'static Db {
    unsafe {
        if DB_PTR.is_null() {
            panic!("card data not loaded: call data::load first");
        }
        &*DB_PTR
    }
}

pub fn loaded() -> bool {
    unsafe { !DB_PTR.is_null() }
}

pub fn info(num: u16) -> &'static CardInfo {
    &db().cards[num as usize]
}

pub fn num_of(number: &str) -> u16 {
    *db().by_num.get(number).unwrap_or_else(|| panic!("unknown card {number}"))
}

pub fn ability(id: &str) -> &'static Ability {
    db().ability.get(id).unwrap_or_else(|| panic!("unknown ability {id}"))
}

fn syms(v: &V) -> Vec<Sym> {
    v.l().iter().map(|x| x.s()).collect()
}

fn opt_int(v: &V) -> Option<i64> {
    match v {
        V::Int(i) => Some(*i),
        _ => None,
    }
}

pub fn rule_list(ab: &V) -> Vec<V> {
    match ab.g("rule") {
        V::List(l) => l.to_vec(),
        V::Null => Vec::new(),
        other => vec![other.clone()],
    }
}

pub fn walk_steps(steps: &V, out: &mut Vec<V>) {
    for step in steps.l() {
        out.push(step.clone());
        for key in ["then", "else", "steps"] {
            walk_steps(step.g(key), out);
        }
        for option in step.g("options").l() {
            if option.is_list() {
                walk_steps(option, out);
            }
        }
    }
}

fn ability_zone(ab: &V) -> Sym {
    if ab.g("zone").t() {
        return ab.g("zone").s();
    }
    match ab.g("kind").s() {
        "main" | "counter" => "hand",
        "trigger" => "life",
        "rule" => "any",
        _ => "field",
    }
}

fn history_conds(node: &V, out: &mut Vec<V>) {
    match node {
        V::Dict(d) => {
            if node.g("op") == &V::Str("history") {
                out.push(node.clone());
            }
            for (_, v) in d.iter() {
                history_conds(v, out);
            }
        }
        V::List(l) => {
            for v in l.iter() {
                history_conds(v, out);
            }
        }
        _ => {}
    }
}

fn read(path: &Path) -> String {
    std::fs::read_to_string(path).unwrap_or_else(|e| panic!("cannot read {}: {e}", path.display()))
}

/// The engine/ folder: GRANDLINE_ENGINE_DIR, else the nearest engine/ above the working directory or the binary.
pub fn find_engine_dir() -> PathBuf {
    if let Ok(dir) = std::env::var("GRANDLINE_ENGINE_DIR") {
        return PathBuf::from(dir);
    }
    let mut starts: Vec<PathBuf> = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        starts.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        starts.push(exe);
    }
    for start in starts {
        let mut cur: Option<&Path> = Some(start.as_path());
        while let Some(dir) = cur {
            let cand = dir.join("engine");
            if cand.join("data").join("corpus").join("cards.json").is_file() {
                return cand;
            }
            if dir.join("data").join("corpus").join("cards.json").is_file() {
                return dir.to_path_buf();
            }
            cur = dir.parent();
        }
    }
    panic!("engine folder not found: set GRANDLINE_ENGINE_DIR")
}

/// The data files, parsed: cards.json, decks.json, formats.json, census.json and every spec file in load order.
pub struct Sources {
    pub cards: V,
    pub decks: V,
    pub formats: V,
    pub census: V,
    pub specs: Vec<V>,
}

pub fn read_sources(dir: &Path) -> Sources {
    let effects = dir.join("cards").join("effects");
    let mut agent: Vec<PathBuf> = std::fs::read_dir(effects.join("agent"))
        .map(|rd| rd.filter_map(|e| e.ok()).map(|e| e.path()).collect())
        .unwrap_or_default();
    agent.retain(|p| p.extension().map(|e| e == "json").unwrap_or(false) && p.file_name().unwrap() != "batches.json");
    agent.sort();
    let mut specs = vec![parse(&read(&effects.join("compiled_specs.json"))), parse(&read(&effects.join("pilot_specs.json")))];
    specs.extend(agent.iter().map(|p| parse(&read(p))));
    let formats = dir.parent().map(|p| p.join("browser").join("web").join("formats.json"));
    Sources {
        cards: parse(&read(&dir.join("data").join("corpus").join("cards.json"))),
        decks: parse(&read(&dir.join("data").join("decks.json"))),
        formats: formats.filter(|p| p.is_file()).map(|p| parse(&read(&p))).unwrap_or_else(|| parse("{\"decks\":[]}")),
        census: parse(&read(&effects.join("census.json"))),
        specs,
    }
}

/// What a card row must keep for the engine: the fields it reads, and no others (prices, printings, pictures).
const CARD_KEYS: [&str; 18] = [
    "number", "name", "category", "colors", "cost", "life", "power", "counter", "types", "effect", "trigger", "keywords", "rarity", "set",
    "block", "attributes", "attribute", "banned_note",
];

/// Every data file as one document for from_bundle. Nothing the engine reads is changed or left out: card rows
/// keep the fields in CARD_KEYS, the census keeps each card's text hash (its only part that is read).
pub fn bundle(src: &Sources) -> V {
    let cards: Vec<V> = src
        .cards
        .l()
        .iter()
        .map(|row| V::from(row.d().iter().filter(|(k, _)| CARD_KEYS.contains(k)).map(|(k, v)| (*k, v.clone())).collect::<Vec<(Sym, V)>>()))
        .collect();
    let hashes: Vec<V> = src.census.g("per_card").l().iter().map(|r| dict! {"number" => r.g("number"), "text_hash" => r.g("text_hash")}).collect();
    dict! {"cards" => cards, "decks" => &src.decks, "formats" => &src.formats, "census" => dict!{"per_card" => hashes},
    "specs" => src.specs.clone()}
}

pub fn from_bundle(doc: &V) -> Sources {
    Sources {
        cards: doc.g("cards").clone(),
        decks: doc.g("decks").clone(),
        formats: doc.g("formats").clone(),
        census: doc.g("census").clone(),
        specs: doc.g("specs").l().to_vec(),
    }
}

pub fn load_dir(dir: &Path) {
    let src = read_sources(dir);
    load(&src, dir.to_path_buf());
}

/// Load from the engine folder, or from a bundle file when GRANDLINE_BUNDLE names one (the document a browser
/// build is given: a way to run every native check on exactly that data).
pub fn load_default() {
    if loaded() {
        return;
    }
    match std::env::var("GRANDLINE_BUNDLE") {
        Ok(path) if !path.is_empty() => load(&from_bundle(&parse(&read(Path::new(&path)))), PathBuf::new()),
        _ => load_dir(&find_engine_dir()),
    }
}

pub fn load(src: &Sources, engine_dir: PathBuf) {
    let rows = src.cards.clone();
    let mut hashes: HashMap<Sym, Sym> = HashMap::new();
    for row in src.census.g("per_card").l() {
        hashes.insert(row.g("number").s(), row.g("text_hash").so());
    }
    // a later fresh record wins; a record off the census hash is held back
    let mut specs: Vec<(Sym, V)> = Vec::new();
    let mut spec_at: HashMap<Sym, usize> = HashMap::new();
    for doc in src.specs.iter() {
        for rec in doc.l() {
            let number = rec.g("number").s();
            let fresh = match (rec.g("text_hash"), hashes.get(number)) {
                (V::Str(a), Some(b)) => a == b,
                (V::Null, None) => true,
                _ => false,
            };
            if fresh {
                if let Some(k) = spec_at.get(number) {
                    specs[*k].1 = rec.clone();
                } else {
                    spec_at.insert(number, specs.len());
                    specs.push((number, rec.clone()));
                }
            }
        }
    }
    let mut cards: Vec<CardInfo> = Vec::new();
    let mut by_num: HashMap<Sym, u16> = HashMap::new();
    let don_row = parse(
        "{\"number\":\"DON\",\"name\":\"DON!!\",\"category\":\"DON\",\"colors\":[],\"cost\":null,\"life\":null,\"power\":null,\
         \"counter\":null,\"attributes\":[],\"types\":[],\"effect\":null,\"trigger\":null,\"keywords\":[]}",
    );
    let mut all_rows: Vec<V> = rows.l().to_vec();
    all_rows.push(don_row);
    let mut ability_map: HashMap<Sym, &'static Ability> = HashMap::new();
    let mut history: Vec<Sym> = Vec::new();
    for raw in all_rows.iter() {
        let number = raw.g("number").s();
        let category = intern(&raw.g("category").s().to_lowercase());
        let stat = |key: &str, kinds: &[&str]| -> Option<i64> {
            match raw.g(key) {
                V::Int(i) => Some(*i),
                _ => {
                    if kinds.contains(&category) {
                        Some(0)
                    } else {
                        None
                    }
                }
            }
        };
        let attributes = if raw.g("attributes").t() {
            syms(raw.g("attributes"))
        } else if raw.g("attribute").t() {
            vec![raw.g("attribute").s()]
        } else {
            Vec::new()
        };
        let power = stat("power", &["leader", "character"]);
        let cost = stat("cost", &["character", "event", "stage"]);
        let mut record = V::empty_dict();
        for k in ["number", "name", "category", "colors", "cost", "life", "power", "counter", "types", "effect", "trigger", "keywords", "rarity", "set", "block"] {
            record.set(k, raw.g(k).clone());
        }
        record.set("power", V::from(power));
        record.set("cost", V::from(cost));
        record.set("category", V::Str(category));
        record.set("attributes", V::from(attributes.iter().map(|s| V::Str(s)).collect::<Vec<V>>()));
        record.set("attribute", if attributes.is_empty() { V::Null } else { V::Str(intern(&attributes.join("/"))) });
        for k in ["colors", "types", "keywords"] {
            if !raw.g(k).t() {
                record.set(k, V::empty_list());
            }
        }
        let has_text = raw.g("effect").t() || raw.g("trigger").t();
        record.set("has_text", has_text);
        let mut info = CardInfo {
            number,
            name: raw.g("name").s(),
            category,
            colors: syms(raw.g("colors")),
            cost,
            life: opt_int(raw.g("life")),
            power,
            counter: opt_int(raw.g("counter")),
            types: syms(raw.g("types")),
            attributes,
            data_keywords: syms(raw.g("keywords")),
            has_text,
            trigger_text: raw.g("trigger").t(),
            record,
            has_spec: false,
            abil: Default::default(),
            keywords: Vec::new(),
            names: vec![raw.g("name").s()],
            perm: false,
            perm_away: false,
            auto_away: false,
            repl: false,
            repl_away: false,
            auto_tmask: 0,
            has_activate: false,
            perm_mmask: 0,
            banned: raw.g("banned_note").t(),
            all: Vec::new(),
            scan: 0,
        };
        info.keywords = info.data_keywords.clone();
        if let Some(k) = spec_at.get(number) {
            let spec = &specs[*k].1;
            info.has_spec = true;
            let mut conds = Vec::new();
            history_conds(spec.g("abilities"), &mut conds);
            for c in conds {
                for t in timing_types(c.g("event").s()) {
                    if !history.contains(t) {
                        history.push(t);
                    }
                }
            }
            for ab in spec.g("abilities").l() {
                let mut steps = Vec::new();
                walk_steps(ab.g("modifiers"), &mut steps);
                let mut mod_ops: Vec<Sym> = Vec::new();
                for s in steps {
                    if !mod_ops.contains(&s.g("op").s()) {
                        mod_ops.push(s.g("op").s());
                    }
                }
                let mmask = mod_mask(&mod_ops);
                let a: &'static Ability = Box::leak(Box::new(Ability {
                    v: ab.clone(),
                    id: ab.g("id").s(),
                    kind: ab.g("kind").s(),
                    zone: ability_zone(ab),
                    mod_ops,
                    timing: ab.g("timing").so(),
                    timing_also: ab.g("timing_also").so(),
                    once_per_turn: ab.g("once_per_turn").t(),
                    tmask: timing_mask(ab.g("timing").so()),
                    tmask_also: timing_mask(ab.g("timing_also").so()),
                    mmask,
                }));
                ability_map.insert(a.id, a);
                let kind = KINDS.iter().position(|k| *k == a.kind).unwrap_or_else(|| panic!("ability kind {}", a.kind));
                info.abil[kind].push(a);
                info.all.push(a);
            }
            info.keywords = info.abil[K_KEYWORD].iter().map(|a| a.v.g("keyword").s()).collect();
            for a in info.abil[K_RULE].iter() {
                for r in rule_list(&a.v) {
                    if r.g("op").s() == "alias" {
                        info.names.extend(syms(r.g("names")));
                    }
                }
            }
            info.auto_tmask = info.abil[K_AUTO].iter().fold(0, |m, a| m | a.tmask | a.tmask_also);
            info.has_activate = !info.abil[K_ACTIVATE].is_empty();
            info.perm = !info.abil[K_PERMANENT].is_empty();
            info.repl = !info.abil[K_REPLACEMENT].is_empty();
            info.perm_away = info.abil[K_PERMANENT].iter().any(|a| a.zone != "field");
            info.auto_away = info.abil[K_AUTO].iter().any(|a| a.zone != "field");
            info.repl_away = info.abil[K_REPLACEMENT].iter().any(|a| a.zone != "field");
            info.perm_mmask = info.abil[K_PERMANENT].iter().fold(0, |m, a| m | a.mmask);
            info.scan = (info.perm as u8)
                | (info.perm_away as u8) << 1
                | ((info.auto_tmask != 0) as u8) << 2
                | ((info.auto_tmask != 0 && info.auto_away) as u8) << 3
                | (info.repl as u8) << 4
                | (info.repl_away as u8) << 5
                | (info.has_activate as u8) << 6;
        }
        by_num.insert(number, cards.len() as u16);
        cards.push(info);
    }
    let don = by_num["DON"];
    let dbv = Db {
        scan: cards.iter().map(|c| c.scan).collect(),
        cards,
        by_num,
        ability: ability_map,
        don,
        history_mask: history.iter().map(|t| etype_bit(t)).fold(0, |a, b| a | b),
        history_types: history,
        decks: src.decks.clone(),
        formats: src.formats.clone(),
        engine_dir,
    };
    unsafe {
        DB_PTR = Box::leak(Box::new(dbv));
    }
}

/// A deck by id from formats.json, else decks.json: (card numbers one per copy, Leader number).
pub fn deck_list(id: &str) -> Option<(Vec<Sym>, Sym)> {
    let d = db();
    let found = d.formats.g("decks").l().iter().find(|x| x.g("id").so() == id).cloned().or_else(|| d.decks.get(id).cloned())?;
    let mut cards = Vec::new();
    for pair in found.g("cards").l() {
        for _ in 0..pair.l()[1].i() {
            cards.push(pair.l()[0].s());
        }
    }
    Some((cards, found.g("leader").s()))
}

/// A deck of engine/data/decks.json (the ids the wire protocol knows): (card numbers, Leader).
pub fn local_deck(id: &str) -> Option<(Vec<Sym>, Sym)> {
    let found = db().decks.get(id)?;
    let mut cards = Vec::new();
    for pair in found.g("cards").l() {
        for _ in 0..pair.l()[1].i() {
            cards.push(pair.l()[0].s());
        }
    }
    Some((cards, found.g("leader").s()))
}

pub fn implemented(num: u16) -> bool {
    let c = info(num);
    num == db().don || c.has_spec || !c.has_text
}
