# The page

The page is one file, `plugin/page/index.html`: plain HTML, CSS and
JavaScript, with no dependency and nothing loaded from the network. It
follows the light or dark setting of your system.

![A part opened, with its changed code](images/code.png)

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
  - The row counts parts to review. A waiting-choice button opens that
    session and goes straight to its first pending choice.
  - *Archive (n)*, under the list, shows the archived pictures in place of
    the sessions, each with the moment it was archived. One opens like any
    other, map and replay; nothing is answered there. Its dots offer
    *Restore*, which brings it back to the list unless a newer picture has
    its name, and *Delete*.

  ![The actions of a row](images/menu.png)
- **The map.** Parts are laid out in columns by what feeds what, and scaled
  to fit the width.
  - A part with a plan and no change yet is dashed, in the colour of its
    plan, with *to come*, *will change* or *will go* in its corner.
  - When a change lands on it, it becomes solid and says *new*, *changed* or
    *gone*.
  - While an agent works on it, it is outlined and pulses, its corner says
    what the agent does (`Edit tax.py`, `Bash tests`), and a
    chip with the agent's name sits above its corner: dark for the session,
    light for an agent it started. An agent is called by its kind, with a
    number once the session has started a second of that kind
    (`Explore 1`, `Explore 2`), in the order they first did something; a
    file's row in the panel names it the same way. Chips on one part share
    its width, their names cut in the middle with the number kept. Calls an
    agent makes together light all their parts. The chip glides to the next
    part the agent works on, fades while the agent works on nothing the map
    has, and goes when the agent ends. A session's journal from before 0.8.6 has no focus: there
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
- **Before and Now.** Shown when the map has plans. *Before* draws the thing
  as it was: without the new parts, with the links of `to_before`. *Now*
  draws it as it is becoming.
- **Since you last looked.** The page highlights edits, fresh demos, and
  test, build, or lint outcomes that changed. Select an entry to open its
  part or choice. *Mark reviewed* saves that point in this browser. A new
  journal for the same session starts a new review.
- **A choice**, above the map: the question and its options side by side,
  the recommended one marked. Each option shows what the agent gave for it:
  a case, a number, a table, a snippet or a picture, with *sketch* beside
  its name when the agent has not run or built it. Where the tables of two
  options differ, the cell stands out. Pointing at an option, or clicking
  it where there is no pointer, draws on the map what it changes: the parts
  it adds, changes or removes as plans, the rest dimmed. Its *Choose* button
  answers.

  Options that show code are drawn wider, and the lines that not every
  option has are coloured. Under the options is a box to ask or say
  something else: what you write goes to the agent at once, and the choice
  stays open with your words under it. While the session waits for the
  answer it does not read the chat, and the choice says so.
  Replies show when they are queued and when the tool or hook hands them
  to the agent. The browser keeps a draft through a reload. If the page
  loses its connection before confirming a send, *Retry reply* resends
  the original request so a reply already saved is recognized.

  ![A choice between three records, with a question being written](images/words.png)

  ![An option pointed at, with what it changes on the map](images/option.png)
- **A part's panel**, below the map, after a click on the part, holds the
  reasons behind its card: its note, what it showed over time, its checks,
  every change in full, and the parts it is fed by and feeds (a click goes
  there):
  - what was last shown for it. A case is played through the part, with what
    came out before struck through after the word *before*; a number is drawn
    as bars; pictures are shown before and after. *Earlier results* opens
    what was shown for it before that, each with its time: a failure the
    agent showed on the way is there, not beside the result that stands;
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
- **The bar at the bottom.** *Play* replays the session from its start, the
  slider moves to any moment of it, *Live* comes back to now. Choices are
  shown only when live.

The page follows the journal: it asks for what is new, and the server
holds the request until a line is written (or 20 seconds pass), so a call an
agent makes is on the page some 10 to 20 ms after its hook records it. The
list of sessions and the choices are asked for every second.

## One window's worth

A device shows the page in windows of their own (see [in a device](#in-a-device)).
With `view` after the `#`, the page draws one of them, larger: text at least 16
pixels, labels 14, everything you pick at least 48 by 48, and no list on the left
or bar at the bottom.

- `view=map`: the map of the session in focus, with *Before* and *Now*, and the
  sessions as tiles along the bottom, in the order they began, each with its
  folder, its map's title and one word for its state: *needs you*, *tests
  failing*, *working* or *quiet*. A tile brings its session into focus.
  Sessions that had ended when the page opened share one tile; one that ends
  while it is open is dimmed where it is, so no tile moves under your hand; one
  with an open choice never folds away. A map wider than the window keeps its
  size and pans.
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
| `GET /api/<name>/asks` | Open and queued choices. `?receipts=1` includes up to five recent completed choices. |
| `POST /api/<name>/answer` | `{"id", "choice"}` or `{"id", "says"}` with up to 2000 characters. Send the same optional `request` id on a retry. A previously accepted request returns 200 again without adding another reply. |
| `GET /kept/<name>/<file>` | A picture a result or an option shows. |
| `POST /api/<name>/archive` | Moves the picture to the archive. |
| `POST /api/<name>/delete` | Removes the picture for good. |
| `GET /api/archive` | The archived pictures, as `/api/stages` gives the others. |
| `GET /api/archive/<name>/journal`, `GET /kept/archive/<name>/<file>` | An archived picture, read as the others are. |
| `POST /api/archive/<name>/restore` | Brings it back; 409 when a picture has its name by now. |
| `POST /api/archive/<name>/delete` | Removes it for good. |

Every request but the first two must carry the key in the `X-Aiviz-Key`
header. Without it the answer is 403. The key is never part of a request's
address.

A request that also carries `X-Aiviz-Client: app` comes from an app, in a
device: it does not count as a page open on this machine, so the page still
opens here by itself as before.

An answer chooses one of the open choice's options or queues words to hand
to the agent. A final selection closes the choice to new replies.

## In a device

A device plugged in over USB can show the page beside your desktop.

- `python3 plugin/tools/aiviz_device.py` keeps it bridged: the device reaches
  the page at its own `127.0.0.1:8377` through `adb reverse`, and after a USB
  reset the bridge is set again within a second or two. Run it on this
  machine while a session serves the page; it runs until stopped, and only
  one runs at a time. `AIVIZ_DEVICE_SERIAL` picks a device when several are
  plugged in.
- **With an app in the device** (`AIVIZ_DEVICE_APP`, its activity, and
  `AIVIZ_DEVICE_RECEIVER`, its broadcast receiver, each as `package/.Name`), it
  opens the app once and hands it the key and the port in a broadcast, sent
  from the device's own shell: again whenever the key changes and whenever
  the app is opened again. It opens nothing else and moves no window; an app
  you closed stays closed. The app decides which senders it takes a key from.
  If the configured app or receiver is missing, the launcher waits for it.
- **With both app settings unset**, it opens the page in the device's browser, once for each
  key. There the address carries the key, as on this machine, and whatever
  program holds the device's port when the page loads could read it: this
  is for devices in developer mode.
- The key is never printed, and never put in a command's arguments on this
  machine: every command that carries it is written to `adb shell`'s input.

### The bridge to an app

An app shows the page in its own web views, one per window, with `view` set
(see [one window's worth](#one-windows-worth)). It adds a JavaScript object
`AivizApp` before the page runs. The page then asks for nothing until the app
starts it, takes its key only from the app, never from its address, marks
every request with `X-Aiviz-Client: app`, and holds no request open, since a
device's web views share six connections: it reads again each time the app
says something changed.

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
meaning. A view that needs a call the app does not offer says *update the
device app*.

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

- **A device.** Over `adb reverse` the device reaches this machine's port as
  its own: any app in it can. An app is handed the key only in a broadcast
  from the device's shell, and asks nothing before it has it; the page's
  proof and the key work there as here.

To look from another device, forward the port yourself, for instance with
`ssh -L 8377:127.0.0.1:8377 <this machine>`, and open the same address
there. Do not put the server on a network as it is: the key travels in
plain HTTP.
