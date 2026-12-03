# CLAUDE.md

Guidance for Claude (and humans) working on **LockIn**, a macOS Pomodoro focus timer for
students. Read this before changing code. The README is the user-facing feature list; this file is
the engineering contract: how the code is organised, the behaviours the user has asked for and
relies on, and the traps that have already bitten this project once.

---

## 1. What the app is

A native **SwiftUI + SwiftData** macOS app (macOS 14+, Xcode 16+). It is a single-user, local-first
study timer modelled on the flow of the Session app (intention → focus → reflection → break), with
a loud **neo-brutalist** look: cream dot-grid paper, thick black borders, hard offset shadows,
coral / yellow / lavender slabs.

Core ideas:

- **Subjects** are what you focus on: classes, side projects, or "other". Each has a name, any emoji
  as its icon, a colour, a free-text **category** (e.g. "Math") and an optional weekly goal.
- **Focus sessions** ("blocks") are the unit of tracked time. They come from the timer, or are typed
  in or corrected by hand.
- **Stats** roll blocks up by day / week / month, by subject and by category.
- Optional integrations: **Google Tasks** (OAuth, user-supplied client) and **Apple Calendar**
  logging via EventKit (the bridge to Notion Calendar).

The owner is a student who uses it daily. Treat correctness of tracked time as the top priority:
losing or mis-attributing focus time is the worst bug this app can have.

---

## 2. Repository layout

```
LockIn.xcodeproj/            Hand-written project file. Uses Xcode 16 synchronized folders
                             (PBXFileSystemSynchronizedRootGroup): every file under LockIn/ is in
                             the target automatically. Do NOT add per-file entries.
LockIn/
  LockInApp.swift            @main. ModelContainer, TimerEngine, main WindowGroup ("main"),
                             MenuBarExtra, Settings scene, Timer menu commands + shortcuts.
  Info.plist                 Only extra keys (calendar usage strings). GENERATE_INFOPLIST_FILE=YES.
  LockIn.entitlements        Sandbox + network client/server (OAuth loopback) + calendars.
  Assets.xcassets/           AppIcon (generated, see §9) and AccentColor (coral).
  Theme/
    Theme.swift              Design system: Ink palette, TypeStyle fonts, DotGrid, PaperBackground,
                             brutalCard modifier, BrutalButtonStyle, BrutalIconButtonStyle, Tag,
                             SectionTitle, MarqueeBar, BrutalProgressBar, Fmt formatters.
    Marquee.swift            Quotes + jokes for the top banner, daily-seeded shuffle.
  Models/
    Models.swift             SwiftData @Model classes Subject and FocusSession, SubjectKind,
                             SubjectCategory suggestions, SeedData (first-launch subjects).
    Stats.swift              Pure functions over [FocusSession]: ranges, totals, bySubject,
                             byCategory, chart buckets, streaks, navigation helpers, labels.
  Engine/
    TimerEngine.swift        The timer state machine and session logging. Also SoundPlayer and
                             Notifier (UserNotifications).
    AppSettings.swift        UserDefaults-backed @Observable settings singleton.
  Views/
    ContentView.swift        Shell: marquee, nav bar, screen switch. Defines `Screen` and the
                             `.lockInShowScreen` notification used for cross-screen navigation.
    TimerView.swift          Focus screen: clock slab, controls, intention, subject picker, Today
                             card (editable block list), DayTimelineCard. Also SubjectChip and
                             FlowLayout (shared).
    DayTimeline.swift        24h horizontal scrolling timeline + week strip.
    ReflectionSheet.swift    Post-block sheet: subject, start/end, rating, notes.
    SessionEditor.swift      Create / edit / delete a block by hand.
    LogView.swift            Every block grouped by day; SessionRow.
    StatsView.swift          Navigator, tiles, Swift Charts bar chart, category/subject
                             breakdowns, recent blocks. StatTile.
    SubjectsView.swift       Subject list, SubjectRow, SubjectEditor.
    TasksView.swift          Google Tasks UI + setup instructions; TaskRow.
    SettingsView.swift       Settings screen; BrutalStepper, BrutalToggle (shared controls).
    MenuBarView.swift        Compact menu-bar panel.
  Integrations/
    GoogleTasks.swift        OAuth 2.0 installed-app flow (PKCE + NWListener loopback on
                             127.0.0.1), token refresh, Tasks REST calls.
    CalendarLogger.swift     EventKit writer for finished blocks.
    Keychain.swift           Data-protection keychain wrapper (see §8).
scripts/
  make_icon.py               Renders the app icon set with Pillow.
  swift_syntax_check.py      tree-sitter parse check for environments without Swift (§3).
docs/icon-preview.png        Icon preview written by make_icon.py.
```

---

## 3. Building and verifying

**On a Mac (the only real build):** open `LockIn.xcodeproj`, scheme `LockIn`, destination My Mac,
pick a signing team under Signing & Capabilities (a real team, not "Sign to Run Locally"; see §8),
then ⌘R. There are no third-party dependencies and no package manager.

**In a Linux cloud container (where Claude usually runs):** there is no Swift toolchain, and
swift.org downloads have been blocked by the network proxy. You cannot compile. Do this instead:

```bash
pip install tree-sitter tree-sitter-swift
python3 scripts/swift_syntax_check.py $(find LockIn -name '*.swift')
```

Every file must print `ok`. This catches syntax errors only: it does not type-check, resolve
symbols, or know SwiftUI. So after any change, also re-read the diff for:

- symbols that exist (grep for them) and correct argument labels;
- `@Observable` / `@MainActor` isolation (closures inside `Task {}` on a `@MainActor` class use
  explicit `self.`);
- SwiftUI view-builder rules (no `func` declarations inside a `ViewBuilder`; use a `let` closure);
- `onChange(of:)` uses the two-parameter form `{ old, new in }` (macOS 14 API).

Be honest in the final message that the change is syntax-checked but not compiled, and name the
riskiest new API usage so the user knows where to look if Xcode complains.

There are no unit tests yet. `Stats` and `SessionEditor.parseMinutes` are pure and are the natural
first candidates if tests are added.

---

## 4. Data model (SwiftData)

`Subject`
- `name`, `emoji` (any single grapheme the user types), `colorHex` (no `#`), `kindRaw`
  (`SubjectKind`: Class / Project / Other), `category` (free text, `""` = uncategorised),
  `weeklyGoalMinutes` (0 = none), `isArchived`, `sortOrder`, `createdAt`.
- `sessions` relationship, delete rule `.nullify`: deleting a subject keeps its time as
  "Unassigned". Never cascade-delete sessions.
- `categoryOrNone` normalises empty categories to `SubjectCategory.none` ("Uncategorized").
- There is deliberately **no short code** field. The user asked for it to be removed; do not bring
  it back.

`FocusSession`
- `startedAt`, `endedAt`, `focusedSeconds` (pauses excluded, the number that counts in stats),
  `plannedSeconds`, `intention`, `completed`, `focusRating` (0 = unrated, 1–5), `reflection`,
  `isManual` (typed in by hand), `wasEdited` (changed after the fact), `subject?`.
- `focusedSeconds` can be less than `endedAt - startedAt` (paused time inside the block). The
  editors show the difference.

**Migration rule.** The store is opened with a plain `ModelConfiguration("LockIn")` and relies on
SwiftData lightweight migration. When adding a stored property, **give it a default value at the
declaration** (`var isManual: Bool = false`) so existing stores migrate. Renaming or removing stored
properties breaks existing users' data; avoid it, or add a proper `VersionedSchema` +
`SchemaMigrationPlan` first. The user runs this daily with real history.

`SeedData.seedIfNeeded` inserts four starter subjects only when the store has zero subjects.

---

## 5. Timer engine semantics (TimerEngine.swift)

The engine is **wall-clock based**: it stores `endDate` / `segmentStart` and derives `remaining`
on each 0.25 s tick, so it stays correct across sleep and UI stalls. Pauses accumulate into
`accumulatedSeconds`.

Behaviours the user explicitly asked for (do not regress):

1. **A focus block never ends by itself.** When the countdown hits zero, `targetReached()` sets
   `overtime = true`, chimes, and notifies. The clock then shows a **stopwatch** of total focused
   time (`clockText` switches to `elapsed`). The block ends only when the user presses
   Finish (`skip()`), which logs it as `completed = overtime`.
2. Pressing **+5 during overtime** turns the block back into a countdown of 5 minutes from now.
3. **Breaks do end automatically** and return to the focus phase (`autoStartFocus` decides whether
   the next focus block starts on its own).
4. Blocks shorter than **60 s** are discarded, not logged.
5. After a block is logged the **intention field is cleared** (`intention = ""`).
6. If reflection is enabled, the logged session is put in `pendingReflection`, which presents
   `ReflectionSheet` from `TimerView`.
7. `reset()` discards the current phase without logging. `skip()` before overtime logs an
   incomplete block (if ≥ 60 s).
8. Long break every `sessionsBeforeLongBreak` completed blocks; `cyclePosition` resets after it.

`activeFocusStart` exposes the running block's start so the timeline can draw it live.
`menuBarTitle` prefixes ⏱ for overtime, ☕ for breaks, ⏸ when paused.

Keyboard: ⌘↩ start/pause, ⌘K skip/finish, ⌘R reset, ⌘= / ⌘- ±5 min (Timer menu), and bare Space
on the Focus screen. Do not use ⌘Space (Spotlight).

---

## 6. Time-editing rules (SessionEditor + ReflectionSheet)

The user was specific about this; keep both editors consistent with it:

- **Changing the start** changes only the start. The end stays; focused time = end − start.
- **Changing the end** changes only the end. The start stays; focused time = end − start.
- **Changing the focused time** (typed field) moves the **end** to start + focused; the start stays.
- Focused time is a **free-text field**, not a stepper with 5-minute steps. `parseMinutes` accepts
  `40`, `1:30`, `1h 30m`, `1.5h`, `45m`. Quick-pick buttons (25/45/60/90/120) are a convenience.
- Guards: a start pushed past the end snaps to end − 1 min; an end before the start snaps to
  start + 1 min. Saved `focusedSeconds` is clamped to the span (minimum 60 s).
- `SessionEditor` uses a `syncing` flag so one programmatic change does not trigger the other
  `onChange` handlers. Preserve that pattern if you add fields.

`ReflectionSheet` shows subject chips and start/end pickers. Until the user touches a time,
focused time stays the timer's real count (pause-aware); once touched, it becomes end − start.
Subject and time corrections are saved even on **Skip**; rating and notes only on **Save**.

Every block is editable from: the Today card on the Focus screen, the day timeline, the Log tab,
and Recent blocks in Stats. New blocks can be logged from the Focus Today card (+), the Log tab and
the Stats header. Manually created blocks set `isManual = true`; edits set `wasEdited = true`.

---

## 7. Screens and UI behaviours worth knowing

- **Navigation** is a `Screen` enum switched in `ContentView`. To jump screens from anywhere, post
  `NotificationCenter.default.post(name: .lockInShowScreen, object: Screen.x.rawValue)`.
- **Marquee banner** (top strip) mixes `Marquee.lineup()` (quotes + jokes, shuffled once per day
  with a seeded generator) with live stats. Toggle: `AppSettings.showMarquee`.
- **Day timeline** (bottom of Focus): always 0:00–24:00 at a fixed `hourWidth` (110 pt) inside a
  horizontal `ScrollView`. On appear and on day change it scrolls so **the current time is
  centred** (past days: first block, else midday). Overlapping blocks are packed into lanes. The
  week strip above it selects the day; future days are disabled.
- **Stats** has an `anchor` date plus a `range` (Day / Week / Month). The navigator steps by the
  range, the date picker jumps, and **clicking a bar in Week/Month view switches to Day view for
  that date** (`chartOverlay` + `proxy.value(atX:)`). The three period tiles follow the anchor
  (e.g. "Yesterday", "Week of Oct 13", "September 2026"); the tile for the active range is yellow.
  Streak is all-time.
- **Categories** roll up in Stats via `Stats.byCategory`; category colours come from
  `Stats.categoryColors` (alphabetical over categories in use, mapped onto the fixed palette;
  Uncategorized is grey).

---

## 8. Integrations

**Google Tasks** (`GoogleTasks.swift`)
- User supplies their own **Desktop OAuth client** (ID in `AppSettings.googleClientID`, secret in
  the Keychain). Flow: PKCE + `state`, browser opened with `NSWorkspace`, redirect caught by
  `LoopbackListener` (an `NWListener` on 127.0.0.1, random port), code exchanged at
  `oauth2.googleapis.com/token`. Scope `https://www.googleapis.com/auth/tasks`.
- Tokens: `google.access`, `google.refresh`, `google.expiry` in the Keychain. Access tokens are
  refreshed 60 s before expiry; a 401 drops the cached access token.
- Requires the `network.client` and `network.server` sandbox entitlements. Do not remove them.
- Never hard-code a client ID or secret, and never log tokens.

**Calendar** (`CalendarLogger.swift`): one-way write of finished blocks to the chosen EventKit
calendar (`requestFullAccessToEvents`, macOS 14). Notion Calendar has no public write API; it
reads Apple / Google calendars, which is why this exists. The Notion/Google connectors available to
Claude in some sessions are for Claude's own use, not something the app can call.

**Keychain** (`Keychain.swift`) uses `kSecUseDataProtectionKeychain = true`. This is deliberate: the
legacy login keychain ACLs items to the exact code signature, which made every rebuild prompt for
the keychain password. Keep the data-protection flag on every query. Stable signing (a real team)
is required for it to work across builds.

---

## 9. Design system rules

Use the primitives in `Theme.swift` instead of styling ad hoc:

- Colours: `Ink.*` only. `Ink.subjectPalette` is the fixed categorical order for subjects and
  categories; assign in order, never generate new hues. Text uses `Ink.black` / `Ink.muted`, never
  a subject colour.
- Fonts: `TypeStyle.display/heading/label/body/mono`. (It is not named `Type`: that collides with
  Swift's `.Type` metatype syntax.) Labels are uppercase with tracking.
- Surfaces: `.brutalCard(fill, border:, shadow:, rotation:)`; slight rotations (±1–2°) on hero
  elements only. Backgrounds: `PaperBackground()`.
- Buttons: `BrutalButtonStyle` / `BrutalIconButtonStyle`. Chips and tags: `Tag`, `SubjectChip`.
  Section headers: `SectionTitle`. Progress: `BrutalProgressBar`. Wrapping rows: `FlowLayout`.
- The app forces light mode (`.preferredColorScheme(.light)`) on every window and sheet. Keep that
  on new sheets.

**App icon:** `python3 scripts/make_icon.py` (needs Pillow) regenerates every size in
`AppIcon.appiconset` and `docs/icon-preview.png`. Edit the script, never the PNGs.

---

## 10. Known SwiftUI traps in this codebase (all hit once already)

1. **Clickable area.** A plain-style `Button` only hits its opaque content, so clicks on padding
   miss. Put `.contentShape(Rectangle())` on the label (inside the `Button`), and in custom
   `ButtonStyle`s apply it before the press `offset`.
2. **Intrinsic width blow-ups.** A very wide child (the marquee text, measured with `.fixedSize()`)
   propagates its width up the stack and stretches the whole window. Anything wider than its
   container must live in an `.overlay` / `.background` of a fixed-size host, then `.clipped()`.
3. **`scrollTo` and `offset`.** `ScrollViewProxy.scrollTo` uses layout frames; `.offset` only moves
   drawing. A scroll target positioned with `offset` stays at x = 0. Position targets with real
   layout (a leading spacer, as in `DayTimeline`), and call `scrollTo` again after a short delay on
   first appearance.
4. **Hard-coded "now".** Any stat or label in a navigable view must derive from the selected
   anchor, not `Date()`. The Stats tiles were wrong for this reason.
5. **Feedback loops between linked fields.** Use a guard flag (`syncing`) when one `onChange`
   writes to another observed field.

---

## 11. Working conventions

- **Branch:** develop on the branch the session assigns (currently `claude/lucid-cori-5u5w4l`) and
  push with `git push -u origin <branch>`. Do not open a pull request unless asked.
- **Commits:** imperative subject line, body explaining what changed and why (user-visible effect
  first). Follow the session's attribution instructions for trailers.
- **README:** update the Features list whenever user-visible behaviour changes. Keep this file
  current when architecture, rules in §5–§6, or traps in §10 change.
- **Scope:** do what the user asked, fully. They give compact multi-part requests; handle every part
  and report each one. If something cannot be verified (always true for compile success here), say
  so first.
- **Product direction under discussion:** an Android companion app with sync. The recommended plan
  was Firebase Auth + Firestore, a Kotlin/Compose Android app, and a sync layer on the Mac
  (stable UUIDs, `updatedAt`, soft deletes, last-write-wins per record). Nothing is built yet; if
  you start on it, add those model fields first, with defaults (§4).
