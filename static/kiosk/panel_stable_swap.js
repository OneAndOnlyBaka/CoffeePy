/* Skips the panel swap when a poll returns exactly what is already on screen.
 *
 * #panel is re-fetched every ~500ms (see panel_scroll.js) so a card tap is picked up in
 * near-real-time, and htmx replaces the subtree every single time - even when the HTML
 * is byte-for-byte identical, which it is for every static screen. That is what kept the
 * "thank you" gifs from ever playing: an <img> that is rebuilt (or merely detached and
 * re-attached, which is what hx-preserve does when it moves the live node into the new
 * content) restarts its animation at frame 0, so nothing past the first half second was
 * ever visible. Dropping the redundant swap leaves the element - and its running gif -
 * completely untouched.
 *
 * A poll that actually carries news (another member's card, the interlude ending, a new
 * balance) returns different HTML and swaps immediately, so nothing gets slower.
 *
 * A poll that predates a tap is never swapped in either. Only the nav's links abort a running poll
 * (hx-sync on .kiosk-nav); the buttons inside the panel - Start, Cancel, OK, Order - don't, so a
 * poll sent just before the tap could arrive after the tap's own answer and put the old screen
 * back for half a second, buttons and all, until the next poll brought the new one again ("the
 * display jumps while a coffee is made", 2026-12-28 - a Pi 3 under load answers slowly enough).
 * Every request aimed at #panel that isn't the poll counts as a tap: while one is under way no poll
 * is sent (panel_scroll.js reads data-tap-pending), and a poll sent before the latest tap is dropped. */
(function () {
  "use strict";

  let lastResponse = null;
  let taps = 0; // taps sent so far
  let pending = 0; // taps not answered yet
  let pendingSince = 0; // when the latest of them was sent
  // htmx 1.9 sets detail.elt to the element an event fires on - #panel for every beforeSwap - so a
  // request is told by its xhr: a poll -> the number of taps sent before it, a tap -> true.
  const requests = new WeakMap();
  // A tap that never ends (a listener cancelled it) must not stop the polls for good.
  const PENDING_MAX_MS = 15000;

  function tapPending() {
    return pending > 0 && Date.now() - pendingSince < PENDING_MAX_MS;
  }

  function showPending() {
    const panel = document.getElementById("panel");
    if (!panel) return;
    if (pending > 0) panel.dataset.tapPending = String(pendingSince + PENDING_MAX_MS);
    else delete panel.dataset.tapPending;
  }

  document.body.addEventListener("htmx:beforeRequest", (evt) => {
    const detail = evt.detail;
    if (!detail.target || detail.target.id !== "panel" || !detail.xhr) return;
    if (detail.elt && detail.elt.id === "panel") {
      requests.set(detail.xhr, taps);
      return;
    }
    taps += 1;
    pending += 1;
    pendingSince = Date.now();
    requests.set(detail.xhr, true);
    showPending();
  });

  // afterRequest comes at every end - answered, failed, aborted, timed out - and before the swap.
  document.body.addEventListener("htmx:afterRequest", (evt) => {
    if (!evt.detail.xhr || requests.get(evt.detail.xhr) !== true) return;
    requests.set(evt.detail.xhr, false); // ended: counted once
    pending = Math.max(0, pending - 1);
    showPending();
  });

  document.body.addEventListener("htmx:beforeSwap", (evt) => {
    if (evt.target.id !== "panel") return;
    const sentAfter = evt.detail.xhr ? requests.get(evt.detail.xhr) : undefined;
    if (typeof sentAfter === "number" && (sentAfter !== taps || tapPending())) {
      evt.detail.shouldSwap = false; // older than the screen the tap brings - or brought
      return;
    }
    // A response that swaps nothing anyway - the 204 of a pick on Order, aimed at #panel through
    // its form - is not what the panel shows. Taken as the last one, it made the next poll look
    // new: the panel was swapped after every pick, and that teardown crashed Chromium (2026-10-31).
    if (!evt.detail.shouldSwap) return;
    const response = evt.detail.serverResponse;
    if (response === lastResponse) {
      evt.detail.shouldSwap = false;
      return;
    }
    lastResponse = response;
  });
})();
