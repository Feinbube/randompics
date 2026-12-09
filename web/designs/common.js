// Shared renderer for the design variants: loads the real manifest and builds
// album sections + a lightbox. Styling lives entirely in each variant's CSS.
(function () {
  const base = window.RP_BASE || "../../";
  const root = document.getElementById("albums");
  const labels = document.getElementById("album-nav");
  let photos = [];
  let cursor = -1;

  const lightbox = document.createElement("div");
  lightbox.id = "lightbox";
  lightbox.hidden = true;
  lightbox.innerHTML =
    '<button class="lb-close" type="button" aria-label="Schließen">×</button>' +
    '<button class="lb-prev" type="button" aria-label="Zurück">‹</button>' +
    '<img id="lb-img" alt="">' +
    '<button class="lb-next" type="button" aria-label="Weiter">›</button>' +
    '<button class="lb-sbs" type="button">3D-Brille: SBS</button>' +
    '<p id="lb-caption"></p>';

  let showSbs = false;

  function setImage() {
    const photo = photos[cursor];
    if (!photo) return;
    document.getElementById("lb-img").src =
      base + "photos/" + photo.id + "/" + (showSbs ? "sbs.jpg" : "scene.jpg");
  }

  function open(index) {
    cursor = index;
    showSbs = false;
    lightbox.querySelector(".lb-sbs").textContent = "3D-Brille: SBS";
    setImage();
    const photo = photos[index];
    document.getElementById("lb-caption").textContent =
      (photo.albumLabel || "") + " · " + photo.id.slice(0, 8);
    lightbox.hidden = false;
    document.body.classList.add("lb-open");
  }

  function close() {
    lightbox.hidden = true;
    document.body.classList.remove("lb-open");
  }

  function step(delta) {
    if (!photos.length) return;
    open((cursor + delta + photos.length) % photos.length);
  }

  function dateOf(id) {
    return id.slice(0, 4) + "-" + id.slice(4, 6) + "-" + id.slice(6, 8);
  }

  Promise.all([
    fetch(base + "photos/manifest.json", { cache: "no-cache" }).then((response) => response.json()),
    fetch(base + "albums.json", { cache: "no-cache" })
      .then((response) => (response.ok ? response.json() : {}))
      .catch(() => ({})),
  ])
    .then(([manifest, meta]) => {
      const byAlbum = new Map();
      for (const photo of manifest) {
        if (!byAlbum.has(photo.album)) byAlbum.set(photo.album, []);
        byAlbum.get(photo.album).push(photo);
      }

      for (const [slug, rows] of byAlbum) {
        const info = meta[slug] || { label: slug };
        const section = document.createElement("section");
        section.className = "album";
        section.id = "album-" + slug;

        const head = document.createElement("div");
        head.className = "album-head";
        head.innerHTML =
          "<h2>" + info.label + "</h2>" +
          (info.sub ? '<p class="sub">' + info.sub + "</p>" : "") +
          '<p class="count">' + rows.length + " Fotos</p>";
        section.appendChild(head);

        const grid = document.createElement("div");
        grid.className = "grid";
        rows.forEach((photo) => {
          photo.albumLabel = info.label;
          const tile = document.createElement("a");
          tile.className = "tile";
          tile.href = "#";
          tile.dataset.id = photo.id;
          tile.setAttribute("aria-label", "Foto " + photo.id);
          const img = document.createElement("img");
          img.src = base + "photos/" + photo.id + "/thumb.jpg";
          img.alt = "";
          img.loading = "lazy";
          tile.appendChild(img);
          tile.addEventListener("click", (event) => {
            event.preventDefault();
            open(photos.indexOf(photo));
          });
          grid.appendChild(tile);
          photos.push(photo);
        });
        section.appendChild(grid);
        root.appendChild(section);

        if (labels) {
          const link = document.createElement("a");
          link.href = "#album-" + slug;
          link.textContent = info.label;
          labels.appendChild(link);
        }
      }

      const counter = document.getElementById("total");
      if (counter) counter.textContent = String(manifest.length);
    })
    .catch((error) => {
      root.textContent = "Galerie nicht ladbar: " + error.message;
    });

  lightbox.querySelector(".lb-close").addEventListener("click", close);
  lightbox.querySelector(".lb-prev").addEventListener("click", () => step(-1));
  lightbox.querySelector(".lb-next").addEventListener("click", () => step(1));
  lightbox.querySelector(".lb-sbs").addEventListener("click", (event) => {
    showSbs = !showSbs;
    event.currentTarget.textContent = showSbs ? "2.5D-Ansicht" : "3D-Brille: SBS";
    setImage();
  });
  lightbox.addEventListener("click", (event) => {
    if (event.target === lightbox) close();
  });
  document.addEventListener("keydown", (event) => {
    if (lightbox.hidden) return;
    if (event.key === "Escape") close();
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  });
  document.body.appendChild(lightbox);

  // Hover-free proof that this is a stereo gallery: alternate the two eyes of
  // the SBS pair. That is what others do (StereoViewer hover-wiggle, NYPL
  // Stereogranimator) and it reads as 3D at a glance.
  function mountWiggle(container) {
    const id = container.dataset.photo;
    if (!id) return;
    const img = document.createElement("img");
    img.alt = "";
    img.onerror = function () {
      const figure = container.closest(".hero-demo");
      if (figure) figure.remove();
    };
    img.src = base + "photos/" + id + "/sbs.jpg";
    container.appendChild(img);
  }
  document.querySelectorAll(".wiggle").forEach(mountWiggle);

  window.RP_DATE = dateOf;
})();
