// Google Analytics 4 runs only after the visitor says yes. The inline bootstrap in every page's
// <head> sets every consent type to "denied"; this file asks once, remembers the answer in
// localStorage, and only then loads gtag.js. Until a visitor allows it, no request goes to Google
// and no cookie is set (basic consent mode: EU/UK ePrivacy and GDPR need opt-in before tracking).
(function () {
  "use strict";
  const KEY = "peakseason-analytics"; // "granted" | "denied"
  const me = document.currentScript;
  const GA_ID = me && me.dataset.ga;

  // One small dictionary per page language; matches the four languages of the site.
  const STRINGS = {
    en: {
      ask: "Can we count your visit with Google Analytics? It sets cookies. Nothing is sent until you choose.",
      allow: "Allow",
      deny: "No thanks",
      settings: "Cookie settings",
    },
    ja: {
      ask: "Google アナリティクスで訪問を計測してもよいですか？Cookie を使用します。選ぶまで何も送信しません。",
      allow: "許可する",
      deny: "許可しない",
      settings: "Cookie 設定",
    },
    ko: {
      ask: "Google 애널리틱스로 방문을 집계해도 될까요? 쿠키를 사용합니다. 선택하기 전에는 아무것도 전송하지 않습니다.",
      allow: "허용",
      deny: "거부",
      settings: "쿠키 설정",
    },
    "zh-TW": {
      ask: "可以用 Google Analytics 統計您的造訪嗎？這會使用 Cookie。在您選擇之前不會傳送任何資料。",
      allow: "允許",
      deny: "不用了",
      settings: "Cookie 設定",
    },
  };
  const lang = document.documentElement.lang;
  const t = STRINGS[lang] || STRINGS[lang.split("-")[0]] || STRINGS.en;

  // localStorage throws in some private modes; treat that as "no choice yet".
  function stored() {
    try {
      return localStorage.getItem(KEY);
    } catch {
      return null;
    }
  }
  function store(value) {
    try {
      localStorage.setItem(KEY, value);
    } catch {
      /* the banner simply comes back next visit */
    }
  }

  let loaded = false;
  function grant() {
    if (typeof gtag !== "function" || !GA_ID) return;
    gtag("consent", "update", { analytics_storage: "granted" });
    if (loaded) return;
    loaded = true;
    const s = document.createElement("script");
    s.async = true;
    s.src = "https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(GA_ID);
    document.head.appendChild(s);
  }

  function revoke() {
    if (typeof gtag === "function") gtag("consent", "update", { analytics_storage: "denied" });
    // Remove the _ga cookies GA already set, on this host and its parent domains.
    const parts = location.hostname.split(".");
    const domains = [""];
    for (let i = 0; i < parts.length - 1; i++) domains.push("; domain=." + parts.slice(i).join("."));
    for (const c of document.cookie.split(";")) {
      const name = c.split("=")[0].trim();
      if (name === "_ga" || name.startsWith("_ga_")) {
        for (const d of domains) {
          document.cookie = name + "=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/" + d;
        }
      }
    }
  }

  let banner = null;
  function showBanner() {
    if (banner) return;
    banner = document.createElement("div");
    banner.className = "consent";
    banner.setAttribute("role", "region");
    banner.setAttribute("aria-label", t.settings);
    const p = document.createElement("p");
    p.textContent = t.ask;
    const yes = document.createElement("button");
    yes.type = "button";
    yes.className = "consent-yes";
    yes.textContent = t.allow;
    const no = document.createElement("button");
    no.type = "button";
    no.className = "consent-no";
    no.textContent = t.deny;
    yes.addEventListener("click", () => choose("granted"));
    no.addEventListener("click", () => choose("denied"));
    const actions = document.createElement("div");
    actions.className = "consent-actions";
    actions.append(no, yes);
    banner.append(p, actions);
    document.body.appendChild(banner);
  }

  function choose(value) {
    store(value);
    if (value === "granted") grant();
    else revoke();
    if (banner) banner.remove();
    banner = null;
  }

  // A "Cookie settings" link in the footer lets visitors change their mind at any time.
  function addSettingsLink() {
    // The footer paragraph that holds the other links (the home page has a prose one first).
    const withLinks = [...document.querySelectorAll("footer p")].filter((p) => p.querySelector("a"));
    const foot = withLinks[0] || document.querySelector("footer");
    if (!foot) return;
    const a = document.createElement("button");
    a.type = "button";
    a.className = "consent-link";
    a.textContent = t.settings;
    a.addEventListener("click", showBanner);
    foot.append(" · ", a);
  }

  function start() {
    const choice = stored();
    if (choice === "granted") grant();
    else if (choice !== "denied") showBanner();
    addSettingsLink();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
