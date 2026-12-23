//! JSON-shaped values with cheap clones (shared lists and maps, copied on write), interned strings,
//! a JSON reader and Python-compatible canonical JSON writer (sorted keys, compact, ASCII only).

use std::cell::RefCell;
use std::collections::HashSet;
use std::rc::Rc;

pub type Sym = &'static str;

thread_local! {
    static INTERN: RefCell<HashSet<&'static str>> = RefCell::new(HashSet::new());
    static EMPTY_LIST: Rc<Vec<V>> = Rc::new(Vec::new());
    static EMPTY_DICT: Rc<Vec<(Sym, V)>> = Rc::new(Vec::new());
}

/// The one shared copy of a string, kept for the life of the process.
pub fn intern(s: &str) -> Sym {
    INTERN.with(|t| {
        let mut t = t.borrow_mut();
        if let Some(x) = t.get(s) {
            return *x;
        }
        let leaked: &'static str = Box::leak(s.to_owned().into_boxed_str());
        t.insert(leaked);
        leaked
    })
}

#[derive(Clone, Debug)]
pub enum V {
    Null,
    Bool(bool),
    Int(i64),
    /// an integer past 64 bits, as its digits: a seed is one (128 random bits); nothing counts with it
    Big(Sym),
    Str(Sym),
    /// only in replies (seconds spent); never in a game state
    Float(f64),
    List(Rc<Vec<V>>),
    Dict(Rc<Vec<(Sym, V)>>),
}

pub const NULL: &V = &V::Null;

impl PartialEq for V {
    fn eq(&self, other: &V) -> bool {
        match (self, other) {
            (V::Null, V::Null) => true,
            (V::Bool(a), V::Bool(b)) => a == b,
            (V::Int(a), V::Int(b)) => a == b,
            (V::Bool(a), V::Int(b)) | (V::Int(b), V::Bool(a)) => (*a as i64) == *b,
            (V::Str(a), V::Str(b)) => a == b,
            (V::Big(a), V::Big(b)) => a == b,
            (V::Float(a), V::Float(b)) => a == b,
            (V::List(a), V::List(b)) => Rc::ptr_eq(a, b) || a == b,
            (V::Dict(a), V::Dict(b)) => {
                Rc::ptr_eq(a, b) || (a.len() == b.len() && a.iter().all(|(k, v)| other.get(k) == Some(v)))
            }
            _ => false,
        }
    }
}

impl From<i64> for V {
    fn from(x: i64) -> V {
        V::Int(x)
    }
}
impl From<bool> for V {
    fn from(x: bool) -> V {
        V::Bool(x)
    }
}
impl From<&'static str> for V {
    fn from(x: &'static str) -> V {
        V::Str(x)
    }
}
impl From<Vec<V>> for V {
    fn from(x: Vec<V>) -> V {
        V::List(Rc::new(x))
    }
}
impl From<Vec<i64>> for V {
    fn from(x: Vec<i64>) -> V {
        V::List(Rc::new(x.into_iter().map(V::Int).collect()))
    }
}
impl From<&[i64]> for V {
    fn from(x: &[i64]) -> V {
        V::List(Rc::new(x.iter().map(|i| V::Int(*i)).collect()))
    }
}
impl From<Vec<(Sym, V)>> for V {
    fn from(x: Vec<(Sym, V)>) -> V {
        V::Dict(Rc::new(x))
    }
}
impl From<&V> for V {
    fn from(x: &V) -> V {
        x.clone()
    }
}
impl<T: Into<V>> From<Option<T>> for V {
    fn from(x: Option<T>) -> V {
        match x {
            Some(v) => v.into(),
            None => V::Null,
        }
    }
}

#[macro_export]
macro_rules! dict {
    ($($k:expr => $v:expr),* $(,)?) => {
        $crate::value::V::Dict(std::rc::Rc::new(vec![$(($k, $crate::value::V::from($v))),*]))
    };
}

impl V {
    pub fn empty_dict() -> V {
        EMPTY_DICT.with(|e| V::Dict(e.clone()))
    }
    pub fn empty_list() -> V {
        EMPTY_LIST.with(|e| V::List(e.clone()))
    }
    pub fn get(&self, k: &str) -> Option<&V> {
        if let V::Dict(d) = self {
            for (key, v) in d.iter() {
                if key.len() == k.len() && *key == k {
                    return Some(v);
                }
            }
        }
        None
    }
    /// dict.get(k): the value, or null when the key is missing.
    pub fn g(&self, k: &str) -> &V {
        self.get(k).unwrap_or(NULL)
    }
    pub fn has(&self, k: &str) -> bool {
        self.get(k).is_some()
    }
    pub fn is_null(&self) -> bool {
        matches!(self, V::Null)
    }
    pub fn is_list(&self) -> bool {
        matches!(self, V::List(_))
    }
    pub fn is_dict(&self) -> bool {
        matches!(self, V::Dict(_))
    }
    pub fn is_int(&self) -> bool {
        matches!(self, V::Int(_) | V::Bool(_))
    }
    pub fn is_str(&self) -> bool {
        matches!(self, V::Str(_))
    }
    pub fn i(&self) -> i64 {
        match self {
            V::Int(x) => *x,
            V::Bool(b) => *b as i64,
            _ => panic!("not an int: {:?}", self),
        }
    }
    /// dict.get(k, default) read as an int.
    pub fn gi(&self, k: &str, default: i64) -> i64 {
        match self.get(k) {
            Some(v) => v.i(),
            None => default,
        }
    }
    pub fn s(&self) -> Sym {
        match self {
            V::Str(x) => x,
            _ => panic!("not a string: {:?}", self),
        }
    }
    /// A number or a boolean as Python's str() writes it (a seed inside a random generator's name).
    pub fn as_py_str(&self) -> String {
        match self {
            V::Bool(b) => if *b { "True" } else { "False" }.to_string(),
            other => dumps(other),
        }
    }
    /// A string, or "" for null (dict.get(k) or "").
    pub fn so(&self) -> Sym {
        match self {
            V::Str(x) => x,
            _ => "",
        }
    }
    pub fn l(&self) -> &[V] {
        match self {
            V::List(x) => x,
            V::Null => &[],
            _ => panic!("not a list: {:?}", self),
        }
    }
    pub fn d(&self) -> &[(Sym, V)] {
        match self {
            V::Dict(x) => x,
            V::Null => &[],
            _ => panic!("not a dict: {:?}", self),
        }
    }
    /// Python truthiness.
    pub fn t(&self) -> bool {
        match self {
            V::Null => false,
            V::Bool(b) => *b,
            V::Int(i) => *i != 0,
            V::Big(_) => true,
            V::Str(s) => !s.is_empty(),
            V::Float(f) => *f != 0.0,
            V::List(l) => !l.is_empty(),
            V::Dict(d) => !d.is_empty(),
        }
    }
    pub fn ints(&self) -> Vec<i64> {
        self.l().iter().map(|v| v.i()).collect()
    }
    pub fn has_int(&self, x: i64) -> bool {
        self.l().iter().any(|v| matches!(v, V::Int(y) if *y == x))
    }
    pub fn has_str(&self, x: &str) -> bool {
        self.l().iter().any(|v| matches!(v, V::Str(y) if *y == x))
    }
    pub fn dm(&mut self) -> &mut Vec<(Sym, V)> {
        match self {
            V::Dict(d) => Rc::make_mut(d),
            _ => panic!("not a dict: {:?}", self),
        }
    }
    pub fn lm(&mut self) -> &mut Vec<V> {
        match self {
            V::List(l) => Rc::make_mut(l),
            _ => panic!("not a list: {:?}", self),
        }
    }
    pub fn set(&mut self, k: Sym, v: impl Into<V>) {
        let d = self.dm();
        let v = v.into();
        for e in d.iter_mut() {
            if e.0 == k {
                e.1 = v;
                return;
            }
        }
        d.push((k, v));
    }
    pub fn remove(&mut self, k: &str) {
        self.dm().retain(|e| e.0 != k);
    }
    /// A mutable reference to an existing key's value.
    pub fn gm(&mut self, k: &str) -> &mut V {
        for e in self.dm().iter_mut() {
            if e.0 == k {
                return &mut e.1;
            }
        }
        panic!("missing key {k}")
    }
    pub fn push(&mut self, v: impl Into<V>) {
        self.lm().push(v.into());
    }
    /// {**self, **other}
    pub fn merged(&self, other: &V) -> V {
        let mut out = self.clone();
        if out.is_null() {
            out = V::empty_dict();
        }
        for (k, v) in other.d() {
            out.set(k, v.clone());
        }
        out
    }
    /// A deep copy sharing nothing (json.loads(json.dumps(x)) keeps values; sharing is invisible here).
    pub fn deep(&self) -> V {
        self.clone()
    }
}

// ---------- JSON reader ----------

struct Reader<'a> {
    b: &'a [u8],
    p: usize,
}

impl<'a> Reader<'a> {
    fn ws(&mut self) {
        while self.p < self.b.len() && matches!(self.b[self.p], b' ' | b'\n' | b'\r' | b'\t') {
            self.p += 1;
        }
    }
    fn hex4(&mut self) -> u32 {
        let s = std::str::from_utf8(&self.b[self.p..self.p + 4]).unwrap();
        self.p += 4;
        u32::from_str_radix(s, 16).unwrap()
    }
    fn string(&mut self) -> String {
        self.p += 1;
        let mut out: Vec<u8> = Vec::new();
        loop {
            let c = self.b[self.p];
            self.p += 1;
            match c {
                b'"' => break,
                b'\\' => {
                    let e = self.b[self.p];
                    self.p += 1;
                    match e {
                        b'n' => out.push(b'\n'),
                        b't' => out.push(b'\t'),
                        b'r' => out.push(b'\r'),
                        b'b' => out.push(8),
                        b'f' => out.push(12),
                        b'u' => {
                            let mut cp = self.hex4();
                            if (0xD800..0xDC00).contains(&cp) && self.b[self.p] == b'\\' && self.b[self.p + 1] == b'u' {
                                self.p += 2;
                                let lo = self.hex4();
                                cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                            }
                            let ch = char::from_u32(cp).unwrap_or('\u{fffd}');
                            let mut buf = [0u8; 4];
                            out.extend_from_slice(ch.encode_utf8(&mut buf).as_bytes());
                        }
                        other => out.push(other),
                    }
                }
                _ => out.push(c),
            }
        }
        String::from_utf8(out).unwrap()
    }
    fn value(&mut self) -> V {
        self.ws();
        match self.b[self.p] {
            b'{' => {
                self.p += 1;
                let mut d: Vec<(Sym, V)> = Vec::new();
                loop {
                    self.ws();
                    if self.b[self.p] == b'}' {
                        self.p += 1;
                        break;
                    }
                    if self.b[self.p] == b',' {
                        self.p += 1;
                        continue;
                    }
                    let k = intern(&self.string());
                    self.ws();
                    self.p += 1; // ':'
                    let v = self.value();
                    if let Some(e) = d.iter_mut().find(|e| e.0 == k) {
                        e.1 = v;
                    } else {
                        d.push((k, v));
                    }
                }
                V::Dict(Rc::new(d))
            }
            b'[' => {
                self.p += 1;
                let mut l = Vec::new();
                loop {
                    self.ws();
                    if self.b[self.p] == b']' {
                        self.p += 1;
                        break;
                    }
                    if self.b[self.p] == b',' {
                        self.p += 1;
                        continue;
                    }
                    l.push(self.value());
                }
                V::List(Rc::new(l))
            }
            b'"' => V::Str(intern(&self.string())),
            b't' => {
                self.p += 4;
                V::Bool(true)
            }
            b'f' => {
                self.p += 5;
                V::Bool(false)
            }
            b'n' => {
                self.p += 4;
                V::Null
            }
            _ => {
                let start = self.p;
                while self.p < self.b.len() && matches!(self.b[self.p], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9') {
                    self.p += 1;
                }
                let s = std::str::from_utf8(&self.b[start..self.p]).unwrap();
                match s.parse::<i64>() {
                    Ok(i) => V::Int(i),
                    Err(_) if s.bytes().all(|b| b == b'-' || b.is_ascii_digit()) => V::Big(intern(s)),
                    Err(_) => V::Int(s.parse::<f64>().expect("bad JSON number") as i64),
                }
            }
        }
    }
}

pub fn parse(text: &str) -> V {
    let mut r = Reader { b: text.as_bytes(), p: 0 };
    r.value()
}

/// One whole JSON value read strictly, as Python's json.loads reads a request line: None for anything else.
pub fn try_parse(text: &str) -> Option<V> {
    let mut r = Strict { b: text.as_bytes(), p: 0 };
    r.ws();
    let v = r.value(0)?;
    r.ws();
    if r.p == r.b.len() {
        Some(v)
    } else {
        None
    }
}

struct Strict<'a> {
    b: &'a [u8],
    p: usize,
}

impl Strict<'_> {
    fn ws(&mut self) {
        while self.p < self.b.len() && matches!(self.b[self.p], b' ' | b'\t' | b'\n' | b'\r') {
            self.p += 1;
        }
    }

    fn word(&mut self, word: &str, v: V) -> Option<V> {
        if self.b[self.p..].starts_with(word.as_bytes()) {
            self.p += word.len();
            Some(v)
        } else {
            None
        }
    }

    fn hex4(&mut self) -> Option<u32> {
        let h = std::str::from_utf8(self.b.get(self.p..self.p + 4)?).ok()?;
        if !h.bytes().all(|c| c.is_ascii_hexdigit()) {
            return None;
        }
        self.p += 4;
        u32::from_str_radix(h, 16).ok()
    }

    fn string(&mut self) -> Option<String> {
        self.p += 1; // the opening quote
        let mut out: Vec<u8> = Vec::new();
        loop {
            let c = *self.b.get(self.p)?;
            self.p += 1;
            match c {
                b'"' => return String::from_utf8(out).ok(),
                b'\\' => {
                    let e = *self.b.get(self.p)?;
                    self.p += 1;
                    let ch = match e {
                        b'"' => '"',
                        b'\\' => '\\',
                        b'/' => '/',
                        b'b' => '\u{8}',
                        b'f' => '\u{c}',
                        b'n' => '\n',
                        b'r' => '\r',
                        b't' => '\t',
                        b'u' => {
                            let mut u = self.hex4()?;
                            if (0xd800..0xdc00).contains(&u) && self.b[self.p..].starts_with(b"\\u") {
                                let back = self.p;
                                self.p += 2;
                                match self.hex4() {
                                    Some(low) if (0xdc00..0xe000).contains(&low) => u = 0x10000 + ((u - 0xd800) << 10) + (low - 0xdc00),
                                    _ => self.p = back,
                                }
                            }
                            char::from_u32(u).unwrap_or('\u{fffd}')
                        }
                        _ => return None,
                    };
                    out.extend(ch.encode_utf8(&mut [0u8; 4]).as_bytes());
                }
                c if c < 0x20 => return None,
                c => out.push(c),
            }
        }
    }

    fn number(&mut self) -> Option<V> {
        let start = self.p;
        let digits = |r: &mut Self| {
            let from = r.p;
            while r.p < r.b.len() && r.b[r.p].is_ascii_digit() {
                r.p += 1;
            }
            r.p - from
        };
        if self.b.get(self.p) == Some(&b'-') {
            self.p += 1;
        }
        if self.b[self.p..].starts_with(b"Infinity") {
            self.p += 8;
            return Some(V::Float(if self.b[start] == b'-' { f64::NEG_INFINITY } else { f64::INFINITY }));
        }
        let lead = self.p;
        let whole = digits(self);
        if whole == 0 || (whole > 1 && self.b[lead] == b'0') {
            return None;
        }
        let mut float = false;
        if self.b.get(self.p) == Some(&b'.') && self.b.get(self.p + 1).is_some_and(|c| c.is_ascii_digit()) {
            self.p += 1;
            digits(self);
            float = true;
        }
        if matches!(self.b.get(self.p), Some(b'e' | b'E')) {
            let back = self.p;
            self.p += 1;
            if matches!(self.b.get(self.p), Some(b'+' | b'-')) {
                self.p += 1;
            }
            if digits(self) == 0 {
                self.p = back;
            } else {
                float = true;
            }
        }
        let text = std::str::from_utf8(&self.b[start..self.p]).ok()?;
        match text.parse::<i64>() {
            Ok(n) if !float => Some(V::Int(n)),
            Err(_) if !float => (text.len() <= 4300).then(|| V::Big(intern(text))), // Python's longest integer
            _ => text.parse::<f64>().ok().map(V::Float),
        }
    }

    fn value(&mut self, depth: usize) -> Option<V> {
        if depth > 900 {
            return None; // json.loads gives up on such nesting too
        }
        match *self.b.get(self.p)? {
            b'{' => {
                self.p += 1;
                let mut d: Vec<(Sym, V)> = Vec::new();
                self.ws();
                if self.b.get(self.p) == Some(&b'}') {
                    self.p += 1;
                    return Some(V::Dict(Rc::new(d)));
                }
                loop {
                    self.ws();
                    if self.b.get(self.p) != Some(&b'"') {
                        return None;
                    }
                    let k = intern(&self.string()?);
                    self.ws();
                    if self.b.get(self.p) != Some(&b':') {
                        return None;
                    }
                    self.p += 1;
                    self.ws();
                    let v = self.value(depth + 1)?;
                    match d.iter_mut().find(|e| e.0 == k) {
                        Some(e) => e.1 = v,
                        None => d.push((k, v)),
                    }
                    self.ws();
                    match self.b.get(self.p) {
                        Some(b',') => self.p += 1,
                        Some(b'}') => {
                            self.p += 1;
                            return Some(V::Dict(Rc::new(d)));
                        }
                        _ => return None,
                    }
                }
            }
            b'[' => {
                self.p += 1;
                let mut l = Vec::new();
                self.ws();
                if self.b.get(self.p) == Some(&b']') {
                    self.p += 1;
                    return Some(V::List(Rc::new(l)));
                }
                loop {
                    self.ws();
                    l.push(self.value(depth + 1)?);
                    self.ws();
                    match self.b.get(self.p) {
                        Some(b',') => self.p += 1,
                        Some(b']') => {
                            self.p += 1;
                            return Some(V::List(Rc::new(l)));
                        }
                        _ => return None,
                    }
                }
            }
            b'"' => self.string().map(|s| V::Str(intern(&s))),
            b't' => self.word("true", V::Bool(true)),
            b'f' => self.word("false", V::Bool(false)),
            b'n' => self.word("null", V::Null),
            b'N' => self.word("NaN", V::Float(f64::NAN)),
            _ => self.number(),
        }
    }
}

// ---------- JSON writer: json.dumps(x, sort_keys=True, separators=(",", ":")) ----------

fn write_str(s: &str, out: &mut String) {
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            '\u{8}' => out.push_str("\\b"),
            '\u{c}' => out.push_str("\\f"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c if c.is_ascii() => out.push(c),
            c if (c as u32) < 0x10000 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => {
                let v = c as u32 - 0x10000;
                out.push_str(&format!("\\u{:04x}\\u{:04x}", 0xD800 + (v >> 10), 0xDC00 + (v & 0x3ff)));
            }
        }
    }
    out.push('"');
}

/// How a dump lays out its JSON: canonical (sorted keys, compact), wire (insertion order, compact) or
/// Python's default (insertion order, ", " and ": ").
#[derive(Clone, Copy, PartialEq)]
pub enum Style {
    Sorted,
    Wire,
    Spaced,
}

pub fn dump_into(v: &V, out: &mut String) {
    dump_style(v, out, Style::Sorted)
}

/// json.dumps(x, separators=(",", ":")): keys in insertion order.
pub fn dumps_wire(v: &V) -> String {
    let mut out = String::new();
    dump_style(v, &mut out, Style::Wire);
    out
}

/// json.dumps(x): keys in insertion order, a space after each comma and colon.
pub fn dumps_spaced(v: &V) -> String {
    let mut out = String::new();
    dump_style(v, &mut out, Style::Spaced);
    out
}

pub fn dump_style(v: &V, out: &mut String, style: Style) {
    let comma = if style == Style::Spaced { ", " } else { "," };
    let colon = if style == Style::Spaced { ": " } else { ":" };
    match v {
        V::Float(f) if f.is_nan() => out.push_str("NaN"),
        V::Float(f) if f.is_infinite() => out.push_str(if *f > 0.0 { "Infinity" } else { "-Infinity" }),
        V::Float(f) => {
            let text = format!("{}", f);
            out.push_str(&text);
            if !text.contains('.') && !text.contains('e') {
                out.push_str(".0");
            }
        }
        V::Null => out.push_str("null"),
        V::Bool(true) => out.push_str("true"),
        V::Bool(false) => out.push_str("false"),
        V::Int(i) => {
            use std::fmt::Write;
            let _ = write!(out, "{}", i);
        }
        V::Big(s) => out.push_str(s),
        V::Str(s) => write_str(s, out),
        V::List(l) => {
            out.push('[');
            for (k, x) in l.iter().enumerate() {
                if k > 0 {
                    out.push_str(comma);
                }
                dump_style(x, out, style);
            }
            out.push(']');
        }
        V::Dict(d) => {
            let mut keys: Vec<usize> = (0..d.len()).collect();
            if style == Style::Sorted {
                keys.sort_by(|a, b| d[*a].0.cmp(d[*b].0));
            }
            out.push('{');
            for (k, idx) in keys.iter().enumerate() {
                if k > 0 {
                    out.push_str(comma);
                }
                write_str(d[*idx].0, out);
                out.push_str(colon);
                dump_style(&d[*idx].1, out, style);
            }
            out.push('}');
        }
    }
}

pub fn dumps(v: &V) -> String {
    let mut out = String::new();
    dump_into(v, &mut out);
    out
}

// ---------- coverage counters (off unless turned on by the comparison tool) ----------

pub static mut COVER_ON: bool = false;

thread_local! {
    static COVER: RefCell<std::collections::HashMap<(Sym, Sym), u64>> = RefCell::new(std::collections::HashMap::new());
}

/// Count one use of a vocabulary entry (op, condition, filter, timing, cost check, ref, ability).
#[inline]
pub fn cover(group: Sym, name: Sym) {
    if unsafe { COVER_ON } {
        COVER.with(|c| *c.borrow_mut().entry((group, name)).or_insert(0) += 1);
    }
}

/// The same for a name that is not interned yet: it is interned only while counting is on.
#[inline]
pub fn cover_str(group: Sym, name: &str) {
    if unsafe { COVER_ON } {
        cover(group, intern(name));
    }
}

pub fn coverage() -> Vec<((Sym, Sym), u64)> {
    let mut out: Vec<((Sym, Sym), u64)> = COVER.with(|c| c.borrow().iter().map(|(k, v)| (*k, *v)).collect());
    out.sort();
    out
}
