"use strict";

const local = ["localhost", "127.0.0.1"].includes(location.hostname);
const api = (local ? "http://localhost:3000" : "https://www.keebart.com") + "/api/display-contest";
const displays = { sharp_mip: "Sharp MiP", oled: "OLED" };
const el = id => document.getElementById(id);
const euros = new Intl.NumberFormat("en-IE", { style: "currency", currency: "EUR", minimumFractionDigits: 0 });
const dates = new Intl.DateTimeFormat("en-GB", {
  day: "numeric", month: "short", year: "numeric", timeZone: "Europe/Berlin",
});

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

function link(text, href, className) {
  const anchor = node("a", text, className);
  anchor.href = href;
  return anchor;
}

function renderPrizes(amounts) {
  const pool = amounts.reduce((sum, amount) => sum + amount, 0);
  el("total").textContent = euros.format(pool * Object.keys(displays).length);
  for (const badge of document.querySelectorAll(".pool")) {
    badge.replaceChildren(node("b", euros.format(pool)), " in coupons");
  }
  const values = el("prizes").querySelectorAll("b");
  [pool, ...amounts].forEach((value, i) => { values[i].textContent = euros.format(value); });
}

// A month-long submission window exceeds the browser's maximum timer delay.
function refreshAt(boundary) {
  const remaining = boundary - Date.now();
  if (remaining <= 0) return;
  const maxDelay = 2147483647;
  setTimeout(() => {
    if (Date.now() >= boundary) location.reload();
    else refreshAt(boundary);
  }, Math.min(remaining + 1000, maxDelay));
}

function renderSchedule(schedule, phase) {
  const { opens, voting, closes } = schedule;
  // The API boundaries are exclusive end dates at Berlin midnight.
  const range = (start, end) => dates.formatRange(new Date(start), new Date(Date.parse(end) - 1));
  el("submission-dates").textContent = range(opens, voting);
  el("voting-dates").textContent = range(voting, closes);
  el("results-date").textContent = dates.format(new Date(closes));
  el("schedule").hidden = false;
  const next = { preview: opens, submissions: voting, voting: closes }[phase];
  if (next) refreshAt(Date.parse(next));
}

function renderStatus({ phase, login, ready, schedule }) {
  const voting = phase === "voting";
  const status = { submissions: "Submissions open", voting: "Voting open", results: "Final results" }[phase];
  if (status) {
    el("phase").textContent = status;
    el("phase").hidden = false;
  }
  if (schedule) renderSchedule(schedule, phase);
  if (phase === "submissions") {
    el("board-link").textContent = "Join contest ↓";
    el("participants").hidden = false;
    el("participant-actions").append(el("account"));
    el("participants").prepend(el("login-error"));
  } else if (voting || phase === "results") {
    el("registration-step").textContent = "Registration has closed. Creators had to join the public list before opening their contest pull requests.";
    el("submission").textContent = "Submissions have closed. Explore the community presets and their source on GitHub.";
    el("board-link").textContent = voting ? "Vote now ↓" : "See results ↓";
  }
  if (phase === "results") {
    el("voting-info").textContent = "Voting has closed. Here’s how the community voted on each display.";
  }
  if (!voting && !ready) return;
  const account = el("account");
  account.hidden = false;
  if (!ready) {
    account.textContent = "Voting is temporarily unavailable. Please try again later.";
    return;
  }
  if (new URLSearchParams(location.search).get("login") === "failed") {
    const error = el("login-error");
    error.textContent = "GitHub sign-in didn’t finish. Please try again.";
    error.hidden = false;
    history.replaceState(null, "", location.pathname + "#boards");
  }
  account.action = api + (login ? "/auth/signout" : "/auth/signin");
  if (login) account.append(node("strong", "Signed in as @" + login));
  const button = node("button", login ? "Sign out" : "Sign in with GitHub", login ? "btn" : "btn primary");
  button.type = "submit";
  account.append(button);
}

async function loadParticipants({ login, phase, ready }) {
  const section = el("participants");
  const list = el("participant-list");
  const button = el("membership");
  const status = el("participant-status");
  const voting = phase === "voting";
  if (voting) {
    el("boards").append(section);
    el("participant-info").textContent = "Registration has closed. Creators must stay on the public list through voting.";
  }

  async function update(method) {
    button.disabled = true;
    el("submit-link").hidden = true;
    el("register-link").hidden = true;
    status.classList.remove("error");
    try {
      const response = await fetch(api + "/participants", {
        method, credentials: "include", cache: "no-store",
        headers: method === "GET" ? {} : { "X-Contest-Login": login },
      });
      if (response.status === 401 || response.status === 409) {
        status.classList.add("error");
        status.textContent = response.status === 401
          ? "Your GitHub session changed. Refresh the page to sign in again."
          : "Registration has closed. Refresh the page for the latest contest status.";
        return;
      }
      if (!response.ok) throw new Error("Participant request failed (" + response.status + ")");
      const { participants, joined } = await response.json();
      section.hidden = voting && participants.length === 0;
      el("participant-count").textContent = String(participants.length);
      el("participant-count").hidden = false;
      list.replaceChildren();
      for (const handle of participants) {
        const row = node("li");
        row.append(link("@" + handle, "https://github.com/" + encodeURIComponent(handle)));
        list.append(row);
      }
      list.hidden = participants.length === 0;
      button.hidden = !login || (voting && !joined);
      button.textContent = joined ? "Withdraw" : "Join contest";
      button.classList.toggle("primary", !joined);
      button.onclick = () => {
        if (joined && !confirm("Leave the public list and withdraw all your contest entries? Rejoining won’t restore earlier submissions.")) return;
        update(joined ? "DELETE" : "PUT");
      };
      if (!voting) {
        const registered = Boolean(login && joined);
        el("submit-link").hidden = !registered;
        el("register-link").hidden = registered;
        el("board-link").textContent = registered ? "How to enter ↓" : "Join contest ↓";
        el("board-link").href = registered ? "#enter" : "#boards";
        if (login) el("join-info").textContent = registered
          ? "You’re registered. Open your pull request with this account and stay on the list through voting."
          : "Join this public list before submitting a design. Your GitHub username will appear here.";
      }
      if (method === "DELETE") {
        location.reload();
        return;
      }
      if (method === "PUT") status.replaceChildren(link("Submit your design ↓", "#submission"));
      else if (!ready && !voting) status.textContent = "GitHub sign-in is temporarily unavailable.";
      else if (!participants.length) status.textContent = "Be the first to join!";
      else status.textContent = "";
    } catch (error) {
      console.error("Could not load or update contest participants", error);
      status.classList.add("error");
      status.textContent = "Couldn’t confirm the participant list. Please refresh to try again.";
    } finally {
      button.disabled = false;
    }
  }
  await update("GET");
}

function renderBallot(container, display, inputs, maxChoices) {
  const controls = node("div", "", "ballot");
  const save = node("button", "Save votes", "btn primary");
  save.type = "button";
  save.setAttribute("aria-label", "Save " + displays[display] + " votes");
  const message = node("p");
  message.setAttribute("role", "status");
  const selection = () => inputs.filter(input => input.checked).map(input => input.value);
  const update = () => {
    const count = selection().length;
    for (const input of inputs) input.disabled = count >= maxChoices && !input.checked;
    message.textContent = count + " of " + maxChoices + " selected";
  };
  for (const input of inputs) input.onchange = update;
  update();
  save.onclick = async () => {
    const choices = selection();
    save.disabled = true;
    for (const input of inputs) input.disabled = true;
    message.textContent = "Saving…";
    let result;
    try {
      const response = await fetch(api, {
        method: "PUT", credentials: "include", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ display, choices }),
      });
      if (response.status === 401) result = "Sign in again to save your votes.";
      else if (response.status === 409) result = "Voting has closed. Refresh for results.";
      else if (!response.ok) throw new Error("Vote request failed (" + response.status + ")");
      else result = choices.length ? "Votes saved." : "Votes cleared.";
    } catch (error) {
      console.error("Could not save display contest ballot", error);
      result = "Couldn’t confirm your votes. Please try again.";
    }
    update();
    save.disabled = false;
    message.textContent = result;
  };
  controls.append(save, message);
  container.append(controls);
}

const motion = matchMedia("(prefers-reduced-motion: reduce)");
let paused = motion.matches;
const players = new Map();
const visibility = window.IntersectionObserver && new IntersectionObserver(changes => {
  for (const change of changes) {
    const player = players.get(change.target);
    if (!player) continue;
    player.visible = change.isIntersecting;
    player.update();
  }
});

function refreshPlayers() {
  const button = el("preview-toggle");
  button.hidden = !players.size;
  button.textContent = paused ? "Play previews" : "Pause previews";
  button.classList.toggle("paused", paused);
  for (const player of players.values()) player.update();
}

el("preview-toggle").onclick = () => {
  paused = !paused;
  refreshPlayers();
};
motion.addEventListener?.("change", () => {
  paused = motion.matches;
  refreshPlayers();
});
document.addEventListener("visibilitychange", refreshPlayers);

function previewPair(id, display) {
  const pair = node("span", "", "pair");
  pair.setAttribute("aria-hidden", "true");
  const contexts = Array.from({ length: 2 }, () => {
    const canvas = node("canvas");
    canvas.width = display === "sharp_mip" ? 68 : 64;
    canvas.height = display === "sharp_mip" ? 160 : 128;
    pair.append(canvas);
    return canvas.getContext("2d", { alpha: false });
  });
  let worker, timer, watchdog, drawn = false;
  function stop() {
    clearTimeout(timer);
    clearTimeout(watchdog);
    worker?.terminate();
    worker = null;
  }
  function failed() {
    stop();
    players.delete(pair);
    visibility?.unobserve(pair);
    pair.classList.add("unavailable");
    pair.textContent = "Preview unavailable";
    el("preview-toggle").hidden = !players.size;
  }
  function frame() {
    watchdog = setTimeout(failed, 10000);
    worker.postMessage({ id, display });
  }
  const player = {
    visible: false,
    update() {
      if (!this.visible || document.hidden) return stop();
      if (paused && drawn) return clearTimeout(timer);
      if (worker) {
        if (!watchdog) {
          clearTimeout(timer);
          frame();
        }
        return;
      }
      try {
        worker = new Worker("previews/player.js");
        worker.onerror = failed;
        worker.onmessage = ({ data }) => {
          clearTimeout(watchdog);
          watchdog = null;
          if (!data) return failed();
          if (!paused || !drawn) {
            contexts.forEach((ctx, i) => ctx.putImageData(data[i], 0, 0));
            drawn = true;
          }
          if (!paused) timer = setTimeout(frame, 100);
        };
        frame();
      } catch {
        failed();
      }
    },
  };
  if (!visibility || !window.Worker || contexts.includes(null)) failed();
  else {
    players.set(pair, player);
    visibility.observe(pair);
  }
  return pair;
}

function renderBoard({ display, entries, choices }, { phase, login, maxChoices }) {
  const container = el(display).querySelector(".results");
  container.replaceChildren();
  if (!entries.length) {
    const empty = node("div", "", "empty");
    const message = {
      submissions: "Reviewed entries will appear here.",
      voting: "No eligible entries on this board.", results: "No entries in this category.",
    }[phase];
    if (message) empty.append(node("p", message));
    empty.append(link("Design for " + displays[display] + " ↗", "designer.html?display=" + display));
    container.append(empty);
    return;
  }
  const list = node("ol", "", "entries");
  const inputs = [];
  for (const entry of entries) {
    const row = node("li");
    const preview = link("", encodeURIComponent(entry.id) + ".html?display=" + display);
    preview.className = "entry-link";
    preview.target = "_blank";
    preview.rel = "noopener";
    const info = node("span", "", "entry-info");
    if (phase === "results") info.append(node("span", "#" + entry.rank, "rank"));
    info.append(node("strong", entry.name, "entry-name"), node("small", "@" + entry.login),
      node("span", "Open simulator", "open-simulator"));
    preview.append(previewPair(entry.id, display), info);
    row.append(preview);
    const actions = node("div", "", "entry-actions");
    if (phase === "results") {
      actions.append(node("strong", entry.votes + (entry.votes === 1 ? " vote" : " votes")));
      if (entry.cents) actions.append(node("span", euros.format(entry.cents / 100) + " coupon", "award"));
    } else if (phase === "voting" && login) {
      if (entry.own) actions.append(node("small", "Your entry"));
      else {
        const label = node("label");
        const input = node("input");
        input.type = "checkbox";
        input.value = entry.id;
        input.checked = choices.includes(entry.id);
        input.setAttribute("aria-label", "Vote for " + entry.name + " on " + displays[display]);
        inputs.push(input);
        label.append(input, "Vote");
        actions.append(label);
      }
    }
    if (actions.childElementCount) row.append(actions);
    list.append(row);
  }
  container.append(list);
  if (inputs.length) renderBallot(container, display, inputs, maxChoices);
}

async function loadContest() {
  // Use one local origin for the OAuth callback and credentialed API requests.
  if (location.origin === "http://127.0.0.1:8765") {
    location.replace("http://localhost:8765/contest.html" + location.hash);
    return;
  }
  try {
    const response = await fetch(api, { credentials: "include", cache: "no-store" });
    if (!response.ok) throw new Error("Contest request failed (" + response.status + ")");
    const contest = await response.json();
    renderPrizes(contest.couponEuros);
    renderStatus(contest);
    for (const board of contest.boards) renderBoard(board, contest);
    refreshPlayers();
    if (contest.phase === "submissions" || contest.phase === "voting") await loadParticipants(contest);
  } catch (error) {
    console.error("Unable to load display contest", error);
    el("notice").hidden = false;
    el("notice").textContent = "Couldn’t load the contest status or leaderboards. Please refresh to try again.";
  }
}

loadContest();
