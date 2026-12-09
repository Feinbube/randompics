// Gallery + 2.5D viewer for randompics.de. The mesh itself lives in viewer.js
// (shared with the admin review preview); this file owns routing and UI.
//
// Two languages: index.html carries German as the no-JS fallback and marks its
// text with data-i18n keys; the dictionary below is the single source of copy.
// The language comes from index.html's head script (saved choice, else the
// browser's preferred language), so the page never paints in the wrong one.

const I18N = {
  de: {
    docTitle: "randompics.de · Stereofotos in 3D",
    metaDescription: "Stereofotos mit echter Tiefe: jedes Bild aus zwei Objektiven, im Browser als bewegliche 2.5D-Ansicht und als SBS-Paar für 3D-Brillen.",
    navPage: "Seite", wordmarkHome: "randompics.de – Startseite", langLabel: "Sprache",
    navAlbums: "Alben", navHow: "Wie es funktioniert",
    eyebrow: "Stereofotografie",
    heroTitle: 'Fotos mit <span class="ana" data-text="Tiefe">Tiefe</span>',
    heroLede: '<strong><span id="total">–</span> Stereofotos</strong> in <span id="album-total">–</span> Alben. Jedes Bild ist mit zwei Objektiven aufgenommen — hier wird daraus ein Raum, in den du hineinschauen kannst.',
    heroCtaAll: '<span>Alle <span id="cta-total">–</span> Fotos in 3D</span>',
    heroCtaAlbums: "Alben ansehen",
    heroHintDesktop: "Maus bewegen – das Bild hat Tiefe",
    heroHintTouch: "Handy neigen oder Bild berühren – das Bild hat Tiefe",
    tiltEnable: "Neigen aktivieren",
    collectionKicker: "Sammlung", collectionTitle: "Alben",
    collectionNote: "Zeige auf ein Album, um hineinzuschauen.",
    allPhotosLink: "Alle Fotos ansehen →",
    howKicker: "Wie es funktioniert", howTitle: "Aus zwei Augen wird ein Raum",
    howStep1Title: "Zwei Augen",
    howStep1Text: "Eine Stereokamera nimmt jede Szene zweimal auf – ein Bild pro Auge, wenige Zentimeter versetzt. Zwei echte Fotos, keine Simulation: daraus entsteht die Tiefe.",
    howStep2Title: "Tiefenkarte",
    howStep2Text: "Depth Anything V2 schätzt für jeden Bildpunkt die Entfernung des linken Auges: hell ist nah, dunkel ist fern.",
    howStep3Title: "Vier Tiefenebenen",
    howStep3Text: "Aus der Tiefenkarte werden vier Schichten. Die fernste wird zu einem Hintergrundbild gerechnet, aus dem alle Objekte entfernt sind; die drei vorderen Ebenen liegen als saubere Masken darüber. An jeder Silhouette bleibt so der echte Hintergrund stehen – kein heller Saum, kein Loch.",
    howStep4Title: "Raum im Browser",
    howStep4Text: "Zeigst du mit der Maus, fährt eine virtuelle Kamera durch die Ebenen. Sie bewegt sich nur so weit, wie das echte Stereopaar reicht, und blendet am Ende auf das rechte Auge um – die freigelegte Seite zeigt also echte Pixel.",
    plateLabel: "Hintergrund ohne Objekte",
    howModesLabel: "Ansichten im Foto",
    howMode1: "Maus bewegen oder Handy neigen, Tiefe stufenlos regeln",
    howMode2: "sieh, wie die Software die Szene vermessen hat",
    howMode3: "das originale Stereopaar für XREAL, VR und 3D-TV",
    footerCredit: "Fotos: Frank Feinbube",
    footerDepth: "Tiefe: Depth Anything V2, vier Ebenen über einem gerechneten Hintergrund",
    footerDepthShort: "Stereo-Tiefe: Depth Anything V2 · vier Ebenen im Browser",
    backAll: "← Alle Alben",
    galleryHintDesktop: "Zeige auf ein Foto für die Tiefe, klicke für die große Ansicht.",
    galleryHintTouch: "Tippe auf ein Foto für die große 3D-Ansicht.",
    photoGallery: "Fotogalerie",
    viewAria: "2.5D-Ansicht des Stereofotos",
    photo: "Foto", loading: "lädt …",
    viewerNav: "Ansicht steuern",
    prevPhoto: "Vorheriges Foto", nextPhoto: "Nächstes Foto",
    closeViewer: "Zurück zur Übersicht",
    depth: "Tiefe", sway: "Bewegung", tilt: "Neigen", depthMap: "Tiefenkarte",
    sbsTitle: "Side-by-Side für XREAL, VR-Brillen und 3D-Displays",
    xrTitle: "Immersive WebXR-Ansicht mit Tiefenwirkung (Quest, Pico, Android XR)",
    xrRawTitle: "Original-Stereopaar je Auge, ohne Tiefenrechnung (WebXR)",
    fullscreen: "Vollbild",
    viewerHint: "Maus bewegen für Tiefe · ← → blättern · Umschalt + ← → umschauen · Esc = zurück",
    sbsAlt: "Original-Stereobild, Seite an Seite",
    allAlbums: "Alle", allPhotos: "Alle Fotos",
    allPhotosSub: (n, albums) => `${n} Stereofotos aus ${albums} Alben`,
    photoCount: (n) => `${n} Foto${n === 1 ? "" : "s"}`,
    photoAria: (date) => `Foto vom ${date}`,
    plain: "2D, ohne Tiefe",
    openThis: "dieses Foto öffnen →",
    imageFailed: "Bild nicht ladbar",
    galleryFailed: "Galerie nicht ladbar: ",
    errorPrefix: "Fehler: ",
    vrStarting: "VR startet …",
    vrFailed: "VR nicht gestartet: ",
    touchHint: "Ziehen oder Handy neigen für Tiefe · „SBS“ = Seite an Seite für XREAL",
    leftRightEye: "linkes ↔ rechtes Auge",
    brightNear: "hell = nah · dunkel = fern",
    moveMouse: "Maus bewegen", tiltWord: "neigen",
    xrBack: "◀  Zurück", xrNext: "Weiter  ▶", xrEnd: "✕  Beenden",
    vrReady: '<strong>VR bereit</strong> — „VR“ startet die immersive Ansicht (Quest, Pico, Android XR).',
    vrBest: '<strong>Am besten in VR:</strong> diese Seite auf Quest 3, Pico oder Android XR öffnen — dort startet „VR“ den Raum.',
  },
  en: {
    docTitle: "randompics.de · Stereo photos in 3D",
    metaDescription: "Stereo photos with real depth: every image shot with two lenses, in the browser as a movable 2.5D view and as an SBS pair for 3D glasses.",
    navPage: "Page", wordmarkHome: "randompics.de – home", langLabel: "Language",
    navAlbums: "Albums", navHow: "How it works",
    eyebrow: "Stereo photography",
    heroTitle: 'Photos with <span class="ana" data-text="depth">depth</span>',
    heroLede: '<strong><span id="total">–</span> stereo photos</strong> in <span id="album-total">–</span> albums. Every image is shot with two lenses — here it becomes a space you can look into.',
    heroCtaAll: '<span>All <span id="cta-total">–</span> photos in 3D</span>',
    heroCtaAlbums: "Browse albums",
    heroHintDesktop: "Move the mouse — the picture has depth",
    heroHintTouch: "Tilt your phone or touch the picture — it has depth",
    tiltEnable: "Enable tilt",
    collectionKicker: "Collection", collectionTitle: "Albums",
    collectionNote: "Hover an album to look inside.",
    allPhotosLink: "See all photos →",
    howKicker: "How it works", howTitle: "Two eyes become a room",
    howStep1Title: "Two eyes",
    howStep1Text: "A stereo camera captures every scene twice — one image per eye, a few centimetres apart. Two real photos, not a simulation: that is where the depth comes from.",
    howStep2Title: "Depth map",
    howStep2Text: "Depth Anything V2 estimates the distance of the left eye for every pixel: bright is near, dark is far.",
    howStep3Title: "Four depth layers",
    howStep3Text: "The depth map becomes four layers. The farthest one is turned into a background plate with every object removed; the three near layers sit on top as clean mattes. At every silhouette the real background stays behind — no bright halo, no hole.",
    howStep4Title: "A room in the browser",
    howStep4Text: "Point at the photo and a virtual camera moves through the layers. It travels only as far as the real stereo pair reaches, and at the far end it fades to the right eye, so the disoccluded side shows real pixels.",
    plateLabel: "Background without objects",
    howModesLabel: "Views in a photo",
    howMode1: "move the mouse or tilt the phone, adjust the depth steplessly",
    howMode2: "see how the software measured the scene",
    howMode3: "the original stereo pair for XREAL, VR and 3D TV",
    footerCredit: "Photos: Frank Feinbube",
    footerDepth: "Depth: Depth Anything V2, four layers over an inpainted background",
    footerDepthShort: "Stereo depth: Depth Anything V2 · four layers in the browser",
    backAll: "← All albums",
    galleryHintDesktop: "Hover a photo for the depth, click for the large view.",
    galleryHintTouch: "Tap a photo for the large 3D view.",
    photoGallery: "Photo gallery",
    viewAria: "2.5D view of the stereo photo",
    photo: "Photo", loading: "loading …",
    viewerNav: "Control the view",
    prevPhoto: "Previous photo", nextPhoto: "Next photo",
    closeViewer: "Back to the overview",
    depth: "Depth", sway: "Motion", tilt: "Tilt", depthMap: "Depth map",
    sbsTitle: "Side by side for XREAL, VR headsets and 3D displays",
    xrTitle: "Immersive WebXR view with depth (Quest, Pico, Android XR)",
    xrRawTitle: "Original stereo pair per eye, no depth (WebXR)",
    fullscreen: "Fullscreen",
    viewerHint: "Move the mouse for depth · ← → to browse · Shift + ← → to look around · Esc = back",
    sbsAlt: "Original stereo image, side by side",
    allAlbums: "All", allPhotos: "All photos",
    allPhotosSub: (n, albums) => `${n} stereo photos from ${albums} albums`,
    photoCount: (n) => `${n} ${n === 1 ? "photo" : "photos"}`,
    photoAria: (date) => `Photo taken ${date}`,
    plain: "2D, no depth",
    openThis: "open this photo →",
    imageFailed: "Image not loadable",
    galleryFailed: "Gallery failed to load: ",
    errorPrefix: "Error: ",
    vrStarting: "Starting VR …",
    vrFailed: "VR did not start: ",
    touchHint: "Drag or tilt the phone for depth · “SBS” = side by side for XREAL",
    leftRightEye: "left ↔ right eye",
    brightNear: "bright = near · dark = far",
    moveMouse: "move the mouse", tiltWord: "tilt",
    xrBack: "◀  Back", xrNext: "Next  ▶", xrEnd: "✕  End",
    vrReady: '<strong>VR ready</strong> — “VR” starts the immersive view (Quest, Pico, Android XR).',
    vrBest: '<strong>Best in VR:</strong> open this page on Quest 3, Pico or Android XR — there “VR” starts the room.',
  },
};

const LANG = window.RP_LANG === "de" || window.RP_LANG === "en" ? window.RP_LANG : "en";
const T = I18N[LANG];

function t(key) {
  const value = T[key] !== undefined ? T[key] : I18N.de[key];
  return value !== undefined ? value : key;
}

/** A translated field of an album entry, e.g. label_en, with German fallback. */
function metaText(meta, field) {
  if (!meta) return "";
  if (LANG === "en") return meta[`${field}_en`] || meta[field] || "";
  return meta[field] || "";
}

// Album labels live in albums.json (shared with the admin UI). A private share
// injects window.RP_ALBUM before this file loads and overrides its album.
let ALBUM_META = {};
let COVER_IDS = {};
const ALBUM_LABELS = { all: t("allAlbums") };
const DATE_FORMAT = new Intl.DateTimeFormat(LANG === "de" ? "de-DE" : "en-GB",
  { day: "numeric", month: "long", year: "numeric" });

async function loadCoverIds() {
  try {
    const response = await fetch("covers.json", { cache: "no-cache" });
    if (response.ok) COVER_IDS = await response.json();
  } catch (error) {
    COVER_IDS = {};
  }
}

async function loadAlbumMeta() {
  try {
    const response = await fetch("albums.json", { cache: "no-cache" });
    if (response.ok) ALBUM_META = await response.json();
  } catch (error) {
    ALBUM_META = {};
  }
  if (window.RP_ALBUM) {
    ALBUM_META[window.RP_ALBUM.slug] = {
      label: window.RP_ALBUM.label,
      label_en: window.RP_ALBUM.label_en || "",
      sub: window.RP_ALBUM.sub || "",
      sub_en: window.RP_ALBUM.sub_en || "",
      url: window.RP_ALBUM.url || "",
    };
  }
  for (const [slug, meta] of Object.entries(ALBUM_META)) {
    ALBUM_LABELS[slug] = metaText(meta, "label") || slug;
  }
}

const $ = (id) => document.getElementById(id);


const ui = {
  grid: $("grid"),
  albums: $("albums"),
  albumsView: $("albums-view"),
  galleryView: $("gallery-view"),
  albumCards: $("album-cards"),
  albumTitle: $("album-title"),
  albumSub: $("album-sub"),
  hero: $("hero"),
  heroCanvas: $("hero-canvas"),
  heroStill: $("hero-still"),
  heroHint: $("hero-hint"),
  heroCredit: $("hero-credit"),
  how: $("how"),
  viewer: $("viewer"),
  canvas: $("view"),
  fallback: $("fallback"),
  title: $("title"),
  source: $("source"),
  loading: $("loading"),
  strength: $("strength"),
  sway: $("sway"),
  depth: $("depth"),
  sbs: $("sbs"),
  xr: $("xr"),
  xrraw: $("xrraw"),
  xrview: $("xrview"),
  full: $("full"),
  prev: $("prev"),
  next: $("next"),
  close: $("close"),
  sbsview: $("sbsview"),
  hint: $("hint"),
  vrNote: $("vr-note"),
};

const media = {
  reducedMotion: window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  touch: window.matchMedia("(hover: none) and (pointer: coarse)").matches,
};

const state = {
  album: "all",
  manifest: [],
  index: -1,
  strength: 1,
  sway: true,
  depthMode: false,
  cache: new Map(),
  photo: null,
  viewer: null,
  preview: null,
  previewViewer: null,
  previewCanvas: null,
  previewToken: 0,
  featured: null,
  heroViewer: null,
  heroVisible: false,
  howViewer: null,
  howVisible: false,
  keepSbs: false,
  xr: null,
  xrHandle: null,
  xrAttempt: 0,
};

const photoUrl = (id, file, v) => `photos/${id}/${file}${v ? `?v=${v}` : ""}`;

// Every decoded scene/depth/matte stays referenced by this cache, so without a
// bound a long browsing session grows by ~25 MB per photo and phones get
// their tab killed. Keep the most recently used entries only (a photo plus
// its neighbours and layers is ~30 entries).
const IMAGE_CACHE_LIMIT = 64;

function loadImage(src) {
  if (state.cache.has(src)) {
    const hit = state.cache.get(src);
    state.cache.delete(src);   // re-insert: Map order is the LRU order
    state.cache.set(src, hit);
    return hit;
  }
  const promise = new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => {
      state.cache.delete(src);
      reject(new Error(`${t("imageFailed")}: ${src}`));
    };
    img.src = src;
  });
  state.cache.set(src, promise);
  while (state.cache.size > IMAGE_CACHE_LIMIT) {
    state.cache.delete(state.cache.keys().next().value);
  }
  return promise;
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/** 20261101-121758 -> "1. November 2026, 12:17" (or the English form) */
function photoDate(id) {
  const match = /^(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})/.exec(id || "");
  if (!match) return id || "";
  const [, year, month, day, hour, minute] = match;
  const date = new Date(Number(year), Number(month) - 1, Number(day));
  return `${DATE_FORMAT.format(date)}, ${hour}:${minute}`;
}

function albumCounts() {
  const counts = {};
  for (const photo of state.manifest) {
    counts[photo.album] = (counts[photo.album] || 0) + 1;
  }
  return counts;
}

/* ---------- gallery ---------- */

function renderGrid() {
  const frag = document.createDocumentFragment();
  for (const photo of state.manifest) {
    const tile = el("a", "tile");
    tile.href = `#${photo.id}`;
    tile.dataset.album = photo.album || "all";
    tile.dataset.photo = photo.id;
    tile.dataset.depth = photo.ok ? "1" : "0";
    tile.setAttribute("aria-label", `${t("photoAria")(photoDate(photo.id))}${photo.ok ? ", 3D" : ""}`);

    const img = el("img");
    img.src = photoUrl(photo.id, "thumb.jpg", photo.v);
    img.alt = "";
    img.loading = "lazy";
    img.decoding = "async";
    img.width = 480;
    img.height = 360;
    tile.appendChild(img);

    tile.appendChild(el("span", photo.ok ? "badge" : "badge plain", photo.ok ? "3D" : "2D"));
    tile.hidden = state.album !== "all" && tile.dataset.album !== state.album;
    frag.appendChild(tile);
  }
  ui.grid.appendChild(frag);
}

function currentList() {
  return state.album === "all"
    ? state.manifest
    : state.manifest.filter((photo) => photo.album === state.album);
}

function renderAlbums() {
  const counts = { all: state.manifest.length, ...albumCounts() };
  const frag = document.createDocumentFragment();
  for (const slug of Object.keys(ALBUM_LABELS)) {
    if (!counts[slug]) continue;
    const button = el("button", "", ALBUM_LABELS[slug]);
    button.type = "button";
    button.dataset.album = slug;
    button.appendChild(el("span", "n", String(counts[slug])));
    button.setAttribute("aria-pressed", String(slug === state.album));
    button.addEventListener("click", () => {
      location.hash = slug === "all" ? "album=all" : `album=${slug}`;
    });
    frag.appendChild(button);
  }
  ui.albums.replaceChildren(frag);
}

function applyAlbum(slug) {
  state.album = ALBUM_LABELS[slug] ? slug : "all";
  for (const button of ui.albums.querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.album === state.album));
  }
  for (const tile of ui.grid.querySelectorAll(".tile")) {
    tile.hidden = state.album !== "all" && tile.dataset.album !== state.album;
  }
  // On phones the chip row scrolls sideways: keep the active album in view.
  const active = ui.albums.querySelector('[aria-pressed="true"]');
  if (active && ui.albums.scrollWidth > ui.albums.clientWidth) {
    ui.albums.scrollLeft = Math.max(0, active.offsetLeft - 16);
  }
}

function renderAlbumCards() {
  const counts = albumCounts();
  const frag = document.createDocumentFragment();
  let shown = 0;
  for (const [slug, meta] of Object.entries(ALBUM_META)) {
    if (!counts[slug]) continue;
    shown += 1;
    const card = el("a", "album-card");
    card.href = `#album=${slug}`;
    card.dataset.cover = COVER_IDS[slug] || "";

    const mediaBox = el("span", "album-media");
    const img = el("img", "cover-img");
    img.src = `covers/${slug}.jpg?v=${encodeURIComponent(COVER_IDS[slug] || "20261127c")}`;
    img.alt = "";
    img.loading = shown <= 2 ? "eager" : "lazy";
    img.decoding = "async";
    img.width = 1200;
    img.height = 800;
    mediaBox.appendChild(img);

    const chip = el("span", "album-chip");
    chip.appendChild(el("span", "pill3d", "3D"));
    chip.appendChild(document.createTextNode(t("photoCount")(counts[slug])));
    mediaBox.appendChild(chip);

    const metaBox = el("span", "album-meta");
    const text = el("span");
    const label = metaText(meta, "label") || slug;
    const sub = metaText(meta, "sub");
    text.appendChild(el("h3", "", label));
    if (sub) text.appendChild(el("span", "sub", sub));
    metaBox.appendChild(text);
    metaBox.appendChild(el("span", "album-go", "→"));
    metaBox.lastChild.setAttribute("aria-hidden", "true");
    mediaBox.appendChild(metaBox);

    card.appendChild(mediaBox);
    card.setAttribute("aria-label", `${label}, ${t("photoCount")(counts[slug])}`);
    frag.appendChild(card);
  }
  ui.albumCards.classList.toggle("odd", shown % 2 === 1 && shown > 1);
  ui.albumCards.replaceChildren(frag);
  return shown;
}

/* ---------- hero + "how it works" ---------- */

function pickFeatured() {
  const usable = (id) => state.manifest.find((photo) => photo.id === id && photo.ok);
  const covers = Object.values(COVER_IDS).map(usable).filter(Boolean);
  const pool = covers.length ? covers : state.manifest.filter((photo) => photo.ok);
  if (!pool.length) return null;
  return pool[Math.floor(Math.random() * pool.length)];
}

function observe(node, onChange) {
  if (!node || !("IntersectionObserver" in window)) {
    onChange(true);
    return;
  }
  new IntersectionObserver((entries) => {
    for (const entry of entries) onChange(entry.isIntersecting);
  }, { threshold: 0.02 }).observe(node);
}

async function mountHero() {
  const photo = state.featured;
  if (!photo) return;
  ui.heroStill.src = photoUrl(photo.id, "scene.jpg", photo.v);
  ui.heroStill.hidden = false;
  ui.heroStill.onload = () => ui.heroStill.classList.add("ready");

  const label = metaText(ALBUM_META[photo.album], "label");
  ui.heroCredit.textContent = `${label ? label + " · " : ""}${t("openThis")}`;
  ui.heroCredit.href = `#${photo.id}`;
  ui.heroCredit.hidden = false;

  if (!window.RPViewer) return;
  try {
    const [scene, depth] = await Promise.all([
      loadImage(photoUrl(photo.id, "scene.jpg", photo.v)),
      loadImage(photoUrl(photo.id, "depth.jpg", photo.v)),
    ]);
    const viewer = RPViewer.create(ui.heroCanvas);
    if (!viewer.load(scene, depth, photo.anchor)) return;
    viewer.setFit("cover");
    viewer.setStrength(media.touch ? 1.9 : 1.5);
    viewer.setSway(!media.reducedMotion);
    viewer.setPaused(!state.heroVisible);
    state.heroViewer = viewer;
    ui.hero.classList.add("live");
  } catch (error) {
    // The still image stays: the page works without WebGL.
  }
}

function wireHero() {
  observe(ui.hero, (visible) => {
    state.heroVisible = visible;
    if (state.heroViewer) state.heroViewer.setPaused(!visible);
  });
  let hinted = false;
  ui.hero.addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch") return;
    const rect = ui.hero.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
    ui.hero.style.setProperty("--ana-shift", `${(x * 0.025).toFixed(3)}em`);
    if (!state.heroViewer) return;
    state.heroViewer.setTarget(x);
    state.heroViewer.notePointer();
    if (!hinted && Math.abs(x) > 0.35) {
      hinted = true;
      setTimeout(() => ui.heroHint.classList.add("gone"), 1800);
    }
  });
  ui.hero.addEventListener("pointerleave", () => {
    ui.hero.style.removeProperty("--ana-shift");
    if (state.heroViewer) state.heroViewer.notePointer(0);
  });
}

async function mountHow() {
  const photo = state.featured;
  if (!photo || !ui.how) return;
  ui.how.hidden = false;

  const pairBox = $("how-pair");
  const pair = el("img");
  pair.alt = "";
  pair.loading = "lazy";
  pair.onerror = () => {
    // No stereo pair (flat photo or a share without thumbs): show the left eye.
    pairBox.classList.remove("wiggle");
    pair.onerror = null;
    pair.src = photoUrl(photo.id, "thumb.jpg", photo.v);
  };
  pair.src = photoUrl(photo.id, photo.single ? "thumb.jpg" : "thumb_sbs.jpg", photo.v);
  if (photo.single) pairBox.classList.remove("wiggle");
  pairBox.dataset.label = t("leftRightEye");
  pairBox.appendChild(pair);

  const depthBox = $("how-depth");
  const depthImg = el("img");
  depthImg.alt = "";
  depthImg.loading = "lazy";
  depthImg.src = photoUrl(photo.id, "depth.jpg", photo.v);
  depthBox.dataset.label = t("brightNear");
  depthBox.appendChild(depthImg);

  // The plate is the scene with every object band removed: it shows what the
  // renderer puts behind the moving layers. Hidden when the build has none
  // (older share snapshot).
  const plateBox = $("how-plate");
  const plateImg = el("img");
  plateImg.alt = "";
  plateImg.loading = "lazy";
  plateImg.onerror = () => {
    plateBox.hidden = true;
  };
  plateImg.src = photoUrl(photo.id, "scene-bg.jpg", photo.v);
  plateBox.dataset.label = t("plateLabel");
  plateBox.appendChild(plateImg);

  const liveBox = $("how-live");
  liveBox.dataset.label = media.touch ? t("tiltWord") : t("moveMouse");
  const canvas = $("how-canvas");
  observe(liveBox, async (visible) => {
    state.howVisible = visible;
    if (state.howViewer) {
      state.howViewer.setPaused(!visible);
      return;
    }
    if (!visible || !window.RPViewer || liveBox.dataset.loading) return;
    liveBox.dataset.loading = "1";
    try {
      const [scene, depth] = await Promise.all([
        loadImage(photoUrl(photo.id, "scene.jpg", photo.v)),
        loadImage(photoUrl(photo.id, "depth.jpg", photo.v)),
      ]);
      const viewer = RPViewer.create(canvas);
      if (!viewer.load(scene, depth, photo.anchor)) throw new Error("WebGL");
      viewer.setFit("cover");
      viewer.setStrength(1.8);
      viewer.setSway(!media.reducedMotion);
      viewer.setPaused(!state.howVisible);
      state.howViewer = viewer;
      // Same layered renderer as the lightbox, so the demo shows the shipped
      // picture; a missing file simply leaves the single-layer mesh.
      fetchLayers(photo)
        .then(([plateScene, plateDepth, ...masks]) => {
          if (state.howViewer !== viewer) return;
          viewer.setLayers(plateScene, plateDepth, masks);
          viewer.setMaskDepths(photo.mask_depths || []);
        })
        .catch(() => {});
    } catch (error) {
      canvas.replaceWith(Object.assign(el("img"), { src: photoUrl(photo.id, "thumb.jpg", photo.v), alt: "" }));
    }
  });
  liveBox.addEventListener("pointermove", (event) => {
    if (!state.howViewer || event.pointerType === "touch") return;
    const rect = liveBox.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1;
    state.howViewer.setTarget(x);
    state.howViewer.notePointer();
  });
  liveBox.addEventListener("pointerleave", () => {
    if (state.howViewer) state.howViewer.notePointer(0);
  });
}

/* ---------- phone tilt (device orientation) ---------- */

const tilt = { active: false, base: null };

function tiltTargets() {
  if (!ui.viewer.hidden) return state.viewer ? [state.viewer] : [];
  const targets = [];
  if (state.heroViewer && state.heroVisible) targets.push(state.heroViewer);
  if (state.howViewer && state.howVisible) targets.push(state.howViewer);
  return targets;
}

function onTilt(event) {
  if (event.gamma === null || event.beta === null) return;
  const angle = (screen.orientation && screen.orientation.angle) || window.orientation || 0;
  let value = event.gamma;
  if (angle === 90) value = event.beta;
  else if (angle === -90 || angle === 270) value = -event.beta;
  if (tilt.base === null) tilt.base = value;
  // Drift the neutral position slowly, so holding the phone at any angle works.
  tilt.base += (value - tilt.base) * 0.004;
  const x = Math.max(-1, Math.min(1, (value - tilt.base) / 14));
  for (const viewer of tiltTargets()) {
    viewer.setTarget(-x);
    viewer.notePointer();
  }
}

function listenTilt(event) {
  if (event.gamma === null || event.beta === null) return;
  if (!tilt.active) {
    // The sensor answers: no permission button needed (Android, granted iOS).
    tilt.active = true;
    for (const button of document.querySelectorAll("[data-tilt]")) button.hidden = true;
  }
  onTilt(event);
}

function setupTilt() {
  if (!media.touch || !("DeviceOrientationEvent" in window)) return;
  window.addEventListener("deviceorientation", listenTilt);
  if (typeof DeviceOrientationEvent.requestPermission !== "function") return;
  // iOS only delivers orientation after a permission prompt, which needs a tap.
  // Browsers that also expose requestPermission but deliver events anyway hide
  // the button again as soon as the first reading arrives.
  for (const button of document.querySelectorAll("[data-tilt]")) {
    button.hidden = false;
    button.addEventListener("click", () => {
      DeviceOrientationEvent.requestPermission()
        .then((answer) => {
          if (answer !== "granted") return;
          for (const node of document.querySelectorAll("[data-tilt]")) node.hidden = true;
        })
        .catch(() => {});
    });
  }
}

/* ---------- small 2.5D previews ---------- */

function findPreviewTarget(node) {
  return node.closest(".tile[data-photo], .album-card[data-cover]");
}

function previewPhotoId(target) {
  return target.dataset.photo || target.dataset.cover || "";
}

function hidePreview() {
  state.previewToken += 1;
  state.preview = null;
  if (state.previewCanvas) {
    state.previewCanvas.remove();
    state.previewCanvas.hidden = true;
  }
  if (state.previewViewer) {
    state.previewViewer.setPaused(true);
    state.previewViewer.clear();
  }
  for (const node of document.querySelectorAll(".previewing")) {
    node.classList.remove("previewing");
  }
}

function pointerRatio(target, event) {
  const rect = target.getBoundingClientRect();
  return [
    ((event.clientX - rect.left) / Math.max(1, rect.width)) * 2 - 1,
    ((event.clientY - rect.top) / Math.max(1, rect.height)) * 2 - 1,
  ];
}

function tiltCard(target, event) {
  if (media.reducedMotion || media.touch) return;
  const [x, y] = pointerRatio(target, event);
  const max = target.classList.contains("album-card") ? 3 : 5;
  target.classList.add("tilting");
  target.style.setProperty("--ry", `${(x * max).toFixed(2)}deg`);
  target.style.setProperty("--rx", `${(-y * max * 0.7).toFixed(2)}deg`);
}

function untiltCard(target) {
  target.classList.remove("tilting");
  target.style.removeProperty("--rx");
  target.style.removeProperty("--ry");
}

function updatePreviewTarget(target, event) {
  if (!state.preview || state.preview.target !== target || !state.preview.viewer) return;
  const [x] = pointerRatio(target, event);
  state.preview.viewer.setTarget(x);
  state.preview.viewer.notePointer();
}

async function showPreview(target) {
  if (!target || !window.RPViewer) return;
  const id = previewPhotoId(target);
  const photo = state.manifest.find((row) => row.id === id);
  if (!photo || !photo.ok) return;
  if (state.preview && state.preview.target === target && state.preview.id === id) return;

  hidePreview();
  const token = state.previewToken;
  const canvas = state.previewCanvas || document.createElement("canvas");
  state.previewCanvas = canvas;
  canvas.className = "preview-canvas";
  canvas.setAttribute("aria-hidden", "true");
  canvas.hidden = true;  // reveal only once the new photo is on the GPU
  (target.querySelector(".album-media") || target).appendChild(canvas);
  target.classList.add("previewing");
  state.preview = { target, id, viewer: null, photo };

  try {
    const [scene, depth] = await Promise.all([
      loadImage(photoUrl(id, "scene.jpg", photo.v)),
      loadImage(photoUrl(id, "depth.jpg", photo.v)),
    ]);
    if (state.previewToken !== token || state.preview?.target !== target) return;
    if (!state.previewViewer) state.previewViewer = RPViewer.create(canvas);
    const viewer = state.previewViewer;
    if (!viewer.load(scene, depth, photo.anchor)) {
      hidePreview();
      return;
    }
    viewer.setStrength(1.25);
    viewer.setFit("cover");
    viewer.setSway(false);
    viewer.setTarget(0);
    canvas.hidden = false;
    viewer.resize();
    viewer.setPaused(false);
    state.preview.viewer = viewer;
  } catch (error) {
    hidePreview();
  }
}

function wirePreviews() {
  for (const root of [ui.grid, ui.albumCards]) {
    root.addEventListener("pointerover", (event) => {
      if (event.pointerType === "touch") return;
      const target = findPreviewTarget(event.target);
      if (target) showPreview(target);
    });
    root.addEventListener("pointermove", (event) => {
      if (event.pointerType === "touch") return;
      const target = findPreviewTarget(event.target);
      if (!target) return;
      updatePreviewTarget(target, event);
      tiltCard(target, event);
    });
    root.addEventListener("pointerout", (event) => {
      const target = findPreviewTarget(event.target);
      const next = event.relatedTarget;
      if (target && !(next instanceof Node && target.contains(next))) {
        hidePreview();
        untiltCard(target);
      }
    });
  }
}

/* ---------- views ---------- */

function showAlbums() {
  stopXr();
  hidePreview();
  ui.albumsView.hidden = false;
  ui.galleryView.hidden = true;
  closeViewer();
  document.title = t("docTitle");
  window.scrollTo(0, 0);
}

function showGallery(slug) {
  hidePreview();
  const wasHidden = ui.galleryView.hidden;
  ui.albumsView.hidden = true;
  ui.galleryView.hidden = false;
  closeViewer();
  const albumTotal = Object.keys(albumCounts()).length;
  const meta = ALBUM_META[slug] || null;
  const label = meta ? (metaText(meta, "label") || slug) : t("allPhotos");
  const sub = meta ? metaText(meta, "sub")
    : t("allPhotosSub")(state.manifest.length, albumTotal);
  if (meta && meta.url) {
    const link = el("a", "", label);
    link.href = meta.url;
    link.target = "_blank";
    link.rel = "noopener";
    ui.albumTitle.replaceChildren(link);
  } else {
    ui.albumTitle.textContent = label;
  }
  ui.albumSub.textContent = sub;
  if (!window.RP_ALBUM) document.title = `${label} · randompics.de`;
  applyAlbum(slug);
  if (wasHidden) window.scrollTo(0, 0);
}

/* ---------- viewer ---------- */

function setPressed(button, on) {
  button.setAttribute("aria-pressed", String(on));
}

function showStatus(message, isError = false) {
  ui.loading.textContent = message;
  ui.loading.classList.toggle("gone", !message);
  ui.loading.classList.toggle("error", isError);
}

// The real right eye, fetched after the photo is on screen. Optional: an older
// build or a share snapshot without the file must not fail the photo.
function loadRightEye(photo) {
  loadImage(photoUrl(photo.id, "scene-r.jpg", photo.v))
    .then((image) => {
      if (state.photo !== photo || !state.viewer) return;
      state.viewer.setRight(image, photo.disparity_px);
    })
    .catch(() => {});
}

// The layered renderer's assets: the inpainted background plate plus one matte
// per object (meta.masks, 1..8). Fetched after the photo is on screen; if any
// file is missing (older build, share snapshot) the viewer keeps the
// single-layer mesh, so nothing breaks.
function maskCount(photo) {
  // meta.masks == 0 is a photo without separable objects: no layers at all.
  // Only a manifest that predates the field (undefined) gets the legacy guess.
  if (photo.masks === undefined || photo.masks === null) return 3;
  const count = Math.round(Number(photo.masks));
  return Number.isFinite(count) && count > 0 ? Math.min(count, 8) : 0;
}

function fetchLayers(photo) {
  if (maskCount(photo) === 0) return Promise.reject(new Error("no layers"));
  // Mask and plate files keep their names across builds, and the vhost serves
  // them with max-age=3600, so a rebuilt matte would sit behind the browser's
  // copy for an hour and the page would look like nothing changed. The build
  // stamps each photo's render assets and the URL carries that stamp.
  const requests = [
    loadImage(photoUrl(photo.id, "scene-bg.jpg", photo.v)),
    loadImage(photoUrl(photo.id, "depth-bg.jpg", photo.v)),
  ];
  const count = maskCount(photo);
  for (let index = 1; index <= count; index += 1) {
    requests.push(loadImage(photoUrl(photo.id, `mask${index}.png`, photo.v)));
  }
  return Promise.all(requests);
}

function loadLayers(photo) {
  fetchLayers(photo)
    .then(([plateScene, plateDepth, ...masks]) => {
      if (state.photo !== photo || !state.viewer) return;
      state.viewer.setLayers(plateScene, plateDepth, masks);
      state.viewer.setMaskDepths(photo.mask_depths || []);
    })
    .catch(() => {});
}

async function openPhoto(id) {
  const list = currentList();
  let index = list.findIndex((p) => p.id === id);
  const photo = state.manifest.find((p) => p.id === id);
  if (!photo) return;
  const keepSbs = state.keepSbs;
  state.keepSbs = false;
  if (index < 0) index = state.manifest.findIndex((p) => p.id === id);
  const total = index >= 0 && list.includes(photo) ? list.length : state.manifest.length;
  state.index = index;
  state.photo = photo;

  ui.viewer.hidden = false;
  document.body.classList.add("locked");
  hidePreview();
  const albumLabel = metaText(ALBUM_META[photo.album], "label");
  ui.title.textContent = `${albumLabel ? albumLabel + " · " : ""}${index + 1} / ${total}`;
  ui.source.textContent = `${photoDate(photo.id)} · ${photo.ok ? "3D" : t("plain")}`;
  showStatus(t("loading"));

  setPressed(ui.depth, false);
  state.depthMode = false;
  setPressed(ui.sbs, false);
  ui.sbsview.hidden = true;
  ui.sbsview.dataset.fallback = "0";
  ui.strength.disabled = !photo.ok;
  ui.depth.disabled = !photo.ok;
  ui.sway.disabled = !photo.ok;
  ui.sbs.disabled = Boolean(photo.single);
  ui.xr.disabled = !photo.ok || Boolean(photo.single);
  ui.xrraw.disabled = !photo.ok || Boolean(photo.single);

  if (keepSbs && !photo.single) {
    setPressed(ui.sbs, true);
    ui.sbsview.dataset.fallback = "0";
    ui.sbsview.src = photoUrl(photo.id, "sbs-raw.jpg", photo.v);
    ui.sbsview.hidden = false;
  }

  if (!photo.ok) {
    if (state.xr) stopXr();   // a headset must not keep showing the old photo
    if (state.viewer) state.viewer.setPaused(true);
    ui.canvas.hidden = true;
    ui.fallback.hidden = false;
    ui.fallback.alt = t("photoAria")(photoDate(photo.id));
    ui.fallback.src = photoUrl(photo.id, "scene.jpg", photo.v);
    showStatus("");
    return;
  }

  try {
    const [scene, depth] = await Promise.all([
      loadImage(photoUrl(photo.id, "scene.jpg", photo.v)),
      loadImage(photoUrl(photo.id, "depth.jpg", photo.v)),
    ]);
    if (state.photo !== photo) return;

    if (!state.viewer) state.viewer = RPViewer.create(ui.canvas);
    if (!state.viewer.load(scene, depth, photo.anchor)) {
      if (state.xr) stopXr();
      ui.canvas.hidden = true;
      ui.fallback.hidden = false;
      ui.fallback.src = scene.src;
      ui.fallback.alt = t("photoAria")(photoDate(photo.id));
      showStatus("");
      return;
    }

    state.viewer.setStrength(state.strength);
    state.viewer.setDisparity(photo.disparity_px);
    state.viewer.setSway(state.sway);
    state.viewer.setDepthMode(false);
    if (state.xr) {
      if (state.xr.mode === "raw") {
        const [pair] = await loadRawPair(photo);
        state.xr.handle.showRaw(pair);
      } else {
        state.xr.handle.showDepth(scene, depth, photo.anchor);
      }
    }
    state.viewer.setPaused(Boolean(state.xr));
    ui.canvas.hidden = false;
    ui.fallback.hidden = true;
    showStatus("");
    loadRightEye(photo);
    loadLayers(photo);
    preloadNeighbours();
  } catch (error) {
    if (state.photo !== photo) return;   // a newer photo already took over the UI
    if (state.xr) stopXr();   // the headset must not keep the previous photo
    ui.canvas.hidden = true;
    ui.fallback.hidden = false;
    ui.fallback.alt = t("photoAria")(photoDate(photo.id));
    ui.fallback.src = photoUrl(photo.id, "scene.jpg", photo.v);
    showStatus(`${t("errorPrefix")}${error.message}`, true);
  }
}

function preloadNeighbours() {
  const list = currentList();
  const index = state.photo ? list.findIndex((p) => p.id === state.photo.id) : -1;
  if (index < 0) return;
  for (const offset of [1, -1]) {
    const neighbour = list[(index + offset + list.length) % list.length];
    if (neighbour && neighbour.ok) {
      // Same URLs (with the ?v stamp) the viewer will request, or the preload
      // fills the cache under keys nothing ever asks for.
      loadImage(photoUrl(neighbour.id, "scene.jpg", neighbour.v)).catch(() => {});
      loadImage(photoUrl(neighbour.id, "depth.jpg", neighbour.v)).catch(() => {});
    }
  }
}

function closeViewer() {
  // Stepping through photos inside an active headset session routes through
  // showGallery(); keep the page shell mounted while the session draws.
  if (state.xr) return;
  ui.viewer.hidden = true;
  document.body.classList.remove("locked");
  state.photo = null;
  state.index = -1;
  if (state.viewer) state.viewer.setPaused(true);
  if (ui.sbs.getAttribute("aria-pressed") === "true") {
    ui.sbs.click();
  }
}

function step(delta) {
  if (state.index < 0) return;
  let list = currentList();
  let index = list.findIndex((p) => p.id === state.photo.id);
  if (index < 0) {
    list = state.manifest;
    index = list.findIndex((p) => p.id === state.photo.id);
  }
  const next = (index + delta + list.length) % list.length;
  state.keepSbs = ui.sbs.getAttribute("aria-pressed") === "true";
  location.hash = list[next].id;
}

function lookAround(direction) {
  state.sway = false;
  setPressed(ui.sway, false);
  if (!state.viewer) return;
  state.viewer.setSway(false);
  state.viewer.setTarget(direction * 0.7);
  state.viewer.notePointer();
}

function route() {
  const raw = decodeURIComponent(location.hash.slice(1));
  if (!raw) {
    if (window.RP_ALBUM) { showGallery(window.RP_ALBUM.slug); return; }
    showAlbums();
    return;
  }
  if (raw.startsWith("album=")) {
    stopXr();
    showGallery(raw.slice(6));
    return;
  }
  const photo = state.manifest.find((p) => p.id === raw);
  if (photo) {
    // Keep "Alle" while stepping through all photos; otherwise open the photo's album.
    showGallery(state.album === "all" && !ui.galleryView.hidden ? "all" : photo.album);
    openPhoto(raw);
    return;
  }
  // A stale link (photo deleted, made private): land on the overview instead
  // of leaving the previous view on screen with a hash that matches nothing.
  if (window.RP_ALBUM) showGallery(window.RP_ALBUM.slug);
  else showAlbums();
}

function toggleSbs() {
  const on = ui.sbs.getAttribute("aria-pressed") !== "true";
  setPressed(ui.sbs, on);
  if (on && state.photo) {
    ui.sbsview.dataset.fallback = "0";
    ui.sbsview.src = photoUrl(state.photo.id, "sbs-raw.jpg", state.photo.v);
    ui.sbsview.hidden = false;
  } else {
    ui.sbsview.hidden = true;
  }
}

/* ---------- immersive WebXR ---------- */

function loadDepthPair(photo) {
  return Promise.all([
    loadImage(photoUrl(photo.id, "scene.jpg", photo.v)),
    loadImage(photoUrl(photo.id, "depth.jpg", photo.v)),
  ]);
}

// The raw mode feeds each eye its own half of the original stereo pair; the
// pair exists for every photo that is not a single-image import.
function loadRawPair(photo) {
  return loadImage(photoUrl(photo.id, "sbs-raw.jpg", photo.v))
    .catch(() => loadImage(photoUrl(photo.id, "sbs.jpg", photo.v)))
    .then((pair) => [pair]);
}

async function startXr(mode) {
  if (state.xr) { stopXr(); return; }
  if (!window.RPXr || !state.photo || !state.photo.ok) return;
  const attempt = (state.xrAttempt += 1);
  const photo = state.photo;
  const images = mode === "raw" ? () => loadRawPair(photo) : () => loadDepthPair(photo);

  showStatus(t("vrStarting"));
  // One renderer per canvas: a new one per start would leak a program, buffers
  // and two textures (≈13 MB) on every retry.
  if (!state.xrHandle) {
    state.xrHandle = RPXr.create(ui.xrview, [t("xrBack"), t("xrNext"), t("xrEnd")]);
  }
  const handle = state.xrHandle;
  state.xr = { handle, mode };
  setPressed(mode === "raw" ? ui.xrraw : ui.xr, true);
  try {
    const started = await handle.start({
      mode, images, anchor: photo.anchor,
      relief: 0.6 * state.strength,
      onNext: () => step(1),
      onPrev: () => step(-1),
      onEnd: endXr,
    });
    if (state.xrAttempt !== attempt) return;   // a newer click superseded this start
    if (!started || !state.xr) { endXr(); return; }
    ui.xrview.hidden = false;
    showStatus("");
    if (state.viewer) state.viewer.setPaused(true);
  } catch (error) {
    if (state.xrAttempt !== attempt) return;
    endXr();
    showStatus(`${t("vrFailed")}${error.message}`, true);
  }
}

function endXr() {
  if (!state.xr) return;
  state.xr = null;
  ui.xrview.hidden = true;
  setPressed(ui.xr, false);
  setPressed(ui.xrraw, false);
  if (state.viewer && state.photo && state.photo.ok && !ui.viewer.hidden) {
    state.viewer.setPaused(false);
  }
}

// Leaving the photo (album, overview) must close the headset session too.
function stopXr() {
  state.xrAttempt += 1;   // invalidate any start still awaiting its session
  const active = state.xr;
  if (!active) return;
  endXr();
  active.handle.end();
}

function wireUi() {
  for (const button of document.querySelectorAll("[data-lang]")) {
    button.addEventListener("click", () => {
      if (button.dataset.lang === LANG) return;
      try { localStorage.setItem("rp-lang", button.dataset.lang); } catch (error) { /* storage disabled */ }
      location.reload();
    });
  }

  ui.strength.addEventListener("input", () => {
    state.strength = Number(ui.strength.value) / 100;
    if (state.viewer) state.viewer.setStrength(state.strength);
  });

  ui.sway.addEventListener("click", () => {
    state.sway = !state.sway;
    setPressed(ui.sway, state.sway);
    if (state.viewer) state.viewer.setSway(state.sway);
  });

  ui.depth.addEventListener("click", () => {
    if (!state.photo || !state.photo.ok) return;
    state.depthMode = !state.depthMode;
    setPressed(ui.depth, state.depthMode);
    if (state.viewer) state.viewer.setDepthMode(state.depthMode);
  });

  ui.sbs.addEventListener("click", toggleSbs);
  ui.xr.addEventListener("click", () => startXr("depth"));
  ui.xrraw.addEventListener("click", () => startXr("raw"));
  ui.sbsview.addEventListener("error", () => {
    if (ui.sbsview.dataset.fallback === "1" || !state.photo) return;
    ui.sbsview.dataset.fallback = "1";
    ui.sbsview.src = photoUrl(state.photo.id, "sbs.jpg", state.photo.v);
  });

  let swipeStart = null;
  ui.sbsview.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    swipeStart = { x: event.clientX, y: event.clientY };
    ui.sbsview.setPointerCapture?.(event.pointerId);
  });
  ui.sbsview.addEventListener("pointerup", (event) => {
    if (!swipeStart) return;
    const dx = event.clientX - swipeStart.x;
    const dy = event.clientY - swipeStart.y;
    swipeStart = null;
    if (Math.abs(dx) >= 45 && Math.abs(dx) > Math.abs(dy) * 1.2) {
      step(dx < 0 ? 1 : -1);   // swipe left = next, swipe right = previous
    }
  });
  ui.sbsview.addEventListener("pointercancel", () => { swipeStart = null; });

  ui.full.addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen().catch(() => {});
  });

  ui.prev.addEventListener("click", () => step(-1));
  ui.next.addEventListener("click", () => step(1));
  ui.close.addEventListener("click", () => {
    if (ui.sbs.getAttribute("aria-pressed") === "true") { toggleSbs(); return; }
    location.hash = `album=${state.album}`;
  });

  ui.canvas.addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch" && event.buttons === 0) return;
    const x = (event.clientX / window.innerWidth) * 2 - 1;
    if (!state.viewer) return;
    state.viewer.setTarget(x);
    state.viewer.notePointer();
  });

  ui.canvas.addEventListener("pointerleave", () => {
    if (state.viewer) state.viewer.notePointer(0);
  });

  for (const link of document.querySelectorAll("[data-scroll]")) {
    link.addEventListener("click", (event) => {
      const target = $(link.dataset.scroll);
      if (!target) return;
      event.preventDefault();
      target.scrollIntoView({ behavior: media.reducedMotion ? "auto" : "smooth", block: "start" });
    });
  }

  window.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!ui.viewer.hidden) {
        if (ui.sbs.getAttribute("aria-pressed") === "true") { toggleSbs(); return; }
        location.hash = `album=${state.album}`;   // Foto -> Album
      } else if (!ui.galleryView.hidden && !window.RP_ALBUM) {
        location.hash = "";                       // Album -> Übersicht
      }
      return;
    }
    if (ui.viewer.hidden || event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target instanceof HTMLInputElement && event.target.type === "range") return;
    if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
      event.preventDefault();
      const direction = event.key === "ArrowRight" ? 1 : -1;
      if (event.shiftKey) lookAround(direction);
      else step(direction);
    } else if (event.key.toLowerCase() === "n") {
      step(1);
    } else if (event.key.toLowerCase() === "p") {
      step(-1);
    } else if (event.key.toLowerCase() === "d" && !ui.depth.disabled) {
      ui.depth.click();
    }
  });

  window.addEventListener("resize", () => {
    for (const viewer of [state.viewer, state.previewViewer, state.heroViewer, state.howViewer]) {
      if (viewer) viewer.resize();
    }
  });
  window.addEventListener("hashchange", route);
}

/** Static copy: translate every tagged node and the document chrome. */
function applyStaticLanguage() {
  document.documentElement.lang = LANG;
  for (const node of document.querySelectorAll("[data-i18n]")) {
    const value = t(node.dataset.i18n);
    if (typeof value === "string") node.textContent = value;
  }
  for (const node of document.querySelectorAll("[data-i18n-html]")) {
    const value = t(node.dataset.i18nHtml);
    if (typeof value === "string") node.innerHTML = value;
  }
  for (const [suffix, attribute] of [["aria", "aria-label"], ["title", "title"],
                                      ["alt", "alt"], ["placeholder", "placeholder"]]) {
    for (const node of document.querySelectorAll(`[data-i18n-${suffix}]`)) {
      const value = t(node.dataset[`i18n${suffix[0].toUpperCase()}${suffix.slice(1)}`]);
      if (typeof value === "string") node.setAttribute(attribute, value);
    }
  }
  for (const button of document.querySelectorAll("[data-lang]")) {
    button.setAttribute("aria-pressed", String(button.dataset.lang === LANG));
  }
  document.title = t("docTitle");
  const description = document.querySelector('meta[name="description"]');
  if (description) description.setAttribute("content", t("metaDescription"));
}

async function init() {
  applyStaticLanguage();
  wireUi();
  wirePreviews();
  wireHero();
  await loadAlbumMeta();
  await loadCoverIds();
  if (window.RPXr) {
    RPXr.supported().then((ok) => {
      ui.vrNote.innerHTML = t(ok ? "vrReady" : "vrBest");
      ui.vrNote.hidden = false;
      if (!ok) return;
      ui.xr.hidden = false;
      ui.xrraw.hidden = false;
    }).catch(() => {
      ui.vrNote.innerHTML = t("vrBest");
      ui.vrNote.hidden = false;
    });
  } else {
    ui.vrNote.innerHTML = t("vrBest");
    ui.vrNote.hidden = false;
  }
  if (media.reducedMotion) {
    state.sway = false;
    setPressed(ui.sway, false);
  }
  // Touch devices have no hover: the ambient sway is the only depth cue, so start
  // at the slider maximum (desktop keeps the gentler default).
  if (window.matchMedia("(pointer: coarse)").matches) {
    ui.strength.value = ui.strength.max;
    state.strength = Number(ui.strength.max) / 100;
    ui.hint.textContent = t("touchHint");
  }
  try {
    const response = await fetch("photos/manifest.json", { cache: "no-cache" });
    if (!response.ok) throw new Error(`manifest: HTTP ${response.status}`);
    state.manifest = await response.json();
  } catch (error) {
    ui.viewer.hidden = false;
    showStatus(`${t("galleryFailed")}${error.message}`, true);
    return;
  }
  for (const node of document.querySelectorAll("#total, #cta-total")) {
    node.textContent = String(state.manifest.length);
  }
  if (window.RP_ALBUM) {
    document.querySelector(".back").hidden = true;
    const shareLabel = metaText(ALBUM_META[window.RP_ALBUM.slug], "label") || window.RP_ALBUM.label;
    document.title = `${shareLabel} · randompics.de`;
  }
  renderGrid();
  renderAlbums();
  const shown = renderAlbumCards();
  $("album-total").textContent = String(shown || Object.keys(albumCounts()).length);
  setupTilt();
  route();
  if (!window.RP_ALBUM) {
    state.featured = pickFeatured();
    mountHero();
    mountHow();
  }
  setTimeout(() => ui.hint.classList.add("gone"), 6000);
}

init();
