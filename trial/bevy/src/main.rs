//! Grandline trial, Bevy candidate: one duel slice and the GL_BENCH measurement.
//!
//! The interactive app and the bench share one renderer and one loop: Bevy's
//! desktop-app loop (reactive winit, vsync Fifo), which redraws only while
//! something moves. The bench drives the same intents a mouse would.

use std::f32::consts::{FRAC_PI_2, TAU};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Mutex, OnceLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use bevy::asset::RenderAssetUsages;
use bevy::image::{CompressedImageFormats, ImageSampler, ImageType};
use bevy::prelude::*;
use bevy::render::view::screenshot::{save_to_disk, Screenshot};
use bevy::render::{Extract, ExtractSchedule, Render, RenderApp, RenderSystems};
use bevy::sprite::{Anchor, SpriteImageMode};
use bevy::text::FontSize;
use bevy::window::{
    CursorLeft, CursorMoved, Monitor, PrimaryMonitor, PrimaryWindow, RequestRedraw,
    WindowOccluded, WindowResolution,
};
use bevy::winit::{EventLoopProxyWrapper, WinitSettings, WinitUserEvent};

// ---------------------------------------------------------------- palette, layout

const fn hex(rgb: u32) -> Color {
    Color::srgb(
        ((rgb >> 16) & 0xff) as f32 / 255.0,
        ((rgb >> 8) & 0xff) as f32 / 255.0,
        (rgb & 0xff) as f32 / 255.0,
    )
}
const SAILCLOTH: Color = hex(0xefe3c6);
const VERMILION: Color = hex(0xcd4942);
const PITCH: Color = hex(0x1c2430);

const W: f32 = 1440.0;
const H: f32 = 900.0;
const CARD: Vec2 = Vec2::new(150.0, 210.0);                     // 5:7, every table card is drawn at this size
const FIELD_SCALE: f32 = 130.0 / 150.0;
const END_TURN_AT: (f32, f32) = (1276.0, 844.0);
const END_TURN_SIZE: Vec2 = Vec2::new(280.0, 64.0);

/// Layout points (from the window's top left at 1440 x 900) to world units (origin at the centre).
fn at(x: f32, y: f32) -> Vec2 {
    Vec2::new(x - W / 2.0, H / 2.0 - y)
}

// ---------------------------------------------------------------- shared clock and frame records

static START: OnceLock<Instant> = OnceLock::new();
static FIRST_PRESENT: OnceLock<(Instant, SystemTime)> = OnceLock::new();
static PRESENTS: Mutex<Vec<(Instant, bool)>> = Mutex::new(Vec::new());
static RECORDING: AtomicBool = AtomicBool::new(false);
static PRESENT_COUNT: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
static OCCLUDED_SEEN: AtomicBool = AtomicBool::new(false);

fn now() -> f64 {
    START.get_or_init(Instant::now).elapsed().as_secs_f64()
}

/// Wall-clock start of this process, from the kernel (not from main()).
fn process_start() -> Option<SystemTime> {
    unsafe {
        let mut info: libc::proc_bsdinfo = std::mem::zeroed();
        let size = std::mem::size_of::<libc::proc_bsdinfo>() as libc::c_int;
        let got = libc::proc_pidinfo(
            libc::getpid(),
            libc::PROC_PIDTBSDINFO,
            0,
            &mut info as *mut _ as *mut libc::c_void,
            size,
        );
        (got == size).then(|| {
            UNIX_EPOCH
                + Duration::new(info.pbi_start_tvsec, (info.pbi_start_tvusec * 1000) as u32)
        })
    }
}

// ---------------------------------------------------------------- config

#[derive(Resource, Clone)]
struct Config {
    assets: PathBuf,
    bench: Option<PathBuf>,
    shot: Option<PathBuf>,
}

impl Config {
    fn from_env() -> Self {
        let bench = (std::env::var("GL_BENCH").as_deref() == Ok("1"))
            .then(|| std::env::var_os("GL_OUT").map(PathBuf::from))
            .flatten()
            .or_else(|| (std::env::var("GL_BENCH").as_deref() == Ok("1")).then(|| PathBuf::from("bench.json")));
        let shot = std::env::var_os("GL_SHOT").map(PathBuf::from);
        Config { assets: asset_root(), bench, shot }
    }
}

/// Bundled app: Contents/Resources/assets beside Contents/MacOS. Development: the trial's assets folder.
fn asset_root() -> PathBuf {
    if let Ok(dir) = std::env::var("GL_ASSETS") {
        return PathBuf::from(dir);
    }
    if let Some(exe_dir) = std::env::current_exe().ok().and_then(|p| p.parent().map(Path::to_path_buf)) {
        let bundled = exe_dir.join("..").join("Resources").join("assets");
        if bundled.join("cards").is_dir() {
            return bundled;
        }
    }
    Path::new(env!("CARGO_MANIFEST_DIR")).join("..").join("assets")
}

// ---------------------------------------------------------------- art loading (synchronous, parallel, mipmapped)

#[derive(Resource)]
struct Art {
    faces: Vec<Handle<Image>>,                                     // 34 card faces then DON: the 35 images
    stencil: Handle<Font>,
}

fn srgb_to_linear_lut() -> [f32; 256] {
    let mut lut = [0.0; 256];
    for (i, v) in lut.iter_mut().enumerate() {
        let c = i as f32 / 255.0;
        *v = if c <= 0.04045 { c / 12.92 } else { ((c + 0.055) / 1.055).powf(2.4) };
    }
    lut
}

fn linear_to_srgb_lut() -> Vec<u8> {
    (0..4096)
        .map(|i| {
            let l = i as f32 / 4095.0;
            let c = if l <= 0.0031308 { l * 12.92 } else { 1.055 * l.powf(1.0 / 2.4) - 0.055 };
            (c * 255.0 + 0.5).clamp(0.0, 255.0) as u8
        })
        .collect()
}

/// Full mip chain, averaged in linear light, so small and moving cards do not shimmer.
fn with_mips(mut img: Image, to_lin: &[f32; 256], to_srgb: &[u8]) -> Image {
    let size = img.texture_descriptor.size;
    let (mut w, mut h) = (size.width as usize, size.height as usize);
    let Some(base) = img.data.take() else { return img };
    let mut out = base.clone();
    let mut cur = base;
    let mut levels = 1;
    while w > 1 || h > 1 {
        let (nw, nh) = ((w / 2).max(1), (h / 2).max(1));
        let mut next = vec![0u8; nw * nh * 4];
        for y in 0..nh {
            let (y0, y1) = ((2 * y).min(h - 1), (2 * y + 1).min(h - 1));
            for x in 0..nw {
                let (x0, x1) = ((2 * x).min(w - 1), (2 * x + 1).min(w - 1));
                let px = [(y0 * w + x0) * 4, (y0 * w + x1) * 4, (y1 * w + x0) * 4, (y1 * w + x1) * 4];
                let o = (y * nw + x) * 4;
                for c in 0..3 {
                    let s: f32 = px.iter().map(|&p| to_lin[cur[p + c] as usize]).sum::<f32>() * 0.25;
                    next[o + c] = to_srgb[(s * 4095.0 + 0.5) as usize];
                }
                let a: u32 = px.iter().map(|&p| cur[p + 3] as u32).sum();
                next[o + 3] = ((a + 2) / 4) as u8;
            }
        }
        out.extend_from_slice(&next);
        cur = next;
        w = nw;
        h = nh;
        levels += 1;
    }
    img.data = Some(out);
    img.texture_descriptor.mip_level_count = levels;
    img.sampler = ImageSampler::linear();
    img
}

fn decode(path: &Path, mips: bool, to_lin: &[f32; 256], to_srgb: &[u8]) -> Image {
    let bytes = std::fs::read(path).unwrap_or_else(|e| panic!("reading {}: {e}", path.display()));
    let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("jpg");
    let img = Image::from_buffer(
        &bytes,
        ImageType::Extension(ext),
        CompressedImageFormats::NONE,
        true,
        ImageSampler::linear(),
        RenderAssetUsages::RENDER_WORLD,
    )
    .unwrap_or_else(|e| panic!("decoding {}: {e}", path.display()));
    if mips { with_mips(img, to_lin, to_srgb) } else { img }
}

// ---------------------------------------------------------------- table state

#[derive(Clone, Copy, PartialEq)]
struct Pose {
    pos: Vec2,
    rot: f32,
    scale: f32,
    z: f32,
}

impl Pose {
    fn new(pos: Vec2, rot: f32, scale: f32, z: f32) -> Self {
        Pose { pos, rot, scale, z }
    }
    fn transform(self) -> Transform {
        Transform {
            translation: self.pos.extend(self.z),
            rotation: Quat::from_rotation_z(self.rot),
            scale: Vec3::splat(self.scale),
        }
    }
}

#[derive(Clone, Copy)]
enum Ease {
    Out,
    InOut,
}

fn ease(e: Ease, t: f32) -> f32 {
    match e {
        Ease::Out => 1.0 - (1.0 - t).powi(3),
        Ease::InOut => {
            if t < 0.5 { 4.0 * t * t * t } else { 1.0 - (-2.0 * t + 2.0).powi(3) / 2.0 }
        }
    }
}

#[derive(Component)]
struct Motion {
    from: Pose,
    to: Pose,
    t0: f64,
    dur: f64,
    ease: Ease,
    live: bool,
}

impl Motion {
    fn rest(p: Pose) -> Self {
        Motion { from: p, to: p, t0: 0.0, dur: 0.0, ease: Ease::Out, live: true }
    }
    fn eval(&self, now: f64) -> (Pose, bool) {
        if self.dur <= 0.0 || now >= self.t0 + self.dur {
            return (self.to, true);
        }
        let k = ease(self.ease, ((now - self.t0) / self.dur).clamp(0.0, 1.0) as f32);
        let (a, b) = (self.from, self.to);
        let pose = Pose {
            pos: a.pos.lerp(b.pos, k),
            rot: a.rot + (b.rot - a.rot) * k,
            scale: a.scale + (b.scale - a.scale) * k,
            z: a.z.max(b.z),                                       // in flight a card stays above what it passes
        };
        (pose, false)
    }
    fn go(&mut self, now: f64, to: Pose, dur: f64, ease: Ease) {
        self.from = self.eval(now).0;
        self.to = to;
        self.t0 = now;
        self.dur = dur;
        self.ease = ease;
        self.live = true;
    }
    fn snap(&mut self, to: Pose) {
        self.from = to;
        self.to = to;
        self.dur = 0.0;
        self.live = true;
    }
}

#[derive(Component, Default)]
struct Shake(Option<f64>);

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Zone {
    Hand,
    Mine(usize),
    Theirs(usize),
    MyLeader,
    TheirLeader,
}

#[derive(Component)]
struct Card {
    zone: Zone,
    power: i32,
    base_power: i32,
    rested: bool,
}

#[derive(Component)]
struct Flying;

#[derive(Component)]
struct Plate {
    card: Entity,
    text: Entity,
    shown: i32,
}

#[derive(Component)]
struct Highlight;

#[derive(Component)]
struct TurnLabel;

#[derive(Component)]
struct Ground;

#[derive(Component)]
struct LineFx {
    from: Vec2,
    to: Vec2,
    t0: f64,
}

#[derive(Component)]
struct FloatFx {
    base: Vec2,
    t0: f64,
}

#[derive(Component)]
struct Stress {
    c: Vec2,
    a: Vec2,
    f: Vec2,
    ph: Vec2,
    spin: f32,
    pulse_f: f32,
    pulse_ph: f32,
}

#[derive(Resource)]
struct Table {
    hand: Vec<Entity>,
    mine: [Option<Entity>; 5],
    theirs: [Entity; 5],
    my_leader: Entity,
    their_leader: Entity,
    hovered: Option<Entity>,
    selected: Option<Entity>,
    turn: u32,
}

fn hand_pose(i: usize, n: usize) -> Pose {
    let x = 720.0 + (i as f32 - (n as f32 - 1.0) / 2.0) * 100.0;
    let u = (x - 720.0) / 300.0;                                   // -1 .. 1 across a full hand of 7
    Pose::new(at(x, 820.0 + 14.0 * u * u), -u * 8f32.to_radians(), 1.0, 30.0 + i as f32 * 0.1)
}

fn hover_pose(i: usize, n: usize) -> Pose {
    let p = hand_pose(i, n);
    Pose::new(p.pos + Vec2::Y * 40.0, p.rot, 1.15, 40.0)
}

fn zone_pose(zone: Zone, rested: bool) -> Pose {
    let rot = if rested { -FRAC_PI_2 } else { 0.0 };
    match zone {
        Zone::Mine(s) => Pose::new(at(400.0 + 160.0 * s as f32, 520.0), rot, FIELD_SCALE, 10.0 + s as f32 * 0.01),
        Zone::Theirs(s) => Pose::new(at(400.0 + 160.0 * s as f32, 250.0), 0.0, FIELD_SCALE, 10.0 + s as f32 * 0.01),
        Zone::MyLeader => Pose::new(at(200.0, 520.0), rot, 1.0, 10.0),
        Zone::TheirLeader => Pose::new(at(1240.0, 250.0), 0.0, 1.0, 10.0),
        Zone::Hand => Pose::new(Vec2::ZERO, 0.0, 1.0, 30.0),
    }
}

// ---------------------------------------------------------------- intents (mouse and bench share these)

#[derive(Message, Clone, Copy)]
enum Intent {
    Hover(Option<Entity>),
    Click(Entity),
    EndTurn,
    Deselect,
    BenchHover(usize),
    BenchPlay,
    BenchAttack(usize),
}

// ---------------------------------------------------------------- bench

#[derive(Resource)]
struct Bench {
    out: PathBuf,
    step: u32,
    stress: bool,
    waker: bool,
}

#[derive(Resource)]
struct Shot {
    path: PathBuf,
    taken_at: Option<f64>,
}

/// Main-world flag, extracted each frame: did this update ask for another frame?
#[derive(Resource, Default, Clone, Copy)]
struct FrameMeta {
    animating: bool,
}

// ---------------------------------------------------------------- app

fn main() {
    START.get_or_init(Instant::now);
    let cfg = Config::from_env();
    RECORDING.store(cfg.bench.is_some(), Ordering::Relaxed);

    let mut app = App::new();
    app.insert_resource(WinitSettings::desktop_app())
        .insert_resource(ClearColor(PITCH))
        .add_plugins(DefaultPlugins.set(WindowPlugin {
            primary_window: Some(Window {
                title: "Grandline trial".into(),
                resolution: WindowResolution::new(1440, 900),
                resizable: true,                ..default()
            }),
            ..default()
        }))
        .add_message::<Intent>()
        .init_resource::<FrameMeta>()
        .add_systems(Startup, setup)
        .add_systems(
            Update,
            (
                (pointer_input, bench_driver, shot_driver),
                apply_intents,
                (apply_motion, run_fx, run_stress),
                (sync_plates, sync_highlight, fit_ground),
            )
                .chain(),
        )
        .add_systems(Last, (mark_frame, watch_occlusion));

    if let Some(out) = cfg.bench.clone() {
        app.insert_resource(Bench { out, step: 0, stress: false, waker: false });
    }
    if let Some(path) = cfg.shot.clone() {
        app.insert_resource(Shot { path, taken_at: None });
    }
    app.insert_resource(cfg);

    let render_app = app.sub_app_mut(RenderApp);
    render_app
        .init_resource::<FrameMeta>()
        .add_systems(ExtractSchedule, extract_meta)
        .add_systems(Render, record_present.in_set(RenderSystems::Cleanup));

    app.run();
}

fn setup(
    mut commands: Commands,
    cfg: Res<Config>,
    mut images: ResMut<Assets<Image>>,
    mut fonts: ResMut<Assets<Font>>,
) {
    let root = &cfg.assets;
    let mut faces: Vec<PathBuf> = std::fs::read_dir(root.join("cards"))
        .unwrap_or_else(|e| panic!("reading {}: {e}", root.join("cards").display()))
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|x| x == "jpg") && p.file_stem().is_some_and(|s| s != "DON"))
        .collect();
    faces.sort();
    faces.push(root.join("cards").join("DON.jpg"));

    let (to_lin, to_srgb) = (srgb_to_linear_lut(), linear_to_srgb_lut());
    let threads = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(4).min(faces.len());
    let per = faces.len().div_ceil(threads);
    let decoded: Vec<Image> = std::thread::scope(|s| {
        let jobs: Vec<_> = faces
            .chunks(per)
            .map(|chunk| {
                let (to_lin, to_srgb) = (&to_lin, &to_srgb);
                s.spawn(move || chunk.iter().map(|p| decode(p, true, to_lin, to_srgb)).collect::<Vec<_>>())
            })
            .collect();
        jobs.into_iter().flat_map(|j| j.join().expect("decode thread")).collect()
    });
    let faces: Vec<Handle<Image>> = decoded.into_iter().map(|i| images.add(i)).collect();
    let don = faces.last().cloned().expect("DON.jpg");
    let wood = images.add(decode(&root.join("wall_timber.png"), false, &to_lin, &to_srgb));
    let read_font = |name: &str| {
        let p = root.join("fonts").join(name);
        Font::from_bytes(std::fs::read(&p).unwrap_or_else(|e| panic!("reading {}: {e}", p.display())))
    };
    let stencil = fonts.add(read_font("StardosStencil-Bold.ttf"));

    commands.spawn(Camera2d);                                      // default MSAA 4x, sRGB swapchain

    // Ground: the timber, tiled at its native pixels on a 2x display.
    commands.spawn((
        Sprite {
            image: wood,
            custom_size: Some(Vec2::new(W, H)),
            image_mode: SpriteImageMode::Tiled { tile_x: true, tile_y: true, stretch_value: 0.5 },
            ..default()
        },
        Transform::from_xyz(0.0, 0.0, 0.0),
        Ground,
    ));

    let card = |commands: &mut Commands, img: &Handle<Image>, pose: Pose, zone: Zone, power: i32| {
        commands
            .spawn((
                Sprite { image: img.clone(), custom_size: Some(CARD), ..default() },
                pose.transform(),
                Motion::rest(pose),
                Shake::default(),
                Card { zone, power, base_power: power, rested: false },
            ))
            .id()
    };

    // Faces are sorted: ST01-001..017 then ST02-001..017.
    let my_leader = card(&mut commands, &faces[0], zone_pose(Zone::MyLeader, false), Zone::MyLeader, 5000);
    let their_leader = card(&mut commands, &faces[17], zone_pose(Zone::TheirLeader, false), Zone::TheirLeader, 5000);
    let powers = [3000, 4000, 5000, 2000, 6000, 3000, 4000];
    let hand: Vec<Entity> = (0..7)
        .map(|i| card(&mut commands, &faces[1 + i], hand_pose(i, 7), Zone::Hand, powers[i]))
        .collect();
    let theirs: [Entity; 5] = std::array::from_fn(|s| {
        card(&mut commands, &faces[18 + s], zone_pose(Zone::Theirs(s), false), Zone::Theirs(s), powers[(s + 2) % 7])
    });

    // Power plates for every card that can stand on a field.
    let stencil_font = |size: f32| TextFont { font: stencil.clone().into(), font_size: FontSize::Px(size), ..default() };
    for &e in hand.iter().chain(theirs.iter()).chain([my_leader, their_leader].iter()) {
        let text = commands
            .spawn((Text2d::new(""), stencil_font(22.0), TextColor(SAILCLOTH), Transform::from_xyz(0.0, 0.0, 0.1)))
            .id();
        commands
            .spawn((
                Sprite::from_color(PITCH, Vec2::new(72.0, 28.0)),
                Transform::from_xyz(0.0, 0.0, 15.0),
                Visibility::Hidden,
                Plate { card: e, text, shown: i32::MIN },
            ))
            .add_child(text);
    }

    // DON!! row: 10 cards 60 wide from x 400, each overlapping the last by half.
    for i in 0..10 {
        commands.spawn((
            Sprite { image: don.clone(), custom_size: Some(Vec2::new(60.0, 84.0)), ..default() },
            Transform::from_translation(at(400.0 + 30.0 * i as f32, 680.0).extend(5.0 + i as f32 * 0.01)),
        ));
    }

    // Turn label, top right.
    commands
        .spawn((Sprite::from_color(PITCH, Vec2::new(250.0, 42.0)), Transform::from_translation(at(1295.0, 40.0).extend(20.0))))
        .with_child((Text2d::new("Turn 3: Main Phase"), stencil_font(22.0), TextColor(SAILCLOTH), Transform::from_xyz(0.0, 0.0, 0.1), TurnLabel));

    // END TURN plank, foot right.
    commands
        .spawn((
            Sprite::from_color(VERMILION, END_TURN_SIZE),
            Transform::from_translation(at(END_TURN_AT.0, END_TURN_AT.1).extend(20.0)),
        ))
        .with_child((Text2d::new("END TURN"), stencil_font(30.0), TextColor(SAILCLOTH), Transform::from_xyz(0.0, 0.0, 0.1)));

    // Selection ring behind a chosen attacker.
    commands.spawn((
        Sprite::from_color(VERMILION, CARD + Vec2::splat(14.0)),
        Transform::default(),
        Visibility::Hidden,
        Highlight,
    ));

    commands.insert_resource(Table {
        hand,
        mine: [None; 5],
        theirs,
        my_leader,
        their_leader,
        hovered: None,
        selected: None,
        turn: 3,
    });
    commands.insert_resource(Art { faces, stencil });
}

// ---------------------------------------------------------------- input

fn cursor_world(window: &Window) -> Option<Vec2> {
    window.cursor_position().map(|c| Vec2::new(c.x - window.width() / 2.0, window.height() / 2.0 - c.y))
}

fn hits(p: Vec2, tf: &Transform) -> bool {
    let local = tf.rotation.inverse() * (p - tf.translation.truncate()).extend(0.0);
    let half = CARD * 0.5 * tf.scale.x;
    local.x.abs() <= half.x && local.y.abs() <= half.y
}

fn topmost(p: Vec2, candidates: impl Iterator<Item = Entity>, cards: &Query<&Transform, With<Card>>) -> Option<Entity> {
    candidates
        .filter_map(|e| cards.get(e).ok().filter(|tf| hits(p, tf)).map(|tf| (e, tf.translation.z)))
        .max_by(|a, b| a.1.total_cmp(&b.1))
        .map(|(e, _)| e)
}

fn pointer_input(
    cfg: Res<Config>,
    window: Single<&Window, With<PrimaryWindow>>,
    mut moved: MessageReader<CursorMoved>,
    mut left: MessageReader<CursorLeft>,
    buttons: Res<ButtonInput<MouseButton>>,
    table: Option<Res<Table>>,
    cards: Query<&Transform, With<Card>>,
    mut intents: MessageWriter<Intent>,
) {
    let moved_any = moved.read().count() > 0;
    let left_any = left.read().count() > 0;
    let Some(table) = table else { return };
    if cfg.bench.is_some() {
        return;                                                    // the bench runs with no input
    }
    let cursor = if left_any { None } else { cursor_world(&window) };
    if moved_any || left_any {
        let hover = cursor.and_then(|p| topmost(p, table.hand.iter().copied(), &cards));
        if hover != table.hovered {
            intents.write(Intent::Hover(hover));
        }
    }
    if buttons.just_pressed(MouseButton::Left) {
        let Some(p) = cursor else { return };
        let plank = at(END_TURN_AT.0, END_TURN_AT.1);
        if (p - plank).abs().cmple(END_TURN_SIZE * 0.5).all() {
            intents.write(Intent::EndTurn);
            return;
        }
        let all = table
            .hand
            .iter()
            .copied()
            .chain(table.mine.iter().flatten().copied())
            .chain(table.theirs.iter().copied())
            .chain([table.my_leader, table.their_leader]);
        match topmost(p, all, &cards) {
            Some(e) => intents.write(Intent::Click(e)),
            None => intents.write(Intent::Deselect),
        };
    }
}

// ---------------------------------------------------------------- rules of the slice

type CardQuery<'w, 's> = Query<'w, 's, (&'static mut Card, &'static mut Motion, &'static mut Shake)>;

struct Ctx<'a, 'qw, 'qs, 'cw, 'cs> {
    now: f64,
    table: &'a mut Table,
    cards: &'a mut CardQuery<'qw, 'qs>,
    commands: &'a mut Commands<'cw, 'cs>,
    art: &'a Art,
}

impl Ctx<'_, '_, '_, '_, '_> {
    fn hand_index(&self, e: Entity) -> Option<usize> {
        self.table.hand.iter().position(|&h| h == e)
    }

    fn layout_hand(&mut self, dur: f64) {
        let n = self.table.hand.len();
        for i in 0..n {
            let e = self.table.hand[i];
            let pose = if Some(e) == self.table.hovered { hover_pose(i, n) } else { hand_pose(i, n) };
            if let Ok((_, mut m, _)) = self.cards.get_mut(e) {
                if dur > 0.0 { m.go(self.now, pose, dur, Ease::Out) } else { m.snap(pose) }
            }
        }
    }

    fn hover(&mut self, target: Option<Entity>) {
        if self.table.hovered == target {
            return;
        }
        let n = self.table.hand.len();
        if let Some(old) = self.table.hovered.take() {
            if let (Some(i), Ok((_, mut m, _))) = (self.hand_index(old), self.cards.get_mut(old)) {
                m.go(self.now, hand_pose(i, n), 0.12, Ease::Out);
            }
        }
        if let Some(e) = target {
            if let Some(i) = self.hand_index(e) {
                if let Ok((_, mut m, _)) = self.cards.get_mut(e) {
                    m.go(self.now, hover_pose(i, n), 0.12, Ease::Out);
                    self.table.hovered = Some(e);
                }
            }
        }
    }

    fn click(&mut self, e: Entity) {
        let Ok((card, _, _)) = self.cards.get(e) else { return };
        match card.zone {
            Zone::Hand => self.play(e),
            Zone::Mine(_) | Zone::MyLeader => {
                let can_attack = !card.rested;
                self.table.selected = (can_attack && self.table.selected != Some(e)).then_some(e);
            }
            Zone::Theirs(_) | Zone::TheirLeader => {
                if let Some(a) = self.table.selected.take() {
                    self.attack(a, e);
                }
            }
        }
    }

    fn play(&mut self, e: Entity) {
        let Some(slot) = self.table.mine.iter().position(Option::is_none) else { return };
        let Some(i) = self.hand_index(e) else { return };
        self.table.hand.remove(i);
        if self.table.hovered == Some(e) {
            self.table.hovered = None;
        }
        self.table.mine[slot] = Some(e);
        if let Ok((mut card, mut m, _)) = self.cards.get_mut(e) {
            card.zone = Zone::Mine(slot);
            card.rested = false;
            m.go(self.now, zone_pose(Zone::Mine(slot), false), 0.30, Ease::InOut);
        }
        self.commands.entity(e).insert(Flying);
        self.layout_hand(0.20);
    }

    fn attack(&mut self, attacker: Entity, target: Entity) {
        let Ok([(mut a, mut am, _), (mut t, tm, mut shake)]) = self.cards.get_many_mut([attacker, target]) else { return };
        let (from, to) = (am.to.pos, tm.to.pos);
        a.rested = true;
        let rest = zone_pose(a.zone, true);
        am.go(self.now, rest, 0.20, Ease::Out);
        t.power -= 1000;
        let impact = self.now + 0.15;
        shake.0 = Some(impact);
        self.commands.spawn((
            Sprite::from_color(VERMILION, Vec2::new(0.0, 6.0)),
            Anchor::CENTER_LEFT,
            Transform::from_translation(from.extend(60.0)).with_rotation(Quat::from_rotation_z((to - from).to_angle())),
            LineFx { from, to, t0: self.now },
        ));
        self.commands.spawn((
            Text2d::new("-1000"),
            TextFont { font: self.art.stencil.clone().into(), font_size: FontSize::Px(30.0), ..default() },
            TextColor(VERMILION),
            Transform::from_translation(to.extend(61.0)),
            Visibility::Hidden,
            FloatFx { base: to, t0: impact },
        ));
    }

    fn end_turn(&mut self, label: &mut Query<&mut Text2d, With<TurnLabel>>) {
        let mine: Vec<Entity> = self.table.mine.iter().flatten().copied().chain([self.table.my_leader]).collect();
        for e in mine {
            if let Ok((mut c, mut m, _)) = self.cards.get_mut(e) {
                if c.rested {
                    c.rested = false;
                    m.go(self.now, zone_pose(c.zone, false), 0.25, Ease::Out);
                }
            }
        }
        for e in self.table.theirs.iter().copied().chain([self.table.their_leader]) {
            if let Ok((mut c, _, _)) = self.cards.get_mut(e) {
                c.power = c.base_power;
            }
        }
        self.table.selected = None;
        self.table.turn += 1;
        for mut t in label.iter_mut() {
            t.0 = format!("Turn {}: Main Phase", self.table.turn);
        }
    }

    /// Bench only: field cards go back to the hand at once.
    fn reset_hand(&mut self) {
        for slot in 0..5 {
            if let Some(e) = self.table.mine[slot].take() {
                if let Ok((mut c, _, _)) = self.cards.get_mut(e) {
                    c.zone = Zone::Hand;
                    c.rested = false;
                }
                self.commands.entity(e).remove::<Flying>();
                self.table.hand.push(e);
            }
        }
        self.table.hovered = None;
        self.table.selected = None;
        self.layout_hand(0.0);
    }
}

fn apply_intents(
    mut intents: MessageReader<Intent>,
    table: Option<ResMut<Table>>,
    art: Option<Res<Art>>,
    mut cards: CardQuery,
    mut label: Query<&mut Text2d, With<TurnLabel>>,
    mut commands: Commands,
) {
    let (Some(mut table), Some(art)) = (table, art) else { return };
    let list: Vec<Intent> = intents.read().copied().collect();
    if list.is_empty() {
        return;
    }
    let mut ctx = Ctx { now: now(), table: &mut table, cards: &mut cards, commands: &mut commands, art: &art };
    for intent in list {
        match intent {
            Intent::Hover(h) => ctx.hover(h),
            Intent::Click(e) => ctx.click(e),
            Intent::EndTurn => ctx.end_turn(&mut label),
            Intent::Deselect => ctx.table.selected = None,
            Intent::BenchHover(i) => {
                if ctx.table.hand.is_empty() || ctx.table.mine.iter().all(Option::is_some) {
                    ctx.reset_hand();
                }
                let e = ctx.table.hand[i % ctx.table.hand.len()];
                ctx.hover(Some(e));
            }
            Intent::BenchPlay => {
                if let Some(e) = ctx.table.hovered {
                    ctx.click(e);
                }
            }
            Intent::BenchAttack(i) => {
                let attacker = ctx
                    .table
                    .mine
                    .iter()
                    .flatten()
                    .copied()
                    .chain([ctx.table.my_leader])
                    .find(|&e| ctx.cards.get(e).is_ok_and(|(c, _, _)| !c.rested));
                if let Some(a) = attacker {
                    let target = ctx.table.theirs[i % 5];
                    ctx.click(a);
                    ctx.click(target);
                }
            }
        }
    }
}

// ---------------------------------------------------------------- per-frame motion

fn apply_motion(
    mut q: Query<(Entity, &mut Motion, &mut Shake, &mut Transform, Has<Flying>)>,
    mut commands: Commands,
    mut redraw: MessageWriter<RequestRedraw>,
) {
    let t = now();
    let mut busy = false;
    for (e, mut m, mut shake, mut tf, flying) in &mut q {
        if !m.live && shake.0.is_none() {
            continue;
        }
        let (mut pose, done) = m.eval(t);
        if let Some(s) = shake.0 {
            let p = ((t - s) / 0.25) as f32;
            if p >= 1.0 {
                shake.0 = None;
            } else {
                busy = true;
                if p >= 0.0 {
                    pose.pos.x += 8.0 * (p * 3.0 * TAU).sin() * (1.0 - p);
                }
            }
        }
        *tf = pose.transform();
        if done {
            m.live = false;
            if flying {
                commands.entity(e).remove::<Flying>();
            }
        } else {
            busy = true;
        }
    }
    if busy {
        redraw.write(RequestRedraw);
    }
}

fn run_fx(
    mut lines: Query<(Entity, &LineFx, &mut Sprite)>,
    mut floats: Query<(Entity, &FloatFx, &mut Transform, &mut Visibility, &mut TextColor)>,
    mut commands: Commands,
    mut redraw: MessageWriter<RequestRedraw>,
) {
    let t = now();
    let mut busy = false;
    for (e, fx, mut sprite) in &mut lines {
        let dt = (t - fx.t0) as f32;
        if dt >= 0.45 {
            commands.entity(e).despawn();
            continue;
        }
        busy = true;
        let len = fx.from.distance(fx.to) * (dt / 0.15).min(1.0);
        let alpha = if dt < 0.15 { 1.0 } else { 1.0 - (dt - 0.15) / 0.30 };
        sprite.custom_size = Some(Vec2::new(len, 6.0));
        sprite.color = VERMILION.with_alpha(alpha);
    }
    for (e, fx, mut tf, mut vis, mut color) in &mut floats {
        let dt = (t - fx.t0) as f32;
        if dt >= 0.6 {
            commands.entity(e).despawn();
            continue;
        }
        busy = true;
        if dt < 0.0 {
            continue;
        }
        let p = dt / 0.6;
        vis.set_if_neq(Visibility::Inherited);
        tf.translation.y = fx.base.y + 60.0 * ease(Ease::Out, p);
        color.0 = VERMILION.with_alpha(1.0 - p * p);
    }
    if busy {
        redraw.write(RequestRedraw);
    }
}

fn run_stress(q: Query<(&Stress, &mut Transform)>, mut redraw: MessageWriter<RequestRedraw>) {
    if q.is_empty() {
        return;
    }
    let t = now() as f32;
    for (s, mut tf) in q {
        tf.translation.x = s.c.x + s.a.x * (s.f.x * t + s.ph.x).sin();
        tf.translation.y = s.c.y + s.a.y * (s.f.y * t + s.ph.y).sin();
        tf.rotation = Quat::from_rotation_z(s.spin * t);
        tf.scale = Vec3::splat(1.0 + 0.2 * (s.pulse_f * t + s.pulse_ph).sin());
    }
    redraw.write(RequestRedraw);
}

fn sync_plates(
    cards: Query<(&Card, &Transform, Has<Flying>)>,
    mut plates: Query<(&mut Plate, &mut Transform, &mut Visibility), Without<Card>>,
    mut texts: Query<&mut Text2d>,
) {
    for (mut plate, mut tf, mut vis) in &mut plates {
        let Ok((card, ctf, flying)) = cards.get(plate.card) else { continue };
        let show = card.zone != Zone::Hand && !flying;
        vis.set_if_neq(if show { Visibility::Inherited } else { Visibility::Hidden });
        if !show {
            continue;
        }
        let foot = ctf.rotation * Vec3::new(0.0, -CARD.y * 0.5 * ctf.scale.x + 16.0, 0.0);
        let p = ctf.translation + foot;
        tf.set_if_neq(Transform::from_xyz(p.x, p.y, 15.0));
        if plate.shown != card.power {
            plate.shown = card.power;
            if let Ok(mut text) = texts.get_mut(plate.text) {
                text.0 = card.power.to_string();
            }
        }
    }
}

fn sync_highlight(
    table: Option<Res<Table>>,
    cards: Query<&Transform, With<Card>>,
    ring: Single<(&mut Transform, &mut Visibility), (With<Highlight>, Without<Card>)>,
) {
    let (mut tf, mut vis) = ring.into_inner();
    let target = table.and_then(|t| t.selected).and_then(|e| cards.get(e).ok());
    match target {
        Some(ctf) => {
            vis.set_if_neq(Visibility::Inherited);
            let mut next = *ctf;
            next.translation.z -= 0.05;
            tf.set_if_neq(next);
        }
        None => {
            vis.set_if_neq(Visibility::Hidden);
        }
    }
}

fn fit_ground(windows: Query<&Window, (With<PrimaryWindow>, Changed<Window>)>, mut ground: Query<&mut Sprite, With<Ground>>) {
    let Some(window) = windows.iter().next() else { return };
    let size = window.size().max(Vec2::new(W, H)) + Vec2::splat(8.0);
    for mut sprite in &mut ground {
        if sprite.custom_size != Some(size) {
            sprite.custom_size = Some(size);
        }
    }
}

// ---------------------------------------------------------------- frame records

fn mark_frame(mut redraw: MessageReader<RequestRedraw>, mut meta: ResMut<FrameMeta>) {
    meta.animating = redraw.read().count() > 0;
}

/// macOS stops vsync pacing for a hidden window; the report says so rather than passing such a run off as real.
fn watch_occlusion(mut events: MessageReader<WindowOccluded>) {
    for e in events.read() {
        if e.occluded {
            OCCLUDED_SEEN.store(true, Ordering::Relaxed);
            warn!("window occluded: frame pacing is not vsync-bound while hidden");
        }
    }
}

fn extract_meta(mut dst: ResMut<FrameMeta>, src: Extract<Res<FrameMeta>>) {
    *dst = **src;
}

/// Runs on the render thread right after Bevy's render_system has presented the surface.
fn record_present(meta: Res<FrameMeta>) {
    let t = Instant::now();
    FIRST_PRESENT.get_or_init(|| (t, SystemTime::now()));
    PRESENT_COUNT.fetch_add(1, Ordering::Relaxed);
    if RECORDING.load(Ordering::Relaxed) {
        PRESENTS.lock().expect("present log").push((t, meta.animating));
    }
}

// ---------------------------------------------------------------- bench and screenshot drivers

fn hash01(i: u32, salt: u32) -> f32 {
    let mut x = i.wrapping_mul(0x9E37_79B9) ^ salt.wrapping_mul(0x85EB_CA6B);
    x ^= x >> 15;
    x = x.wrapping_mul(0x2C1B_3C6D);
    x ^= x >> 12;
    (x & 0x00FF_FFFF) as f32 / 16_777_216.0
}

fn spawn_stress(commands: &mut Commands, art: &Art) {
    for i in 0..200u32 {
        let r = |salt| hash01(i, salt);
        commands.spawn((
            Sprite { image: art.faces[i as usize % art.faces.len()].clone(), custom_size: Some(Vec2::new(100.0, 140.0)), ..default() },
            Transform::from_xyz(0.0, 0.0, 100.0 + i as f32 * 0.01),
            Stress {
                c: Vec2::ZERO,
                a: Vec2::new(300.0 + 340.0 * r(1), 200.0 + 220.0 * r(2)),
                f: Vec2::new(0.4 + 1.2 * r(3), 0.4 + 1.2 * r(4)),
                ph: Vec2::new(TAU * r(5), TAU * r(6)),
                spin: (r(7) - 0.5) * 3.0,
                pulse_f: 1.0 + 3.0 * r(8),
                pulse_ph: TAU * r(9),
            },
        ));
    }
}

fn bench_driver(
    bench: Option<ResMut<Bench>>,
    art: Option<Res<Art>>,
    proxy: Res<EventLoopProxyWrapper>,
    mut intents: MessageWriter<Intent>,
    mut commands: Commands,
    window: Single<&Window, With<PrimaryWindow>>,
    monitors: Query<&Monitor, With<PrimaryMonitor>>,
    mut exit: MessageWriter<AppExit>,
) {
    let (Some(mut bench), Some(art)) = (bench, art) else { return };
    let Some(&(first, _)) = FIRST_PRESENT.get() else { return };
    if !bench.waker {
        // Stands in for the user's hand: wakes the reactive loop at each scripted moment.
        bench.waker = true;
        let proxy = (**proxy).clone();
        std::thread::spawn(move || {
            for k in 0..=51u32 {
                let due = first + Duration::from_secs_f64(5.0 + 0.5 * k as f64);
                let wait = due.saturating_duration_since(Instant::now());
                std::thread::sleep(wait);
                if proxy.send_event(WinitUserEvent::WakeUp).is_err() {
                    return;
                }
            }
        });
    }
    let t = first.elapsed().as_secs_f64();
    while bench.step < 50 && t >= 5.0 + 0.5 * bench.step as f64 {
        let cycle = (bench.step / 4) as usize;
        intents.write(match bench.step % 4 {
            0 => Intent::BenchHover(cycle),
            1 => Intent::BenchPlay,
            2 => Intent::BenchAttack(cycle),
            _ => Intent::EndTurn,
        });
        bench.step += 1;
    }
    if t >= 15.0 && !bench.stress {
        bench.stress = true;
        spawn_stress(&mut commands, &art);
    }
    if t >= 30.0 {
        let hz = monitors.iter().next().and_then(|m| m.refresh_rate_millihertz).map(|mhz| mhz as f64 / 1000.0);
        write_report(&bench.out, &window, hz);
        exit.write(AppExit::Success);
        RECORDING.store(false, Ordering::Relaxed);
        bench.step = u32::MAX;
    }
}

fn percentile(sorted: &[f64], p: f64) -> f64 {
    if sorted.is_empty() {
        return 0.0;
    }
    let rank = ((p / 100.0) * sorted.len() as f64).ceil() as usize;
    sorted[rank.clamp(1, sorted.len()) - 1]
}

fn write_report(out: &Path, window: &Window, hz: Option<f64>) {
    let (first, first_wall) = *FIRST_PRESENT.get().expect("first present");
    let display_hz = hz.unwrap_or(60.0);
    let budget = 1000.0 / display_hz * 1.5;
    let log = PRESENTS.lock().expect("present log").clone();
    let mut phases: [Vec<f64>; 3] = Default::default();
    for pair in log.windows(2) {
        let ((t0, asked), (t1, _)) = (pair[0], pair[1]);
        if !asked {
            continue;                                              // the loop was idle by design, not late
        }
        let at = t1.saturating_duration_since(first).as_secs_f64();
        let ms = (t1 - t0).as_secs_f64() * 1000.0;
        let idx = if at < 5.0 { 0 } else if at < 15.0 { 1 } else if at <= 30.0 { 2 } else { continue };
        phases[idx].push(ms);
    }
    let first_ms = process_start()
        .and_then(|s| first_wall.duration_since(s).ok())
        .map(|d| format!("{:.1}", d.as_secs_f64() * 1000.0))
        .unwrap_or_else(|| "null".into());
    let total = |v: &Vec<f64>| v.len();
    let phase_json = |v: &mut Vec<f64>| {
        v.sort_by(f64::total_cmp);
        if v.is_empty() {
            return "{\"frames\": 0, \"p50_ms\": null, \"p95_ms\": null, \"p99_ms\": null, \"max_ms\": null, \"over_budget\": 0}".to_string();
        }
        format!(
            "{{\"frames\": {}, \"p50_ms\": {:.3}, \"p95_ms\": {:.3}, \"p99_ms\": {:.3}, \"max_ms\": {:.3}, \"over_budget\": {}}}",
            total(v),
            percentile(v, 50.0),
            percentile(v, 95.0),
            percentile(v, 99.0),
            v.last().copied().unwrap_or(0.0),
            v.iter().filter(|&&ms| ms > budget).count()
        )
    };
    let frame_ms = 1000.0 / display_hz;
    let vsync_effective = [&phases[1], &phases[2]].iter().all(|v| {
        let mut s = (*v).clone();
        s.sort_by(f64::total_cmp);
        !s.is_empty() && percentile(&s, 50.0) >= 0.75 * frame_ms
    });
    if !vsync_effective {
        warn!("bench: median frame interval is under 75% of the display frame time; vsync was not pacing this run");
    }
    let [mut idle, mut interact, mut stress] = phases;
    let presents_total = log.len();
    let json = format!(
        "{{\n  \"candidate\": \"bevy\",\n  \"renderer\": \"Bevy 0.20.1 2D sprite renderer on wgpu (Metal), Fifo vsync, MSAA 4x, reactive desktop-app loop\",\n  \"display_hz\": {display_hz},\n  \"window_px\": [{}, {}],\n  \"scale\": {},\n  \"first_frame_ms\": {first_ms},\n  \"phases\": {{\n    \"idle\": {},\n    \"interact\": {},\n    \"stress\": {}\n  }},\n  \"notes\": {{\n    \"frame_source\": \"render thread timestamp right after wgpu surface present (Bevy render_system), one per presented frame\",\n    \"interval_rule\": \"an interval counts when the frame before it asked for a next frame; gaps where the reactive loop sleeps on purpose are not frames\",\n    \"display_hz_measured\": {},\n    \"presents_total\": {presents_total},\n    \"window_occluded_seen\": {},\n    \"vsync_effective\": {vsync_effective}\n  }}\n}}\n",
        window.physical_width(),
        window.physical_height(),
        window.scale_factor(),
        phase_json(&mut idle),
        phase_json(&mut interact),
        phase_json(&mut stress),
        hz.is_some(),
        OCCLUDED_SEEN.load(Ordering::Relaxed),
    );
    if let Some(dir) = out.parent() {
        let _ = std::fs::create_dir_all(dir);
    }
    std::fs::write(out, json).unwrap_or_else(|e| panic!("writing {}: {e}", out.display()));
}

fn shot_driver(
    shot: Option<ResMut<Shot>>,
    mut commands: Commands,
    mut redraw: MessageWriter<RequestRedraw>,
    mut exit: MessageWriter<AppExit>,
) {
    let Some(mut shot) = shot else { return };
    let t = now();
    redraw.write(RequestRedraw);
    match shot.taken_at {
        None if t > 1.5 => {
            commands.spawn(Screenshot::primary_window()).observe(save_to_disk(shot.path.clone()));
            shot.taken_at = Some(t);
        }
        Some(t0) if t > t0 + 1.5 => {
            info!("screenshot mode: {} frames presented", PRESENT_COUNT.load(Ordering::Relaxed));
            exit.write(AppExit::Success);
        }
        _ => {}
    }
}
