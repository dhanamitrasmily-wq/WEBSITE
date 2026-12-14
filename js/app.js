"use strict";

const MAX_PROFILE_PHOTO_BYTES = 700 * 1024;
const MAX_PROFILE_PHOTOS = 5;
const state = {
  user: null,
  profile: null,
  profiles: [],
  sent: [],
  received: [],
  shortlist: [],
  threads: [],
  refreshThreads: null,
  refreshDashboard: null
};
let csrfToken = "";

function showToast(message) {
  const oldToast = document.querySelector(".toast");
  if (oldToast) oldToast.remove();
  const toast = document.createElement("div");
  toast.className = "toast";
  toast.setAttribute("role", "status");
  toast.textContent = message;
  document.body.append(toast);
  window.setTimeout(() => toast.remove(), 3600);
}

async function requestApi(path, options) {
  const settings = { credentials: "same-origin", ...(options || {}) };
  settings.headers = { ...(settings.headers || {}) };
  if (settings.body && !(settings.body instanceof FormData)) {
    settings.headers["Content-Type"] = "application/json";
  }
  if (settings.method && settings.method !== "GET") {
    if (!csrfToken) {
      const tokenResponse = await fetch("/api/auth/csrf", { credentials: "same-origin" });
      if (!tokenResponse.ok) throw new Error("Could not verify your session. Refresh the page and try again.");
      csrfToken = (await tokenResponse.json()).csrf_token;
    }
    settings.headers["X-CSRF-Token"] = csrfToken;
  }
  const response = await fetch(path, settings);
  const result = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && result.login_required) {
      const next = `${window.location.pathname}${window.location.search}${window.location.hash}`;
      window.location.href = `/login.html?next=${encodeURIComponent(next)}`;
    }
    throw new Error(result.error || "Something went wrong. Please try again.");
  }
  if (result.csrf_token) csrfToken = result.csrf_token;
  return result;
}

function escapeHTML(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[character]);
}

function photoList(profile) {
  const photos = Array.isArray(profile.photos) ? profile.photos : [];
  return [...new Set([...photos, profile.photo || ""].filter(Boolean))].slice(0, MAX_PROFILE_PHOTOS);
}

function profilePhotoMarkup(profile, className) {
  const name = escapeHTML(profile.name || "2gether member");
  const photo = photoList(profile)[0];
  const image = photo
    ? `<img src="${escapeHTML(photo)}" alt="Portrait of ${name}" loading="lazy" referrerpolicy="no-referrer" onerror="this.remove()">`
    : "";
  return `<div class="profile-photo-single ${className}" role="img" aria-label="Portrait of ${name}"><span class="photo-initials">${escapeHTML(name.charAt(0).toUpperCase())}</span>${image}</div>`;
}

function profileGalleryMarkup(profile) {
  const photos = photoList(profile);
  if (photos.length < 2) return "";
  return `<div class="profile-gallery" aria-label="More profile photographs">${photos.slice(1).map((photo, index) =>
    `<img src="${escapeHTML(photo)}" alt="Photo ${index + 2} of ${escapeHTML(profile.name)}" loading="lazy">`
  ).join("")}</div>`;
}

function showError(element, error) {
  if (!element) {
    showToast(error.message);
    return;
  }
  element.textContent = error.message;
  element.hidden = false;
}

async function loadCurrentUser() {
  try {
    const result = await requestApi("/api/auth/me");
    state.user = result.user;
  } catch (error) {
    showToast(error.message);
  }
}

function initNavigation() {
  const toggle = document.querySelector(".menu-toggle");
  const nav = document.querySelector(".main-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", () => {
      const isOpen = nav.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(isOpen));
      toggle.setAttribute("aria-label", isOpen ? "Close navigation" : "Open navigation");
    });
  }
  document.querySelectorAll("[data-current-year]").forEach((el) => {
    el.textContent = String(new Date().getFullYear());
  });
  if (state.user) {
    document.querySelectorAll('a[href="register.html"], a[href="/register.html"]').forEach((link) => {
      link.href = state.user.has_profile ? "/profile.html" : "/register.html";
      if (link.classList.contains("header-cta")) {
        link.innerHTML = `${state.user.has_profile ? "My Profile" : "Complete Profile"} <span aria-hidden="true">↗</span>`;
      } else {
        link.textContent = state.user.has_profile ? "My Profile" : "Create Profile";
      }
    });
    if (nav && !nav.querySelector("[data-logout]")) {
      const logout = document.createElement("button");
      logout.className = "nav-logout";
      logout.type = "button";
      logout.dataset.logout = "";
      logout.textContent = "Log out";
      nav.append(logout);
      logout.addEventListener("click", async () => {
        try {
          await requestApi("/api/auth/logout", { method: "POST" });
          window.location.href = "/";
        } catch (error) {
          showToast(error.message);
        }
      });
    }
  } else {
    if (nav && !window.location.pathname.endsWith("/login.html") && !nav.querySelector("[data-login-link]")) {
      const loginLink = document.createElement("a");
      loginLink.href = "/login.html";
      loginLink.dataset.loginLink = "";
      loginLink.textContent = "Log in";
      nav.append(loginLink);
    }
    document.querySelectorAll(".header-cta").forEach((link) => {
      const loginPage = window.location.pathname.endsWith("/login.html");
      link.href = loginPage ? "/register.html" : "/login.html";
      link.innerHTML = `${loginPage ? "Create Profile" : "Log in"} <span aria-hidden="true">↗</span>`;
    });
  }
  const registerPage = window.location.pathname.endsWith("/register.html");
  if (registerPage && state.user && state.user.has_profile) {
    window.location.replace("/profile.html");
  }
  if (registerPage && !state.user) {
    const headerCta = document.querySelector(".header-cta");
    if (headerCta) headerCta.hidden = true;
  }
}

function initLoginForm() {
  const form = document.querySelector("#login-form");
  if (!form) return;
  const error = document.querySelector("#login-error");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    const data = new FormData(form);
    try {
      await requestApi("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: data.get("email"), password: data.get("password") })
      });
      const next = new URLSearchParams(window.location.search).get("next") || form.dataset.next || "/matches.html";
      const destination = new URL(next, window.location.origin);
      window.location.href = destination.origin === window.location.origin ? destination.href : "/matches.html";
    } catch (requestError) {
      showError(error, requestError);
    }
  });
}

async function initProfileForm() {
  const form = document.querySelector("#profile-form");
  if (!form) return;
  const error = document.querySelector("#profile-error");
  const fileInput = form.querySelector('input[name="photos"]');
  const previewPanel = document.querySelector("#photo-preview-panel");
  const previewList = document.querySelector("#photo-preview-list");
  let existingProfile = null;

  if (state.user) {
    try {
      const result = await requestApi("/api/profiles/me");
      existingProfile = result.profile;
      state.profile = existingProfile;
    } catch (requestError) {
      showError(error, requestError);
      return;
    }
  }

  const accountFields = form.querySelector("[data-account-fields]");
  if (state.user && accountFields) {
    accountFields.hidden = true;
    accountFields.querySelectorAll("input").forEach((input) => { input.required = false; });
  }

  if (existingProfile) {
    ["name", "gender", "age", "city", "profession", "education", "religion", "maritalStatus", "height", "about", "familyDetails", "partnerPreferences"].forEach((name) => {
      const field = form.elements.namedItem(name);
      if (field) field.value = existingProfile[name] || "";
    });
    const photoUrl = form.elements.namedItem("photo");
    if (photoUrl && /^https?:\/\//i.test(existingProfile.photo || "")) photoUrl.value = existingProfile.photo;
    const photos = photoList(existingProfile);
    if (photos.length) {
      photos.forEach((photo, index) => {
        const image = document.createElement("img");
        image.src = photo;
        image.alt = `Saved profile photo ${index + 1}`;
        previewList.append(image);
      });
      previewPanel.hidden = false;
    }
    document.querySelector(".form-card-heading h2").textContent = "Edit your profile";
    document.querySelector(".form-kicker").textContent = "YOUR PROFILE";
    document.querySelector(".page-banner h1").innerHTML = 'Your profile, <em>your story.</em>';
    document.querySelector(".page-banner-inner > p:not(.eyebrow)").textContent = "Keep your introduction current and make it your own.";
    form.querySelector(".form-submit").innerHTML = 'Save profile changes <span aria-hidden="true">→</span>';
    form.querySelector(".form-footnote").textContent = "Your profile is securely saved to the 2gether database.";
    form.elements.namedItem("consent").checked = true;
    const viewLink = document.createElement("a");
    const profileUrl = new URL("/matches.html", window.location.origin);
    profileUrl.searchParams.set("profile", existingProfile.id);
    viewLink.className = "text-link profile-view-link";
    viewLink.href = profileUrl.href;
    viewLink.textContent = "View my profile →";
    form.querySelector(".form-submit").insertAdjacentElement("afterend", viewLink);
  }

  function updateProfileQuality() {
    const profile = {
      photo: String(form.elements.namedItem("photo").value || "").trim(),
      photos: existingProfile?.photos || [],
      education: String(form.elements.namedItem("education").value || "").trim(),
      about: String(form.elements.namedItem("about").value || "").trim(),
      partnerPreferences: String(form.elements.namedItem("partnerPreferences").value || "").trim()
    };
    const quality = getProfileQuality(profile, fileInput.files.length > 0);
    const progress = document.querySelector("#profile-quality-progress");
    const count = document.querySelector("#profile-quality-count");
    const copy = document.querySelector("#profile-quality-copy");
    const panel = document.querySelector("#profile-quality");
    progress.value = quality.completed;
    count.textContent = `${quality.completed}/${quality.total}`;
    copy.textContent = quality.highlighted
      ? "Your profile is ready for the Discover spotlight."
      : "Add a photo, education, a 100+ character introduction, and partner preferences to unlock a profile highlight.";
    panel.classList.toggle("is-ready", quality.highlighted);
  }

  form.addEventListener("input", updateProfileQuality);
  form.addEventListener("change", updateProfileQuality);
  updateProfileQuality();

  fileInput.addEventListener("change", () => {
    const files = Array.from(fileInput.files || []);
    previewList.textContent = "";
    previewPanel.hidden = true;
    error.hidden = true;
    if (files.length > MAX_PROFILE_PHOTOS) {
      fileInput.value = "";
      showError(error, new Error(`Please choose no more than ${MAX_PROFILE_PHOTOS} photos.`));
      return;
    }
    if (files.some((file) => !file.type.startsWith("image/"))) {
      fileInput.value = "";
      showError(error, new Error("Please choose image files only."));
      return;
    }
    if (files.some((file) => file.size > MAX_PROFILE_PHOTO_BYTES)) {
      fileInput.value = "";
      showError(error, new Error("Each photo must be no larger than 700 KB."));
      return;
    }
    files.forEach((file, index) => {
      const image = document.createElement("img");
      image.src = URL.createObjectURL(file);
      image.alt = `Selected profile photo ${index + 1}`;
      previewList.append(image);
    });
    previewPanel.hidden = files.length === 0;
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    const data = new FormData(form);
    if (data.get("consent") !== "on") {
      showError(error, new Error("Please confirm that you are at least 18 and agree to share your profile."));
      return;
    }
    const submit = form.querySelector(".form-submit");
    submit.disabled = true;
    try {
      let endpoint = "/api/auth/register";
      let method = "POST";
      if (state.user) {
        data.delete("email");
        data.delete("password");
        endpoint = existingProfile ? "/api/profiles/me" : "/api/profiles";
        method = existingProfile ? "PUT" : "POST";
      }
      const result = await requestApi(endpoint, { method, body: data });
      state.user = state.user || result.user;
      state.profile = result.profile;
      showToast(existingProfile ? "Your profile changes have been saved." : "Your profile is ready. Taking you to discover…");
      if (!existingProfile) window.setTimeout(() => { window.location.href = "/matches.html"; }, 600);
    } catch (requestError) {
      showError(error, requestError);
    } finally {
      submit.disabled = false;
    }
  });
}

function getProfileQuality(profile, hasSelectedPhoto = false) {
  const hasPhoto = hasSelectedPhoto || Boolean(profile.photo) || (Array.isArray(profile.photos) && profile.photos.length > 0);
  const about = String(profile.about || "").trim();
  const preferences = String(profile.partnerPreferences || "").trim();
  const checks = [
    hasPhoto,
    Boolean(String(profile.education || "").trim()),
    about.length >= 100,
    preferences.length >= 40
  ];
  const completed = checks.filter(Boolean).length;
  return { completed, total: checks.length, highlighted: completed === checks.length };
}

function renderProfileCard(profile, sentIds, shortlistIds) {
  const id = escapeHTML(profile.id);
  const interested = sentIds.has(Number(profile.id));
  const shortlisted = shortlistIds.has(Number(profile.id));
  const highlighted = !profile.is_demo && getProfileQuality(profile).highlighted;
  const meta = [profile.city, profile.profession].filter(Boolean).map(escapeHTML).join(" <span aria-hidden=\"true\">·</span> ");
  const personal = [profile.height, profile.education, profile.religion].filter(Boolean).map(escapeHTML).join(" <span aria-hidden=\"true\">·</span> ");
  const badge = profile.is_demo ? '<span class="match-badge">Sample profile</span>' : highlighted ? '<span class="match-badge match-featured-badge">Profile spotlight</span>' : "";
  return `<article class="match-card${highlighted ? " is-highlighted" : ""}" data-open-profile="${id}" tabindex="0">
    <div class="match-photo">${profilePhotoMarkup(profile, "match-photo")}${badge}<button class="match-shortlist${shortlisted ? " is-saved" : ""}" type="button" data-shortlist="${id}" aria-label="${shortlisted ? "Remove" : "Add"} ${escapeHTML(profile.name)} ${shortlisted ? "from" : "to"} shortlist" aria-pressed="${shortlisted}">${shortlisted ? "★" : "☆"}</button><button class="match-heart${interested ? " interested" : ""}" type="button" data-interest="${id}" aria-label="${interested ? "Connection request sent to" : "Send connection request to"} ${escapeHTML(profile.name)}" aria-pressed="${interested}">♡</button></div>
    <div class="match-info"><div class="match-name-row"><h3>${escapeHTML(profile.name)}</h3><span class="match-age">${escapeHTML(profile.age)} years</span></div>
    <p class="match-meta">${meta || "Details to come"}</p><p class="match-card-details">${personal}</p><p class="match-bio">${escapeHTML(profile.about)}</p>
    <div class="match-actions"><button type="button" class="view-button" data-view="${id}">View profile</button><button type="button" class="interest-button${interested ? " interested" : ""}" data-interest="${id}" aria-pressed="${interested}">${interested ? "Request sent ✓" : "Send interest ♡"}</button></div>
    </div></article>`;
}

async function refreshMemberActions() {
  if (!state.user) return;
  try {
    const [connections, shortlist] = await Promise.all([
      requestApi("/api/connections?type=sent"),
      requestApi("/api/shortlist")
    ]);
    state.sent = connections.requests.filter((item) => item.status !== "rejected");
    state.shortlist = shortlist.profiles;
  } catch (error) {
    showToast(error.message);
  }
}

async function initMatches() {
  const grid = document.querySelector("#match-grid");
  if (!grid) return;
  const search = document.querySelector("#match-search");
  const gender = document.querySelector("#gender-filter");
  const age = document.querySelector("#age-filter");
  const city = document.querySelector("#city-filter");
  const count = document.querySelector("#results-count");
  const empty = document.querySelector("#empty-state");
  const params = new URLSearchParams(window.location.search);
  const requestedProfileId = params.get("profile");
  let requestedProfileShown = false;
  search.value = params.get("q") || "";
  gender.value = params.get("gender") || "";
  age.value = params.get("age") || "";
  await refreshMemberActions();
  try {
    const cityResults = await requestApi("/api/profiles");
    const cities = [...new Set(cityResults.profiles.map((profile) => profile.city).filter(Boolean))].sort((a, b) => a.localeCompare(b));
    cities.forEach((name) => city.add(new Option(name, name)));
  } catch (error) {
    showToast(error.message);
  }

  async function render() {
    const query = search.value.trim();
    const filters = new URLSearchParams();
    if (query) filters.set("q", query);
    if (gender.value) filters.set("gender", gender.value);
    if (city.value) filters.set("city", city.value);
    if (age.value) {
      const range = age.value.split("-").map(Number);
      filters.set("age_min", String(range[0]));
      filters.set("age_max", String(range[1]));
    }
    const suffix = filters.size ? `?${filters.toString()}` : "";
    try {
      const result = await requestApi(`/api/profiles${suffix}`);
      state.profiles = result.profiles;
      const filtered = state.profiles;
      const sentIds = new Set(state.sent.filter((item) => item.status === "pending" || item.status === "accepted").map((item) => Number(item.profile.id)));
      const shortlistIds = new Set(state.shortlist.map((profile) => Number(profile.id)));
      grid.innerHTML = filtered.map((profile) => renderProfileCard(profile, sentIds, shortlistIds)).join("");
      count.textContent = `${filtered.length} ${filtered.length === 1 ? "profile" : "profiles"} to discover`;
      empty.hidden = filtered.length !== 0;
      grid.hidden = filtered.length === 0;
      if (requestedProfileId && !requestedProfileShown) {
        let requested = state.profiles.find((profile) => String(profile.id) === requestedProfileId);
        if (!requested) {
          try {
            requested = (await requestApi(`/api/profiles/${encodeURIComponent(requestedProfileId)}`)).profile;
          } catch (error) {
            showToast(error.message);
            requested = null;
            requestedProfileShown = true;
          }
        }
        if (requested) {
          openProfileModal(requested);
          requestedProfileShown = true;
        }
      }
    } catch (error) {
      count.textContent = error.message;
      grid.replaceChildren();
      empty.hidden = true;
      grid.hidden = false;
    }
  }

  [search, gender, age, city].forEach((control) => {
    control.addEventListener(control === search ? "input" : "change", render);
  });
  document.querySelector("#clear-filters").addEventListener("click", () => {
    search.value = "";
    gender.value = "";
    age.value = "";
    city.value = "";
    render();
  });
  grid.addEventListener("click", async (event) => {
    const target = event.target instanceof Element ? event.target.closest("button") : null;
    if (target && target.dataset.shortlist) {
      try {
        const result = await requestApi("/api/shortlist", {
          method: "POST",
          body: JSON.stringify({ profile_id: target.dataset.shortlist })
        });
        await refreshMemberActions();
        await render();
        showToast(result.action === "added" ? "Profile added to shortlist." : "Profile removed from shortlist.");
      } catch (error) {
        showToast(error.message);
      }
      return;
    }
    if (target && target.dataset.interest) {
      try {
        const result = await requestApi("/api/connections", {
          method: "POST",
          body: JSON.stringify({ profile_id: target.dataset.interest })
        });
        await refreshMemberActions();
        await render();
        showToast(result.message);
      } catch (error) {
        showToast(error.message);
      }
      return;
    }
    const profileId = target && target.dataset.view
      ? target.dataset.view
      : event.target instanceof Element ? event.target.closest("[data-open-profile]")?.dataset.openProfile : null;
    const profile = state.profiles.find((item) => String(item.id) === profileId);
    if (profile) openProfileModal(profile);
  });
  grid.addEventListener("keydown", (event) => {
    if ((event.key === "Enter" || event.key === " ") && event.target instanceof Element && event.target.matches("[data-open-profile]")) {
      event.preventDefault();
      const profile = state.profiles.find((item) => String(item.id) === event.target.dataset.openProfile);
      if (profile) openProfileModal(profile);
    }
  });
  await render();
}

function initHomePage() {
  const form = document.querySelector("#home-search-form");
  if (!form) return;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const data = new FormData(form);
    const params = new URLSearchParams();
    ["gender", "age", "q"].forEach((key) => {
      const value = String(data.get(key) || "").trim();
      if (value) params.set(key, value);
    });
    window.location.href = `/matches.html${params.size ? `?${params}` : ""}`;
  });
}

function openProfileModal(profile) {
  const backdrop = document.querySelector("#profile-modal");
  const content = document.querySelector("#modal-content");
  if (!backdrop || !content) return;
  const personal = [profile.city, profile.profession, `${profile.age} years old`].filter(Boolean).map(escapeHTML).join(" <span aria-hidden=\"true\">·</span> ");
  const details = [profile.height, profile.education, profile.religion, profile.maritalStatus].filter(Boolean).map(escapeHTML).join(" <span aria-hidden=\"true\">·</span> ");
  const requestSent = state.sent.some((item) => Number(item.profile.id) === Number(profile.id) && item.status !== "rejected" && item.status !== "withdrawn");
  content.innerHTML = `${profilePhotoMarkup(profile, "modal-photo")}${profileGalleryMarkup(profile)}<div class="modal-details"><p class="eyebrow">A little introduction</p><h2 id="modal-name">${escapeHTML(profile.name)}, ${escapeHTML(profile.age)}</h2><p class="match-meta">${personal}</p>${details ? `<p class="match-meta">${details}</p>` : ""}<p class="modal-bio">${escapeHTML(profile.about)}</p><div class="profile-extra-details"><section><h3>Family</h3><p>${escapeHTML(profile.familyDetails || "Not shared")}</p></section><section><h3>Partner preferences</h3><p>${escapeHTML(profile.partnerPreferences || "Not shared")}</p></section></div><div class="modal-actions"><button class="button button-primary modal-interest" type="button" data-interest="${escapeHTML(profile.id)}"${requestSent ? " disabled" : ""}>${requestSent ? "Request sent ✓" : "Send interest ♡"}</button></div></div>`;
  backdrop.hidden = false;
  document.body.classList.add("modal-open");
  backdrop.querySelector(".modal-close").focus();
  content.querySelector(".modal-interest").addEventListener("click", async (event) => {
    try {
      const result = await requestApi("/api/connections", {
        method: "POST",
        body: JSON.stringify({ profile_id: event.currentTarget.dataset.interest })
      });
      event.currentTarget.textContent = "Request sent ✓";
      event.currentTarget.disabled = true;
      showToast(result.message);
      await refreshMemberActions();
    } catch (error) {
      showToast(error.message);
    }
  });
}

function initModal() {
  const backdrop = document.querySelector("#profile-modal");
  if (!backdrop) return;
  const close = () => {
    backdrop.hidden = true;
    document.body.classList.remove("modal-open");
  };
  backdrop.querySelector(".modal-close").addEventListener("click", close);
  backdrop.addEventListener("click", (event) => {
    if (event.target === backdrop) close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !backdrop.hidden) close();
  });
}

function renderConnectionCard(item, activeTab) {
  const profile = item.profile;
  const id = escapeHTML(profile.id);
  const shortlisted = state.shortlist.some((person) => Number(person.id) === Number(profile.id));
  const meta = [profile.city, profile.profession].filter(Boolean).map(escapeHTML).join(" <span aria-hidden=\"true\">·</span> ");
  let actions = "";
  if (activeTab === "received" && item.status === "pending") {
    actions = `<button class="connection-action primary" type="button" data-request-action="accepted" data-request-id="${item.id}">Accept interest <span aria-hidden="true">→</span></button><button class="connection-action secondary" type="button" data-request-action="rejected" data-request-id="${item.id}">Not now</button>`;
  } else if (activeTab === "sent" && item.status === "pending") {
    actions = `<span class="connection-status sent">Interest sent · Chat opens if accepted</span><button class="connection-action secondary" type="button" data-request-action="withdrawn" data-request-id="${item.id}">Withdraw</button>`;
  } else if (item.status === "accepted") {
    actions = `<span class="connection-status connected">Connected ✓</span><button class="connection-action primary" type="button" data-open-chat="${item.id}">Open chat <span aria-hidden="true">→</span></button>`;
  } else {
    actions = `<span class="connection-status ${item.status === "accepted" ? "connected" : "sent"}">${item.status === "accepted" ? "Connected ✓" : item.status === "rejected" ? "Request declined" : "Interest sent ✓"}</span>`;
  }
  const badge = profile.is_demo ? "Sample profile" : activeTab === "chats" ? "Chat available" : activeTab === "received" ? "Interest received" : "Interest sent";
  return `<article class="connection-person-card"><div class="connection-person-photo">${profilePhotoMarkup(profile, "connection-person-photo")}<span class="connection-person-badge">${badge}</span><button class="connection-shortlist-toggle${shortlisted ? " is-saved" : ""}" type="button" data-toggle-shortlist="${id}" aria-label="${shortlisted ? "Remove from" : "Add to"} shortlist">${shortlisted ? "★" : "☆"}</button></div><div class="connection-person-content"><div class="connection-person-title"><h3>${escapeHTML(profile.name)}</h3><span>${escapeHTML(profile.age)} yrs</span></div><p class="connection-person-meta">${meta}</p><p class="connection-person-about">${escapeHTML(profile.about)}</p><div class="connection-person-actions"><button class="connection-action secondary connection-view-button" type="button" data-view="${id}">View profile</button>${actions}</div></div></article>`;
}

async function loadConnections() {
  if (!state.user) {
    state.received = [];
    state.sent = [];
    state.shortlist = [];
    return;
  }
  const [connections, shortlist] = await Promise.all([
    requestApi("/api/connections"),
    requestApi("/api/shortlist")
  ]);
  state.received = connections.requests.filter((item) => item.direction === "received");
  state.sent = connections.requests.filter((item) => item.direction === "sent");
  state.shortlist = shortlist.profiles;
}

async function initConnectionDashboard() {
  const panel = document.querySelector("#connection-panel");
  if (!panel) return;
  const search = document.querySelector("#connection-search");
  const empty = document.querySelector("#connection-empty");
  const emptyTitle = document.querySelector("#connection-empty-title");
  const emptyCopy = document.querySelector("#connection-empty-copy");
  const tabs = [...document.querySelectorAll("[data-connection-tab]")];
  let activeTab = window.location.hash === "#shortlist" ? "shortlist" : window.location.hash === "#chats" ? "chats" : "received";
  try {
    await loadConnections();
  } catch (error) {
    showToast(error.message);
  }

  function getCurrentItems() {
    if (activeTab === "received") return state.received.filter((item) => item.status !== "rejected" && item.profile);
    if (activeTab === "sent") return state.sent.filter((item) => item.status !== "withdrawn" && item.profile);
    if (activeTab === "shortlist") return state.shortlist.map((profile) => ({ profile, status: "shortlisted" }));
    return state.threads.map((profile) => ({ id: profile.connection_id, profile, status: "accepted" }));
  }

  function render() {
    const pending = state.received.filter((item) => item.status === "pending").length;
    const sentCount = state.sent.filter((item) => item.status === "pending" || item.status === "accepted").length;
    const counts = { received: pending, sent: sentCount, shortlist: state.shortlist.length, chats: state.threads.length };
    document.querySelector("#received-count").textContent = String(pending);
    document.querySelector("#sent-count").textContent = String(sentCount);
    document.querySelector("#shortlist-count").textContent = String(state.shortlist.length);
    document.querySelector("#received-tab-count").textContent = String(pending);
    document.querySelector("#sent-tab-count").textContent = String(sentCount);
    document.querySelector("#shortlist-tab-count").textContent = String(state.shortlist.length);
    document.querySelector("#chats-tab-count").textContent = String(state.threads.length);
    tabs.forEach((tab) => {
      const selected = tab.dataset.connectionTab === activeTab;
      tab.classList.toggle("is-active", selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.setAttribute("tabindex", selected ? "0" : "-1");
    });
    const selectedTab = tabs.find((tab) => tab.dataset.connectionTab === activeTab);
    if (selectedTab) panel.setAttribute("aria-labelledby", selectedTab.id);
    const query = search.value.trim().toLocaleLowerCase();
    const filtered = getCurrentItems().filter(({ profile }) =>
      [profile.name, profile.city, profile.profession, profile.about].join(" ").toLocaleLowerCase().includes(query)
    );
    panel.innerHTML = filtered.map((item) => renderConnectionCard(item, activeTab)).join("");
    panel.hidden = filtered.length === 0;
    empty.hidden = filtered.length !== 0;
    if (!filtered.length) {
      const hasItems = counts[activeTab] > 0;
      emptyTitle.textContent = hasItems ? "No profiles match your search." : activeTab === "received" ? "No new interests just yet." : activeTab === "sent" ? "You haven’t sent an interest yet." : activeTab === "chats" ? "No chats available yet." : "Your shortlist is ready when you are.";
      emptyCopy.textContent = hasItems ? "Try a different name, city, or profession." : activeTab === "chats" ? "When someone accepts your interest, the chat will appear here." : "Explore thoughtful profiles and let your next connection begin.";
    }
  }

  state.refreshDashboard = render;

  let refreshing = false;
  async function refreshDashboard() {
    if (!state.user || refreshing) return;
    refreshing = true;
    try {
      await loadConnections();
      if (state.refreshThreads) await state.refreshThreads();
      render();
    } catch (error) {
      showToast(error.message);
    } finally {
      refreshing = false;
    }
  }

  tabs.forEach((tab) => tab.addEventListener("click", () => {
    activeTab = tab.dataset.connectionTab;
    search.value = "";
    render();
  }));
  window.addEventListener("hashchange", () => {
    if (window.location.hash === "#shortlist") {
      activeTab = "shortlist";
      search.value = "";
      render();
    } else if (window.location.hash === "#chats") {
      activeTab = "chats";
      search.value = "";
      render();
    }
  });
  search.addEventListener("input", render);
  window.addEventListener("focus", refreshDashboard);
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") refreshDashboard();
  });
  window.setInterval(() => {
    if (document.visibilityState === "visible") refreshDashboard();
  }, 15000);
  panel.addEventListener("click", async (event) => {
    const button = event.target instanceof Element ? event.target.closest("button") : null;
    if (!button) return;
    try {
      if (button.dataset.requestAction) {
        await requestApi(`/api/connections/${button.dataset.requestId}`, {
          method: "PUT",
          body: JSON.stringify({ status: button.dataset.requestAction })
        });
        await loadConnections();
        if (button.dataset.requestAction === "accepted" && state.refreshThreads) {
          await state.refreshThreads();
        }
        render();
        showToast(button.dataset.requestAction === "accepted" ? "You’ve accepted the interest." : button.dataset.requestAction === "rejected" ? "This request was declined." : "Your request was withdrawn.");
      } else if (button.dataset.toggleShortlist) {
        const result = await requestApi("/api/shortlist", {
          method: "POST",
          body: JSON.stringify({ profile_id: button.dataset.toggleShortlist })
        });
        await loadConnections();
        render();
        showToast(result.action === "added" ? "Profile added to shortlist." : "Profile removed from shortlist.");
      } else if (button.dataset.view) {
        const profile = [...state.received, ...state.sent, ...state.shortlist.map((profile) => ({ profile })), ...state.threads.map((profile) => ({ profile }))]
          .map((item) => item.profile).find((item) => String(item.id) === button.dataset.view);
        if (profile) openProfileModal(profile);
      } else if (button.dataset.openChat) {
        const thread = document.getElementById(`message-thread-${button.dataset.openChat}`);
        if (!thread) {
          showToast("Chat is available after the accepted connection has loaded.");
          return;
        }
        thread.scrollIntoView({ behavior: "smooth", block: "center" });
        thread.classList.add("is-highlighted");
        window.setTimeout(() => thread.classList.remove("is-highlighted"), 2200);
        thread.querySelector(".message-compose textarea")?.focus({ preventScroll: true });
      }
    } catch (error) {
      showToast(error.message);
    }
  });
  window.addEventListener("storage", render);
  render();
}

async function initMessages() {
  const list = document.querySelector("#message-list");
  if (!list) return;
  if (!state.user) {
    list.innerHTML = '<div class="message-empty"><span aria-hidden="true">♡</span><h3>Log in to manage your conversations.</h3><p>Accepted connections and your messages are private to your account.</p><a class="button button-primary" href="/login.html">Log in <span aria-hidden="true">→</span></a></div>';
    return;
  }
  try {
    const result = await requestApi("/api/messages");
    state.threads = result.threads;
  } catch (error) {
    showToast(error.message);
    return;
  }
  function render() {
    if (!state.threads.length) {
      list.innerHTML = '<div class="message-empty"><span aria-hidden="true">♡</span><h3>Your conversations start with a connection.</h3><p>Accept an interest in Received to open a conversation.</p><a class="button button-primary" href="/connections.html">View connections <span aria-hidden="true">→</span></a></div>';
      return;
    }
    list.innerHTML = state.threads.map((profile) => {
      const history = profile.messages.length
        ? profile.messages.map((message) => `<p class="message-bubble${message.mine ? " is-mine" : ""}">${escapeHTML(message.text)}<time>${new Date(message.sent_at).toLocaleString()}</time></p>`).join("")
        : '<p class="message-first-note">Your introduction is accepted. Say hello whenever you’re ready.</p>';
      return `<article class="message-thread" id="message-thread-${profile.connection_id}"><div class="message-thread-heading">${profilePhotoMarkup(profile, "message-avatar")}<div><h3>${escapeHTML(profile.name)}</h3><p>${escapeHTML(profile.city)} · ${escapeHTML(profile.profession)}</p></div></div><div class="message-history">${history}</div><form class="message-compose" data-message-form="${profile.connection_id}"><label class="sr-only" for="message-${profile.connection_id}">Message ${escapeHTML(profile.name)}</label><textarea id="message-${profile.connection_id}" name="message" rows="2" maxlength="500" placeholder="Write a thoughtful message…" required></textarea><button class="button button-primary" type="submit">Send <span aria-hidden="true">→</span></button></form></article>`;
    }).join("");
  }
  state.refreshThreads = async () => {
    const result = await requestApi("/api/messages");
    state.threads = result.threads;
    render();
    if (state.refreshDashboard) state.refreshDashboard();
  };
  list.addEventListener("submit", async (event) => {
    const form = event.target instanceof Element ? event.target.closest("[data-message-form]") : null;
    if (!form) return;
    event.preventDefault();
    const message = String(new FormData(form).get("message") || "").trim();
    try {
      await requestApi("/api/messages", {
        method: "POST",
        body: JSON.stringify({ connection_id: form.dataset.messageForm, message })
      });
      const result = await requestApi("/api/messages");
      state.threads = result.threads;
      render();
      showToast("Your message has been sent.");
    } catch (error) {
      showToast(error.message);
    }
  });
  render();
  if (state.refreshDashboard) state.refreshDashboard();
}

function initContactForm() {
  const form = document.querySelector("#contact-form");
  if (!form) return;
  const error = document.querySelector("#contact-error");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    error.hidden = true;
    const data = new FormData(form);
    try {
      const result = await requestApi("/api/contact", {
        method: "POST",
        body: JSON.stringify({
          name: data.get("name"),
          email: data.get("email"),
          subject: data.get("subject"),
          message: data.get("message")
        })
      });
      form.reset();
      showToast(result.message);
    } catch (requestError) {
      showError(error, requestError);
    }
  });
}

document.addEventListener("DOMContentLoaded", async () => {
  await loadCurrentUser();
  initNavigation();
  initHomePage();
  initLoginForm();
  await initProfileForm();
  initModal();
  await initMatches();
  await initConnectionDashboard();
  await initMessages();
  initContactForm();
});
