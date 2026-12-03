(() => {
  const $ = (id) => document.getElementById(id);
  const chat = $("chat"), messages = $("messages"), welcome = $("welcome");
  const input = $("input"), sendBtn = $("sendBtn"), composer = $("composer"), piiWarning = $("piiWarning");
  let busy = false;

  const ICONS = {
    bot: '<svg viewBox="0 0 24 24"><path d="M5 15l4.5-4.5 3.5 3.5 6-6.5"/></svg>',
    link: '<svg viewBox="0 0 24 24"><path d="M10 14a4 4 0 005.66 0l3-3a4 4 0 00-5.66-5.66l-1 1"/><path d="M14 10a4 4 0 00-5.66 0l-3 3a4 4 0 005.66 5.66l1-1"/></svg>',
    ext: '<svg viewBox="0 0 24 24"><path d="M7 17L17 7M9 7h8v8"/></svg>',
    clock: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    info: '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8h.01M11 12h1v5h1"/></svg>',
    shield: '<svg viewBox="0 0 24 24"><path d="M12 3l8 3v6c0 4.5-3.4 8.4-8 9-4.6-.6-8-4.5-8-9V6l8-3z"/></svg>',
    copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15V5a2 2 0 012-2h10"/></svg>',
    check: '<svg viewBox="0 0 24 24"><path d="M5 12l5 5 9-10"/></svg>',
    ex: [
      '<svg viewBox="0 0 24 24"><path d="M4 19h16M7 15V9M12 15V5M17 15v-4"/></svg>',
      '<svg viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/></svg>',
      '<svg viewBox="0 0 24 24"><path d="M12 3v18M17 7H9.5a3 3 0 000 6h5a3 3 0 010 6H6"/></svg>',
    ],
  };
  const TAGS = { amc: "AMC", large_cap: "LARGE", flexi_cap: "FLEXI", elss: "ELSS", mid_cap: "MID" };

  // Client-side PII guard: blocks sending so personal data never leaves the browser.
  const PII = [
    /\b[A-Z]{5}\d{4}[A-Z]\b/i,                         // PAN
    /\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b/,                 // Aadhaar
    /\b[\w.+-]+@[\w-]+\.[\w.-]+\b/,                    // email
    /(?<!\d)(?:\+?91[\s-]?|0)?[6-9]\d{4}[\s-]?\d{5}(?!\d)/, // phone
    /\b(?:otp|pin|cvv)\b\D{0,15}\d{4,8}\b/i,           // OTP
    /(?<![\d.,₹])\d{9,18}(?![\d.,])/,                  // account number
  ];
  const hasPII = (t) => PII.some((r) => r.test(t));

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const host = (u) => { try { const x = new URL(u); return x.host + x.pathname; } catch { return u; } };

  // ---------------------------------------------------------------- meta
  async function loadMeta() {
    try {
      const m = await (await fetch("/api/meta")).json();
      $("lastUpdated").textContent = m.last_updated;
      $("disclaimer").textContent = m.disclaimer.replace(/^Facts-only\. No investment advice\.\s*/, "");
      $("sourceList").innerHTML = m.sources.map((s) =>
        `<li><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer"><span class="src-tag">${TAGS[s.id] || "PAGE"}</span><span>${esc(s.title)}</span></a></li>`).join("");
      $("schemeStrip").innerHTML = m.sources.filter((s) => s.id !== "amc").map((s) => `<span class="scheme-chip">${esc(s.title)}</span>`).join("");
      $("examples").innerHTML = m.examples.map((q, i) =>
        `<button class="example" data-q="${esc(q)}"><span class="ex-icon">${ICONS.ex[i % 3]}</span>${esc(q)}</button>`).join("");
      document.querySelectorAll(".example").forEach((b) => b.addEventListener("click", () => ask(b.dataset.q)));
      const badge = $("modeBadge");
      const PROVIDER = { groq: ["Groq", "GROQ_API_KEY"], mistral: ["Mistral AI", "MISTRAL_API_KEY"], gemini: ["Gemini", "GEMINI_API_KEY"] };
      const [pName, pKey] = PROVIDER[m.provider] || [m.provider, "API key"];
      if (m.mode !== "extractive") { badge.textContent = `${pName} · ${m.model}`; }
      else { badge.textContent = `Offline mode · add ${pKey}`; badge.classList.add("offline"); }
    } catch {
      $("modeBadge").textContent = "Server unreachable";
      $("modeBadge").classList.add("offline");
    }
  }

  // ---------------------------------------------------------------- rendering
  function scrollDown() { chat.scrollTop = chat.scrollHeight; }

  function addUser(text) {
    const el = document.createElement("div");
    el.className = "msg user";
    el.innerHTML = `<div class="bubble">${esc(text)}</div>`;
    messages.appendChild(el);
    scrollDown();
  }

  function addTyping() {
    const el = document.createElement("div");
    el.className = "msg bot";
    el.innerHTML = `<div class="avatar">${ICONS.bot}</div><div class="bot-body"><div class="typing"><span></span><span></span><span></span></div></div>`;
    messages.appendChild(el);
    scrollDown();
    return el;
  }

  function renderBot(el, r) {
    const type = r.type || "error";
    const icon = type === "pii" ? ICONS.shield : ICONS.info;
    const body = type === "answer"
      ? `<div class="answer">${esc(r.answer)}</div>`
      : `<div class="callout ${type}">${icon}<div>${esc(r.answer)}</div></div>`;
    const label = { answer: "Source", refusal: "Learn more", performance: "Official factsheet", pii: "Learn more", not_found: "Closest source", clarify: "Schemes covered" }[type] || "Source";
    const src = r.source && r.source.url ? `
      <a class="source-card" href="${esc(r.source.url)}" target="_blank" rel="noopener noreferrer">
        <span class="source-icon">${ICONS.link}</span>
        <span class="source-meta">
          <div class="source-label">${label}</div>
          <div class="source-title">${esc(r.source.title)}</div>
          <div class="source-url">${esc(host(r.source.url))}</div>
        </span>${ICONS.ext}
      </a>` : "";
    const upd = r.last_updated ? `<div class="updated">${ICONS.clock}Last updated from sources: ${esc(r.last_updated)}</div>` : "";
    const copyText = `${r.answer}${r.source?.url ? `\nSource: ${r.source.url}` : ""}${r.last_updated ? `\nLast updated from sources: ${r.last_updated}` : ""}`;
    el.querySelector(".bot-body").innerHTML = `${body}${src}${upd}
      <div class="actions"><button class="copy" title="Copy answer">${ICONS.copy}<span>Copy</span></button></div>`;
    el.querySelector(".copy").addEventListener("click", (e) => {
      navigator.clipboard?.writeText(copyText);
      const b = e.currentTarget; b.innerHTML = `${ICONS.check}<span>Copied</span>`;
      setTimeout(() => (b.innerHTML = `${ICONS.copy}<span>Copy</span>`), 1500);
    });
    scrollDown();
  }

  // ---------------------------------------------------------------- send
  async function ask(text) {
    const q = (text ?? input.value).trim();
    if (!q || busy) return;
    if (hasPII(q)) { piiWarning.hidden = false; return; }
    busy = true;
    welcome.style.display = "none";
    input.value = ""; autosize(); updateState();
    addUser(q);
    const t = addTyping();
    try {
      const res = await fetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
      renderBot(t, await res.json());
    } catch {
      renderBot(t, { type: "error", answer: "Couldn't reach the server. Please check it is running and try again." });
    } finally {
      busy = false; updateState(); input.focus();
    }
  }

  function autosize() { input.style.height = "auto"; input.style.height = Math.min(input.scrollHeight, 160) + "px"; }
  function updateState() {
    const v = input.value.trim();
    const pii = v && hasPII(v);
    piiWarning.hidden = !pii;
    sendBtn.disabled = !v || busy || pii;
  }

  composer.addEventListener("submit", (e) => { e.preventDefault(); ask(); });
  input.addEventListener("input", () => { autosize(); updateState(); });
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask(); }
  });
  $("newChat").addEventListener("click", () => {
    messages.innerHTML = ""; welcome.style.display = ""; input.value = ""; updateState(); closeMenu(); input.focus();
  });

  // mobile sidebar
  const sidebar = $("sidebar"), scrim = $("scrim");
  const closeMenu = () => { sidebar.classList.remove("open"); scrim.classList.remove("show"); };
  $("menuBtn").addEventListener("click", () => { sidebar.classList.add("open"); scrim.classList.add("show"); });
  scrim.addEventListener("click", closeMenu);

  loadMeta();
  input.focus();
})();
