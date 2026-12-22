# The line editor from other computers (21 December 2026)

Ben: "Can you make changes to the line editor in order to have it be remote accessible (not just localhost, but able to
be accessed and worked on by me using other computers)?"

Changed: `tools/sanborn/unet/edit_server.py` and `tools/sanborn/unet/edit_page.html` (not committed). The technical
notes are in the docstring of edit_server.py ("From other computers", "Two computers on one plate").

## Start it

Stop the editor that is running now (the app's `line-editor` on port 8770) first. A second start on a port that is in
use now stops with a message instead of running beside the old one. Then, from the `_Cincinnati Rail` folder:

    python 3D\tools\sanborn\unet\edit_server.py 8770 --remote

- The first `--remote` start makes the key, `%USERPROFILE%\.sanborn_editor_key`: 14 letters and digits. To read it:
  `Get-Content $HOME\.sanborn_editor_key`. To change it, write 14 or more characters of your own into the file and
  restart. That logs every browser out.
- Windows Firewall asks once whether Python may take connections. Tick **Private networks** only and click Allow.
  (The home Wi-Fi is set as Private, so that is all it needs.)
- At start it prints the addresses to use, e.g. `http://Dekstop:8770` and the PC's current Wi-Fi address.
- Without `--remote` it works as before (this PC only, no key).

## Open it from another computer

- **On the home Wi-Fi:** `http://Dekstop:8770` (or the address it printed), give the key once. That browser stays
  logged in for a year.
- **Away from home:** install Tailscale (free) on this PC and the other computer, sign in with one account on both, then
  open `http://<this PC's Tailscale address>:8770` or `http://dekstop.<tailnet>.ts.net:8770`. Tailscale encrypts the
  connection. Do not forward the port on the router: the editor is plain HTTP.
- This PC has to be on and awake, with the editor running.
- After any restart of the editor, reload every editor tab that was open before it.

## Two computers on one plate

Each save names the version of `edges_ben.json` / `rail_ben.json` the page loaded. If another computer saved the plate
since then, the save is not written over the newer file. It goes to `edges_ben.conflict_<page id>.json` (or
`rail_ben.conflict_...`) beside it, and the page says **NOT SAVED over the plate's file ... Reload (F5)**. Nothing is
lost. No tool reads the conflict files; they are kept so the work can be merged by hand.

## Also changed (security and save fixes)

- Without `--remote`, the editor now answers only to localhost / 127.0.0.1 / [::1]. A web site cannot reach it by
  pointing a name of its own at this PC (DNS rebinding). Saves must come from the editor page itself, and no other site
  may show the editor in a frame.
- With `--remote`, it answers only to this PC's own names (Dekstop, Dekstop.local, Dekstop.<tailnet>.ts.net, a bare IP
  address, or any `--host NAME`). Wrong keys are answered one a second for all comers together, and each is printed with
  the address it came from.
- Page: a save is built from the plate it was made on. A plate switch waits for pending saves. If a save failed, the
  plate stays open with "NOT SAVED". The closing warning stays on until the last change is really saved (rail included).
- Rail: when a save drops most tracks, the old file is now copied to `.before_...`, not moved. If the write fails,
  `rail_ben.json` is still there.

## Checks

- `test_remote.py` (copy here): 52 checks of the server, run on a throwaway folder. All pass. They cover the key,
  cookie, lengths, throttle, host names, frames, saves from other sites, version clashes, dry run, the rail backup, old
  tabs and a second start on a port in use.
- In the browser, on a dry-run copy (port 8778, a test key), these all worked:
  - logging in, including a wrong key (the plate number in the address is kept);
  - plate 53 loads, with tiles;
  - edge and rail saves, and the clash message;
  - a slow save followed by a quick plate switch (both saves went to 53, nothing to 51);
  - a failed save keeps the plate open.
- Ben's files were never written: every test ran on copies or in dry run.
- An independent review ran: 2 reviewers, each finding checked by a second agent. `review_findings.json` here holds what
  it found. Of the 13 findings, 12 were confirmed. All 12 are fixed except the per-login cookie, the connection cap and
  plain HTTP. The 13th, base-less saves overwriting, was judged as designed, but with `--remote` they are now kept apart
  anyway.

## Not done (left on purpose)

- The cookie is the same for every browser, made from the key. A device can be logged out only by changing the key,
  which logs out every device.
- No cap on connections (a stalled request is dropped after 30 s).
- Plain HTTP: fine on the home Wi-Fi and over Tailscale, not on public Wi-Fi without Tailscale.
