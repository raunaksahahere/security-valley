const $ = (id) => document.getElementById(id);
const STORE = "security-valley-session";

const store = {
  get: () => { try { return localStorage.getItem(STORE); } catch { return null; } },
  set: (value) => { try { localStorage.setItem(STORE, value); } catch { /* private mode */ } },
};
let session = store.get();

// Everything is written as text, because remembered content is never trusted as markup.
function write(kind, text) {
  const line = document.createElement("p");
  line.className = kind;
  line.textContent = text;
  $("output").append(line);
  $("output").scrollTop = $("output").scrollHeight;
}

async function request(path, body) {
  let response;
  try {
    response = await fetch(`/api/${path}`, {
      method: body ? "POST" : "GET",
      headers: { "Content-Type": "application/json", "X-Showcase-Session": session ?? "" },
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("The server could not be reached. Check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof data.detail === "string" ? data.detail : "The server is still waking up. Try again in a minute.";
    throw Object.assign(new Error(message), { status: response.status });
  }
  return data;
}

async function newSession() {
  session = (await request("sessions", {})).session;
  store.set(session);
}

async function call(path, body) {
  if (!session) await newSession();
  try {
    return await request(path, body);
  } catch (error) {
    if (error.status !== 401) throw error;
    await newSession();
    return request(path, body);
  }
}

async function showMemory() {
  const { findings, dead_ends: deadEnds, decisions } = await call("memory");
  const lines = [
    ...findings.map((f) => `${f.title}: ${f.history.map((e) => e.status.replaceAll("_", " ")).filter((s, i, all) => s !== all[i - 1]).join(", then ")}`),
    ...deadEnds.map((d) => `Dead end at ${d.area}: ${d.reason}`),
    ...decisions.map((d) => `You said: ${d.text}`),
  ];
  $("memory").replaceChildren(...(lines.length ? lines : ["Nothing yet."]).map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }));
  return lines.length;
}

async function busy(work) {
  const buttons = document.querySelectorAll("#demo button");
  buttons.forEach((button) => { button.disabled = true; });
  try { await work(); } catch (error) { write("bad", error.message); } finally {
    buttons.forEach((button) => { button.disabled = false; });
  }
}

for (const button of document.querySelectorAll("[data-release]")) {
  button.addEventListener("click", () => busy(async () => {
    const useMemory = $("use-memory").checked;
    write("command", `Assess shop.test, release ${button.dataset.release}${useMemory ? "" : ", memory off"}`);
    const result = await call("assess", { release: Number(button.dataset.release), use_memory: useMemory });
    result.lines.forEach((line) => write(line.kind, line.text));
    write("info", `${result.requests} requests sent`);
    const recalled = result.lines.some((line) => line.text.startsWith("Recalled"));
    $(recalled ? "count-on" : "count-off").textContent = result.requests;
    await showMemory();
  }));
}

$("decide").addEventListener("submit", (event) => {
  event.preventDefault();
  busy(async () => {
    await call("decisions", { text: $("decision").value.trim() });
    $("decision").value = "";
    await showMemory();
  });
});

$("forget").addEventListener("click", () => busy(async () => {
  await call("forget", {});
  $("count-on").textContent = $("count-off").textContent = "-";
  await showMemory();
  write("memory", "Everything in this session was erased from Geniffy.");
}));

if (session) {
  busy(async () => {
    if (await showMemory()) write("memory", "Welcome back. Your earlier session was recalled from Geniffy. Assess another release.");
  });
}
