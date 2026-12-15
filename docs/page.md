# The page

The page is one file, `plugin/page/index.html`: plain HTML, CSS and
JavaScript, with no dependency and nothing loaded from the network. It
follows the light or dark setting of your system.

![A ticket PDF failed after payment. Email delivery is unverified.](images/tickets.png)

## Choosing a view

**Follow outcomes** keeps a single question or outcome above the map. A pending
question takes priority. An incoming failure stays in focus until an edit,
a matching pass or material work elsewhere at least 90 seconds later.
In the latter case the warning stays available. Reading files moves
agent markers without changing the main outcome. The info icon explains
the current view.

- **Pin** keeps a part in focus while its evidence changes. Select another
  part to move the pin. **Overview** leaves the map and folds questions.
  You can always open a pending question.
- A failed check, edit and rerun become one sequence only when the part,
  command fingerprint and check type match, and the rerun started after
  the edit. It records the order of events without assuming a cause.
  Select a step to inspect it in history.
- For repeated measurements the last 16 comparable runs form a series.
  The part, command, directory, label and unit must agree. Select a point
  to see that event. A single observation stands alone.
- Elapsed time appears after three seconds for tracked commands. Multiple
  agents get separate lanes. A missing finish ages out after ten minutes.
  A progress bar requires a reported count with a positive total.
- The page can also show changed Markdown headings, a short diff, a group
  of generated files or the connections added and removed by a plan.
  Equal-sized pictures get a draggable divider. Other pairs stay side by
  side. Use the arrow keys to move a focused divider.

The **bar chart** opens [local estimates](tools.md#rendering-and-token-cost)
and the source of the outcomes. The page requests usage data only while
that panel is open. It lists the page and server versions and, when
available, the latest observed tool and hook versions for this picture.

## What it shows

- **The list on the left**: every picture kept on this machine, the most
  recently changed first. One is shown under the name of the folder its
  session started in; the sessions started in one folder are a row each,
  told apart by their maps' titles. A session that has drawn nothing is not
  listed. The address `http://127.0.0.1:8377/#key=<key>&stage=<name>` opens one
  directly.
  - The three dots on a row, shown when you point at it, open what can be
    done with that picture. *Archive* takes it off the list, whole; if
    its session draws again, it starts a new picture.
    *Delete* removes its map, its history and its pictures from the machine,
    after asking once.
  - The row shows a queued reply or the number of parts to review.
    A waiting-choice button opens that session and goes straight to
    its first pending choice.
  - *Archive (n)*, under the list, shows the archived pictures in place of
    the sessions, each with the moment it was archived. One opens like any
    other, map and replay; nothing is answered there. Its dots offer
    *Restore*, which brings it back to the list unless a newer picture has
    its name, and *Delete*.

- **The map.** Parts are laid out in columns by what feeds what, and scaled
  to fit the width.
  - A part with a plan and no change yet is dashed, in the colour of its
    plan, with *to come*, *will change* or *will go* in its corner.
  - When a change lands on it, it becomes solid and says *new*, *changed* or
    *gone*.
  - While an agent works on it, it is outlined and pulses, its corner says
    what the agent does (`Edit tax.py`, `Bash tests`), and a
    chip with the agent's name sits above its corner, in the agent's colour:
    purple for the session, one colour of eight for each agent it started,
    in the order they started; the part's outline pulses in the same
    colour. An agent is called by its kind, with a
    number once the session has started a second of that kind
    (`Explore 1`, `Explore 2`), in the order they first did something; a
    file's row in the panel names it the same way. Chips on one part share
    its width, their names cut in the middle with the number kept. Calls an
    agent makes together light all their parts. The chip glides to the next
    part the agent works on, fades while the agent works on nothing the map
    has. When the agent ends, its chip stays on the last part it was at
    with a ✓, outlined in its colour, and fades over eight seconds. A session's journal from before 0.8.6 has no focus: there
    a part pulses for a minute and a half after a change instead.
  - Each part is a card that shows one proof, the one that says most at a
    glance: a test that fails, else the result the agent showed (what comes
    out, a number, a chart, the picture), else the lines that changed, else
    a test that passes. Before anything happens on it, its note says what is
    planned. Its mark says where it stands: dashed to come, filled done, a
    tick when its last check passed after its last change, red when it
    fails, pulsing while an agent is at it.
  - The cards are arranged by the shape of the work: as a map with its
    links when parts feed each other, as a board (to come, doing, done) when
    they are independent pieces, as a story of findings when the agent says
    the work is an investigation. The agent picks it with `show`; without
    it, a map when parts link and a board when they do not. Cards glide to
    their new place as the work moves on.
  - A part that a choice is about says *your choice*.
- **Maps in the session list.** A change in the top-level title starts a
  new map. When a session has multiple maps, its **Live** row shows the
  number of earlier maps. Click the row to unfold them, newest first.
  On narrow screens the titles scroll horizontally. Opening the list
  keeps live updates running and leaves the replay bar closed.
  Select an earlier map to see its last event before the next map began.
  Use the clock beside the title to replay events from that point.
  **Back to live** or Escape restores the live pin and zoom and folds the list.
- **Zoom and pan.** Ctrl or ⌘ with the wheel, or a pinch, zooms about the
  pointer from 30% to 300%. Drag to pan. The buttons below the map, or
  `+`, `-` and `0`, zoom in, out and back to fit. Double-click a part with a
  map of its own or select *Open its map*. With the wheel over the part,
  zooming in to 220% also opens it. Zooming out to 50% returns to the
  parent map. The title and the browser’s Back button return to the
  parent map. A live link can name an inner map with `&inside=<part>`.
- **Follow the agent.** The arrow below the map or `F` toggles automatic
  movement to the active part. A manual pan, zoom or scroll pauses it.
  This setting is independent of the result pinned above the map.
  When the map extends beyond its frame, a miniature shows the visible
  area and each agent’s position. Click or drag there to move the view.
- **Before and Now.** Shown when the map has plans. *Before* draws the thing
  as it was: without the new parts, with the links of `to_before`. *Now*
  draws it as it is becoming.
- **Since you last looked.** The bookmark in History marks the current
  event as reviewed in this browser. The session list then counts parts
  with newer edits, measurements, results or changed check outcomes.
  Select a part in History to jump to its latest change. Use the bookmark
  at the same event to clear it. A replacement journal starts a new review.
- **Decisions** appear above the map, one expanded at a time. The page
  starts with the recommendation and its reason. *Agent’s leaning* means
  the agent proceeds with that option. *Waiting for you here* means the
  tool is waiting. After its timeout the agent can work on other things.
  A *sketch* marks an example the agent has not built or run.
  - Pick a label to preview the outcome. Its proposed map changes appear
    dashed and the surrounding parts stay visible. The map wraps on narrow
    screens. Tables highlight cells that differ, and snippets highlight
    lines unique to some options. *Choose* submits the displayed option.
  - *Send* queues words and folds the question. Queued replies stay
    visible. After three minutes without a session heartbeat the page
    suggests resuming that session in chat to deliver them. When the tool
    or hook picks up your words, the question moves to *Recent decisions*
    with the status *With agent*. *Reopen* there brings back the options
    and your messages. A new human chat turn can move one waiting question
    to *Discussing in chat*. *Dismiss* puts it away without answering.
    Both can be reopened. Completed, withdrawn and superseded decisions
    appear under recent decisions.
  - When supported, *Speak* uses the app’s voice bridge or the browser’s
    on-device recognition for its current language. A browser may offer a
    speech pack download before requesting microphone access. Review or
    edit the draft and press *Send*. The page has no cloud speech fallback.
    Typing is always available.
  - The browser keeps drafts, unconfirmed submissions and review points
    in local storage when available. They survive a reload. Clear site
    data for the page to remove them. *Retry reply* uses the same request
    ID so the server can recognize a previously saved reply.
- **A part’s panel** opens below the map. A separate part window uses
  the same evidence rules. It shows the part’s name, note and files,
  plus any result that is not already above the map.
  - *Earlier results* opens older outcomes, including results made stale
    by an edit.
  - its test, build and lint results, with captured output and a tool
    label when available. A later edit on the same part marks the evidence
    as stale. If the hook recorded when the command started, edits during
    the run also mark it as stale;
  - its changed files, each with its lines added and removed and who changed
    it. A click on a file opens the code, removed lines struck through and
    added lines in green. A file a command changed shows the lines it put
    in; a picture, or a long file, shows no count; a file removed says
    *gone*;
  - *Open its own map*, when an agent drew one inside the part.
- **Changed, on no part of the map**: files the agent changed that the map
  does not cover yet.
- **Test results, on no part of the map**: results the agent got before it
  drew a map, or after the part it was at was taken off.
- **History** opens with the clock icon beside the title. The bottom bar
  appears only while inspecting the journal. Use the event menu to jump
  to a nearby event, or drag the slider across the entire journal.
  Green and red ticks mark passing and failing checks. Purple marks a
  result. Step one event at a time with the previous and next buttons.
  Play starts from the beginning at the last event and resumes from any
  other position. Playback groups bursts of four or more command writes.
  You can step through individual writes. Pause holds your place while new work arrives.
  The broadcast icon, close icon and Escape dismiss history. The latest
  view restores open choices and their drafts. Closing history in an
  archived session shows its last state.
- The browser tab shows the page version and session title. The version
  beside the page title identifies the server. A warning offers
  a reload when the tab and server versions differ. Relaunch an agent
  that still has older tools. You can keep your pictures.

The browser asks for new journal lines on a held request of up to 20
seconds. Session lists and questions refresh separately. Failed reads
retry with bounded delays. A brief interruption leaves the last map and
draft in place. When a journal is replaced, its generation changes and
the page starts again at byte zero. A changed key requires a new trusted
address or a key supplied by the app.

## One window's worth

An app can show the page in windows of its own (see [in an app](#in-an-app)).
With `view` after the `#`, the page draws one of them, larger: text at least 16
pixels, labels 14, everything you pick at least 48 by 48, and no list on the left
or bar at the bottom.

- `view=map`: the map of the session in focus, with *Before* and *Now*, and the
  sessions as tiles along the bottom, in the order they began, each with its
  folder, its map's title and one word for its state: *needs you*, *tests
  failing*, *working* or *quiet*. A tile brings its session into focus.
  Sessions that had ended when the page opened share one tile; one that ends
  while it is open is dimmed where it is, so no tile moves under your hand; one
  with an open question or queued reply stays visible. Resuming a folded
  session reveals it. *Archive all* covers only sessions still folded.
  The server checks again for activity and pending replies before moving
  each one. The map fits the window down to 60% scale. **Open its map**
  stays at least 48 by 48 CSS pixels as the map shrinks.
  Drag to pan. Pinch, use Ctrl or ⌘ with the wheel, or press **+** and
  **−** to zoom up to 3×. Tap the percentage or press **0** to fit.
  The crosshair centers and enlarges the selected part or the agent’s
  active part. Inspecting a part, panning or zooming pauses automatic
  movement while live updates continue. Use the arrow or **F** to resume.
  **Open its map** opens a part’s inner map. Back or Escape restores the
  parent view. Zooming alone keeps you on the current map.
- `view=part&stage=<name>&part=<id>`, with `&inside=<id>` for a part of a map
  inside a part: that part's panel, with *Close*.
- `view=choice&stage=<name>`: the session's open choices. An option is selected
  only by picking it, never by pointing at it; picking it again clears it, and
  *Choose* shows on the selected option only.

Without `view` the page is as above.

## The server behind it

`plugin/tools/aiviz_page.py` serves the page with Python's standard library.

- The agent's server starts it and keeps it for as long as a session runs.
  With several sessions open, on Linux each of them serves on the same
  port, which the system lets only one user's processes share; elsewhere
  one serves and the others stand by, taking over when it ends.
- After an update, sessions with the version from before may still run.
  On Linux each server says its version, and every few seconds looks at who else
  answers on the port: one that finds a newer version there stops serving
  and stands by, so within seconds the page comes from the newest version
  only. The key stays the same through it.
- `python3 plugin/tools/aiviz_page.py` prints the page's address. When a
  session is serving the page it prints and ends; with no session open it
  serves the page itself until stopped.
- **It opens by itself**, once a session, when the session draws its first
  map: there is something to look at from then on. It does not when a page
  is open already, in any tab: a page that asks for news with the key is
  noted for every session, and one that asked in the last minute and a half
  counts as open (a tab out of sight asks about once a minute). It does not
  either when `AIVIZ_OPEN` is `0`, in a session reached over SSH, or on a
  machine with no desktop. A page you closed is not opened again by the
  same session.
- **It opens again when your open page loses its key.** When every session
  that serves ends at once and others start, as after an update of the
  plugin, the port was let go for a moment and the key is new: the page you
  had open says so and lists no session, since the server would refuse
  whatever is asked from it. The server that starts then opens the page
  with the new key, two seconds later, once however many sessions start
  together, and only if a page was open. The same settings keep it from
  opening.
- **What your browser is handed** is the file `open.html` of the live
  folder, not the address: a command's arguments can be seen by the
  machine's other users for a moment, and the address carries the key. The
  file is yours only; it sends the browser on to the page's address. It is
  written again whenever the page is served, so a bookmark of it keeps
  leading to the page after the key has changed.
- It listens on `127.0.0.1` only, on port 8377 or `AIVIZ_PORT`.

| Request | Answer |
| --- | --- |
| `GET /` | The page. It holds no data. With `?nonce=<text>`, its answer carries `X-Aiviz-Page-Proof`: a proof, made with the key, of that text and of the page's own bytes, by which an app that loads the page checks it came from this server, unchanged. |
| `GET /api/proof?nonce=<text>` | A proof that this server knows the key, which does not reveal it. |
| `GET /api/stages` | The pictures that have a journal: name, title, when last changed. |
| `GET /api/now?since=<token>&wait=<seconds>` | Every session at once, for a page or an app that follows several: each one's title, when it began and last changed, whether it has ended, its choices, its latest test, build and lint results, who wrote last, and its state; which session to look at first (`look`); the server's clock (`now`); and a `token` that changes whenever any of it does. With `since` and `wait` (at most 25), held until the token differs from `since` or the wait ends. |
| `GET /api/now?updates=1` | Active sessions and pending choices, with each journal's review cursor and the last material changes per part. |
| `GET /api/<name>/journal?from=<byte>&wait=<seconds>&generation=<id>` | Complete lines, the next byte, the journal generation, the journal ID (`id`), and the server clock in milliseconds (`now`). Pass the previous generation to detect replacement even when the new journal is longer. A reset returns `next: 0`. With `wait` (at most 25), held until there is a new line or the wait ends. |
| `GET /api/<name>/journal?from=<byte>&batch=1` | Read complete lines in chunks of about 512 KiB. While `more` is true, request the next byte immediately with the returned generation. |
| `GET /api/<name>/usage` | Registration reference, per-tool and hook counts, recent call estimates and versions. |
| `GET /api/<name>/asks` | Open and queued choices. `?receipts=1` includes up to five recent completed choices. |
| `POST /api/<name>/answer` | `{"id","choice"}`, `{"id","says"}` (up to 2,000 characters), or `{"id","action"}` with `dismiss` or `reopen`. Reuse the same optional `request` ID on retry. |
| `GET /kept/<name>/<file>` | A picture a result or an option shows. |
| `POST /api/<name>/archive` | Moves the picture to the archive. With `{"ifEnded":true}`, returns 409 if active, awaiting a choice or carrying a pending reply. |
| `POST /api/<name>/delete` | Removes the picture for good. |
| `GET /api/archive` | The archived pictures, as `/api/stages` gives the others. |
| `GET /api/archive/<name>/journal`, `GET /kept/archive/<name>/<file>` | An archived picture, read as the others are. |
| `POST /api/archive/<name>/restore` | Brings it back; 409 when a picture has its name by now. |
| `POST /api/archive/<name>/delete` | Removes it for good. |

Every request but the first two must carry the key in the `X-Aiviz-Key`
header. Without it the answer is 403. The key is never part of a request's
address.

A request that also carries `X-Aiviz-Client: app` comes from an app that
shows the page: it does not count as a page open on this machine, so the page still
opens here by itself as before.

The choices in `/api/now` include `needsReply` and can report a `status`
such as `chat` or `dismissed`. A message can have `reply` set to `queued`
or `received`. These states remove urgency without approving an option.
`answered` stays null until *Choose*. The summary omits message text.
The [decision lifecycle](stage.md#choices) describes delivery and receipts.

## In an app

An app can show the page in windows of its own, on this machine or on a
device bridged to it: over USB, `adb reverse` makes this machine's port the
device's own `127.0.0.1:8377`. The app gets the page's key from a program it
trusts on this machine, never from an address, and gives it only to a server
that has just proved it knows it (`GET /api/proof`).

### The bridge to an app

An app shows the page in its own web views, one per window, with `view` set
(see [one window's worth](#one-windows-worth)). It adds a JavaScript object
`AivizApp` before the page runs. The page then asks for nothing until the app
starts it, takes its key only from the app, never from its address, marks
every request with `X-Aiviz-Client: app`, and uses short reads. The app
normally supplies change notifications. A failed read triggers retries
even if no further notifications arrive. When the app supplies a new key
the view can recover in place.

The page calls, when the app offers them:

| Call | When |
| --- | --- |
| `AivizApp.ready(view, bridge)` | Once, when the page can be started; `bridge` is the version of this interface the page speaks, now `1`. |
| `AivizApp.focus(stage)` | A tile is picked. |
| `AivizApp.part(stage, inside, part)` | A part of the map is picked: the app shows it in a window of its own. |
| `AivizApp.closePart()` | The same part is picked again, or *Close* in the part's window. |
| `AivizApp.preview(stage, ask, option, parts)` | An option is selected (`option` null when cleared); `parts` is its parts as JSON. |
| `AivizApp.listen(ask)` | *Speak* by a choice's box. |

The app calls:

| Call | What it does |
| --- | --- |
| `aiviz.start({key, port, view, stage, part, inside})` | Starts the page. |
| `aiviz.rekey(key)` | A new key, with no reload: what is typed, the focus and the open part stay. |
| `aiviz.changed(token, now)` | Something changed (`token` and `now` from `/api/now`): the page reads what it shows again. |
| `aiviz.preview(stage, ask, option, parts)` | The map goes to Now and draws what the option changes (`option` null clears it). |
| `aiviz.say(ask, text)` | Puts spoken words in that choice's box; dropped once the choice is closed. |

This interface only grows: names are not taken away or given another
meaning. A view that needs a call the app does not offer says to update the
app.

### Map navigation in an app

Use `typeof window.aiviz?.navigate === 'function'` to detect support. The
existing bridge version stays at `1`. The map works on its own, so an app
can forward just the gestures it handles. Send each gesture once. For
example, if the web view already receives the pinch, let it handle zoom.

```js
const map = window.aiviz?.navigation?.()
if (map) {
  // Zoom toward a point a quarter of the way across the visible map.
  window.aiviz.navigate({
    action: 'zoom', factor: 1.25, x: 0.25, y: 0.5,
    stage: map.stage, inside: map.inside
  })
}
```

`aiviz.navigate(command)` accepts an object or its JSON string. It returns
`true` for a handled command. Invalid commands, unavailable targets and
commands outside a ready map return `false`. Include `stage` and `inside`
to reject a delayed gesture after the viewer changes maps.

| Action | Arguments and effect |
| --- | --- |
| `in`, `out` | Multiply zoom by 1.25 or its inverse. |
| `zoom` | Multiply by a positive `factor`, clamped to 1–3 times fit. All three zoom commands accept a normalized anchor `x`, `y` from 0 to 1. The origin is the top left of the map viewport. Both default to 0.5. |
| `pan` | Move the content by `dx`, `dy` in CSS pixels. Positive values move right and down. The page limits travel to keep the map in reach. |
| `fit` | Restore the original scale and position. |
| `focus` | Center and enlarge `part` by ID. Defaults to the selected part, then the active one. Leaves the detail window alone. |
| `follow` | Set `enabled` to a boolean, or omit it to toggle. Resuming brings the active part into view. |
| `enter`, `back` | Open the inner map of `part` (same default as focus), or return to the parent at its previous zoom and position. |

`aiviz.navigation()` returns `null` until a map is ready. Otherwise it
returns `stage`, `inside` (empty at the top level), `selected`, `active`,
`following`, `zoom`, pan offsets `x` and `y`, and the viewport rectangle
`left`, `top`, `width`, `height` in CSS pixels relative to the web view.
For a pointer at client coordinates, use `(clientX - map.left) / map.width`
and `(clientY - map.top) / map.height` as the zoom anchor. An app can
provide `AivizApp.navigation(json)` to receive that same state as JSON
when it changes, at most once per frame. The callback is optional.


## Who can reach it

You, on this machine.

- **The key.** A random key is kept in the folder of pictures
  (`~/.aiviz/live/.key`, readable by your user only). Another user of the
  machine can reach the port, and reads nothing without the key.
- **Where the key travels.** It is in the page's address after the `#`,
  the part of an address a browser keeps to itself, so opening the address
  sends the key to nobody. Before each round of requests the page asks the
  server to prove it knows the key, with a question that does not reveal
  it, and sends the key only after a right answer. A program that sits on
  the port while no session serves the page is given nothing by a page
  left open. Pictures are fetched the same way, after the same proof.
- **How long the key lasts.** For as long as the port is held without a
  break, and no longer. A server that finds the port free starts with a new
  key, so a key that an address kept from before, or a page left open,
  could have handed to a program on the port meanwhile opens nothing. On
  Linux a server takes the port first and asks who serves on it after, so
  there is no moment in between for another program to slip into: a
  session that starts while another serves joins it on the port and the
  key goes on until the last session ends. Elsewhere a port has one holder,
  so to have it is the proof that nobody else serves, and nothing is asked:
  the session that takes over has a new key, and an open page asks for the
  new address.
- **The folder.** `~/.aiviz/live/` is opened to your user only, since the
  journals in it hold code.
- **This machine only.** The server binds to `127.0.0.1`. It also refuses a
  request whose `Host` is not `127.0.0.1` or `localhost` at its own port
  (what a request sent through another name for this address would carry),
  a request whose `Origin` is another site (what a script on a web page you
  have open would send), and an answer that is not sent as
  `application/json`.
- **Another program on the port.** A session that finds the port taken does
  not assume the page is there. It asks whoever holds the port to prove it
  knows the key, with a question that does not reveal the key. If the proof
  fails, the session gives you no address and tells you to set
  `AIVIZ_PORT`, instead of sending you to a stranger.
- **Names.** Names in addresses are checked against a plain pattern
  (letters, digits, `.`, `-`, `~`, `_`), so a request cannot reach outside
  the folder of pictures.
- **Pictures.** The only files the page serves besides itself are the
  pictures the agent attached, and the agent can attach only real image
  files ([the tools](tools.md#results)).

- **A bridged device.** Over `adb reverse` a device reaches this machine's
  port as its own: any app on it can. An app that shows the page asks
  nothing before it is handed the key, and the page's proof and the key work
  there as here.

To look from another device, forward the port yourself, for instance with
`ssh -L 8377:127.0.0.1:8377 <this machine>`, and open the same address
there. Do not put the server on a network as it is: the key travels in
plain HTTP.
